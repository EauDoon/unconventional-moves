import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.moves import read_plan
from scripts.portfolio import analyze_portfolio

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "examples/bounded-plan.json"


class PortfolioTests(unittest.TestCase):
    def setUp(self):
        self.plan = read_plan(PLAN)

    def test_serial_gaps_and_precedence_match_all_orders(self):
        from itertools import permutations
        moves = self.plan["moves"]
        a, b, c, d, _ = [m["id"] for m in moves]
        for move, duration, latest in zip(moves, (4, 2, 3, 1, 5), (6, 3, 7, 2, 9)):
            move["experiment"].update(duration_hours=duration, start_within_hours=latest)
        base = {"max_minutes": 150, "serial": True}
        for gap in (0, 1, 3):
            for before in ([], [[c, a]], [[c, a], [a, b]], [[a, b], [b, d], [d, a]]):
                legal = set()
                for size in range(1, len(moves) + 1):
                    for order in permutations(moves, size):
                        ids = [m["id"] for m in order]
                        if any(u in ids and v in ids and ids.index(u) > ids.index(v) for u, v in before):
                            continue
                        clock = 1
                        for move in order:
                            if clock > move["experiment"]["start_within_hours"]:
                                break
                            clock += move["experiment"]["duration_hours"] + gap
                        else:
                            legal.add(tuple(sorted(ids)))
                rules = dict(base, serial_gap_hours=gap, serial_before=before, available_after_hours=1)
                rows = analyze_portfolio(self.plan, rules)["feasible"]
                self.assertEqual({tuple(r["ids"]) for r in rows}, legal)
                for row in rows:
                    slots = row["serial_schedule"]
                    order = [s["move_id"] for s in slots]
                    for u, v in before:
                        if u in order and v in order:
                            self.assertLess(order.index(u), order.index(v))
                    for left, right in zip(slots, slots[1:]):
                        self.assertEqual(right["start_hours"] - left["finish_hours"], gap)

    def test_serial_settings_require_known_moves_and_a_serial_task(self):
        a, b = [m["id"] for m in self.plan["moves"][:2]]
        for options in ({"serial_gap_hours": True}, {"serial_gap_hours": 49}, {"serial_gap_hours": -1},
                        {"serial_before": [[a, a]]}, {"serial_before": [[a, b], [a, b]]},
                        {"serial_before": [[a, "missing"]]}, {"serial_before": [[a, b]], "serial": False},
                        {"serial_gap_hours": 1, "serial": False}):
            with self.assertRaises(ValueError):
                analyze_portfolio(self.plan, {"max_minutes": 100, "serial": True, **options})

    def test_serial_portfolios_match_exhaustive_order_oracle(self):
        from itertools import permutations
        rules = {"max_minutes": 100, "serial": True, "min_moves": 2}
        self.assertEqual(analyze_portfolio(self.plan, rules)["feasible_count"], 0)
        for move, duration, latest in zip(self.plan["moves"], (8, 4, 2, 1, 5), (6, 3, 7, 2, 9)):
            move["experiment"].update(duration_hours=duration, start_within_hours=latest)
        for earliest in (0, 1, 2, 4):
            allowed = set()
            for size in range(2, 6):
                for order in permutations(self.plan["moves"], size):
                    clock = earliest
                    for move in order:
                        if clock > move["experiment"]["start_within_hours"]:
                            break
                        clock += move["experiment"]["duration_hours"]
                    else:
                        allowed.add(tuple(sorted(m["id"] for m in order)))
            result = analyze_portfolio(self.plan, dict(rules, available_after_hours=earliest))
            self.assertEqual({tuple(r["ids"]) for r in result["feasible"]}, allowed)
            for row in result["feasible"]:
                self.assertEqual(sorted(s["move_id"] for s in row["serial_schedule"]), row["ids"])
                clock = earliest
                for slot in row["serial_schedule"]:
                    self.assertEqual(slot["start_hours"], clock)
                    move = next(m for m in self.plan["moves"] if m["id"] == slot["move_id"])
                    self.assertLessEqual(clock, move["experiment"]["start_within_hours"])
                    clock += move["experiment"]["duration_hours"]
                    self.assertEqual(slot["finish_hours"], clock)

    def test_availability_filters_draft_repairs_backups_and_budget_witnesses(self):
        rules = json.loads((ROOT / "examples/portfolio-rules.json").read_text(encoding="utf-8"))
        draft = ["move-01", "move-04"]
        self.assertEqual(analyze_portfolio(self.plan, dict(rules, available_after_hours=24))["feasible_count"], 3)
        late = analyze_portfolio(self.plan, dict(rules, available_after_hours=25), draft=draft,
                                 unavailable=["move-04"])
        self.assertEqual(late["draft_review"]["violations"]["available_after_hours"], draft)
        for key in ("feasible", "backup_pairs", "budget_breakpoints", "time_tradeoffs"):
            self.assertEqual(late[key], [])
        self.assertEqual(late["draft_recovery"]["alternatives"], [])
        for invalid in ({"available_after_hours": True}, {"available_after_hours": 49}, {"serial": 1}):
            with self.assertRaises(ValueError):
                analyze_portfolio(self.plan, dict(rules, **invalid))

    def test_backup_reports_shared_dependency_without_counting_nested_sets(self):
        rules = json.loads((ROOT / "examples/portfolio-rules.json").read_text(encoding="utf-8"))
        report = analyze_portfolio(self.plan, rules)
        self.assertIsNone(report["disjoint_backup"]["minimum_minutes"])
        self.assertEqual(report["backup_pairs"], [
            {"shared": ["move-01"], "plans": [["move-01", "move-04"], ["move-01", "move-05"]],
             "minimum_minutes": 25}])
        # Only one alternative remains at a tighter budget.
        self.assertEqual(analyze_portfolio(self.plan, dict(rules, max_minutes=23))["backup_pairs"], [])
        nested = dict(rules, required=["move-01", "move-04"])
        self.assertEqual(analyze_portfolio(self.plan, nested)["backup_pairs"], [])

    def test_team_relief_preserves_each_other_limit_and_distinct_tradeoffs(self):
        rules = json.loads((ROOT / "examples/portfolio-rules.json").read_text(encoding="utf-8"))
        rules["team_workloads"] = [
            {"minutes": {"move-01": 7, "move-04": 2}, "max_minutes": 6},
            {"minutes": {"move-05": 4}, "max_minutes": 0}]
        report = analyze_portfolio(self.plan, rules)
        self.assertEqual(report["feasible_count"], 0)
        self.assertEqual(report["team_relief"], [
            {"additional_minutes": [1, 4], "witnesses": [["move-01", "move-05"]]},
            {"additional_minutes": [3, 0], "witnesses": [["move-01", "move-04"]]}])
        self.assertEqual(analyze_portfolio(self.plan, dict(rules, max_minutes=21))["team_relief"], [])
        for item in report["team_relief"]:
            adjusted = [dict(team, max_minutes=team["max_minutes"] + extra)
                        for team, extra in zip(rules["team_workloads"], item["additional_minutes"])]
            fixed = analyze_portfolio(self.plan, dict(rules, team_workloads=adjusted))
            self.assertEqual([row["ids"] for row in fixed["feasible"]], item["witnesses"])
            self.assertEqual(fixed["team_relief"], [])

    def test_group_limits_keep_budget_and_repairs_consistent(self):
        a, b, c, d, e = [m["id"] for m in self.plan["moves"]]
        rules = dict(max_minutes=50, min_moves=3, max_moves=3,
                     group_limits=[{"ids": [a, b, c], "min_moves": 2},
                                   {"ids": [a, c, d], "max_moves": 2}])
        report = analyze_portfolio(self.plan, rules, draft=[a, d, e])
        self.assertEqual([x["ids"] for x in report["feasible"]], [[a, c, e]])
        self.assertEqual(report["draft_review"]["violations"]["group_limits"][0]["actual"], 1)
        short = analyze_portfolio(self.plan, dict(rules, max_minutes=49))
        self.assertFalse(short["feasible"])
        self.assertEqual(short["budget_breakpoints"][0]["additional_minutes_needed"], 1)
        for bad in (True, -1, 3):
            with self.assertRaises(ValueError):
                analyze_portfolio(self.plan, dict(rules, group_limits=[{"ids": [a, c], "min_moves": bad}]))

    def test_distinct_representatives_retry_a_shared_first_choice(self):
        a, b, c, d, e = [m["id"] for m in self.plan["moves"]]
        rules = dict(max_minutes=45, min_moves=2, max_moves=2,
                     distinct_representatives=[[a, c], [a, d]])
        report = analyze_portfolio(self.plan, rules, draft=[a, e])
        feasible = {tuple(row["ids"]): row["representatives"] for row in report["feasible"]}
        self.assertEqual(feasible[(a, c)], [c, a])
        self.assertNotIn((a, e), feasible)
        self.assertIn("distinct_representatives", report["draft_review"]["violations"])
        with self.assertRaises(ValueError):
            analyze_portfolio(self.plan, dict(rules, distinct_representatives=[[a, c], [c, a]]))

    def test_assigned_workload_preserves_the_overall_ceiling(self):
        a, b, c, d, e = [m["id"] for m in self.plan["moves"]]
        pool = {"minutes": {a: 3, c: 4, d: 1, e: 2}, "max_minutes": 5}
        rules = dict(max_minutes=30, min_moves=2, max_moves=2, team_workloads=[pool])
        report = analyze_portfolio(self.plan, rules, draft=[c, e])
        self.assertEqual(report["draft_review"]["violations"]["team_workloads"][0]["actual"], 6)
        self.assertEqual([r["team_minutes"] for r in report["feasible"]], [[4], [5], [5], [3]])
        self.assertEqual([r["active_minutes_ceiling"] for r in report["feasible"]], [22, 25, 27, 7])
        for bad in ({a: 21}, {d: True}, {}, {"unknown": 2}):
            with self.assertRaises(ValueError):
                analyze_portfolio(self.plan, dict(rules, team_workloads=[dict(pool, minutes=bad)]))

    def test_setup_charged_once_per_used_group_even_when_groups_overlap(self):
        a, b, c, d, e = [m["id"] for m in self.plan["moves"]]
        setup = {"ids": [d, e], "minutes": 5}
        rules = dict(max_minutes=30, min_moves=2, max_moves=2, shared_setup=[setup])
        report = analyze_portfolio(self.plan, rules, draft=[c, d])
        self.assertEqual([r["active_minutes_ceiling"] for r in report["feasible"]], [27, 30, 12])
        self.assertEqual(report["draft_review"]["violations"]["max_minutes"]["actual"], 32)
        self.assertEqual(report["disjoint_backup"]["minimum_minutes"], 32)
        extra = analyze_portfolio(self.plan, dict(rules, shared_setup=[setup, {"ids": [a, d], "minutes": 4}]))
        self.assertEqual([r["ids"] for r in extra["feasible"]], [[d, e]])
        self.assertEqual(extra["feasible"][0]["setup_minutes"], 9)
        with self.assertRaises(ValueError):
            analyze_portfolio(self.plan, dict(rules, shared_setup=[setup, dict(setup, ids=[e, d])]))

    def test_disjoint_backup_needs_the_larger_of_two_individual_budgets(self):
        rules = {"max_minutes": 26, "min_moves": 2, "max_moves": 2}
        backup = analyze_portfolio(self.plan, rules)["disjoint_backup"]
        self.assertEqual(backup, {"minimum_minutes": 27, "additional_minutes_needed": 1,
                         "witnesses": [[["move-01", "move-05"], ["move-03", "move-04"]]]})
        required = dict(rules, required=["move-01"])
        self.assertIsNone(analyze_portfolio(self.plan, required)["disjoint_backup"]["minimum_minutes"])

    def test_lost_trials_change_the_time_frontier(self):
        a, c, d, e = "move-01", "move-03", "move-04", "move-05"
        rules = dict(min_moves=2, max_moves=2, max_minutes=26, max_finish_hours=60)
        def recover(**extra):
            return analyze_portfolio(self.plan, dict(rules, **extra), draft=[a, d],
                                     unavailable=[a, d])["draft_recovery"]
        self.assertEqual(recover()["time_tradeoffs"], [
            dict(additional_finish_hours_needed=12, additional_minutes_needed=4, witnesses=[[c, e]])])
        self.assertFalse(recover(required=[a])["time_tradeoffs"])
        self.assertFalse(recover(max_finish_hours=72, max_minutes=30)["time_tradeoffs"])

    def test_restoring_a_required_move_can_still_need_a_time_extension(self):
        a, b, c, d, e = [m["id"] for m in self.plan["moves"]]
        rules = dict(min_moves=2, max_moves=2, max_minutes=22, max_finish_hours=60, required=[a])

        def options(lost, **changes):
            report = analyze_portfolio(self.plan, dict(rules, **changes), draft=[a, d], unavailable=lost)
            return report["draft_recovery"]["combined_tradeoffs"]

        self.assertEqual(options([a]), [dict(restore=[a], additional_minutes_needed=0,
                                             additional_finish_hours_needed=12, witnesses=[[a, d]])])
        # A smaller restoration at higher cost and a larger one at lower cost both matter.
        self.assertEqual(options([a, d]), [
            dict(restore=[a], additional_minutes_needed=3, additional_finish_hours_needed=12,
                 witnesses=[[a, e]]),
            dict(restore=[a, d], additional_minutes_needed=0, additional_finish_hours_needed=12,
                 witnesses=[[a, d]])])
        self.assertEqual(options([a], max_finish_hours=72), [])
        self.assertEqual(options([a], excluded=[b, c, d, e]), [])
        self.assertEqual(options([a], required=[], max_minutes=7), [])
        self.plan["moves"][4]["experiment"]["max_minutes"] = 2
        self.assertEqual(options([a])[0]["witnesses"], [[a, d], [a, e]])

    def test_minimal_restorations_keep_all_witnesses(self):
        a, c, d, e = "move-01", "move-03", "move-04", "move-05"
        rules = dict(min_moves=2, max_moves=2, max_minutes=26)
        def recover(lost):
            return analyze_portfolio(self.plan, rules, draft=[a, d], unavailable=lost)["draft_recovery"]
        self.assertEqual(recover([a, d])["restorations"],
                         [dict(restore=[a], witnesses=[[a, e]]), dict(restore=[d], witnesses=[[d, e]])])
        self.assertEqual(recover([a, c, d, e])["restorations"],
                         [dict(restore=p, witnesses=[p]) for p in [[a, d], [a, e], [d, e]]])
        self.assertEqual(recover([a])["restorations"], [])

    def test_draft_recovery_preserves_ties_and_rejects_unknown_losses(self):
        a, c, d, e = "move-01", "move-03", "move-04", "move-05"
        rules = {"max_minutes": 30, "min_moves": 2, "max_moves": 2}
        def recover(lost):
            return analyze_portfolio(self.plan, rules, draft=[a, d], unavailable=lost)["draft_recovery"]
        self.assertEqual([row["ids"] for row in recover([a])["alternatives"]], [[c, d], [d, e]])
        self.assertEqual(recover([a, d])["minimum_edits"], 4)
        self.assertIsNone(recover([a, c, d])["minimum_edits"])
        for bad in ([a, a], [], ["missing"]):
            with self.assertRaises(ValueError):
                recover(bad)

    def test_backups_after_losses_exclude_lost_moves_and_keep_original_results(self):
        a, c, d, e = "move-01", "move-03", "move-04", "move-05"
        rules = {"max_minutes": 30, "min_moves": 2, "max_moves": 2}
        def recovery(lost):
            return analyze_portfolio(self.plan, rules, draft=[a, d], unavailable=lost)["draft_recovery"]
        remaining = recovery([a])
        self.assertEqual(remaining["backup_pairs"], [{"shared": [d], "plans": [[c, d], [d, e]],
                                                     "minimum_minutes": 27}])
        self.assertEqual(recovery([a, d])["backup_pairs"], [])
        self.assertEqual(recovery([a, c, d])["backup_pairs"], [])
        # All four survivors are needed. The 40-minute trial must share its
        # set with at least the 2-minute trial. The other two fit in 30.
        self.assertEqual(remaining["disjoint_backup"]["minimum_minutes"], max(40 + 2, 25 + 5))
        self.assertEqual(remaining["disjoint_backup"]["witnesses"], [[["move-02", d], [c, e]]])
        self.assertIsNone(recovery([a, d])["disjoint_backup"]["minimum_minutes"])

    def test_team_budgets_apply_even_when_the_total_fits(self):
        a, c, d = "move-01", "move-03", "move-04"
        rules = {"max_minutes": 60, "required": [a, d],
                 "minute_pools": [{"ids": [d, a], "max_minutes": 21}]}
        report = analyze_portfolio(self.plan, rules, draft=[a, d])
        self.assertFalse(report["feasible"])
        self.assertFalse(report["time_tradeoffs"])
        self.assertEqual(report["draft_review"]["violations"]["minute_pools"],
                         [{"ids": [a, d], "actual": 22, "limit": 21}])
        for ids in ([], [c, c], ["absent"], [a, d]):
            with self.assertRaises(ValueError):
                analyze_portfolio(self.plan, dict(rules, minute_pools=rules["minute_pools"]
                                                  + [{"ids": ids, "max_minutes": 30}]))

    def test_participation_limit_cannot_relax_the_exposure_ceiling(self):
        for move in self.plan["moves"][:2]:
            move["experiment"]["exposure"] = "consenting_participants"
        rules = {"max_minutes": 60, "max_participant_moves": 1, "required": ["move-01"]}
        self.assertFalse(analyze_portfolio(self.plan, rules)["feasible"])
        allowed = analyze_portfolio(self.plan, dict(rules, exposure="consenting_participants"))
        self.assertTrue(allowed["feasible"])
        self.assertTrue(all("move-02" not in row["ids"] for row in allowed["feasible"]))
        with self.assertRaises(ValueError):
            analyze_portfolio(self.plan, dict(rules, max_participant_moves=True))

    def test_cli_finds_minimum_draft_edits_with_all_ties(self):
        args = [sys.executable, str(ROOT / "scripts/moves.py"), "portfolio", str(PLAN),
                "--rules", str(ROOT / "examples/portfolio-rules.json")]
        plain = json.loads(subprocess.check_output(args))
        self.assertNotIn("draft_review", plain)
        report = json.loads(subprocess.check_output(args + ["--draft", "move-02", "--draft", "move-01"]))
        review = report.pop("draft_review")
        self.assertEqual(report, plain)
        self.assertEqual(review, {
            "ids": ["move-01", "move-02"], "minimum_edits": 2,
            "violations": {"max_minutes": {"actual": 60, "limit": 30}},
            "alternatives": [
                {"ids": ["move-01", "move-04"], "remove": ["move-02"], "add": ["move-04"], "unused_minutes": 8},
                {"ids": ["move-01", "move-05"], "remove": ["move-02"], "add": ["move-05"], "unused_minutes": 5},
            ],
        })
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, "review.json")
            for invalid in ("move-01", "absent"):
                result = subprocess.run(args + ["--draft", "move-01", "--draft", invalid, "--output", str(path)],
                                        capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("unique, known", result.stderr)
                self.assertFalse(path.exists())

    def test_draft_review_never_relaxes_rules(self):
        draft = ["move-04"]
        def review(**rules):
            return analyze_portfolio(self.plan, rules, draft=draft)["draft_review"]
        self.assertEqual(review(max_minutes=2)["minimum_edits"], 0)
        self.assertEqual(review(max_minutes=2)["violations"], {})
        self.assertEqual(review(max_minutes=0), {
            "ids": draft, "minimum_edits": None, "alternatives": [],
            "violations": {"max_minutes": {"actual": 2, "limit": 0}}})
        self.assertEqual(review(max_minutes=7, required=["move-05"])["alternatives"], [
            {"ids": ["move-04", "move-05"], "remove": [], "add": ["move-05"], "unused_minutes": 0}])

    def test_cli_explains_all_draft_violations_without_a_feasible_alternative(self):
        rules = {"max_minutes": 10, "max_finish_hours": 60, "min_moves": 3, "min_mechanisms": 3,
                 "required": ["move-02"], "excluded": ["move-04"],
                 "incompatible": [["move-03", "move-04"], ["move-04", "move-01"]]}
        with tempfile.TemporaryDirectory() as d:
            limits = Path(d, "rules.json")
            limits.write_text(json.dumps(rules), encoding="utf-8")
            report = json.loads(subprocess.check_output([
                sys.executable, str(ROOT / "scripts/moves.py"), "portfolio", str(PLAN),
                "--rules", str(limits), "--draft", "move-04", "--draft", "move-03"]))
        self.assertEqual(report["feasible_count"], 0)
        self.assertEqual(report["draft_review"]["violations"], {
            "required": ["move-02"], "excluded": ["move-04"], "incompatible": [["move-03", "move-04"]],
            "min_moves": {"actual": 2, "limit": 3}, "min_mechanisms": {"actual": 2, "limit": 3},
            "max_minutes": {"actual": 27, "limit": 10}, "max_finish_hours": {"actual": 72, "limit": 60},
        })
        self.plan["moves"][0]["experiment"]["exposure"] = "consenting_participants"
        report = analyze_portfolio(self.plan, {"max_moves": 1, "max_minutes": 60},
                                   draft=["move-02", "move-01"])
        self.assertEqual(report["draft_review"]["violations"], {
            "exposure": ["move-01"], "max_moves": {"actual": 2, "limit": 1}})

    def test_cli_shows_minimal_time_changes_without_changing_feasibility(self):
        for move, finish in zip(self.plan["moves"], (36, 36, 48, 72, 60)):
            move["experiment"].update(start_within_hours=finish - 36, duration_hours=36)
        rules = {"min_moves": 2, "max_moves": 2, "min_mechanisms": 2,
                 "required": ["move-01"], "max_minutes": 25, "max_finish_hours": 36}
        with tempfile.TemporaryDirectory() as d:
            plan, limits = Path(d, "plan.json"), Path(d, "rules.json")
            plan.write_text(json.dumps(self.plan), encoding="utf-8")
            limits.write_text(json.dumps(rules), encoding="utf-8")
            report = json.loads(subprocess.check_output([
                sys.executable, str(ROOT / "scripts/moves.py"), "portfolio",
                str(plan), "--rules", str(limits)]))
            self.assertEqual(json.loads(plan.read_text(encoding="utf-8")), self.plan)
            self.assertEqual(json.loads(limits.read_text(encoding="utf-8")), rules)

        self.assertEqual(report["feasible_count"], 0)
        self.assertEqual(report["budget_breakpoints"][0]["additional_minutes_needed"], 35)
        # The cheap fourth move needs 36 extra hours. The fifth needs only 24
        # and also fits the original minute budget.
        self.assertEqual(report["time_tradeoffs"], [
            {"additional_finish_hours_needed": 0, "additional_minutes_needed": 35,
             "witnesses": [["move-01", "move-02"]]},
            {"additional_finish_hours_needed": 12, "additional_minutes_needed": 20,
             "witnesses": [["move-01", "move-03"]]},
            {"additional_finish_hours_needed": 24, "additional_minutes_needed": 0,
             "witnesses": [["move-01", "move-05"]]},
        ])
        rules["max_finish_hours"] = 60
        exact = analyze_portfolio(self.plan, rules)
        self.assertEqual(exact["feasible_count"], 1)
        self.assertEqual(exact["time_tradeoffs"], [])

    def test_time_tradeoffs_keep_ties_and_respect_non_time_rules(self):
        rules = {"max_minutes": 5, "max_finish_hours": 71}
        self.assertEqual(analyze_portfolio(self.plan, rules)["time_tradeoffs"], [
            {"additional_finish_hours_needed": 1, "additional_minutes_needed": 0,
             "witnesses": [["move-04"], ["move-05"]]},
        ])
        self.plan["moves"][3]["experiment"]["exposure"] = "consenting_participants"
        rules.update(required=["move-01"], excluded=["move-02", "move-03"],
                     incompatible=[["move-01", "move-05"]], min_mechanisms=2)
        self.assertEqual(analyze_portfolio(self.plan, rules)["time_tradeoffs"], [])

    def test_enumeration_budget_frontier_and_witness_ties(self):
        r = analyze_portfolio(self.plan, {"max_minutes": 7})
        self.assertEqual(r["examined"],31)
        self.assertEqual({tuple(x["ids"]) for x in r["feasible"]},
                         {("move-04",),("move-05",),("move-04","move-05")})
        self.assertEqual(r["frontier"],[["move-04"],["move-04","move-05"]])
        self.assertEqual(r["exclusion_counts"], {"effort_budget":28})
        b = r["budget_breakpoints"]
        self.assertEqual([(v["minimum_minutes"],v["additional_minutes_needed"]) for v in b],
                         [(2,0),(7,0),(27,20),(52,45),(92,85)])
        self.plan["moves"][4]["experiment"]["max_minutes"]=2
        tie = analyze_portfolio(self.plan, {"max_minutes":2})
        self.assertEqual(tie["frontier"], [["move-04"],["move-05"]])

    def test_semantic_constraints_and_overlap(self):
        self.plan["moves"][0]["experiment"]["exposure"]="consenting_participants"
        self.plan["moves"][3]["mechanism"] = '  '+self.plan["moves"][4]["mechanism"].upper()+' '
        rules={"max_minutes":100,"min_moves":2,"max_moves":2,"min_mechanisms":2,
               "required":["move-04"],"excluded":["move-02"],"incompatible":[["move-04","move-03"]]}
        r=analyze_portfolio(self.plan,rules)
        self.assertEqual(r["feasible"],[])
        self.assertFalse(r["budget_breakpoints"])
        self.assertEqual(set(r["exclusion_counts"]), {"move_count","mechanism_floor","required_missing",
            "excluded_present","incompatible_pair","participant_exposure"})
        self.assertFalse(analyze_portfolio(self.plan,{"max_minutes":100,"max_finish_hours":1})["feasible"])

    def test_diagnostic_witnesses_and_absence(self):
        r = analyze_portfolio(self.plan, {"max_minutes": 7})
        self.assertEqual(r["sole_blocker_counts"], {"effort_budget": 28})
        self.assertEqual(r["mandatory_among_feasible"], [])
        self.assertEqual(r["inclusion_minimal_sets"], [["move-04"], ["move-05"]])
        self.assertEqual(r["one_move_swaps"], [{"from_ids": ["move-04"], "to_ids": ["move-05"],
                                                "replace": "move-04", "with": "move-05", "minute_delta": 3}])
        self.assertEqual([v["feasible_sets"] for v in r["participation"]], [0, 0, 0, 2, 2])
        self.assertEqual([v["pair"] for v in r["pair_coexistence"] if v["feasible_sets"]], [["move-04", "move-05"]])
        self.assertEqual(r["selection_comparison"][0]["with_selected"], {"minimum_minutes": None, "witnesses": []})
        self.assertEqual(r["selection_comparison"][1]["without_selected"]["minimum_minutes"], 7)
        self.assertEqual(analyze_portfolio(self.plan, {"max_minutes": 3})["mandatory_among_feasible"], ["move-04"])
        empty = analyze_portfolio(self.plan, {"max_minutes": 0})
        self.assertEqual(empty["feasible_count"], 0)
        self.assertFalse(empty["mandatory_among_feasible"])
        self.assertFalse(empty["one_move_swaps"])
        self.assertFalse(empty["selection_comparison"])

    def test_cli_reports_joint_losses_that_eliminate_every_fallback(self):
        args = [sys.executable, str(ROOT / "scripts/moves.py"), "portfolio", str(PLAN),
                "--rules", str(ROOT / "examples/portfolio-rules.json")]
        report = json.loads(subprocess.check_output(args))
        self.assertEqual(report["minimal_blocking_losses"], [["move-01"], ["move-04", "move-05"]])
        self.assertEqual(report["feasible_count"], 3)
        # Every pair from three moves fits. Losing any two leaves no pair.
        rules = {"min_moves": 2, "max_moves": 2, "max_minutes": 100, "excluded": ["move-02", "move-03"]}
        self.assertEqual(analyze_portfolio(self.plan, rules)["minimal_blocking_losses"],
                         [["move-01", "move-04"], ["move-01", "move-05"], ["move-04", "move-05"]])
        self.assertEqual(analyze_portfolio(self.plan, {"max_minutes": 0})["minimal_blocking_losses"], [])

    def test_cli_explains_independent_non_time_conflicts(self):
        rules = {"max_minutes": 120, "required": ["move-01", "move-02", "move-03"],
                 "incompatible": [["move-01", "move-02"]], "max_moves": 2}
        with tempfile.TemporaryDirectory() as d:
            limits = Path(d, "rules.json")
            limits.write_text(json.dumps(rules), encoding="utf-8")
            report = json.loads(subprocess.check_output([
                sys.executable, str(ROOT / "scripts/moves.py"), "portfolio",
                str(PLAN), "--rules", str(limits)]))
            self.assertEqual(json.loads(limits.read_text(encoding="utf-8")), rules)
        self.assertEqual(report["non_time_conflicts"], [
            ["incompatible", "required"], ["max_moves", "required"]])
        self.assertEqual(report["time_tradeoffs"], [])
        self.assertEqual(report["feasible_count"], 0)

    def test_conflicts_preserve_exposure_and_distinguish_both_count_bounds(self):
        self.plan["moves"][0]["experiment"]["exposure"] = "consenting_participants"
        rules = {"max_minutes": 0, "required": ["move-01"], "min_mechanisms": 3,
                 "max_moves": 2, "excluded": ["move-03", "move-04", "move-05"],
                 "min_moves": 2}
        # Only moves 1 and 2 are allowed by excluded. The first needs participants.
        self.assertEqual(analyze_portfolio(self.plan, rules)["non_time_conflicts"], [
            ["excluded", "min_mechanisms"], ["exposure", "required"],
            ["max_moves", "min_mechanisms"], ["excluded", "exposure", "min_moves"]])
        for minutes in (0, 100):
            report = analyze_portfolio(self.plan, {"max_minutes": minutes})
            self.assertEqual(report["non_time_conflicts"], [])
            self.assertEqual(bool(report["time_tradeoffs"]), minutes == 0)

    def test_group_coverage_allows_overlaps_and_checks_draft(self):
        a, c, d, e = "move-01", "move-03", "move-04", "move-05"
        rules = {"max_minutes": 30, "max_moves": 2, "at_least_one_of": [[c, a], [d, e]]}
        report = analyze_portfolio(self.plan, rules, draft=[d])
        self.assertEqual([row["ids"] for row in report["feasible"]], [[a, d], [a, e], [c, d], [c, e]])
        self.assertEqual(report["draft_review"]["violations"], {"at_least_one_of": [[a, c]]})
        self.assertEqual(report["budget_breakpoints"][0]["witnesses"], [[a, d]])
        rules.update(at_least_one_of=[[a, d], [d, e]], max_moves=1)
        self.assertEqual(analyze_portfolio(self.plan, rules)["frontier"], [[d]])
        rules["excluded"] = [d, e]
        blocked = analyze_portfolio(self.plan, rules)
        self.assertIn(["at_least_one_of", "excluded"], blocked["non_time_conflicts"])
        self.assertEqual(blocked["time_tradeoffs"], [])

    def test_conditional_inclusion_is_directional_and_chains(self):
        a, d, e = "move-01", "move-04", "move-05"
        rules = {"max_minutes": 30, "requires": [[d, e], [e, a]]}
        report = analyze_portfolio(self.plan, rules, draft=[d])
        self.assertEqual(report["draft_review"]["violations"], {"requires": [[d, e]]})
        self.assertEqual([r["ids"] for r in report["feasible"] if d in r["ids"]], [[a, d, e]])
        self.assertIn([a], report["frontier"])
        rules.update(required=[d], excluded=[a])
        self.assertEqual(analyze_portfolio(self.plan, rules)["non_time_conflicts"],
                         [["excluded", "required", "requires"]])

    def test_invalid_conditional_rules(self):
        a, d = "move-01", "move-04"
        for key in ("at_least_one_of", "requires"):
            for invalid in (None, [a, d], [[a]], [[a, a]], [[a, "unknown"]], [[a, d], [a, d]]):
                with self.subTest(key=key, invalid=invalid), self.assertRaisesRegex(ValueError, key):
                    analyze_portfolio(self.plan, {"max_minutes": 30, key: invalid})
        with self.assertRaisesRegex(ValueError, "at_least_one_of"):
            analyze_portfolio(self.plan, {"max_minutes": 30, "at_least_one_of": [[d, a], [a, d]]})

    def test_fail_closed_rules(self):
        for rule in ({"max_minutes":True},{"foo":3},{"max_minutes":1,"excluded":["missing"]},
                     {"max_minutes":1,"incompatible":[["move-01","move-01"]]},
                     {"max_minutes":1,"required":["move-01"],"excluded":["move-01"]},
                     {"max_minutes":1,"min_moves":4,"max_moves":3}):
            with self.assertRaises(ValueError): analyze_portfolio(self.plan,rule)
        with self.assertRaises(ValueError): analyze_portfolio(read_plan(ROOT/"examples/example-plan.json"),{"max_minutes":1})

    def test_cli_schema_exclusive_output_and_shim_bad_path(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d,"report.json")
            args=[sys.executable,str(ROOT/"scripts/moves_cli.py"),"portfolio",str(PLAN),
                  "--rules",str(ROOT/"examples/portfolio-rules.json"),"--output",str(out)]
            p=subprocess.run(args,capture_output=True);self.assertEqual(p.returncode,0,p.stderr)
            r=json.loads(out.read_text(encoding="utf-8"));self.assertEqual(r["feasible_count"],3)
            self.assertEqual(len(r["plan_sha256"]),64)
            self.assertNotEqual(subprocess.run(args,capture_output=True).returncode,0)
            fail=subprocess.run([sys.executable,str(ROOT/"scripts/moves_cli.py"),"index","z"*400],
                                capture_output=True,text=True,cwd=d)
            self.assertNotEqual(fail.returncode,0);self.assertNotIn("Traceback",fail.stderr)

    def test_availability_before_choosing_a_draft(self):
        args = [sys.executable, str(ROOT / "scripts/moves_cli.py"), "portfolio", str(PLAN),
                "--rules", str(ROOT / "examples/portfolio-rules.json")]
        original = json.loads(subprocess.check_output(args))
        for lost, expected in [(["move-04"], [["move-01", "move-05"]]),
                               (["move-01"], []), (["move-05", "move-04"], [])]:
            flags = [item for move in lost for item in ("--unavailable", move)]
            result = json.loads(subprocess.check_output(args + flags))
            after = result.pop("availability_review")
            self.assertEqual(result, original)
            self.assertEqual(after["unavailable"], sorted(lost))
            self.assertEqual(after["frontier"], expected)
            self.assertEqual([row["ids"] for row in after["feasible"]], expected)
            self.assertEqual(after["feasible_count"], len(expected))
        for invalid in (["move-01", "move-01"], ["move-99"]):
            flags = [item for move in invalid for item in ("--unavailable", move)]
            failed = subprocess.run(args + flags, capture_output=True)
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn(b"unique, known move IDs", failed.stderr)

    def test_loss_impact_holds_breadth_and_other_limits_constant(self):
        a, d, e = "move-01", "move-04", "move-05"
        rules = json.loads((ROOT / "examples/portfolio-rules.json").read_text(encoding="utf-8"))
        rules["max_minutes"] = 22
        report = analyze_portfolio(self.plan, rules)
        rows = {row["move_id"]: row for row in report["loss_impact"]}
        self.assertEqual(rows[d], {"move_id": d, "at_least_mechanisms": 2,
                                   "minimum_minutes": 25, "additional_minutes_needed": 3,
                                   "witnesses": [[a, e]]})
        self.assertIsNone(rows[a]["minimum_minutes"])
        self.assertIsNone(rows[a]["additional_minutes_needed"])
        self.assertEqual(rows[a]["witnesses"], [])
        self.assertEqual(rows[e]["additional_minutes_needed"], 0)
        self.assertEqual(analyze_portfolio(self.plan, dict(rules, max_minutes=21))["loss_impact"], [])
        rules["max_minutes"] = 30
        full = analyze_portfolio(self.plan, rules)["loss_impact"]
        self.assertTrue(all(row["at_least_mechanisms"] == 3 for row in full))
        after_d = next(row for row in full if row["move_id"] == d)
        # 20 + 25 + 5 = 50, with a 30-minute budget.
        self.assertEqual(after_d["witnesses"], [[a, "move-03", e]])
        self.assertEqual(after_d["minimum_minutes"], 50)
        self.assertEqual(after_d["additional_minutes_needed"], 20)
        self.plan["moves"][4]["experiment"]["max_minutes"] = 2
        tied = analyze_portfolio(self.plan, dict(rules, max_moves=2))["loss_impact"]
        self.assertEqual(next(row for row in tied if row["move_id"] == "move-02")["witnesses"],
                         [[a, d], [a, e]])
