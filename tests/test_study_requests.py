"""Source retrieval and atomic returns over restored study workspaces."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import subprocess
import sys
import unittest

try:
    from . import test_study, test_study_effect
except ImportError:
    import test_study
    import test_study_effect


class RequestTests(unittest.TestCase):
    setUp = test_study_effect.EffectTests.setUp
    save = test_study_effect.EffectTests.save
    cli = test_study_effect.EffectTests.cli
    setup_round = test_study_effect.EffectTests.setup_round
    allocate = test_study_effect.EffectTests.allocate
    start = test_study_effect.EffectTests.start
    review = test_study_effect.EffectTests.review
    observe = test_study_effect.EffectTests.observe
    open_next = test_study_effect.EffectTests.open_next
    save_schedule = test_study_effect.EffectTests.save_schedule
    prepare = test_study_effect.EffectTests.prepare
    make = test_study_effect.EffectTests.make
    report = test_study_effect.EffectTests.report

    def fixture(self, *, required=3, extra=()):
        self.setup_round()
        self.allocate()
        self.start()
        for hour, value in [(1, 0), (2, 1), (3, None), (4, 2)]:
            self.observe("first", f"a{hour}", hour, value)
        self.review(decision="iterate")
        self.cli("revise", "first", "next", self.save("next.json", self.design), "--reason", "Repeat")
        self.prepare(1, 2, 3, 4, *extra)
        self.make(minimum="2", required=required)
        self.open_next()
        for card, hour, value in [("b1", 1, 2), ("b2", 2, None), ("b3", 3, None),
                                  ("b4-a", 4, 8), ("b4-b", 4, 8)]:
            self.observe("next", card, hour, value)
        self.packet = self.root / "request.json"

    def queue(self):
        receipt = self.cli("evidence-queue", self.rule, "--sha256", self.rsha, "--schedule", self.schedule,
                           "--baseline", self.baseline, "--output", self.packet)
        self.digest = receipt["sha256"]
        self.assertEqual(self.digest, hashlib.sha256(self.packet.read_bytes()).hexdigest())
        return receipt, json.loads(self.packet.read_bytes())

    def cell(self, rnd, card, value):
        return {"round": rnd, "move": "move-01", "evidence_id": card, "value": value,
                "by": "Reader", "reason": "Read original card", "reference": "Fictional source " + card}

    def return_args(self, cells):
        path = self.save("returns.json", {"packet_sha256": self.digest, "returns": cells})
        return ("evidence-return", self.packet, "--sha256", self.digest, "--records", path,
                "--rule", self.rule, "--schedule", self.schedule, "--baseline", self.baseline)

    def test_bounds_and_costs_count_existing_cells_and_blind_packet(self):
        self.fixture()
        receipt, packet = self.queue()
        self.assertEqual(receipt["bounds"], {"lower": 1, "upper": 4, "planned": 4, "required": 3})
        for path in receipt["paths"].values():
            self.assertEqual(path, {"possible": True, "hours_needed": 2, "minimum_records": 3,
                                    "elapsed_hours": ["2", "3"]})
        self.assertEqual(receipt["unrecoverable"], [{"elapsed_hours": "4", "reference": "measured",
                                                    "followup": "multiple_at_clock"}])
        self.assertEqual(set(packet), {"format", "revision", "state_sha256", "rule_sha256", "requests"})
        self.assertEqual([[r["evidence_id"] for r in q["records"]] for q in packet["requests"]],
                         [["b2"], ["a3", "b3"]])
        self.assertEqual(set(packet["requests"][0]["records"][0]), {"round", "move", "evidence_id", "source"})

    def test_partial_return_then_source_completion_and_adjudication_survive_restore(self):
        self.fixture()
        receipt, _ = self.queue()
        first = self.cli(*self.return_args([self.cell("next", "b3", 0)]))
        self.assertEqual(first["revision"], receipt["revision"] + 1)
        self.assertEqual(self.report()["bounds"], receipt["bounds"])
        self.packet = self.root / "remainder.json"
        r, _ = self.queue()
        self.assertEqual(r["paths"]["exclude"]["minimum_records"], 2)
        result = self.cli(*self.return_args([self.cell("first", "a3", 1), self.cell("next", "b2", 0)]))
        self.assertEqual((result["revision"], result["applied"]), (first["revision"] + 2, 2))
        self.assertIn("pending_adjudications", self.report()["blockers"])
        self.cli("adjudicate", "first", "move-01", "iterate", "--through", 1, "--by", "Reader",
                 "--reason", "Reviewed correction", "--reference", "Fictional decision")
        observed = self.report()
        self.assertEqual((observed["status"], observed["bounds"]["upper"]), ("threshold_unreachable", 2))
        self.assertIsNone(observed["checkpoints"][2]["reference"]["readings"][0]["raw_value"])
        archive = self.root / "snapshot.json"
        h = self.cli("archive", "--output", archive)["sha256"]
        self.db = self.root / "moved.sqlite"
        self.cli("restore", archive, "--sha256", h)
        self.assertEqual(self.report(), observed)
        self.packet = self.root / "finished.json"
        rr, p = self.queue()
        self.assertIsNone(rr["paths"])
        self.assertFalse(p["requests"])

    def test_infeasible_paths_do_not_remove_unknown_hours(self):
        self.fixture(required=4, extra=(5, 6))
        receipt, packet = self.queue()
        self.assertEqual(receipt["bounds"]["upper"], 6)
        self.assertEqual(receipt["recoverable_hours"], 2)
        self.assertEqual([r["elapsed_hours"] for r in receipt["unrecoverable"]], ["4", "5", "6"])
        self.assertFalse(any(p["possible"] for p in receipt["paths"].values()))
        self.assertEqual(packet["requests"], [])

    def test_multi_record_failures_are_atomic(self):
        self.fixture()
        self.queue()
        before = self.cli("dossier")
        good = self.cell("next", "b2", 2)
        for invalid in [good, self.cell("next", "b3", None), self.cell("first", "a1", 2),
                        self.cell("next", "b4-a", 3), {**self.cell("next", "b3", 3), "by": ""}]:
            self.cli(*self.return_args([good, invalid]), ok=False)
            self.assertEqual(self.cli("dossier"), before)
        args = self.return_args([self.cell("next", "b2", 1.0)])
        path = self.root / "returns.json"
        path.write_bytes(path.read_bytes().replace(b'"value": 1.0', b'"value": 1.0000000000000001'))
        self.assertIn("changing its value", self.cli(*args, ok=False))
        self.assertEqual(self.cli("dossier"), before)

    def test_rehashed_edited_packet_and_changed_inputs_fail_before_amendment(self):
        self.fixture()
        _, p = self.queue()
        before = self.cli("dossier")
        for field in ("source", "evidence_id"):
            q = json.loads(json.dumps(p))
            q["requests"][0]["records"][0][field] = "Other card"
            self.packet.write_text(json.dumps(q), encoding="utf-8")
            self.digest = hashlib.sha256(self.packet.read_bytes()).hexdigest()
            self.cli(*self.return_args([self.cell("next", "b2", 1)]), ok=False)
            self.assertEqual(before, self.cli("dossier"))
        self.packet = self.root / "current.json"
        self.queue()
        self.schedule.write_bytes(self.schedule.read_bytes() + b" ")
        self.cli(*self.return_args([self.cell("next", "b2", 1)]), ok=False)
        self.assertEqual(before, self.cli("dossier"))

    def test_simultaneous_returns_commit_only_once_and_stale_packet_refuses(self):
        self.fixture()
        receipt, _ = self.queue()
        args = list(map(str, self.return_args([self.cell("next", "b2", 1)])))
        cmd = [sys.executable, str(test_study.CLI), "study", str(self.db), *args]
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: subprocess.run(cmd, text=True, capture_output=True), range(2)))
        self.assertEqual(sorted(p.returncode for p in results), [0, 1])
        self.assertIn("stale packet", next(p.stderr for p in results if p.returncode))
        self.assertEqual(self.cli("dossier")["revision"], receipt["revision"] + 1)

    def test_stop_blocks_collection_and_preserves_existing_output(self):
        self.fixture()
        self.queue()
        original = self.packet.read_bytes()
        self.cli("stop", "next", "move-01", "--reason", "Stop observed")
        self.cli("evidence-queue", self.rule, "--sha256", self.rsha, "--schedule", self.schedule,
                 "--baseline", self.baseline, "--output", self.packet, ok=False)
        self.assertEqual(original, self.packet.read_bytes())
        self.cli(*self.return_args([self.cell("next", "b2", 1)]), ok=False)
        self.packet = self.root / "stopped.json"
        rr, p = self.queue()
        self.assertEqual(rr["status"], "blocked")
        self.assertFalse(p["requests"])
