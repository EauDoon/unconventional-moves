"""Acceptance through the packaged CLI. Every invocation reopens the database."""
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts/moves_cli.py"
PLAN = ROOT / "examples/bounded-plan.json"
DESIGN = ROOT / "examples/study-design.json"
EVIDENCE = ROOT / "examples/study-evidence.json"


class StudyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.db = self.root / "study.sqlite"
        self.plan = json.loads(PLAN.read_text(encoding="utf-8"))
        self.design = json.loads(DESIGN.read_text(encoding="utf-8"))
        self.evidence = json.loads(EVIDENCE.read_text(encoding="utf-8"))

    def save(self, name, data):
        path = self.root / name
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def cli(self, *args, ok=True):
        result = subprocess.run([sys.executable, str(CLI), "study", str(self.db), *map(str, args)],
                                cwd=self.root, text=True, capture_output=True)
        if not ok:
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return json.loads(result.stdout) if result.stdout.strip() else None

    def setup_round(self, plan=PLAN, **changes):
        self.cli("init", plan)
        self.cli("design", "first", self.save("design.json", {**self.design, **changes}))

    def allocate(self, move="move-01", minutes=10):
        return self.cli("allocate", "first", move, minutes)

    def start(self, move="move-01", *extra, ok=True):
        return self.cli("start", "first", move, "--owner", "operator", "--after-hours", "0", *extra, ok=ok)

    def checkpoint(self, move="move-01", ok=True, **updates):
        path = self.save("evidence.json", {**self.evidence, **updates})
        return self.cli("observe", "first", move, path, ok=ok)

    def review(self, move="move-01", decision="advance", ok=True):
        return self.cli("review", "first", move, decision, "--by", "reviewer", "--reason", "recorded review", ok=ok)

    def test_init_snapshots_validated_input_without_clobbering(self):
        self.cli("init", ROOT / "examples/example-plan.json", ok=False)
        self.assertFalse(self.db.exists())
        source = self.save("mutable.json", self.plan)
        initial = self.cli("init", source)
        source.write_text("{}", encoding="utf-8")
        self.cli("init", PLAN, ok=False)
        dossier = self.cli("dossier")
        self.assertEqual(dossier["revision"], 1)
        self.assertEqual(dossier["plans"][initial["plan_sha256"]], self.plan)

    def test_design_rejects_unknown_fields_and_freezes_after_activation(self):
        self.setup_round()
        self.allocate()
        self.start()
        self.cli("allocate", "first", "move-02", 1, ok=False)
        self.cli("design", "second", DESIGN, ok=False)
        self.assertEqual(self.cli("dossier")["rounds"]["first"]["design"], self.design)

    def test_allocations_enforce_joint_and_individual_budgets_and_can_be_rebalanced(self):
        self.setup_round(max_minutes=15)
        self.allocate(minutes=10)
        self.cli("allocate", "first", "move-02", 6, ok=False)
        self.cli("allocate", "first", "move-01", 21, ok=False)
        self.cli("unallocate", "first", "move-01")
        self.assertEqual(self.cli("compare", "first")["trials"], [])
        self.allocate(minutes=6)
        self.assertEqual(self.allocate("move-02", 9)["round_remaining"], 0)
        self.assertEqual(len(self.cli("compare", "first")["trials"]), 2)

    def test_start_enforces_window_exposure_consent_and_high_stakes_review(self):
        self.plan["moves"][0]["experiment"]["exposure"] = "consenting_participants"
        self.plan["high_stakes"] = True
        self.plan["sources"] = [{"title": "Synthetic", "url": "https://example.org/", "supports": "fixture"}]
        source = self.save("participant.json", self.plan)
        self.setup_round(source)
        self.cli("allocate", "first", "move-01", 5, ok=False)
        self.db = self.root / "participant.sqlite"
        self.setup_round(source, exposure="consenting_participants")
        self.allocate()
        self.start(ok=False)
        self.start("move-01", "--consent", "record A", ok=False)
        self.cli("start", "first", "move-01", "--owner", "tester", "--after-hours", 47,
                 "--consent", "record A", "--verification", "review B", ok=False)
        self.start("move-01", "--consent", "record A", "--verification", "review B")
        self.assertEqual(self.checkpoint(consent_confirmed=False)["status"], "stopped")

    def test_retries_are_idempotent_and_missing_values_are_distinct_from_zero(self):
        self.setup_round()
        self.allocate()
        self.start()
        first = self.checkpoint(observed_value=0)
        self.assertEqual(first, self.checkpoint(observed_value=0))
        self.assertIn("conflicting evidence", self.checkpoint(observed_value=2, ok=False))
        self.checkpoint(id="second", observed_value=None)
        latest = self.cli("compare", "first")["trials"][0]
        self.assertIsNone(latest["latest"])
        self.assertEqual((latest["observations"], latest["measurements"]), (2, 1))
        self.checkpoint(id="bad-time", elapsed_hours=0, active_minutes=0, ok=False)
        self.review(ok=False)

    def test_active_minutes_fit_each_elapsed_interval_before_advancement(self):
        self.setup_round(min_measurements=2)
        self.allocate()
        self.start()
        self.checkpoint(id="one", elapsed_hours=0.2, active_minutes=2, observed_value=0)
        before = self.cli("dossier")
        for hours, minutes in [(0.2, 3), (0.3, 9), (0.3, 8.000000000000002)]:
            error = self.checkpoint(id="two", elapsed_hours=hours, active_minutes=minutes, ok=False)
            self.assertIn("elapsed interval", error)
            self.assertEqual(self.cli("dossier"), before)
        self.review(ok=False)
        at_limit = self.checkpoint(id="two", elapsed_hours=0.3, active_minutes=8)
        self.assertEqual(self.checkpoint(id="two", elapsed_hours=0.3, active_minutes=8), at_limit)
        self.checkpoint(id="tie", elapsed_hours=0.3, active_minutes=8)
        self.review()

    def test_compare_distinguishes_a_first_hit_from_permission_to_advance(self):
        self.setup_round(min_measurements=2)
        self.allocate()
        self.start()
        self.checkpoint()
        first = self.cli("compare", "first")["review_options"]["move-01"]
        self.assertEqual(first["advance_blockers"], ["insufficient_measurements"])
        self.assertEqual(first["needed_measurements"], 1)
        self.assertEqual(first["decisions"], ["iterate", "retire"])
        self.review(ok=False)
        self.checkpoint(id="second", elapsed_hours=2, active_minutes=6)
        ready = self.cli("compare", "first")["review_options"]["move-01"]
        self.assertEqual(ready["decisions"], ["advance", "iterate", "retire"])
        self.assertEqual(ready["advance_blockers"], [])
        self.review()
        closed = self.cli("compare", "first")["review_options"]["move-01"]
        self.assertEqual(closed["decisions"], [])
        self.assertIsNone(closed["capacity_after"])

    def test_advance_preview_follows_parent_adjudication(self):
        self.setup_round()
        self.allocate()
        self.start()
        self.checkpoint()
        self.review()
        self.cli("revise", "first", "child", DESIGN, "--reason", "Retest")
        self.cli("allocate", "child", "move-01", 10)
        self.cli("start", "child", "move-01", "--owner", "operator", "--after-hours", "0")
        self.cli("observe", "child", "move-01", EVIDENCE)
        self.cli("correct", "first", "move-01", self.evidence["id"], "--expected-value", "2", "--value", "0",
                 "--by", "owner", "--reason", "Reread", "--reference", "notebook")
        blocked = self.cli("compare", "child")["review_options"]["move-01"]
        self.assertEqual(blocked["advance_blockers"], ["pending_adjudication"])
        review = ("review", "child", "move-01", "advance", "--by", "reviewer", "--reason", "Latest hit")
        self.cli(*review, ok=False)
        self.cli("adjudicate", "first", "move-01", "iterate", "--through", "1", "--by", "owner",
                 "--reason", "Correction", "--reference", "review")
        self.assertIn("advance", self.cli("compare", "child")["review_options"]["move-01"]["decisions"])
        self.cli(*review)

    def test_preview_of_independent_actions_matches_real_capacity(self):
        self.setup_round()
        self.allocate()
        self.allocate("move-02", 20)
        self.start()
        self.checkpoint(active_minutes=12.25)
        before = self.db.read_bytes()
        options = self.cli("compare", "first")["review_options"]
        self.assertEqual(self.db.read_bytes(), before)
        stopped = options["move-01"]
        self.assertEqual((stopped["next_action"], stopped["decisions"]), ("rollback", []))
        self.assertEqual(stopped["capacity_after"]["remaining_minutes"], "-2.25")
        self.assertEqual(options["move-02"]["decisions"], ["retire"])
        self.assertEqual(options["move-02"]["capacity_after"]["free_slots"], 0)
        self.cli("rollback", "first", "move-01", "--by", "owner", "--action", "removed aid", "--reference", "card")
        rolled = self.cli("compare", "first")
        self.assertEqual(stopped["capacity_after"], rolled["capacity"])
        self.assertEqual(rolled["review_options"]["move-01"]["decisions"], ["iterate", "retire"])
        self.review("move-02", "retire")
        self.assertEqual(rolled["review_options"]["move-02"]["capacity_after"],
                         self.cli("compare", "first")["capacity"])

    def test_capacity_separates_slots_from_time_commitments(self):
        self.setup_round()
        self.allocate()
        self.allocate("move-02", 20)
        self.start()
        self.checkpoint(active_minutes=12.25)
        stopped = self.cli("compare", "first")
        self.assertEqual(stopped["capacity"], {
            "max_active": 1, "occupied_by": ["move-01"], "pending_rollback": ["move-01"],
            "free_slots": 0, "committed_minutes": "32.25", "remaining_minutes": "-2.25",
            "blockers": ["active_limit", "round_budget"]})
        self.assertIn("active-trial limit", self.start("move-02", ok=False))
        self.assertEqual(self.cli("compare", "first"), stopped)
        self.cli("rollback", "first", "move-01", "--by", "owner", "--action", "removed aid", "--reference", "card")
        rolled = self.cli("compare", "first")["capacity"]
        self.assertEqual((rolled["free_slots"], rolled["pending_rollback"], rolled["blockers"]),
                         (1, [], ["round_budget"]))
        self.assertIn("overrun", self.start("move-02", ok=False))
        self.review("move-02", "retire")
        after = self.cli("dossier")["comparisons"]["first"]["capacity"]
        self.assertEqual((after["committed_minutes"], after["remaining_minutes"], after["blockers"]),
                         ("12.25", "17.75", []))

    def test_combined_reviews_can_free_a_slot_and_keep_the_last_reservation(self):
        self.setup_round(max_active=3)
        a, b, c, d = ("move-01", "move-02", "move-03", "move-04")
        for key, minutes in zip((a, b, c, d), (10, 10, 8, 2)):
            self.allocate(key, minutes)
        for key in (a, b, c):
            self.start(key)
        for key, used in zip((a, b, c), (14.25, 7, 6)):
            self.checkpoint(key, active_minutes=used)
        saved = self.db.read_bytes()
        result = self.cli("compare", "first")
        self.assertEqual(self.db.read_bytes(), saved)
        self.assertEqual(result["budget_recovery"]["options"], [])
        self.review(b, "iterate")
        self.assertEqual(self.cli("compare", "first")["capacity"]["remaining_minutes"], "-1.25")
        self.review(c, "retire")
        after = self.cli("compare", "first")
        self.assertEqual(result["capacity_recovery"], [
            dict(review=[b, c], rollback=[], retire=[], keep=[d], capacity_after=after["capacity"])])
        self.assertEqual(after["capacity"]["remaining_minutes"], "0.75")
        self.assertEqual(after["capacity"]["pending_rollback"], [a])
        self.assertEqual(after["capacity_recovery"], [])

    def test_capacity_recovery_requires_both_a_free_slot_and_a_kept_trial(self):
        self.setup_round(max_minutes=14)
        self.allocate()
        self.allocate("move-02", 2)
        self.allocate("move-03", 2)
        self.start()
        self.checkpoint(active_minutes=12)
        options = self.cli("compare", "first")["capacity_recovery"]
        self.assertEqual([item["retire"] for item in options], [["move-02"], ["move-03"]])
        self.assertEqual([item["rollback"] for item in options], [["move-01"], ["move-01"]])
        self.assertTrue(all(item["capacity_after"]["remaining_minutes"] == "0" for item in options))
        self.review("move-02", "retire")
        self.review("move-03", "retire")
        self.assertEqual(self.cli("compare", "first")["capacity_recovery"], [])

    def test_overrun_options_preserve_unstarted_trials_and_other_gates(self):
        self.setup_round()
        for number, minutes in enumerate((10, 13, 3, 2, 2), 1):
            self.allocate(f"move-{number:02}", minutes)
        self.start()
        self.checkpoint(active_minutes=14.25)
        original = self.db.read_bytes()
        report = self.cli("compare", "first")
        recovery = report["budget_recovery"]
        self.assertEqual(recovery["options"], [
            {"retire": ["move-02"], "keep": ["move-03", "move-04", "move-05"],
             "released_minutes": 13, "remaining_minutes": "8.75"},
            {"retire": ["move-03", "move-04"], "keep": ["move-02", "move-05"],
             "released_minutes": 5, "remaining_minutes": "0.75"},
            {"retire": ["move-03", "move-05"], "keep": ["move-02", "move-04"],
             "released_minutes": 5, "remaining_minutes": "0.75"},
        ])
        self.assertEqual(self.cli("dossier")["comparisons"]["first"]["budget_recovery"], recovery)
        self.assertEqual(self.db.read_bytes(), original)
        self.review("move-03", "retire")
        self.review("move-04", "retire")
        self.assertIsNone(self.cli("compare", "first")["budget_recovery"])
        self.assertIn("active-trial limit", self.start("move-02", ok=False))
        self.cli("rollback", "first", "move-01", "--by", "owner", "--action", "removed aid", "--reference", "card")
        self.assertEqual(self.start("move-02")["status"], "active")

    def test_overrun_exact_fit_and_irrecoverable_spend(self):
        self.setup_round(max_minutes=15)
        self.allocate()
        self.allocate("move-02", 3)
        self.allocate("move-03", 2)
        self.start()
        self.checkpoint(active_minutes=12)
        recovery = self.cli("compare", "first")["budget_recovery"]
        self.assertEqual([row["remaining_minutes"] for row in recovery["options"]], ["1", "0"])
        self.review("move-02", "retire")
        self.assertIsNone(self.cli("compare", "first")["budget_recovery"])
        self.cli("rollback", "first", "move-01", "--by", "owner", "--action", "removed aid", "--reference", "card")
        self.start("move-03")
        self.checkpoint("move-03", active_minutes=4)
        recovery = self.cli("compare", "first")["budget_recovery"]
        self.assertEqual(recovery["options"], [])
        self.assertEqual(recovery["shortfall_after_all_retired"], "1")

    def test_fully_reserved_round_can_start_and_hold_unused_minutes(self):
        self.setup_round(max_minutes=10)
        self.allocate(minutes=10)
        capacity = self.cli("compare", "first")["capacity"]
        self.assertEqual((capacity["remaining_minutes"], capacity["blockers"]), ("0", []))
        self.start()
        self.checkpoint(active_minutes=1)
        active = self.cli("compare", "first")["capacity"]
        self.assertEqual((active["committed_minutes"], active["pending_rollback"]), ("10", []))
        self.review()
        self.assertEqual(self.cli("compare", "first")["capacity"]["remaining_minutes"], "9")

    def test_overspend_is_preserved_and_requires_rollback_before_review_or_reallocation(self):
        self.setup_round(max_minutes=20)
        self.allocate()
        self.allocate("move-02")
        self.start()
        self.assertEqual(self.checkpoint(active_minutes=12)["status"], "stopped")
        self.checkpoint(id="post-stop", ok=False)
        self.review(decision="retire", ok=False)
        self.start("move-02", ok=False)
        self.cli("rollback", "first", "move-01", "--by", "owner", "--action", "removed aid", "--reference", "card")
        self.review(ok=False)
        self.review(decision="iterate")
        self.assertIn("overrun", self.start("move-02", ok=False))
        self.review("move-02", "retire")
        self.cli("revise", "first", "second", DESIGN, "--reason", "reserve more time for the second arm")
        old = self.cli("dossier")["rounds"]["first"]["trials"]["move-01"]
        self.assertEqual(old["rollback"]["action"], "removed aid")
        self.assertIn("allocated_minutes_reached", old["stop"]["reasons"])

    def test_review_uses_preregistered_n_and_latest_target(self):
        self.setup_round(min_measurements=2)
        self.allocate()
        self.start()
        self.checkpoint()
        self.review(ok=False)
        self.checkpoint(id="card-02", observed_value=0)
        self.review(ok=False)
        self.checkpoint(id="card-03", observed_value=2)
        self.assertEqual(self.review()["status"], "reviewed")
        self.review(decision="retire", ok=False)
        self.assertEqual(self.cli("compare", "first")["trials"][0]["decision"]["by"], "reviewer")

    def test_compare_only_pairs_matching_metrics_and_directions(self):
        first = self.plan["moves"][0]["experiment"]
        self.plan["moves"][1]["experiment"].update(metric=first["metric"], direction=first["direction"])
        self.setup_round(self.save("matched-plan.json", self.plan), max_minutes=40)
        for move in ("move-01", "move-02", "move-03"):
            self.allocate(move)
        for index, move in enumerate(("move-01", "move-02", "move-03")):
            self.start(move)
            self.checkpoint(move, observed_value=index)
            self.review(move, "iterate")
        comparison = self.cli("compare", "first")
        self.assertEqual([p["observed_values"] for p in comparison["pairs"]], [[0, 1], None, None])
        self.assertEqual(comparison["minutes_used"], 15)

    def test_revision_keeps_parent_evidence_and_new_plan_does_not_inherit_measurements(self):
        self.setup_round()
        self.allocate()
        self.cli("revise", "first", "second", DESIGN, "--reason", "too early", ok=False)
        self.start()
        self.checkpoint()
        self.review()
        self.plan["moves"][0]["experiment"]["target"] = 3
        self.cli("revise", "first", "second", DESIGN, "--plan", self.save("new.json", self.plan),
                 "--reason", "test a higher target")
        path = self.root / "decision.json"
        self.cli("dossier", "--output", path)
        original = path.read_bytes()
        self.cli("dossier", "--output", path, ok=False)
        self.assertEqual(original, path.read_bytes())
        dossier = json.loads(original)
        self.cli("revise", "first", "overlap", DESIGN, "--reason", "parallel capacity", ok=False)
        self.assertEqual(len(dossier["plans"]), 2)
        self.assertEqual(dossier["rounds"]["second"]["parent"], "first")
        self.assertEqual(dossier["rounds"]["second"]["trials"], {})
        self.assertEqual(dossier["rounds"]["first"]["trials"]["move-01"]["evidence"], [self.evidence])

    def test_contention_crash_and_stale_revision_preserve_state(self):
        self.setup_round()
        self.allocate()
        self.allocate("move-02")
        def race(move):
            return subprocess.run([sys.executable, str(CLI), "study", str(self.db), "start", "first", move,
                                   "--owner", "operator", "--after-hours", "0"], capture_output=True)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(race, ("move-01", "move-02")))
        self.assertEqual(sorted(r.returncode for r in results), [0, 1])
        previous = self.cli("dossier")
        self.cli("--expected", previous["revision"] - 1, "compare", "first", ok=False)
        interrupted = subprocess.run([sys.executable, "-c",
            "import os,sqlite3,sys; db=sqlite3.connect(sys.argv[1]); db.execute('BEGIN IMMEDIATE'); "
            "db.execute('UPDATE workspace SET state=?',('interrupted',)); os._exit(7)", str(self.db)])
        self.assertEqual(interrupted.returncode, 7)
        self.assertEqual(previous, self.cli("dossier"))

    def test_unknown_workspace_and_malformed_import_leave_no_partial_records(self):
        self.cli("dossier", ok=False)
        self.assertFalse(self.db.exists())
        foreign = self.root / "foreign.sqlite"
        with closing(sqlite3.connect(foreign)) as con, con:
            con.execute("CREATE TABLE unrelated(id)")
        self.db = foreign
        self.cli("dossier", ok=False)
        self.db = self.root / "fresh.sqlite"
        self.cli("init", PLAN)
        for data in (dict(self.design, max_active=True), dict(self.design, unexpected="extra")):
            self.cli("design", "first", self.save("bad.json", data), ok=False)
        self.assertEqual(self.cli("dossier")["revision"], 1)
        duplicate = self.root / "duplicate.json"
        duplicate.write_text('{"question":"one","question":"two"}', encoding="utf-8")
        self.cli("design", "first", duplicate, ok=False)

    def test_decimal_target_matches_original_evaluator_at_review(self):
        for direction, baseline, observed, met in (("increase", 0, 10**100, True),
                                                  ("decrease", 10**101, 10**100 + 1, False)):
            with self.subTest(direction=direction):
                self.db = self.root / (direction + ".sqlite")
                self.plan["moves"][0]["experiment"].update(target=1e100, direction=direction, baseline=baseline)
                self.setup_round(self.save("large.json", self.plan))
                self.allocate()
                self.start()
                self.checkpoint(observed_value=observed)
                self.assertIs(self.cli("compare", "first")["trials"][0]["target_met"], met)
                self.review(ok=met)

    def test_installed_skill_from_archive_can_draft_both_study_contracts(self):
        dist = self.root / "dist"
        subprocess.run([sys.executable, str(ROOT / "scripts/package.py"), "--output", str(dist)],
                       capture_output=True, check=True)
        package_dir = self.root / "unpacked"
        with zipfile.ZipFile(next(dist.glob("*.zip"))) as archive:
            archive.extractall(package_dir)
        package = next(package_dir.iterdir())
        installed = self.root / "installed-skill"
        for flags in ([], ["--check"]):
            subprocess.run([sys.executable, str(package / "scripts/install_skill.py"),
                            "--dest", str(installed), *flags], cwd=self.root, capture_output=True, check=True)
        # The study commands load on demand, so an ordinary request does not carry them.
        skill = (installed / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("(references/portfolio-study.md)", skill)
        self.assertNotIn("moves_cli.py", skill)
        followup = (installed / "references/portfolio-study.md").read_text(encoding="utf-8")
        for field in set(self.design) | set(self.evidence):
            self.assertIn("`" + field + "`", followup)
        self.assertIn("python scripts/moves_cli.py study WORKSPACE", followup)
        self.assertTrue((package / "docs/portfolio-study.md").is_file())
        for word in ("archive --output", "--sha256", "`correct`", "`adjudicate`"):
            self.assertIn(word, followup)
        self.assertTrue((package / "docs/portable-studies.md").is_file())
        for command in ("`fork`", "`reconcile-plan`", "`reconcile`"):
            self.assertIn(command, followup)
        self.assertTrue((package / "docs/reconcile-studies.md").is_file())
        self.assertIn("`verify-sources`", followup)
        self.assertIn("`recover-verified`", followup)
        self.assertTrue((package / "docs/verify-study-sources.md").is_file())
        self.assertIn("`source-review-sheet`", followup)
        self.assertIn("`source-review-plan`", followup)
        self.assertTrue((package / "docs/source-review-plan.md").is_file())
        self.assertIn("`source-review-dispatch`", followup)
        self.assertIn("`source-review-collect`", followup)
        self.assertTrue((package / "docs/dispatch-source-reviews.md").is_file())
        self.assertIn("`source-review-join`", followup)
        self.assertTrue((package / "docs/join-source-reviews.md").is_file())
        self.assertIn("`source-map`", followup)
        self.assertIn("`source-stress`", followup)
        self.assertTrue((package / "docs/source-dependence.md").is_file())
        self.assertIn("`audit-return`", followup)
        self.assertTrue((package / "docs/audit-source-return.md").is_file())
        self.assertIn("`evidence-queue`", followup)
        self.assertIn("`evidence-return`", followup)
        self.assertTrue((package / "docs/recover-source-readings.md").is_file())
        self.assertIn("`effect-plan`", followup)
        self.assertIn("`effect-report`", followup)
        self.assertTrue((package / "docs/practical-effect.md").is_file())
        self.assertIn("matched-report PLAN", followup)
        self.assertTrue((package / "docs/matched-checkpoints.md").is_file())

    def test_manual_stop_retains_reason_and_blocks_expansion(self):
        self.setup_round()
        self.allocate()
        self.start()
        self.checkpoint()
        self.cli("stop", "first", "move-01", "--reason", "participant withdrew")
        self.review(ok=False)
        self.cli("rollback", "first", "move-01", "--by", "owner", "--action", "put away card", "--reference", "log")
        self.review(ok=False)
        self.review(decision="retire")
        self.assertEqual(self.cli("compare", "first")["trials"][0]["stop"]["reasons"], ["participant withdrew"])


if __name__ == "__main__":
    unittest.main()
