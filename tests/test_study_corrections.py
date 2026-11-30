"""Exercise post-review corrections through independent CLI processes."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import study_corrections as corrections


class CorrectionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.sqlite = self.root / "notes.sqlite"
        self.design = ROOT / "examples/study-design.json"
        self.run_cli("init", ROOT / "examples/bounded-plan.json")
        self.run_cli("design", "first", self.design)
        self.run_cli("allocate", "first", "move-01", 10)
        self.run_cli("start", "first", "move-01", "--owner", "learner", "--after-hours", "0")
        self.evidence = json.loads((ROOT / "examples/study-evidence.json").read_text(encoding="utf-8"))
        self.run_cli("observe", "first", "move-01", ROOT / "examples/study-evidence.json")

    def run_cli(self, *args, code=0):
        p = subprocess.run([sys.executable, str(ROOT / "scripts/moves_cli.py"), "study", str(self.sqlite),
                            *map(str, args)], cwd=self.root, capture_output=True, text=True)
        self.assertEqual(p.returncode, code, p.stderr + p.stdout)
        self.assertNotIn("Traceback", p.stderr)
        return json.loads(p.stdout) if code == 0 else p.stderr

    def correct(self, old, new, *, reason="Reread private card", code=0, evidence_id=None):
        return self.run_cli("correct", "first", "move-01", evidence_id or self.evidence["id"],
                            "--expected-value", old, "--value", new, "--by", "owner",
                            "--reason", reason, "--reference", "notebook B", code=code)

    def adjudicate(self, decision, *, through=1, code=0):
        return self.run_cli("adjudicate", "first", "move-01", decision,
                            "--through", through, "--by", "reviewer", "--reason", "Reconsidered follow-up",
                            "--reference", "review B", code=code)

    def review(self, decision="advance", code=0):
        return self.run_cli("review", "first", "move-01", decision, "--by", "first reviewer",
                            "--reason", "original interpretation", code=code)

    def test_post_review_amendment_blocks_descendant_until_adjudication(self):
        self.review()
        self.run_cli("revise", "first", "second", self.design, "--reason", "Retest")
        self.run_cli("allocate", "second", "move-01", 1)
        original = self.run_cli("dossier")["rounds"]["first"]["trials"]["move-01"]
        self.correct("2", "0")
        compare = self.run_cli("compare", "second")
        self.assertEqual(compare["pending_adjudications"], [{"round": "first", "move": "move-01", "amendment_count": 1}])
        start = ("start", "second", "move-01", "--owner", "learner", "--after-hours", "0")
        self.run_cli(*start, code=1)
        self.adjudicate("advance", code=1)
        self.adjudicate("iterate", through=0, code=1)
        receipt = self.adjudicate("iterate")
        self.assertEqual(receipt["affected_descendants"], ["second"])
        self.assertEqual(self.adjudicate("iterate")["revision"], receipt["revision"])
        self.run_cli(*start)
        report = self.run_cli("dossier")
        trial = report["rounds"]["first"]["trials"]["move-01"]
        self.assertEqual(trial["review"], original["review"])
        self.assertEqual(trial["evidence"], original["evidence"])
        self.assertEqual(trial["amendments"][0]["before"], 2)
        self.assertEqual(trial["adjudications"][0]["decision"], "iterate")
        self.assertEqual(report["comparisons"]["first"]["trials"][0]["decision"]["decision"], "iterate")
        self.assertEqual(report["comparisons"]["second"]["pending_adjudications"], [])

    def test_idempotent_retry_stale_expected_and_nullable_count(self):
        a = self.correct("2", "null")
        self.assertEqual(self.correct("2.0", "null")["revision"], a["revision"])
        self.correct("2", "0", code=1)
        row = self.run_cli("compare", "first")["trials"][0]
        self.assertEqual((row["measurements"], row["latest"]), (0, None))
        self.review(code=1)
        b = self.correct("null", "0")
        self.assertEqual(b["amendment"], 2)
        retry = self.correct("2", "null")
        self.assertEqual((retry["amendment"], retry["effective_value"], retry["revision"]), (1, 0, b["revision"]))
        row = self.run_cli("compare", "first")["trials"][0]
        self.assertEqual((row["measurements"], row["latest"]), (1, 0))
        self.correct("0", "2", reason="Recovered original count")
        self.review()
        data = self.run_cli("dossier")
        trial = data["rounds"]["first"]["trials"]["move-01"]
        self.assertEqual(trial["review_amendment_count"], 3)
        self.assertEqual(data["comparisons"]["first"]["pending_adjudications"], [])
        self.run_cli("revise", "first", "second", self.design, "--reason", "Retest")

    def test_bad_inputs_and_changed_checkpoints_cannot_overwrite_original(self):
        before = self.run_cli("dossier")
        for value in ("true", "NaN", "Infinity", "1e999", '"2"', "[2]"):
            self.correct("2", value, code=2)
        self.correct("2", "2.0", code=1)
        self.correct("2", "0", reason=" ", code=1)
        self.correct("2", "0", evidence_id="unknown", code=1)
        self.assertEqual(self.run_cli("dossier"), before)
        self.correct("2", "1")
        self.run_cli("observe", "first", "move-01", ROOT / "examples/study-evidence.json")
        path = self.root / "altered.json"
        path.write_text(json.dumps({**self.evidence, "observed_value": 1}), encoding="utf-8")
        self.run_cli("observe", "first", "move-01", path, code=1)

    def test_successor_review_and_revision_wait_for_reconsideration(self):
        self.review()
        self.correct("2", "3")
        self.run_cli("revise", "first", "second", self.design, "--reason", "Retest", code=1)
        self.adjudicate("advance")
        self.run_cli("revise", "first", "second", self.design, "--reason", "Retest")
        self.run_cli("allocate", "second", "move-01", 10)
        self.run_cli("start", "second", "move-01", "--owner", "learner", "--after-hours", "0")
        self.correct("3", "null", reason="Withdrew unconfirmed value")
        self.run_cli("observe", "second", "move-01", ROOT / "examples/study-evidence.json")
        review = ("review", "second", "move-01", "advance", "--by", "reviewer", "--reason", "Reported target met")
        self.run_cli(*review, code=1)
        self.adjudicate("retire", through=2)
        self.run_cli(*review)
        self.run_cli("revise", "second", "third", self.design, "--reason", "Retest the second round")

    def test_rollback_and_original_stops_remain_binding(self):
        self.run_cli("stop", "first", "move-01", "--reason", "Stopped for the original constraint")
        self.run_cli("rollback", "first", "move-01", "--by", "owner", "--action", "removed cue", "--reference", "log")
        self.review("retire")
        self.correct("2", "7")
        self.adjudicate("advance", code=1)
        self.adjudicate("retire")
        trial = self.run_cli("dossier")["rounds"]["first"]["trials"]["move-01"]
        self.assertEqual(trial["stop"]["reasons"], ["Stopped for the original constraint"])
        self.assertEqual(trial["rollback"]["action"], "removed cue")
        self.assertEqual(trial["review"]["decision"], "retire")

    def test_replay_validator_rejects_forged_links_decisions_and_lineage(self):
        self.review()
        self.correct("2", "0")
        self.adjudicate("iterate")
        d = self.run_cli("dossier")
        rnd = d["rounds"]["first"]
        trial = rnd["trials"]["move-01"]
        card = next(m["experiment"] for m in d["plans"][rnd["plan_sha256"]]["moves"] if m["id"] == "move-01")
        corrections.validate_lineage(trial, card, 1, [])
        for key, field, wrong in (("amendments", "before", 99), ("amendments", "after", True),
                                  ("adjudications", "amendment_count", 0), ("adjudications", "decision", "advance"),
                                  ("adjudications", "affected_descendants", ["fabricated"])):
            bad = copy.deepcopy(trial)
            bad[key][0][field] = wrong
            with self.subTest(key=key, field=field), self.assertRaises(ValueError):
                corrections.validate_lineage(bad, card, 1, [])
        disputed = copy.deepcopy(trial)
        disputed["amendments"].append({**trial["amendments"][0], "before": 0, "after": 1})
        first = disputed["adjudications"][0]
        first["affected_descendants"] = ["second"]
        disputed["adjudications"].append({**first, "amendment_count": 2, "affected_descendants": []})
        with self.assertRaisesRegex(ValueError, "lost an existing descendant"):
            corrections.validate_lineage(disputed, card, 1, ["second"])


if __name__ == "__main__":
    unittest.main()
