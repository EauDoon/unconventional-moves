"""Synthetic language-practice regressions for checkpoint review."""
import copy
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from decimal import Decimal, localcontext

import test_workflow as fixtures
import moves


class CheckpointReviewTests(unittest.TestCase):
    def test_selection_switch_compares_choices_even_when_moves_are_unchanged(self):
        self.plan["moves"][1]["experiment"]["max_minutes"] = 40
        revised = dict(self.plan, selected_move_id="move-02", moves=self.plan["moves"][::-1])
        result = moves.compare_plans(self.plan, revised)
        self.assertEqual(result["changed_moves"], [])
        impact = result["selection_switch"]
        self.assertEqual(impact["time_delta"]["max_minutes"], 20)
        self.assertEqual(impact["after"]["stop_condition"], self.plan["moves"][1]["stop_condition"])
        self.assertIsNone(moves.compare_plans(self.plan, self.plan)["selection_switch"])
        self.assertIsNone(moves.compare_plans(fixtures.example(), self.plan)["selection_switch"])

    def test_revision_tracks_document_replacement_by_claim(self):
        a = dict(title="Synthetic note", url="https://example.org/a", supports="First")
        b = dict(a, supports="Other")
        before = dict(self.plan, sources=[a, b, dict(a, url=a["url"] + "#2")])
        after = dict(self.plan, sources=[dict(b, url="https://EXAMPLE.org:443/a#3"),
                                       dict(a, url=a["url"] + "?new")])
        self.assertEqual(moves.compare_plans(before, after)["support_changes"], [
            dict(supports="First", removed=[[1, 3]], added=[[2]], retained_documents=0)])
        self.assertEqual(moves.compare_plans(before, dict(before, sources=[b, a]))["support_changes"], [])

    def test_timeline_csv_preserves_missing_measurements_and_earlier_stops(self):
        observations = [{**self.first, "observed_value": None, "stop_triggered": True}, self.second]
        original = copy.deepcopy(observations)
        rows = list(csv.DictReader(io.StringIO(moves.timeline_csv(self.plan, observations))))
        self.assertEqual(len(rows), 2)
        self.assertEqual([row["checkpoint"] for row in rows], ["1", "2"])
        self.assertEqual(rows[0]["observed_value"], "")
        self.assertEqual(rows[0]["target_met"], "")
        self.assertEqual(rows[0]["measurement_available"], "False")
        self.assertEqual(rows[1]["observed_value"], str(self.second["observed_value"]))
        self.assertEqual(rows[1]["target_met"], "True")
        self.assertEqual(rows[1]["decision"], "'stop_and_review")
        self.assertEqual(rows[1]["stop_reasons"], "'declared_stop_condition_triggered")
        self.assertEqual(rows[1]["after_stop"], "True")
        self.assertEqual(rows[1]["plan_sha256"], "'" + moves.plan_digest(self.plan))
        self.assertEqual(rows[1]["review_state"], "'human_review_required")
        self.assertEqual(observations, original)

    def test_timeline_csv_quotes_authored_cells_and_preserves_decimal_progress(self):
        first = {**self.first, "elapsed_hours": 0.03, "active_minutes": 1.8,
                 "notes": '\n=HYPERLINK("https://example.org")\nSynthetic, "only"', "observed_value": 0}
        rows = list(csv.DictReader(io.StringIO(moves.timeline_csv(self.plan, [first]))))
        self.assertEqual(rows[0]["notes"], "'" + first["notes"])
        self.assertEqual(rows[0]["interval_hours"], "'0.03")
        self.assertEqual(rows[0]["interval_active_minutes"], "'1.8")
        self.assertEqual(rows[0]["interval_activity_fraction"], "'1")
        self.assertEqual(rows[0]["progress_fraction"], "'0")
        self.assertEqual(rows[0]["observed_value"], "0")
        self.assertEqual(rows[0]["measurement_available"], "True")
        self.assertEqual(rows[0]["target_met"], "False")

    def test_timeline_csv_stop_history_is_cumulative_not_retroactive(self):
        self.plan["moves"][0]["experiment"].update(exposure="consenting_participants", baseline=10,
                                                    target=2, direction="decrease")
        first = {**self.first, "plan_sha256": moves.plan_digest(self.plan), "consent_confirmed": True,
                 "observed_value": 6, "elapsed_hours": 0, "active_minutes": 0}
        second = {**first, "elapsed_hours": 1, "consent_confirmed": False, "observed_value": 2}
        third = {**second, "elapsed_hours": 2, "consent_confirmed": True, "observed_value": 1}
        rows = list(csv.DictReader(io.StringIO(moves.timeline_csv(self.plan, [first, second, third]))))
        self.assertEqual([row["decision"] for row in rows],
                         ["'review_observation", "'stop_and_review", "'stop_and_review"])
        self.assertEqual([row["after_stop"] for row in rows], ["False", "False", "True"])
        self.assertEqual(rows[0]["interval_activity_fraction"], "")
        self.assertEqual(rows[0]["progress_fraction"], "'0.5")
        self.assertEqual(rows[1]["target_met"], "True")
        self.assertEqual(rows[2]["stop_reasons"], "'consent_not_confirmed")
        self.assertEqual(rows[2]["consent_confirmed"], "True")

    def test_timeline_csv_cli_defaults_to_json_and_rejects_invalid_history(self):
        runner = fixtures.FullWorkflowTests()
        with tempfile.TemporaryDirectory() as td:
            directory = Path(td)
            plan, history, output = [directory / name for name in ("plan.json", "history.json", "history.csv")]
            plan.write_text(json.dumps(self.plan), encoding="utf-8")
            history.write_text(json.dumps([self.first, self.second]), encoding="utf-8")
            result = runner.run_cli("timeline", plan, history)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(len(json.loads(result.stdout)["checkpoints"]), 2)
            result = runner.run_cli("timeline", plan, history, "--format", "csv", "--output", output)
            self.assertEqual(result.returncode, 0, result.stderr)
            original = output.read_bytes()
            self.assertEqual(len(list(csv.DictReader(io.StringIO(original.decode("utf-8"))))), 2)
            result = runner.run_cli("timeline", plan, history, "--format", "csv", "--output", output)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(output.read_bytes(), original)
            for invalid in ([], [self.second, self.first], [{**self.first, "plan_sha256": "wrong"}]):
                history.write_text(json.dumps(invalid), encoding="utf-8")
                result = runner.run_cli("timeline", plan, history, "--format", "csv", "--output", directory / "invalid.csv")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertFalse((directory / "invalid.csv").exists())

    def test_mixed_numeric_types_use_declared_decimal_target_comparisons(self):
        experiment = self.plan["moves"][0]["experiment"]
        for baseline, direction, observed, attained in (
                (0, "increase", 10**100, True),
                (10**101, "decrease", 10**100 + 1, False)):
            experiment.update(baseline=baseline, target=1e100, direction=direction)
            self.assertEqual(fixtures.validate_plan_data(self.plan), [])
            observation = {**self.first, "observed_value": observed,
                           "plan_sha256": moves.plan_digest(self.plan)}
            review = moves.evaluate_outcome(self.plan, observation)
            self.assertIs(review["target_met"], attained)
            self.assertTrue(moves.verify_handoff(moves.handoff_bundle(self.plan, observation))["consistent"])
            self.assertIs(moves.review_timeline(self.plan, [observation])["measurement_summary"]["latest_checkpoint_target_met"], attained)

    def test_withdrawn_consent_remains_a_stop_after_later_confirmation(self):
        self.plan["moves"][0]["experiment"]["exposure"] = "consenting_participants"
        first = {**self.first, "plan_sha256": moves.plan_digest(self.plan), "consent_confirmed": False}
        second = {**self.second, "plan_sha256": moves.plan_digest(self.plan), "consent_confirmed": True}
        result = moves.review_timeline(self.plan, [first, second])
        self.assertTrue(result["measurement_summary"]["latest_checkpoint_target_met"])
        self.assertEqual(result["decision"], "stop_and_review")
        self.assertIn("consent_not_confirmed", result["reasons"])
        self.assertTrue(result["checkpoints"][1]["after_stop"])
        self.assertIn("consent_not_confirmed", moves.review_limits(self.plan, [first, second])["reasons"])

    def test_outcome_exact_decimal_elapsed_time_is_shared_by_all_review_paths(self):
        observation = {**self.first, "elapsed_hours": 0.03, "active_minutes": 1.8}
        self.assertEqual(moves.evaluate_outcome(self.plan, observation)["decision"], "review_observation")
        self.assertTrue(moves.verify_handoff(moves.handoff_bundle(self.plan, observation))["consistent"])
        self.assertEqual(len(moves.append_checkpoint(self.plan, observation, [])), 1)
        with self.assertRaises(ValueError):
            moves.evaluate_outcome(self.plan, {**observation, "active_minutes": 1.800001})

    def test_debrief_locates_new_stops_and_keeps_prior_stops_after_target(self):
        rows = [{**self.first, "observed_value": None, "stop_triggered": True},
                self.second,
                {**self.second, "elapsed_hours": 48, "active_minutes": 20, "observed_value": 0}]
        rendered = moves.render_debrief(self.plan, rows)
        _, first, second, third = rendered.split("## Checkpoint ")
        self.assertIn("Target status: unmeasured", first)
        self.assertIn("New stop reasons: declared stop condition triggered", first)
        self.assertNotIn("active time limit reached", first)
        self.assertIn("Target status: met", second)
        self.assertIn("New stop reasons: none", second)
        self.assertIn("Stops in effect: declared stop condition triggered", second)
        self.assertIn("Target status: missed", third)
        self.assertIn("New stop reasons: active time limit reached, experiment window ended", third)
        self.assertIn("Stops in effect: active time limit reached, declared stop condition triggered, experiment window ended", third)

    def test_debrief_does_not_backdate_or_repeat_a_stop(self):
        stop = {**self.second, "stop_triggered": True}
        rows = [self.first, stop, {**stop, "elapsed_hours": 1}]
        _, first, second, third = moves.render_debrief(self.plan, rows).split("## Checkpoint ")
        self.assertIn("Stops in effect: none", first)
        self.assertIn("New stop reasons: declared stop condition triggered", second)
        self.assertIn("New stop reasons: none", third)
        self.assertIn("Stops in effect: declared stop condition triggered", third)

    def test_debrief_includes_evidence_and_escapes_authored_markup(self):
        first = {**self.first, "stop_triggered": True, "notes": '<script>synthetic</script> [link](https://example.org)'}
        rendered = moves.render_debrief(self.plan, [first, self.second])
        self.assertIn("stop_and_review", rendered)
        self.assertIn("After earlier stop: True", rendered)
        self.assertIn(moves.plan_digest(self.plan), rendered)
        self.assertNotIn("<script>", rendered)
        self.assertNotIn("[link](", rendered)
        self.assertIn("alternative explanation", rendered)
        self.assertIn("Rollback:", rendered)
        self.assertIn("None supplied.", rendered)

    def test_new_commands_run_end_to_end_and_reject_mixed_handoff_inputs(self):
        with tempfile.TemporaryDirectory() as td:
            directory = Path(td)
            plan, observation, history, bundle = [directory / name for name in ("plan.json", "observation.json", "history.json", "bundle.json")]
            plan.write_text(json.dumps(self.plan), encoding="utf-8")
            observation.write_text(json.dumps(self.first), encoding="utf-8")
            runner = fixtures.FullWorkflowTests()
            commands = [("record", plan, observation, "--output", history),
                        ("limits", plan, history), ("table", plan), ("table", plan, "--format", "csv"),
                        ("screen", plan, "--max-minutes", 20, "--exposure", "self_only", "--max-start-hours", 24, "--max-duration-hours", 48),
                        ("handoff", plan, "--timeline", history, "--output", bundle),
                        ("verify-handoff", bundle), ("debrief", plan, history, "--output", directory / "debrief.md")]
            for command in commands:
                result = runner.run_cli(*command)
                self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Human learning review", (directory / "debrief.md").read_text(encoding="utf-8"))
            result = runner.run_cli("handoff", plan, "--timeline", history, "--observation", observation, "--output", directory / "invalid.json")
            self.assertEqual(result.returncode, 2)
            self.assertFalse((directory / "invalid.json").exists())

    def test_whole_timeline_handoff_preserves_stops_and_detects_partial_tampering(self):
        first = {**self.first, "stop_triggered": True}
        bundle = moves.timeline_handoff(self.plan, [first, self.second])
        result = moves.verify_handoff(json.loads(json.dumps(bundle)))
        self.assertEqual(result["checkpoint_count"], 2)
        self.assertTrue(result["human_review_required"])
        self.assertEqual(bundle["timeline_review"]["decision"], "stop_and_review")
        for field in ("observations", "timeline_review", "observations_sha256"):
            bad = copy.deepcopy(bundle)
            if field == "observations":
                bad[field][0]["notes"] = "Altered synthetic note"
            elif field == "timeline_review":
                bad[field]["decision"] = "continue"
            else:
                bad[field] = "wrong"
            with self.assertRaises(ValueError):
                moves.verify_handoff(bad)
        self.assertTrue(moves.verify_handoff(moves.handoff_bundle(self.plan, self.first))["consistent"])
        oversized = {**self.first, "notes": "x" * moves.MAX_PLAN_BYTES}
        with self.assertRaisesRegex(ValueError, "byte limit"):
            moves.timeline_handoff(self.plan, [oversized])

    def test_portfolio_table_preserves_order_and_quotes_spreadsheet_text(self):
        self.plan["moves"][0]["title"] = '\n=HYPERLINK("https://example.org")'
        self.plan["moves"][0]["experiment"]["metric"] = 'Practice, "blocks"\nper day'
        rows = moves.portfolio_rows(self.plan)
        self.assertEqual([row["move_id"] for row in rows], [move["id"] for move in self.plan["moves"]])
        self.assertEqual(sum(row["selected"] for row in rows), 1)
        parsed = list(csv.DictReader(io.StringIO(moves.portfolio_csv(self.plan))))
        self.assertEqual(len(parsed), 5)
        self.assertEqual(parsed[0]["title"], "'" + rows[0]["title"])
        self.assertEqual(parsed[0]["metric"], "'" + rows[0]["metric"])
        self.assertEqual(parsed[0]["baseline"], "0")
        self.assertEqual(rows[0]["review_state"], "human_review_required")
        with self.assertRaises(ValueError):
            moves.portfolio_rows(fixtures.example())

    def test_sources_identify_repeated_citations_without_merging_distinct_paths(self):
        self.plan["sources"] = [{"title": "Synthetic language source", "url": url, "publisher": publisher,
                                  "supports": "Practice hypothesis", "date": "2026-09-10"}
                                 for url, publisher in [("https://example.org/Study#one", " Example  Publisher "),
                                    ("https://EXAMPLE.org/Study#two", "example publisher"),
                                    ("https://example.org/study", ""), ("https://example.org/Study?q=2", "")]]
        result = moves.audit_sources(self.plan, "2026-09-11", 30)
        self.assertEqual(result["repeated_url_groups"], [[1, 2]])
        self.assertEqual(result["shared_declared_publisher_groups"], [[1, 2]])
        self.assertTrue(result["independence_review_required"])
        self.assertTrue(result["human_verification_required"])
        self.assertEqual(len(result["sources"]), 4)

    def test_source_review_window_preserves_claims_and_excludes_future_sources(self):
        dates = ["2024-02-27", "2024-02-28", "2024-03-01", "2024-02-29", "invalid"]
        self.plan["sources"] = [
            {"title": "Synthetic citation", "url": f"https://example.org/{index}", "date": day,
             "supports": "Practice" if index < 3 else "practice"}
            for index, day in enumerate(dates)]
        baseline = moves.audit_sources(self.plan, "2024-02-29", 2)
        extended = moves.audit_sources(self.plan, "2024-02-29", 2, "2024-03-02")
        window = extended.pop("review_window")
        self.assertEqual(extended, baseline)
        self.assertEqual(window, {"through": "2024-03-02", "claims": [
            {"supports": "Practice", "sources": [1, 2, 3], "within_at_start": [1, 2], "within_at_end": [],
             "first_uncovered": "2024-03-02"},
            {"supports": "practice", "sources": [4, 5], "within_at_start": [4], "within_at_end": [4],
             "first_uncovered": None}]})

    def test_dated_review_slots_and_minimum_relief_follow_claim_deadlines(self):
        self.plan["sources"] = [
            {"title": "Note", "url": f"https://example.org/{i}", "supports": str(i), "date": "2026-12-" + day}
            for i, day in enumerate(["06", "06", "09", "09", "09"])]
        run = fixtures.FullWorkflowTests().run_cli
        start, end = "2026-12-10", "2026-12-13"
        with tempfile.TemporaryDirectory() as td:
            path = Path(td, "plan.json")
            path.write_text(json.dumps(self.plan), encoding="utf-8")
            base = ("sources", path, "--as-of", start, "--max-age-days", "3", "--review-through", end)
            args = (*base, "--reviews-per-day", "1")
            add = ("--extra-reviews", start, "1")

            def schedule(*options):
                return json.loads(run(*args, *options).stdout)["review_window"]["schedule"]

            closed = ("--unavailable-on", "2026-12-11")
            remedy = schedule(*closed)["recovery"]
            self.assertEqual(remedy, {"extra_reviews": [{"date": start, "count": 1}, {"date": end, "count": 1}],
                                      "blocked_claims": []})
            fixed = schedule(*closed, *add, "--extra-reviews", end, "1")
            self.assertEqual((fixed["unscheduled"], fixed["minimum_daily_capacity"]), (0, 1))
            self.assertEqual(fixed["recovery"]["extra_reviews"], [])
            self.assertEqual(schedule("--extra-reviews", end, "6")["unscheduled"], 1)
            blocked = schedule("--unavailable-on", start)
            self.assertEqual(blocked["recovery"], {"extra_reviews": [], "blocked_claims": [1, 2]})
            self.assertIsNone(blocked["minimum_daily_capacity"])
            loss = json.loads(run(*args, *add, "--without-document", "3").stdout)
            self.assertEqual(loss["review_window"]["schedule"]["unscheduled"], 0)
            self.assertEqual(loss["document_loss"]["schedule"]["unscheduled"], 1)
            out = Path(td, "invalid.json")
            for cmd in ((*base, *add), (*args, *add, *add), (*args, *add, "--unavailable-on", start),
                        (*args, "--extra-reviews", start, "0"), (*args, "--extra-reviews", end, "1.5"),
                        (*args, "--extra-reviews", "2026-12-14", "1")):
                self.assertNotEqual(run(*cmd, "--output", out).returncode, 0)
                self.assertFalse(out.exists())

    def test_blocked_days_can_make_a_deadline_impossible_but_leave_later_slots(self):
        self.plan["sources"] = [
            {"title": "Synthetic note", "url": f"https://example.org/{i}", "supports": str(i), "date": day}
            for i, day in enumerate(["2026-12-06", "2026-12-09", "2026-12-09", "2026-12-09"])]
        start, closed, end = "2026-12-10", "2026-12-11", "2026-12-13"
        def schedule(*days):
            return moves.audit_sources(self.plan, start, 3, end, reviews_per_day=2,
                                       unavailable_on=days)["review_window"]["schedule"]
        self.assertEqual(schedule(closed)["minimum_daily_capacity"], 2)
        blocked = schedule(closed, start, start)
        self.assertIsNone(blocked["minimum_daily_capacity"])
        self.assertEqual(blocked["unavailable_on"], [start, closed])
        self.assertEqual([r["review_on"] for r in blocked["reviews"]], [None, "2026-12-12", "2026-12-12", end])
        self.assertEqual(schedule(start, closed, "2026-12-12", end)["unscheduled"], 4)
        with self.assertRaises(ValueError):
            schedule("2026-12-14")
        with self.assertRaises(ValueError):
            moves.audit_sources(self.plan, start, 3, end, unavailable_on=[closed])

    def test_publisher_withdrawal_includes_url_twins_and_replans_on_the_same_calendar(self):
        self.plan["sources"] = [
            {"title": "Synthetic citation", "url": "https://example.org/" + path, "supports": str(i),
             "date": "2026-12-10", "publisher": pub}
            for i, (path, pub) in enumerate([("a#1", "Example Press"), ("b", "EXAMPLE PRESS"),
                                            ("a#2", "Other"), ("c", "Other")])]
        run = fixtures.FullWorkflowTests().run_cli
        with tempfile.TemporaryDirectory() as td:
            path = Path(td, "plan.json")
            path.write_text(json.dumps(self.plan), encoding="utf-8")
            args = ("sources", path, "--as-of", "2026-12-10", "--max-age-days", "3", "--min-publishers", "1",
                    "--review-through", "2026-12-13", "--reviews-per-day", "1", "--unavailable-on", "2026-12-11")
            loss = ("--without-publisher", "example   press")
            result = json.loads(run(*args, *loss).stdout)
            projected = result.pop("document_loss")
            self.assertEqual(result, json.loads(run(*args).stdout))
            self.assertEqual(projected.pop("excluded_publishers"), ["Example Press"])
            self.assertEqual(projected["excluded_sources"], [1, 2, 3])
            self.assertEqual(projected["schedule"]["unscheduled"], 2)
            manual = run(*args, "--without-document", "1", "--without-document", "2")
            self.assertEqual(projected, json.loads(manual.stdout)["document_loss"])
            both = run(*args, *loss, "--without-document", "4")
            self.assertEqual(json.loads(both.stdout)["document_loss"]["excluded_sources"], [1, 2, 3, 4])
            self.assertNotEqual(run(*args, "--without-publisher", "Missing").returncode, 0)

    def test_document_withdrawal_and_daily_claim_reviews(self):
        self.plan["sources"] = [
            {"title": "Synthetic citation", "url": "https://example.org/" + path, "supports": claim,
             "date": "2026-12-" + day, "publisher": pub}
            for claim, day, path, pub in [("A", "10", "one#A", "X"), ("A", "09", "two", "Y"),
                                        ("B", "10", "one#B", "X"), ("B", "08", "three", "Z"),
                                        ("C", "07", "four", "W"), ("D", "12", "five", "Z")]]
        run = fixtures.FullWorkflowTests().run_cli
        with tempfile.TemporaryDirectory() as td:
            path = Path(td, "plan.json")
            path.write_text(json.dumps(self.plan), encoding="utf-8")
            args = ("sources", path, "--as-of", "2026-12-10", "--max-age-days", "3",
                    "--review-through", "2026-12-13")
            baseline = json.loads(run(*args).stdout)
            cmd = (*args, "--without-document", "3", "--reviews-per-day", "1")
            result = run(*cmd)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report["review_window"]["claims"], baseline["review_window"]["claims"])
            loss = report["document_loss"]
            self.assertEqual(loss["excluded_sources"], [1, 3])
            self.assertEqual([row["first_uncovered"] for row in loss["claims"]],
                             ["2026-12-13", "2026-12-12", "2026-12-11", "2026-12-10"])
            self.assertEqual([r["claim"] for r in loss["schedule"]["reviews"]], [4, 3, 2, 1])
            joint = json.loads(run(*cmd, "--without-document", "2").stdout)["document_loss"]
            self.assertEqual(joint["schedule"]["minimum_daily_capacity"], 2)
            self.assertEqual([r["review_on"] for r in joint["schedule"]["reviews"]],
                             ["2026-12-10", None, "2026-12-11", "2026-12-12"])
            out = Path(td, "unused.json")
            for flag, value in (("--without-document", "7"), ("--reviews-per-day", "0")):
                self.assertNotEqual(run(*args, flag, value, "--output", out).returncode, 0)
                self.assertFalse(out.exists())
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), self.plan)

    def test_cli_reports_first_publisher_shortfall_before_the_last_source_expires(self):
        self.plan["sources"] = [
            {"title": "Synthetic citation", "url": f"https://example.test/{i}", "supports": claim,
             "date": "2026-12-" + day, "publisher": publisher}
            for i, (claim, day, publisher) in enumerate([
                ("Practice", "02", "Café Press"), ("Practice", "08", "Cafe\u0301  PRESS"),
                ("Practice", "04", "Study Group"), ("Practice", "11", "Future"),
                ("Practice", "08", ""), ("Recall", "07", "Study Group")])]
        runner = fixtures.FullWorkflowTests()
        with tempfile.TemporaryDirectory() as td:
            path = Path(td, "plan.json")
            path.write_text(json.dumps(self.plan), encoding="utf-8")
            args = ("sources", path, "--as-of", "2026-12-08", "--max-age-days", "10",
                    "--review-through", "2026-12-16")
            result = runner.run_cli(*args, "--min-publishers", "2")
            self.assertEqual(result.returncode, 0, result.stderr)
            first, second = json.loads(result.stdout)["review_window"]["claims"]
            self.assertIsNone(first["first_uncovered"])
            self.assertEqual(first["publisher_coverage"], {
                "minimum": 2, "at_start": 2, "at_end": 1, "first_below_minimum": "2026-12-15",
                "source_groups_at_start": [[1, 2], [3]]})
            self.assertEqual(second["publisher_coverage"]["first_below_minimum"], "2026-12-08")
            single = runner.run_cli(*args, "--min-publishers", "1")
            self.assertIsNone(json.loads(single.stdout)["review_window"]["claims"][0]
                              ["publisher_coverage"]["first_below_minimum"])
            today = runner.run_cli(*args[:-2], "--min-publishers", "2")
            window = json.loads(today.stdout)["review_window"]
            self.assertEqual(window["through"], "2026-12-08")
            self.assertIsNone(window["claims"][0]["publisher_coverage"]["first_below_minimum"])
            self.assertNotEqual(runner.run_cli(*args, "--min-publishers", "0").returncode, 0)

    def test_single_publisher_loss_moves_multiple_claim_dates_without_double_counting(self):
        self.plan["sources"] = [
            {"title": "Synthetic citation", "url": f"https://example.test/{i}", "supports": claim,
             "date": "2026-12-" + day, "publisher": publisher}
            for i, (claim, day, publisher) in enumerate([
                ("Timing", "01", "Shared"), ("Timing", "08", " Shared "),
                ("Timing", "07", "Backup"), ("Timing", "02", "Early"),
                ("Recall", "08", "SHARED"), ("Recall", "06", "Last"), ("Recall", "09", "Future"),
                ("Tied", "05", "Shared"), ("Tied", "05", "Second"), ("Tied", "05", "Third")])]
        with tempfile.TemporaryDirectory() as td:
            path = Path(td, "plan.json")
            path.write_text(json.dumps(self.plan), encoding="utf-8")
            result = fixtures.FullWorkflowTests().run_cli(
                "sources", path, "--as-of", "2026-12-08", "--max-age-days", "10",
                "--review-through", "2026-12-18", "--min-publishers", "2")
            self.assertEqual(result.returncode, 0, result.stderr)
            window = json.loads(result.stdout)["review_window"]
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), self.plan)
        self.assertEqual(window["single_publisher_losses"], [
            {"publisher": "Shared", "impacts": [
                {"claim": 1, "sources": [1, 2], "baseline": "2026-12-18", "without_publisher": "2026-12-13"},
                {"claim": 2, "sources": [5], "baseline": "2026-12-17", "without_publisher": "2026-12-08"}]},
            {"publisher": "Backup", "impacts": [
                {"claim": 1, "sources": [3], "baseline": "2026-12-18", "without_publisher": "2026-12-13"}]},
            {"publisher": "Last", "impacts": [
                {"claim": 2, "sources": [6], "baseline": "2026-12-17", "without_publisher": "2026-12-08"}]},
        ])
        today = moves.audit_sources(self.plan, "2026-12-08", 10, min_publishers=2)["review_window"]
        self.assertEqual([loss["publisher"] for loss in today["single_publisher_losses"]], ["Shared", "Last"])
        self.assertIsNone(today["single_publisher_losses"][0]["impacts"][0]["baseline"])
        uncovered = moves.audit_sources(self.plan, "2026-12-08", 10, min_publishers=4)["review_window"]
        self.assertEqual(uncovered["single_publisher_losses"], [])

    def test_review_window_accepts_last_representable_day_and_empty_claims(self):
        self.plan["sources"] = []
        def audit(through):
            return moves.audit_sources(self.plan, "9999-12-31", 0, through)["review_window"]
        self.assertEqual(audit("9999-12-31")["claims"], [])
        self.plan["sources"] = [
            {"title": "Synthetic citation", "url": "https://example.org/", "supports": "Days", "date": "9999-12-31"}]
        self.assertIsNone(audit("9999-12-31")["claims"][0]["first_uncovered"])
        self.plan["sources"][0].pop("date")
        self.assertEqual(audit("9999-12-31")["claims"][0]["first_uncovered"], "9999-12-31")
        with self.assertRaisesRegex(ValueError, "on or after"):
            audit("9999-12-30")

    def test_publishers_that_differ_by_format_characters_are_grouped(self):
        names = ("Example Publisher", "Example\u200b Publisher", "ExamplePublisher", "Example\u200bPublisher", "Other House")
        self.plan["sources"] = [{"title": "Synthetic language source", "url": f"https://example.org/source-{index}",
                                  "publisher": name, "supports": "Practice hypothesis"}
                                 for index, name in enumerate(names, 1)]
        result = moves.audit_sources(self.plan, "2026-09-11", 30)
        self.assertEqual(result["shared_declared_publisher_groups"], [[1, 2], [3, 4]])
        self.assertTrue(result["independence_review_required"])
        self.assertEqual(result["repeated_url_groups"], [])

    def test_equivalent_publisher_spellings_share_a_group_without_losing_accents(self):
        names = ("Café Press", "Cafe\u0301 Press", "Cafe Press")
        self.plan["sources"] = [{"title": "Synthetic source", "url": f"https://example.org/{i}",
                                 "publisher": name, "supports": "Practice hypothesis"}
                                for i, name in enumerate(names)]
        original = copy.deepcopy(self.plan)
        report = moves.audit_sources(self.plan, "2026-09-11", 30)
        self.assertEqual(report["shared_declared_publisher_groups"], [[1, 2]])
        self.assertTrue(report["independence_review_required"])
        self.assertEqual(report["repeated_url_groups"], [])
        self.assertEqual(self.plan, original)

    def test_repeated_urls_ignore_default_and_empty_ports(self):
        urls = [
            "https://example.org/Study#one",
            "https://EXAMPLE.org:443/Study#two",
            "https://example.org:/Study",
            "https://example.org:8443/Study",
            "http://example.org:80/other",
            "http://example.org/other",
            "https://[2001:DB8::1]/a#x",
            "https://[2001:db8::1]:443/a",
        ]
        self.plan["sources"] = [{"title": "Synthetic language source", "url": url,
                                  "supports": "Practice hypothesis"} for url in urls]
        result = moves.audit_sources(self.plan, "2026-09-11", 30)
        self.assertEqual(result["repeated_url_groups"], [[1, 2, 3], [5, 6], [7, 8]])
        self.assertNotIn(4, [index for group in result["repeated_url_groups"] for index in group])

    def test_bare_host_urls_group_with_the_root_path(self):
        urls = [
            "https://example.test",
            "https://EXAMPLE.test/",
            "HTTPS://example.test:443/#x",
            "https://example.test/a",
            "https://example.test?q=1",
            "https://example.test/?q=1",
        ]
        self.plan["sources"] = [{"title": "Synthetic language source", "url": url,
                                  "supports": "Practice hypothesis"} for url in urls]
        result = moves.audit_sources(self.plan, "2026-09-11", 30)
        self.assertEqual(result["repeated_url_groups"], [[1, 2, 3], [5, 6]])

    def test_screen_respects_start_and_duration_without_reselection(self):
        self.plan["moves"][1]["experiment"].update(start_within_hours=0, duration_hours=1)
        result = moves.screen_moves(self.plan, 20, "self_only", 0, 1)
        self.assertEqual(result["matching_move_ids"], ["move-02"])
        self.assertEqual(result["excluded"][0]["reasons"], ["start_window_exceeds_ceiling", "duration_exceeds_ceiling"])
        self.assertEqual(self.plan["selected_move_id"], "move-01")
        self.assertEqual(len(moves.screen_moves(self.plan, 20, "self_only")["matching_move_ids"]), 5)
        for start, duration in ((-1, 1), (0, 0), (49, 1), (0, True)):
            with self.assertRaises(ValueError):
                moves.screen_moves(self.plan, 20, "self_only", start, duration)

    def test_unused_time_that_fits_inside_the_remaining_window(self):
        for elapsed, within, outside in ((47.9, 6, 6), (47.8, 12, 0), (48, 0, 12), (49, 0, 12)):
            rows = [{**self.first, "stop_triggered": True}, {**self.second, "elapsed_hours": elapsed}]
            result = moves.review_limits(self.plan, rows)
            self.assertEqual(result["bounds"]["active_minutes"]["remaining"], "12")
            self.assertEqual(result["decision"], "stop_and_review")
            self.assertEqual(Decimal(result["time_overlap"]["within_both_minutes"]), within)
            self.assertEqual(Decimal(result["time_overlap"]["outside_window_minutes"]), outside)
            self.assertIn("within both", moves.render_debrief(self.plan, rows))
        # Subtraction must retain even a tiny amount of consumed effort.
        row = {**self.first, "elapsed_hours": 47.9, "active_minutes": 1e-300}
        overlap = moves.review_limits(self.plan, [row])["time_overlap"]
        with localcontext() as context:
            context.prec = 400
            self.assertEqual(Decimal(overlap["outside_window_minutes"]), Decimal(14) - Decimal("1e-300"))

    def test_remaining_bounds_preserve_stops_and_measure_overruns(self):
        first = {**self.first, "stop_triggered": True}
        result = moves.review_limits(self.plan, [first, self.second])
        self.assertEqual(result["bounds"]["active_minutes"]["remaining"], "12")
        self.assertEqual(result["decision"], "stop_and_review")
        last = {**self.second, "elapsed_hours": 50, "active_minutes": 21}
        result = moves.review_limits(self.plan, [first, last])
        self.assertEqual(result["bounds"]["elapsed_hours"]["overrun"], "2")
        self.assertEqual(result["bounds"]["active_minutes"]["overrun"], "1")
        self.assertEqual(result["bounds"]["active_minutes"]["remaining"], "0")
        self.assertTrue(result["bounds"]["active_minutes"]["limit_reached"])
        with self.assertRaises(ValueError):
            moves.review_limits(self.plan, [])

    def test_measurement_summary_keeps_gaps_regressions_and_stop_history(self):
        rows = [{**self.first, "elapsed_hours": index, "observed_value": value, "stop_triggered": index == 1}
                for index, value in enumerate([None, 2, None, 1, 3], 1)]
        result = moves.review_timeline(self.plan, rows)
        summary = result["measurement_summary"]
        self.assertEqual(summary["missing_checkpoints"], [1, 3])
        self.assertEqual(summary["measured_checkpoints"], 3)
        self.assertEqual(summary["first_target_checkpoint"], 2)
        self.assertEqual(summary["target_lost_checkpoints"], [4])
        self.assertTrue(summary["first_target_after_stop"])
        self.assertTrue(summary["latest_checkpoint_target_met"])
        self.assertEqual(result["decision"], "stop_and_review")
        self.plan["moves"][0]["experiment"].update(baseline=10, target=2, direction="decrease")
        for row in rows:
            row["plan_sha256"] = moves.plan_digest(self.plan)
        self.assertEqual(moves.review_timeline(self.plan, rows)["measurement_summary"]["target_lost_checkpoints"], [5])

    def test_record_validates_history_and_preserves_original(self):
        history = [self.first]
        self.assertEqual(moves.append_checkpoint(self.plan, self.second, history), [self.first, self.second])
        self.assertEqual(history, [self.first])
        for invalid in ({}, [self.second], [self.first] * 100):
            with self.assertRaises(ValueError):
                moves.append_checkpoint(self.plan, self.second, invalid)
        with tempfile.TemporaryDirectory() as td:
            directory = Path(td)
            plan, observation, output = [directory / name for name in ("plan.json", "observation.json", "history.json")]
            plan.write_text(json.dumps(self.plan), encoding="utf-8")
            observation.write_text(json.dumps(self.first), encoding="utf-8")
            command = ["record", str(plan), str(observation), "--output", str(output)]
            self.assertEqual(moves.main(command), 0)
            before = output.read_bytes()
            self.assertEqual(moves.main(command), 1)
            self.assertEqual(output.read_bytes(), before)
            null_history = directory / "null.json"
            null_history.write_text("null", encoding="utf-8")
            rejected_output = directory / "rejected.json"
            self.assertEqual(moves.main(["record", str(plan), str(observation), "--history", str(null_history),
                                         "--output", str(rejected_output)]), 1)
            self.assertFalse(rejected_output.exists())

    def setUp(self):
        self.plan = fixtures.bounded_example()
        self.first = fixtures.OutcomeTests().observation(self.plan)
        self.first.update(elapsed_hours=0.2, active_minutes=2)
        self.second = {**self.first, "elapsed_hours": 0.3, "active_minutes": 8}

    def test_stop_accounting_retains_the_first_trigger_and_later_spend(self):
        stop = dict(self.first, stop_triggered=True)
        rows = [stop, self.second, dict(self.second, elapsed_hours=1, active_minutes=21)]
        report = moves.review_limits(self.plan, rows)["stop_accounting"]
        self.assertEqual(report["at_stop"], dict(elapsed_hours=0.2, active_minutes=2))
        self.assertEqual(report["subsequent_active_minutes"], "19")
        self.assertEqual(report["subsequent_elapsed_hours"], "0.8")
        self.assertEqual(report["first_trigger"], {
            "declared_stop_condition_triggered": 1, "active_time_limit_reached": 3})
        self.assertIsNone(moves.review_limits(self.plan, [self.first])["stop_accounting"])

    def test_debrief_separates_results_at_and_after_a_stop(self):
        rows = [dict(self.first, observed_value=None),
                dict(self.second, stop_triggered=True),
                dict(self.second, elapsed_hours=1, observed_value=1)]
        report = moves.render_debrief(self.plan, rows)
        self.assertIn("Before the stop: 0 met, 0 missed, 1 unmeasured", report)
        self.assertIn("At the stop: met", report)
        self.assertIn("After the stop: 0 met, 1 missed, 0 unmeasured", report)
        self.assertNotIn("## Evidence at the stop", moves.render_debrief(self.plan, [self.first]))

    def test_decimal_checkpoint_intervals_accept_exact_boundary(self):
        self.assertEqual(len(moves.review_timeline(self.plan, [self.first, self.second])["checkpoints"]), 2)
        with self.assertRaises(ValueError):
            moves.review_timeline(self.plan, [self.first, {**self.second, "active_minutes": 8.000001}])

    def test_interval_and_bound_arithmetic_stay_exact_across_magnitudes(self):
        tiny = {**self.first, "elapsed_hours": 1e-300, "active_minutes": 0}
        # The second interval is 6e-299 minutes shorter than 60 minutes.
        with self.assertRaisesRegex(ValueError, "checkpoint active-time increase exceeds the elapsed interval"):
            moves.review_timeline(self.plan, [tiny, {**self.first, "elapsed_hours": 1, "active_minutes": 60}])
        rows = moves.review_timeline(self.plan, [tiny, {**self.first, "elapsed_hours": 1, "active_minutes": 59}])["checkpoints"]
        remaining = moves.review_limits(self.plan, [tiny])["bounds"]["elapsed_hours"]["remaining"]
        with localcontext() as context:
            context.prec = 400
            self.assertEqual(Decimal(rows[1]["interval_hours"]), Decimal(1) - Decimal("1e-300"))
            self.assertEqual(Decimal(remaining), Decimal(48) - Decimal("1e-300"))
        self.assertLess(Decimal(rows[1]["interval_activity_fraction"]), 1)

    def test_interval_fraction_keeps_earlier_precision_when_intervals_are_exact(self):
        # The values span more than 24 digits but subtract exactly, so the
        # fraction keeps the 28 digits that 0.2.0 wrote into timeline handoffs.
        row = {**self.first, "elapsed_hours": 10000, "active_minutes": 1.2345678901234568e-05}
        checkpoint = moves.review_timeline(self.plan, [row])["checkpoints"][0]
        self.assertEqual(checkpoint["interval_active_minutes"], "0.000012345678901234568")
        self.assertEqual(checkpoint["interval_activity_fraction"], "2.057613150205761333333333333E-11")

    def test_activity_ledger_distinguishes_idle_and_full_intervals(self):
        observations = [self.first, self.second, {**self.second, "elapsed_hours": 1}]
        rows = moves.review_timeline(self.plan, observations)["checkpoints"]
        self.assertEqual(rows[1]["interval_active_minutes"], "6")
        self.assertEqual(rows[1]["interval_hours"], "0.1")
        self.assertEqual(rows[1]["interval_activity_fraction"], "1")
        self.assertEqual(Decimal(rows[2]["interval_activity_fraction"]), 0)
        zero = {**self.first, "elapsed_hours": 0, "active_minutes": 0}
        self.assertIsNone(moves.review_timeline(self.plan, [zero])["checkpoints"][0]["interval_activity_fraction"])
