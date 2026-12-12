"""Practical-change decisions through the released study entry point in fresh processes."""
import hashlib
import json
import unittest

try:
    from . import test_study_checkpoints as fixtures
except ImportError:
    import test_study_checkpoints as fixtures


class EffectTests(unittest.TestCase):
    setUp = fixtures.CheckpointTests.setUp
    save = fixtures.CheckpointTests.save
    cli = fixtures.CheckpointTests.cli
    setup_round = fixtures.CheckpointTests.setup_round
    allocate = fixtures.CheckpointTests.allocate
    start = fixtures.CheckpointTests.start
    review = fixtures.CheckpointTests.review
    observe = fixtures.CheckpointTests.observe
    adjacent = fixtures.CheckpointTests.adjacent
    open_next = fixtures.CheckpointTests.open_next
    save_schedule = fixtures.CheckpointTests.save_schedule

    def prepare(self, *hours):
        self.save_schedule(*hours)
        self.baseline = self.root / "baseline.json"
        self.bsha = self.cli("archive", "--output", self.baseline)["sha256"]
        self.rule = self.root / "rule.json"

    def make(self, minimum="2", required=2, ok=True):
        receipt = self.cli("effect-plan", self.schedule, "--sha256", self.sha, "--baseline", self.baseline,
                           "--baseline-sha256", self.bsha, "--minimum-effect", minimum, "--required", required,
                           "--output", self.rule, ok=ok)
        if ok:
            self.rsha = receipt["sha256"]
            self.assertEqual(self.rsha, hashlib.sha256(self.rule.read_bytes()).hexdigest())
        return receipt

    def report(self, *extra, ok=True):
        return self.cli("effect-report", self.rule, "--sha256", self.rsha, "--schedule", self.schedule,
                        "--baseline", self.baseline, *extra, ok=ok)

    def correct(self, evidence, before, after):
        self.cli("correct", "next", "move-01", evidence, "--expected-value", before, "--value", after,
                 "--by", "Reader", "--reason", "Recount", "--reference", "Synthetic notebook")

    def test_all_clocks_and_missingness_bounds_survive_corrections_and_restart(self):
        self.adjacent()
        self.prepare(1, 2, 3)
        self.make()
        self.assertIn("followup_not_started", self.report()["blockers"])
        self.open_next()
        self.observe("next", "hit", 1, 4)
        self.observe("next", "miss", 2, 4)
        self.observe("next", "absent-value", 3, None)
        original = self.report()
        self.assertEqual(original["status"], "unresolved")
        self.assertEqual(original["bounds"], {"lower": 1, "upper": 2, "required": 2, "planned": 3})
        self.correct("absent-value", "null", 2)
        successful = self.report()
        self.assertEqual(successful["status"], "threshold_met")
        self.assertEqual(successful["checkpoints"][2]["improvement_exact"], "2")
        self.assertEqual(successful["checkpoints"][2]["followup"]["readings"][0]["raw_value"], None)
        self.correct("hit", 4, 0)
        final = self.report()
        self.assertEqual((final["status"], final["bounds"]["upper"]), ("threshold_unreachable", 1))
        archive = self.root / "latest.json"
        h = self.cli("archive", "--output", archive)["sha256"]
        self.db = self.root / "portable.sqlite"
        self.cli("restore", archive, "--sha256", h)
        self.assertEqual(self.report(), final)

    def test_off_schedule_interval_conflict_is_visible_after_restore_and_correction(self):
        self.adjacent()
        self.prepare(1)
        self.make(required=1)
        self.assertIsNone(self.report()["followup"]["first_interval_conflict"])
        self.open_next()
        self.observe("next", "A", 0.2, 0, active_minutes=2)
        self.observe("next", "B", 0.3, 2, active_minutes=8)
        self.observe("next", "C", 1, 4, active_minutes=9)
        self.assertIsNone(self.report()["followup"]["first_interval_conflict"])

        # Older archives permitted this seven-minute increase over six minutes.
        archive = self.root / "trial.json"
        self.cli("archive", "--output", archive)
        legacy = json.loads(archive.read_text(encoding="utf-8"))
        legacy["state"]["rounds"]["next"]["trials"]["move-01"]["evidence"][1]["active_minutes"] = 9
        saved = self.save("legacy.json", legacy)
        self.db = self.root / "restored.sqlite"
        self.cli("restore", saved, "--sha256", hashlib.sha256(saved.read_bytes()).hexdigest())
        self.correct("C", 4, 5)
        before = self.cli("dossier")
        matched = self.cli("matched-report", self.schedule, "--sha256", self.sha)
        effect = self.report()
        for report in (matched, effect):
            self.assertIsNone(report["reference"]["first_interval_conflict"])
            self.assertEqual(report["followup"]["first_interval_conflict"],
                             {"from_id": "A", "to_id": "B", "active_minutes": "7", "elapsed_minutes": "6"})
            self.assertEqual(report["checkpoints"][0]["delta_exact"], "3")
        self.assertEqual(effect["status"], "threshold_met")
        self.assertEqual(self.cli("dossier"), before)

    def test_manual_stop_overrides_any_success_and_duplicate_is_unknown(self):
        self.adjacent()
        self.prepare(1, 2)
        self.make(required=1)
        self.open_next()
        self.observe("next", "one", 1, 4)
        self.observe("next", "two", 2, 40)
        self.observe("next", "two-again", 2, 40)
        r = self.report()
        self.assertEqual((r["status"], r["bounds"]["lower"], r["bounds"]["upper"]), ("threshold_met", 1, 2))
        self.cli("stop", "next", "move-01", "--reason", "Synthetic interruption")
        r = self.report()
        self.assertEqual((r["status"], r["bounds"]), ("blocked", None))
        self.assertIn("followup_stopped", r["blockers"])
        self.assertEqual(r["checkpoints"][0]["classification"], "meets")

    def test_decrease_and_inclusive_decimal_threshold(self):
        move = self.plan["moves"][0]
        move["experiment"].update(direction="decrease", baseline=20, target=5)
        self.setup_round(self.save("decreasing.json", self.plan))
        self.allocate()
        self.start()
        self.observe("first", "one", 1, 1)
        self.observe("first", "two", 2, 1)
        self.review(decision="iterate")
        self.cli("revise", "first", "next", self.save("design2.json", self.design), "--reason", "Repeat")
        self.prepare(1, 2)
        self.make(minimum="0.1", required=2)
        self.open_next()
        self.observe("next", "one", 1, 0.9)
        self.observe("next", "two", 2, 1.2)
        r = self.report()
        self.assertEqual([row["improvement_exact"] for row in r["checkpoints"]], ["0.1", "-0.2"])
        self.assertEqual([row["classification"] for row in r["checkpoints"]], ["meets", "below"])
        self.assertEqual(r["status"], "threshold_unreachable")

    def test_unadjudicated_changes_and_diverging_reservations_block(self):
        self.adjacent()
        self.prepare(1, 2)
        self.make()
        self.open_next(minutes=9)
        self.observe("next", "one", 1, 6)
        self.assertIn("reserved_minutes", self.report()["blockers"])
        self.cli("correct", "first", "move-01", "p1", "--expected-value", 2, "--value", 3,
                 "--by", "Reader", "--reason", "Recount", "--reference", "Synthetic record")
        self.assertIn("pending_adjudications", self.report()["blockers"])

    def test_rules_refuse_late_current_rounds_and_stale_baselines(self):
        self.adjacent()
        self.prepare(1, 2)
        self.open_next()
        self.assertIn("current study revision", self.make(ok=False))
        self.assertFalse(self.rule.exists())
        self.baseline = self.root / "new.json"
        self.bsha = self.cli("archive", "--output", self.baseline)["sha256"]
        self.assertIn("unopened", self.make(ok=False))
        self.assertFalse(self.rule.exists())

    def test_rejects_out_of_range_rule_and_an_unreachable_clock(self):
        self.adjacent()
        self.prepare(1, 2)
        for minimum, count in [("0", 1), ("Infinity", 1), ("0.2", 0), ("1", 3)]:
            self.make(minimum, count, ok=False)
            self.assertFalse(self.rule.exists())
        self.schedule.unlink()
        self.save_schedule(1, 48)
        self.assertIn("boundary", self.make(ok=False))
        self.assertFalse(self.rule.exists())

    def test_pin_external_artifacts_and_preserve_existing_destinations(self):
        self.adjacent()
        self.prepare(1, 2)
        self.make()
        rule_bytes = self.rule.read_bytes()
        self.make(ok=False)
        self.assertEqual(self.rule.read_bytes(), rule_bytes)
        dest = self.root / "report.json"
        for artifact in (self.rule, self.schedule, self.baseline):
            saved = artifact.read_bytes()
            artifact.write_bytes(saved + b" ")
            self.report("--output", dest, ok=False)
            self.assertFalse(dest.exists())
            artifact.write_bytes(saved)
        self.report("--output", dest)
        original = dest.read_bytes()
        self.report("--output", dest, ok=False)
        self.assertEqual(dest.read_bytes(), original)

    def test_same_design_but_different_historical_reference_is_rejected(self):
        self.setup_round()
        self.allocate()
        self.start()
        work = self.root
        start = work / "before-observations.json"
        hashes = {start: self.cli("archive", "--output", start)["sha256"]}
        histories = []
        for name in ("morning", "afternoon"):
            self.root = work / name
            self.root.mkdir()
            self.db = self.root / "study.sqlite"
            self.cli("restore", start, "--sha256", hashes[start])
            self.observe("first", "p1", 1, 2, source=name + " notebook")
            for clock, value in ((2, 3), (3, 0), (4, 5), (5, 9)):
                self.observe("first", f"p{clock}", clock, value)
            self.review(decision="iterate")
            self.cli("revise", "first", "next", self.save("design2.json", self.design),
                     "--reason", "Synthetic repetition")
            self.prepare(1, 2)
            self.make()
            self.open_next()
            self.observe("next", "one", 1, 4)
            own_report = self.report()
            self.assertEqual(own_report["checkpoints"][0]["classification"], "meets")

            transfer = self.root / "transfer.json"
            hashes[transfer] = self.cli("archive", "--output", transfer)["sha256"]
            self.db = self.root / "restored.sqlite"
            self.cli("restore", transfer, "--sha256", hashes[transfer])
            self.assertEqual(self.report(), own_report)
            hashes.update({self.rule: self.rsha, self.schedule: self.sha, self.baseline: self.bsha,
                           self.db: hashlib.sha256(self.db.read_bytes()).hexdigest()})
            histories.append((self.db, self.rule, self.rsha, self.schedule, self.baseline))

        morning, afternoon = histories
        for target, other in ((morning, afternoon), (afternoon, morning)):
            self.db = target[0]
            _, self.rule, self.rsha, self.schedule, self.baseline = other
            out = self.db.with_name("report.json")
            message = self.report("--output", out, ok=False)
            self.assertIn("differs from baseline at /rounds/first/trials/move-01/evidence/0/source", message)
            self.assertFalse(out.exists())
        self.assertEqual(hashes, {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in hashes})
