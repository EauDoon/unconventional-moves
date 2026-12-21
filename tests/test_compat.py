"""Handoffs and histories written by release 0.3.0 still verify, restore, and extend."""

import copy
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import moves

CORPUS = ROOT / "tests/fixtures/v0.3.0"
HANDOFFS = ("plan-only.handoff.json", "observation.handoff.json", "replay.handoff.json", "precision.handoff.json")


def run(*args):
    return subprocess.run([sys.executable, str(ROOT / "scripts/moves.py"), *map(str, args)], capture_output=True,
                          text=True, encoding="utf-8", env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})


class ReconcileHistoryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name)
        self.plan = CORPUS / "record-plan.json"
        self.history = json.loads((CORPUS / "record-checkpoints.json").read_text(encoding="utf-8"))
        self.left = self.work / "left.json"
        self.right = self.work / "right.json"
        self.saved = self.work / "saved.json"

    def compare(self, left, right, *extra):
        self.left.write_bytes(json.dumps(left, indent=2).replace("\n", "\r\n").encode("utf-8"))
        self.right.write_bytes(json.dumps(right, sort_keys=True).encode("utf-8"))
        return run("reconcile-history", self.plan, self.left, self.right, *extra)

    def test_preview_distinguishes_gap_recovery_overlap_and_unanchored_exports(self):
        a, b, c, d, e = [dict(self.history[0], elapsed_hours=i, active_minutes=i) for i in range(5)]
        def preview(left, right):
            result = self.compare(left, right)
            self.assertEqual(result.returncode, 1)
            self.assertFalse(self.saved.exists())
            return json.loads(result.stdout)["recovery_preview"]
        self.assertEqual(preview([a,b,d], [a,c,d])["operation"], "--recover-gaps")
        self.assertEqual(preview([a,b,c], [b,c,d])["operation"], "--join-overlap")
        self.assertIsNone(preview([a,b,c], [c,d,e])["operation"])
        self.assertIsNone(preview([a,b,d], [a,dict(c, active_minutes=0),d])["operation"])

    def test_stop_changes_how_an_unchanged_later_checkpoint_is_reviewed(self):
        row = dict(self.history[0], elapsed_hours=1, active_minutes=1, consent_confirmed=True,
                   stop_triggered=False, notes="Private synthetic notes.")
        last = dict(row, elapsed_hours=2)
        result = self.compare([row,last], [dict(row, stop_triggered=True),last])
        report = json.loads(result.stdout)
        self.assertEqual([r["elapsed_hours"] for r in report["review_differences"]], [1, 2])
        self.assertTrue(report["review_differences"][1]["right"]["after_stop"])
        self.assertNotIn(row["notes"], result.stdout)
        self.assertIsNone(report["recovery_preview"]["operation"])

    def test_combined_timing_pinpoints_a_cross_copy_excess(self):
        def row(t, m):
            return dict(self.history[0], elapsed_hours=t, active_minutes=m)
        left = [row(0, 0), row(1, 5), row(2, 15)]
        right = [left[0], row(1.1, 12), left[2]]
        result = json.loads(self.compare(left, right).stdout)["combined_timing"]
        issue, = result["interval_conflicts"]
        self.assertEqual(issue["from"], {"left": 2, "right": None})
        self.assertEqual(issue["to"], {"left": None, "right": 2})
        self.assertEqual(float(issue["excess_minutes"]), 1)
        right[1]["active_minutes"] = 11
        result = json.loads(self.compare(left, right).stdout)["combined_timing"]
        self.assertEqual(result["status"], "consistent")
        self.assertFalse(self.saved.exists())

    def test_overlapping_exports_need_two_identical_shared_checkpoints(self):
        rows = [dict(self.history[0], elapsed_hours=i, active_minutes=5 * i) for i in range(4)]
        rows[1]["stop_triggered"] = True
        rows[2]["observed_value"] = None
        def join(left, right):
            return self.compare(left, right, "--join-overlap", self.saved)
        self.assertEqual(join(rows[:2], rows[1:]).returncode, 1)
        self.assertEqual(join(rows[:3], [dict(rows[1], notes="Changed."), *rows[2:]]).returncode, 1)
        self.assertFalse(self.saved.exists())
        result = join(rows[1:], rows[:3])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.saved.read_bytes()), rows)
        self.assertEqual(json.loads(result.stdout)["recovery"]["sources"][1], {"left": 1, "right": 2})
        self.assertEqual(join(rows[:3], rows[1:]).returncode, 1)
        self.assertEqual(json.loads(self.saved.read_bytes()), rows)

    def test_recover_gaps_requires_matching_ends_and_replays_interleaved_stops(self):
        first, second = self.history
        second = {**second, "observed_value": None, "stop_triggered": True}
        third = {**second, "elapsed_hours": 0.4, "active_minutes": 14, "observed_value": 0,
                 "stop_triggered": False}
        last = {**third, "elapsed_hours": 0.5, "observed_value": 1}
        left, right = [first, second, last], [first, third, last]
        self.assertEqual(self.compare(left, right, "--save-history", self.saved).returncode, 1)
        self.assertFalse(self.saved.exists())
        result = self.compare(left, right, "--recover-gaps", self.saved)
        self.assertEqual(result.returncode, 0, result.stderr)
        receipt = json.loads(result.stdout)["recovery"]
        self.assertEqual(receipt["sources"], [{"left": 1, "right": 1}, {"left": 2, "right": None},
                                             {"left": None, "right": 2}, {"left": 3, "right": 3}])
        self.assertEqual(receipt["first_stop_checkpoint"], 1)  # The legacy first row lacks consent.
        self.assertIn("declared_stop_condition_triggered", receipt["reasons"])
        self.assertEqual(json.loads(self.saved.read_bytes()), [first, second, third, last])
        replay = json.loads(run("timeline", self.plan, self.saved).stdout)
        self.assertEqual(replay["measurement_summary"]["missing_checkpoints"], [2])
        self.assertEqual(replay["decision"], "stop_and_review")
        original = self.saved.read_bytes()
        self.assertEqual(self.compare(right, left, "--recover-gaps", self.saved).returncode, 1)
        self.assertEqual(self.saved.read_bytes(), original)
        self.saved.unlink()
        self.assertEqual(self.compare(right, left, "--recover-gaps", self.saved).returncode, 0)
        self.assertEqual(self.saved.read_bytes(), original)

    def test_gap_recovery_refuses_conflicts_unanchored_and_impossible_joins(self):
        first, second = self.history
        last = {**second, "elapsed_hours": 1, "active_minutes": 30}
        second = {**second, "active_minutes": 10}
        left = [first, second, last]
        for right, message in (
            ([], "first and last"),
            ([second, last], "first and last"),
            ([first, second], "first and last"),
            ([first, {**second, "notes": "Changed note."}, last], "notes"),
            ([first, {**second, "active_minutes": 10.0}, last], "active_minutes"),
            ([first, {**second, "elapsed_hours": 0.4, "active_minutes": 17}, last], "interval"),
        ):
            with self.subTest(message=message):
                result = self.compare(left, right, "--recover-gaps", self.saved)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(message, result.stderr)
                self.assertFalse(self.saved.exists())

    def test_gap_recovery_checks_combined_limits_before_publication(self):
        first = self.history[0]
        rows = [{**first, "elapsed_hours": i} for i in range(1, 102)]
        for left, right, message in (
            (rows[::2], [rows[0], *rows[1::2], rows[-1]], "1 to 100"),
            ([rows[0], {**rows[1], "notes": "a" * 510000}, rows[3]],
             [rows[0], {**rows[2], "notes": "b" * 510000}, rows[3]], "byte limit"),
        ):
            result = self.compare(left, right, "--recover-gaps", self.saved)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn(message, result.stderr)
            self.assertFalse(self.saved.exists())

    def test_either_prefix_can_be_saved_and_replayed(self):
        self.history[0]["stop_triggered"] = True
        for left, right, relation in ((self.history[:1], self.history, "right_extends_left"),
                                      (self.history, self.history[:1], "left_extends_right"),
                                      (self.history, self.history, "identical"),
                                      ([], self.history, "right_extends_left"),
                                      ([], [], "identical")):
            with self.subTest(relation=relation, left=len(left), right=len(right)):
                result = self.compare(left, right, "--save-history", self.saved)
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(report["relationship"], relation)
                self.assertEqual(report["common_checkpoints"], min(len(left), len(right)))
                self.assertIsNone(report["first_difference"])
                expected = left if len(left) >= len(right) else right
                source = self.left if len(left) >= len(right) else self.right
                self.assertEqual(self.saved.read_bytes(), source.read_bytes())
                if expected:
                    replay = run("timeline", self.plan, self.saved)
                    self.assertEqual(replay.returncode, 0, replay.stderr)
                    self.assertEqual(json.loads(replay.stdout)["first_stop_checkpoint"], 1)
                    self.assertEqual(report["left" if left else "right"]["first_stop_checkpoint"], 1)
                self.saved.unlink()

    def test_reconciliation_keeps_cumulative_stop_reasons_on_each_side(self):
        prefix = self.history[:1]
        extended = [*prefix, {**self.history[1], "consent_confirmed": True, "stop_triggered": True}]
        for short, long in (("left", "right"), ("right", "left")):
            left, right = (prefix, extended) if short == "left" else (extended, prefix)
            result = self.compare(left, right, "--save-history", self.saved)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(self.saved.read_bytes(), getattr(self, long).read_bytes())
            self.assertEqual(report[short]["reasons"], ["consent_not_confirmed"])
            self.assertFalse(report[short]["observations_after_stop"])
            self.assertEqual(report[long]["reasons"], ["consent_not_confirmed", "declared_stop_condition_triggered"])
            self.assertTrue(report[long]["observations_after_stop"])
            for side in ("left", "right"):
                replay = json.loads(run("timeline", self.plan, getattr(self, side)).stdout)
                self.assertEqual(report[side]["first_stop_checkpoint"], 1)
                for field in ("decision", "reasons", "observations_after_stop"):
                    self.assertEqual(report[side][field], replay[field])
            self.saved.unlink()

        empty = json.loads(self.compare([], []).stdout)["left"]
        self.assertEqual(empty["decision"], "human_review_required")
        self.assertEqual(empty["reasons"], [])
        self.assertFalse(empty["observations_after_stop"])
        diverged = self.compare(extended, self.history, "--save-history", self.saved)
        self.assertEqual(diverged.returncode, 1)
        self.assertFalse(self.saved.exists())
        self.assertEqual(json.loads(diverged.stdout)["right"]["reasons"], ["consent_not_confirmed"])

    def test_divergence_compares_full_records_in_original_order(self):
        for field, value in (("notes", "Different synthetic note."), ("observed_value", None),
                             ("active_minutes", float(self.history[1]["active_minutes"]))):
            with self.subTest(field=field):
                alternative = [self.history[0], {**self.history[1], field: value}]
                result = self.compare(self.history, alternative, "--save-history", self.saved)
                self.assertEqual(result.returncode, 1, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(report["relationship"], "diverged")
                self.assertEqual(report["common_checkpoints"], 1)
                self.assertEqual(report["first_difference"], {"checkpoint": 2, "fields": [field]})
                self.assertNotIn("Different synthetic note.", result.stdout)
                self.assertFalse(self.saved.exists())
                self.assertEqual(json.loads(self.left.read_bytes()), self.history)
                self.assertEqual(json.loads(self.right.read_bytes()), alternative)

    def test_elapsed_alignment_finds_a_late_change_after_an_omitted_checkpoint(self):
        shared = {**self.history[1], "elapsed_hours": 0.4}
        last = {**shared, "elapsed_hours": 0.5}
        left = [*self.history, shared, last]
        right = [self.history[0], shared, {**last, "stop_triggered": True, "notes": "Synthetic change."}]
        for a, b, missing, changed in ((left, right, (2, None), (4, 3)), (right, left, (None, 2), (3, 4))):
            result = self.compare(a, b, "--save-history", self.saved)
            self.assertEqual(result.returncode, 1)
            report = json.loads(result.stdout)
            self.assertEqual(report["first_difference"], {"checkpoint": 2, "fields": ["elapsed_hours"]})
            self.assertEqual(report["elapsed_differences"], [
                {"elapsed_hours": 0.3, "left_checkpoint": missing[0], "right_checkpoint": missing[1], "fields": []},
                {"elapsed_hours": 0.5, "left_checkpoint": changed[0], "right_checkpoint": changed[1],
                 "fields": ["notes", "stop_triggered"]},
            ])
            self.assertNotIn("Synthetic change.", result.stdout)
            self.assertFalse(self.saved.exists())

    def test_alignment_keeps_numeric_representation_and_compatible_extensions(self):
        one = {**self.history[-1], "elapsed_hours": 1}
        result = self.compare([one], [{**one, "elapsed_hours": 1.0}])
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)["elapsed_differences"], [
            {"elapsed_hours": 1, "left_checkpoint": 1, "right_checkpoint": 1, "fields": ["elapsed_hours"]}])
        extension = self.compare([], [one], "--save-history", self.saved)
        self.assertEqual(extension.returncode, 0)
        self.assertEqual(self.saved.read_bytes(), self.right.read_bytes())
        self.assertEqual(json.loads(extension.stdout)["elapsed_differences"], [
            {"elapsed_hours": 1, "left_checkpoint": None, "right_checkpoint": 1, "fields": []}])
        self.assertEqual(json.loads(self.compare([one], [one]).stdout)["elapsed_differences"], [])

    def test_locates_invalid_checkpoint_without_saving_either_history(self):
        for index, change, message in ((1, {"notes": " "}, "outcome notes"),
                                       (0, {"move_id": "move-02"}, "current plan revision"),
                                       (1, {"elapsed_hours": 0.2}, "increasing elapsed"),
                                       (1, {"active_minutes": 13}, "elapsed interval")):
            broken = copy.deepcopy(self.history)
            broken[index].update(change)
            for side, left, right in (("left", broken, self.history), ("right", self.history, broken)):
                with self.subTest(side=side, change=change):
                    result = self.compare(left, right, "--save-history", self.saved)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn(f"{side} history", result.stderr)
                    self.assertIn(f"checkpoint {index + 1}", result.stderr)
                    self.assertIn(message, result.stderr)
                    self.assertEqual(result.stdout, "")
                    self.assertFalse(self.saved.exists())
                    self.assertEqual(self.left.read_bytes(), json.dumps(left, indent=2).replace("\n", "\r\n").encode())
                    self.assertEqual(self.right.read_bytes(), json.dumps(right, sort_keys=True).encode())

    def test_reconcile_locates_interrupted_history_and_preserves_both_inputs(self):
        full = (CORPUS / "record-checkpoints.json").read_bytes()
        prefix = json.dumps(self.history[:1]).encode()
        for side, broken, other in (("right", self.right, self.left), ("left", self.left, self.right)):
            other.write_bytes(prefix)
            for data, reason in ((None, "unavailable"), (b"\xff", "UTF-8"),
                                 (b"[\n  {},\n", "invalid JSON at line 3, column 1"),
                                 (b"null", "must be an array"),
                                 (b'[{"notes":"private one","notes":"private two"}]', "duplicate key")):
                with self.subTest(side=side, reason=reason):
                    if data is None:
                        broken.unlink(missing_ok=True)
                    else:
                        broken.write_bytes(data)
                    result = run("reconcile-history", self.plan, self.left, self.right, "--save-history", self.saved)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn(f"{side} history", result.stderr)
                    self.assertIn(reason, result.stderr)
                    self.assertNotIn("private", result.stderr)
                    self.assertNotIn(str(self.work), result.stderr)
                    self.assertEqual(result.stdout, "")
                    self.assertFalse(self.saved.exists())
                    self.assertEqual(other.read_bytes(), prefix)
                    self.assertEqual(broken.read_bytes() if broken.exists() else None, data)
            broken.write_bytes(full)
            recovered = run("reconcile-history", self.plan, self.left, self.right, "--save-history", self.saved)
            self.assertEqual(recovered.returncode, 0, recovered.stderr)
            self.assertEqual(json.loads(recovered.stdout)[side]["first_stop_checkpoint"], 1)
            self.assertEqual(self.saved.read_bytes(), full)
            self.saved.unlink()

    def test_invalid_or_unbound_history_and_existing_output_are_refused(self):
        earlier_difference = {**self.history[0], "notes": "Another synthetic note."}
        for invalid in ([earlier_difference, {**self.history[1], "plan_sha256": "b" * 64}],
                        [earlier_difference, {**self.history[1], "move_id": "move-02"}],
                        list(reversed(self.history)), {"observations": self.history}):
            result = self.compare(self.history, invalid, "--save-history", self.saved)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, "")
            self.assertFalse(self.saved.exists())
        self.saved.write_text("prior report", encoding="utf-8")
        result = self.compare(self.history, self.history, "--save-history", self.saved)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertEqual(self.saved.read_text(encoding="utf-8"), "prior report")


