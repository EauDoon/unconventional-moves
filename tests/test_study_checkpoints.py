"""An external schedule compares adjacent rounds through independent CLI processes."""
import hashlib
import json
import subprocess
import sys
import unittest

try:
    from . import test_study as fixture
except ImportError:
    import test_study as fixture


class CheckpointTests(unittest.TestCase):
    setUp = fixture.StudyTests.setUp
    save = fixture.StudyTests.save
    cli = fixture.StudyTests.cli
    setup_round = fixture.StudyTests.setup_round
    allocate = fixture.StudyTests.allocate
    start = fixture.StudyTests.start
    review = fixture.StudyTests.review

    def observe(self, key, name, clock, value, **fields):
        entry = {**self.evidence, "id": name, "elapsed_hours": clock, "active_minutes": 1,
                 "observed_value": value, **fields}
        self.cli("observe", key, "move-01", self.save("entry.json", entry))

    def adjacent(self, *, design=None, plan=None):
        self.setup_round()
        self.allocate()
        self.start()
        for clock, value in [(1, 2), (2, 3), (3, 0), (4, 5), (5, 9)]:
            self.observe("first", f"p{clock}", clock, value)
        self.review(decision="iterate")
        args = ["--plan", self.save("plan2.json", plan)] if plan else []
        self.cli("revise", "first", "next", self.save("design2.json", design or self.design),
                 "--reason", "Synthetic repetition", *args)

    def open_next(self, minutes=10):
        self.cli("allocate", "next", "move-01", minutes)
        self.cli("start", "next", "move-01", "--owner", "observer", "--after-hours", 0)

    def save_schedule(self, *clocks):
        self.schedule = self.root / "schedule.json"
        options = [arg for clock in clocks for arg in ("--at-hour", str(clock))]
        receipt = self.cli("match-plan", "first", "next", "move-01", *options, "--output", self.schedule)
        self.sha = receipt["sha256"]
        self.assertEqual(self.sha, hashlib.sha256(self.schedule.read_bytes()).hexdigest())
        return receipt

    def report(self, *extra, ok=True):
        return self.cli("matched-report", self.schedule, "--sha256", self.sha, *extra, ok=ok)

    def test_unequal_terminal_clocks_missing_zero_ties_and_amendments(self):
        self.adjacent()
        p = self.save_schedule(6, 5, 4, 3, 2, 1)
        self.assertEqual(p["followup_status_at_authoring"], "unallocated")
        self.assertEqual(self.report()["checkpoints"][0]["followup"]["status"], "not_started")
        self.open_next()
        for clock, value in [(1, 1), (2, None), (3, 0), (4, 0), (4, 1), (6, 25), (7, 26)]:
            self.observe("next", f"c{clock}-{value}", clock, value, active_minutes=2)
        self.cli("correct", "first", "move-01", "p1", "--expected-value", 2, "--value", 4,
                 "--by", "reader", "--reason", "Transcription", "--reference", "Synthetic card")
        before = self.cli("dossier")
        r = self.report()
        self.assertEqual(r["paired_checkpoints"], 2)
        self.assertEqual(r["planned_checkpoints"], 6)
        rows = r["checkpoints"]
        self.assertEqual([x["delta_exact"] for x in rows], ["-3", None, "0", None, None, None])
        reading = rows[0]["reference"]["readings"][0]
        self.assertEqual((reading["id"], reading["raw_value"], reading["effective_value"]), ("p1", 2, 4))
        self.assertEqual(reading["amendments"][0]["reference"], "Synthetic card")
        self.assertEqual(r["reference"]["pending_adjudications"][0]["round"], "first")
        self.assertEqual(rows[1]["followup"]["status"], "unmeasured")
        self.assertEqual(rows[3]["followup"]["status"], "multiple_at_clock")
        self.assertEqual(len(rows[3]["followup"]["readings"]), 2)
        self.assertEqual(rows[4]["followup"]["status"], "no_checkpoint")
        self.assertEqual(rows[5]["reference"]["status"], "no_checkpoint")
        self.assertEqual(r["followup"]["off_schedule"], [{"elapsed_hours": "7", "evidence_ids": ["c7-26"]}])
        self.assertEqual(self.cli("dossier"), before)
        archive = self.root / "snapshot.json"
        digest = self.cli("archive", "--output", archive)["sha256"]
        self.db = self.root / "portable.sqlite"
        self.cli("restore", archive, "--sha256", digest)
        self.assertEqual(self.report(), r)

    def test_automatic_stop_at_a_tied_clock_preserves_all_raw_readings_and_stops_pairing(self):
        self.adjacent()
        self.open_next()
        self.observe("next", "one", 1, 2)
        self.observe("next", "manual", 2, 3)
        self.observe("next", "terminal", 2, 4, stop_triggered=True)
        self.save_schedule(1, 2, 4)
        r = self.report()
        self.assertEqual(r["followup"]["stop_elapsed_hours"], "2")
        self.assertEqual([(c["followup"]["status"], c["delta_exact"]) for c in r["checkpoints"]],
                         [("measured", "0"), ("stop_boundary", None), ("after_stop", None)])
        self.assertEqual(len(r["checkpoints"][1]["followup"]["readings"]), 2)

    def test_manual_stop_has_no_invented_boundary(self):
        self.adjacent()
        self.open_next()
        self.observe("next", "manual", 1, 2)
        self.cli("stop", "next", "move-01", "--reason", "Synthetic pause")
        self.save_schedule(1, 2, 48)
        r = self.report()
        self.assertIsNone(r["followup"]["stop_elapsed_hours"])
        self.assertEqual([c["followup"]["status"] for c in r["checkpoints"]],
                         ["measured", "manual_stop_time_unknown", "outside_window"])

    def test_method_metric_stop_conditions_and_reservations_prevent_numeric_pairing(self):
        plan = self.plan
        plan["moves"][0]["experiment"]["metric"] = "Minutes spent practising"
        plan["moves"][0]["stop_condition"] = "Stop at an interruption."
        self.adjacent(design={**self.design, "method": "Read another synthetic instrument."}, plan=plan)
        self.open_next(minutes=9)
        self.observe("next", "one", 1, 25)
        self.save_schedule(1)
        r = self.report()
        self.assertEqual(set(r["condition_differences"]), {"method", "metric", "stop_condition", "reserved_minutes"})
        self.assertEqual(r["checkpoints"][0]["followup"]["status"], "measured")
        self.assertIsNone(r["checkpoints"][0]["delta_exact"])

    def test_changed_plan_receipt_wrong_bindings_and_malformed_hours(self):
        self.adjacent()
        self.save_schedule(1)
        dest = self.root / "saved.json"
        self.schedule.write_bytes(self.schedule.read_bytes() + b" ")
        self.assertIn("SHA-256", self.report("--output", dest, ok=False))
        self.assertFalse(dest.exists())
        data = json.loads(self.schedule.read_bytes())
        for field, val, word in (("bindings", {}, "designs"), ("authored_revision", 1000, "predates"),
                                 ("at_hours", [False], "elapsed hour"), ("at_hours", ["1", "1"], "duplicate"),
                                 ("at_hours", ["1e+2000000000"], "elapsed hour")):
            with self.subTest(field=field, value=val):
                self.save("schedule.json", {**data, field: val})
                self.sha = hashlib.sha256(self.schedule.read_bytes()).hexdigest()
                self.assertIn(word, self.report("--output", dest, ok=False))
                self.assertFalse(dest.exists())

    def test_clock_bounds_adjacent_rounds_and_exclusive_outputs(self):
        self.adjacent()
        path = self.root / "clock.json"
        def make(ref, follow, args, ok):
            return self.cli("match-plan", ref, follow, "move-01", *args, "--output", path, ok=ok)
        for args in (["--at-hour", "1", "--at-hour", "1.0"], ["--at-hour", "1e-325"],
                     ["--at-hour", "1000001"], ["--at-hour", "NaN"]):
            make("first", "next", args, False)
            self.assertFalse(path.exists())
        make("next", "first", ["--at-hour", "1"], False)
        original = make("first", "next", ["--at-hour", "1e-200", "--at-hour", "0"], True)
        self.assertEqual(original["at_hours"], ["0", "0." + "0" * 199 + "1"])
        self.assertEqual(self.cli("matched-report", path, "--sha256", original["sha256"])["planned_checkpoints"], 2)
        make("first", "next", ["--at-hour", "1"], False)
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), original["sha256"])
        dest = self.root / "existing.json"
        dest.write_bytes(b"retain")
        self.cli("matched-report", path, "--sha256", original["sha256"], "--output", dest, ok=False)
        self.assertEqual(dest.read_bytes(), b"retain")

    def test_signed_differences_keep_integer_and_tiny_decimal_precision(self):
        self.adjacent()
        self.open_next()
        self.observe("next", "big", 1, 10**100 + 1)
        self.observe("next", "small", 2, 1e-100)
        self.save_schedule(1, 2)
        rows = self.report()["checkpoints"]
        self.assertEqual(rows[0]["delta_exact"], str(10**100 - 1))
        self.assertEqual(rows[1]["delta_exact"], "-2." + "9" * 100)


    def test_lossy_source_decimals_cannot_create_a_false_pair_or_a_wrong_stop(self):
        self.adjacent()
        self.open_next()
        original = self.cli("dossier")
        path = self.root / "literal.json"
        for field in ("elapsed_hours", "observed_value", "active_minutes"):
            entry = {**self.evidence, "active_minutes": 1, "elapsed_hours": 1, field: "TOKEN"}
            path.write_text(json.dumps(entry).replace('"TOKEN"', "1.0000000000000001"), encoding="utf-8")
            self.assertIn("changing its value", self.cli("observe", "next", "move-01", path, ok=False))
        self.assertEqual(self.cli("dossier"), original)
        entry = {**self.evidence, "elapsed_hours": "TOKEN", "observed_value": 1}
        path.write_text(json.dumps(entry).replace('"TOKEN"', "1.0000000000000000"), encoding="utf-8")
        self.cli("observe", "next", "move-01", path)
        self.save_schedule(1)
        self.assertEqual(self.report()["checkpoints"][0]["delta_exact"], "-1")
        for expected, value in (("1.0000000000000001", "3"), ("1", "4e-324")):
            cmd = [sys.executable, str(fixture.CLI), "study", str(self.db), "correct", "next", "move-01", "card-01",
                   "--expected-value", expected, "--value", value, "--by", "Reader", "--reason", "Copy",
                   "--reference", "Card"]
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("losslessly", result.stderr)
        self.assertEqual(self.report()["checkpoints"][0]["delta_exact"], "-1")

    def test_rehashed_archive_cannot_introduce_new_clock_rounding(self):
        self.adjacent()
        self.open_next()
        self.observe("next", "week-two", 1, 4)
        path = self.root / "portable.json"
        self.cli("archive", "--output", path)
        raw = path.read_bytes().replace(b'"elapsed_hours":1,', b'"elapsed_hours":1.0000000000000001,', 1)
        self.assertNotEqual(raw, path.read_bytes())
        path.write_bytes(raw)
        self.db = self.root / "new.sqlite"
        msg = self.cli("restore", path, "--sha256", hashlib.sha256(raw).hexdigest(), ok=False)
        self.assertIn("changing its value", msg)
        self.assertFalse(self.db.exists())
