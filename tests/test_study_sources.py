"""Audit and recovery from external files, using fresh CLI processes throughout."""
import hashlib
import json
import subprocess
import sys
import unittest

try:
    from . import test_study as fixture
    from . import test_study_reconcile as forks
except ImportError:
    import test_study as fixture
    import test_study_reconcile as forks


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


class SourceVerificationTests(unittest.TestCase):
    setUp = fixture.StudyTests.setUp
    save = fixture.StudyTests.save
    cli = fixture.StudyTests.cli
    setup_round = fixture.StudyTests.setup_round
    allocate = fixture.StudyTests.allocate
    start = fixture.StudyTests.start
    checkpoint = fixture.StudyTests.checkpoint
    review = fixture.StudyTests.review
    archive = forks.ReconciliationTests.archive
    make_base = forks.ReconciliationTests.make_base
    correct = forks.ReconciliationTests.correct
    edit_branch = forks.ReconciliationTests.edit_branch
    merge_args = forks.ReconciliationTests.merge_args
    fresh_destination = forks.ReconciliationTests.fresh_destination
    decide = forks.ReconciliationTests.decide

    def make_join(self, conflict=True):
        self.make_base()
        if conflict:
            left = self.edit_branch("left", "card-02", 3, 0)
        else:
            left = self.edit_branch("left", "card-01", 4, 0)
        right = self.edit_branch("right", "card-02", 3, 2)
        self.independent = [*self.merge_args(left, right)]
        self.fresh_destination()
        proposal = self.cli("reconcile-plan", *self.independent)
        self.decision_args = []
        decisions = []
        if conflict:
            self.choice = self.save("decision.json", {"proposal_sha256": proposal["proposal_sha256"],
                                                       "resolutions": [self.decide(proposal, "right")]})
            decisions = ["--decisions", self.choice]
            self.decision_args = [*decisions, "--decisions-sha256", file_hash(self.choice)]
        receipt = self.cli("reconcile", *self.independent, *decisions)
        self.assertEqual(receipt["decision_sha256"], file_hash(self.choice) if conflict else None)
        self.assertEqual(receipt["inputs"]["left"]["sha256"], left[1])
        self.historical = receipt["revision"]
        self.joined = self.cli("dossier")
        self.inputs = [left[0], right[0], self.base[0]]
        self.revision_args = ["--merge-revision", str(self.historical)]

    def source_call(self, command="verify-sources", *, extra=(), decisions=None, sources=None, code=0):
        args = [command, *(self.independent if sources is None else sources), *self.revision_args,
                *(self.decision_args if decisions is None else decisions), *extra]
        proc = subprocess.run([sys.executable, str(fixture.CLI), "study", str(self.db), *map(str, args)],
                              cwd=self.root, capture_output=True, text=True)
        self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        return json.loads(proc.stdout) if proc.stdout else None

    def test_recover_exact_historical_state_and_allow_independent_restart(self):
        self.make_join()
        audit = self.source_call()
        self.assertEqual((audit["verified"], audit["mode"], audit["merge_revision"]), (True, "exact", self.historical))
        self.cli("adjudicate", "first", "move-01", "iterate", "--by", "editor", "--reason", "adjust",
                 "--reference", "later note")
        self.cli("allocate", "next", "move-01", 5)
        self.cli("start", "next", "move-01", "--owner", "new owner", "--after-hours", 0)
        source_files = [self.db, *self.inputs, self.choice]
        hashes = {path: file_hash(path) for path in source_files}
        after = self.source_call()
        self.assertEqual(after["mode"], "later")
        self.assertEqual(after["target_revision"], self.historical + 3)
        self.assertEqual(after["replayed_state_sha256"], audit["replayed_state_sha256"])
        result_file = self.root / "audit.json"
        self.source_call(extra=("--output", result_file))
        self.assertEqual(after, json.loads(result_file.read_bytes()))
        restored = self.root / "replayed.sqlite"
        self.assertEqual(self.source_call("recover-verified", extra=("--destination", restored))["recovered_revision"],
                         self.historical)
        self.assertEqual(hashes, {p: file_hash(p) for p in source_files})
        self.db = restored
        self.assertEqual(self.cli("dossier"), self.joined)
        self.cli("adjudicate", "first", "move-01", "retire", "--by", "second editor", "--reason", "end",
                 "--reference", "fresh note")

    def test_verified_replay_finds_rehashed_unchosen_source_and_does_not_recover(self):
        self.make_join()
        archive, _ = self.archive("case")
        data = json.loads(archive.read_bytes())
        rec = data["state"]["reconciliations"][0]
        rec["proposal"]["conflicts"][0]["left"][0]["reference"] = "Different fictional note"
        binding = {"format": "unconventional-moves/reconciliation-v1", "inputs": rec["inputs"], "proposal": rec["proposal"]}
        rec["proposal_sha256"] = hashlib.sha256(canonical(binding)).hexdigest()
        archive.write_bytes(canonical(data))
        self.fresh_destination("rehashed")
        self.cli("restore", archive, "--sha256", file_hash(archive))
        report = self.source_call(code=1)
        self.assertFalse(report["verified"])
        self.assertIn("/reconciliations/0/proposal/conflicts/0/left/0/reference",
                      {item["path"] for item in report["differences"]})
        new = self.root / "refused.sqlite"
        rejected = self.source_call("recover-verified", extra=("--destination", new), code=1)
        self.assertEqual(rejected, report)
        self.assertFalse(new.exists())
        saved = self.root / "discrepancy.json"
        self.source_call(extra=("--output", saved), code=1)
        self.assertEqual(report, json.loads(saved.read_bytes()))

    def test_required_decisions_are_external_and_rationale_is_audited(self):
        self.make_join()
        for args in ([], ["--decisions", self.choice], ["--decisions-sha256", file_hash(self.choice)],
                     ["--decisions", self.choice, "--decisions-sha256", "0" * 64]):
            result = self.source_call(decisions=args, code=1)
            self.assertEqual(result["status"], "decision_input_rejected")
        d = json.loads(self.choice.read_bytes())
        d["resolutions"][0]["reason"] = "Corrected decision rationale after the fact"
        revised = self.save("changed-decision.json", d)
        result = self.source_call(decisions=["--decisions", revised, "--decisions-sha256", file_hash(revised)], code=1)
        self.assertIn("/reconciliations/0/resolutions/0/reason", {item["path"] for item in result["differences"]})
        inputs = list(self.independent)
        inputs[inputs.index("--right-sha256") + 1] = "0" * 64
        self.assertEqual(self.source_call(sources=inputs, code=1)["status"], "source_input_rejected")

    def test_uncontested_join_verifies_without_a_decision_file_and_cannot_overwrite(self):
        self.make_join(conflict=False)
        result = self.source_call()
        self.assertIsNone(result["decision_sha256"])
        self.assertEqual(result["differences"], [])
        occupied = self.root / "untouched"
        occupied.write_bytes(b"keep")
        self.source_call("recover-verified", extra=("--destination", occupied), code=1)
        self.source_call(extra=("--output", occupied), code=1)
        self.assertEqual(occupied.read_bytes(), b"keep")
        self.revision_args[-1] = str(self.historical + 1)
        self.assertEqual(self.source_call(code=1)["status"], "merge_not_found")

    def test_later_target_cannot_rewrite_preexisting_observer(self):
        self.make_join()
        self.cli("adjudicate", "first", "move-01", "iterate", "--by", "editor", "--reason", "adjust",
                 "--reference", "later note")
        archive, _ = self.archive("later")
        data = json.loads(archive.read_bytes())
        evidence = data["state"]["rounds"]["first"]["trials"]["move-01"]["evidence"]
        evidence[0]["observer"] = "fictional replacement observer"
        archive.write_bytes(canonical(data))
        self.fresh_destination("later-modified")
        self.cli("restore", archive, "--sha256", file_hash(archive))
        result = self.source_call(code=1)
        self.assertEqual(result["mode"], "later")
        self.assertIn("/rounds/first/trials/move-01/evidence/0/observer",
                      {item["path"] for item in result["differences"]})


if __name__ == "__main__":
    unittest.main()