class Release030CorpusTests(unittest.TestCase):
    def test_every_fixture_matches_its_recorded_digest(self):
        listed = {}
        for line in (CORPUS / "SHA256SUMS").read_text(encoding="ascii").splitlines():
            digest, name = line.split("  ")
            listed[name] = digest
        self.assertEqual(set(listed), {*HANDOFFS, "record-plan.json", "record-checkpoints.json"})
        for name, digest in listed.items():
            with self.subTest(name=name):
                self.assertEqual(hashlib.sha256((CORPUS / name).read_bytes()).hexdigest(), digest)

    def test_corpus_covers_both_handoff_versions_and_the_widened_precision(self):
        read = lambda name: moves.read_json_file(CORPUS / name)
        self.assertIsNone(read("plan-only.handoff.json")["observation"])
        self.assertEqual(read("observation.handoff.json")["outcome_review"]["measurement"]["progress_fraction"],
                         "0.04285714285714286285714285714285714")
        self.assertEqual(read("replay.handoff.json")["contract_version"], "unconventional-moves/handoff-v0.2")
        precision = read("precision.handoff.json")["timeline_review"]
        self.assertEqual(precision["checkpoints"][0]["review"]["measurement"]["progress_fraction"],
                         "-0.99999999999999999999999999999999998")
        self.assertEqual(precision["checkpoints"][1]["interval_hours"], "0.1")
        self.assertIn("consent_not_confirmed", precision["reasons"])

    def test_every_handoff_verifies_and_restores_its_exact_records(self):
        with tempfile.TemporaryDirectory() as td:
            for name in HANDOFFS:
                with self.subTest(name=name):
                    bundle = moves.read_json_file(CORPUS / name)
                    self.assertTrue(moves.verify_handoff(copy.deepcopy(bundle))["consistent"])
                    result = run("verify-handoff", CORPUS / name)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertTrue(json.loads(result.stdout)["consistent"])
                    restored = Path(td) / name
                    result = run("unpack-handoff", CORPUS / name, "--output-dir", restored)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(moves.read_json_file(restored / "plan.json"), bundle["plan"])
                    expected = (bundle["observations"] if "observations" in bundle
                                else [] if bundle["observation"] is None else [bundle["observation"]])
                    self.assertEqual(moves.read_json_file(restored / "checkpoints.json"), expected)
                    self.assertEqual((restored / "handoff.json").read_bytes(),
                                     (json.dumps(bundle, indent=2) + "\n").encode("utf-8"))

    def test_record_extends_the_stored_history(self):
        plan = moves.read_json_file(CORPUS / "record-plan.json")
        history = moves.read_json_file(CORPUS / "record-checkpoints.json")
        self.assertEqual(moves.read_json_file(CORPUS / "precision.handoff.json")["observations"], history)
        with tempfile.TemporaryDirectory() as td:
            observation = Path(td) / "next.json"
            observation.write_text(json.dumps({**history[-1], "elapsed_hours": 0.4, "active_minutes": 12,
                                               "observed_value": None}), encoding="utf-8")
            output = Path(td) / "extended.json"
            result = run("record", CORPUS / "record-plan.json", observation, "--history",
                         CORPUS / "record-checkpoints.json", "--output", output)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(moves.read_json_file(output)[:2], history)
            self.assertEqual(moves.review_timeline(plan, moves.read_json_file(output))["decision"], "stop_and_review")

    def test_a_tampered_fixture_copy_yields_a_named_difference(self):
        bundle = moves.read_json_file(CORPUS / "observation.handoff.json")
        bundle["outcome_review"]["measurement"]["progress_fraction"] = "0.0428571428571428628571428571428571"
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "tampered.json"
            path.write_text(json.dumps(bundle, indent=2) + "\n", encoding="utf-8")
            result = run("verify-handoff", path, "--diff")
            self.assertEqual(result.returncode, 1)
            report = json.loads(result.stdout)
            self.assertEqual([item["path"] for item in report["mismatches"]],
                             ["outcome_review.measurement.progress_fraction"])
            self.assertEqual(report["mismatches"][0]["recomputed"], "0.04285714285714286285714285714285714")


if __name__ == "__main__":
    unittest.main()
