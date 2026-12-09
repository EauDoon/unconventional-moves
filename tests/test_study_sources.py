"""Audit external files through the public CLI and its comparison contract."""
from contextlib import redirect_stdout
import hashlib
import io
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

try:
    from . import test_study as fixture
    from . import test_study_reconcile as forks
except ImportError:
    import test_study as fixture
    import test_study_reconcile as forks

sys.path.insert(0, str(fixture.CLI.parent))
import moves_cli
import study_anchors


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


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

    def make_join(self, conflict=True, *, left_reference="left notebook"):
        self.make_base()
        if conflict:
            self.db = self.branch_db["left"]
            self.cli("correct", "first", "move-01", "card-02", "--expected-value", 3, "--value", 0,
                     "--by", "left reviewer", "--reason", "Recount recorded on left", "--reference", left_reference)
            left = self.archive("left")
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

    def verified_history(self, directory, *, left_reference="left notebook", observer=None):
        directory.mkdir()
        self.root = directory
        self.db = directory / "study.sqlite"
        if observer is not None:
            self.evidence["observer"] = observer
        self.make_join(left_reference=left_reference)
        archived, digest = self.archive("historical")
        hashes = {p: file_hash(p) for p in [self.db, archived, *self.inputs, self.choice]}
        original = self.source_call()
        self.assertEqual((original["verified"], original["mode"], original["merge_revision"]),
                         (True, "exact", self.historical))
        self.fresh_destination("restored")
        self.cli("restore", archived, "--sha256", digest)
        self.assertEqual(self.cli("dossier"), self.joined)
        self.assertEqual(self.source_call(), original)
        self.assertEqual(hashes, {p: file_hash(p) for p in hashes})
        return {"sources": self.independent, "decisions": self.decision_args}, hashes

    def assert_matching_inputs_honor_comparison(self, mode, guarded_path):
        # Observe intact source records through the same public command. At one leaf
        # simulate an unavailable comparison and check that the CLI honors its result.
        receipt = ("reconciliations", 0)
        required = {
            receipt + ("proposal", "conflicts", 0, side, 0, "reference") for side in ("left", "right")
        }
        required.update(receipt + ("inputs", side, "sha256") for side in ("base", "left", "right"))
        required.add(("rounds", "first", "trials", "move-01", "evidence", 0, "observer"))
        self.assertIn(guarded_path, required)
        exact = study_anchors._Comparison.exact
        observed = set()

        def inspect(comparison, expected, actual, path):
            exact(comparison, expected, actual, path)
            if path in required:
                self.assertEqual(expected, actual)
                observed.add(path)
            if path == guarded_path:
                comparison.difference(path, "unavailable")

        source_args = [*self.independent, *self.revision_args, *self.decision_args]
        report_file = self.root / "comparison-result.json"
        recovered = self.root / "comparison-refused.sqlite"
        wanted = {"path": "/" + "/".join(map(str, guarded_path)), "kind": "unavailable"}
        with patch.object(study_anchors._Comparison, "exact", inspect):
            for operation, option, path in (("verify-sources", "--output", report_file),
                                            ("recover-verified", "--destination", recovered)):
                observed.clear()
                stdout = io.StringIO()
                with redirect_stdout(stdout):
                    code = moves_cli.main(list(map(str, ["study", self.db, operation, *source_args, option, path])))
                self.assertEqual(code, 1)
                self.assertEqual(observed, required)
                report = json.loads(report_file.read_bytes() if operation == "verify-sources" else stdout.getvalue())
                self.assertEqual((report["verified"], report["mode"], report["status"], report["differences"]),
                                 (False, mode, "history_mismatch", [wanted]))
                self.assertEqual(report, json.loads(report_file.read_bytes()))
                self.assertFalse(recovered.exists())

    def assert_cross_source_refusal(self, other_inputs, mode, expected_pointer):
        report = self.source_call(**other_inputs, code=1)
        self.assertFalse(report["verified"])
        self.assertEqual((report["mode"], report["status"], report["replayed_revision"]),
                         (mode, "history_mismatch", self.historical))
        self.assertIn({"path": expected_pointer, "kind": "changed"}, report["differences"])
        new = self.root / "refused.sqlite"
        rejected = self.source_call("recover-verified", **other_inputs, extra=("--destination", new), code=1)
        self.assertEqual(rejected, report)
        self.assertFalse(new.exists())
        saved = self.root / "discrepancy.json"
        self.source_call(**other_inputs, extra=("--output", saved), code=1)
        self.assertEqual(report, json.loads(saved.read_bytes()))

    def test_verified_replay_distinguishes_independent_unchosen_records_and_does_not_recover(self):
        parent = self.root
        first, hashes = self.verified_history(parent / "first-study", left_reference="morning notebook")
        first_revision = self.historical
        first_joined = self.joined
        _, second_hashes = self.verified_history(parent / "second-study", left_reference="afternoon notebook")
        self.assertEqual(self.historical, first_revision)
        self.assertEqual(first_joined["rounds"], self.joined["rounds"])
        hashes.update(second_hashes)
        hashes[self.db] = file_hash(self.db)
        retained_note = ("reconciliations", 0, "proposal", "conflicts", 0, "left", 0, "reference")
        self.assert_matching_inputs_honor_comparison("exact", retained_note)
        self.assert_cross_source_refusal(first, "exact", "/reconciliations/0/proposal/conflicts/0/left/0/reference")
        self.assertEqual(hashes, {p: file_hash(p) for p in hashes})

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

    def test_later_target_distinguishes_independently_recorded_observers(self):
        parent = self.root
        first, hashes = self.verified_history(parent / "first-study", observer="morning observer")
        first_revision = self.historical
        _, second_hashes = self.verified_history(parent / "second-study", observer="afternoon observer")
        self.assertEqual(self.historical, first_revision)
        self.cli("adjudicate", "first", "move-01", "iterate", "--by", "editor", "--reason", "adjust",
                 "--reference", "later note")
        later, digest = self.archive("later")
        hashes.update(second_hashes)
        hashes[later] = digest
        hashes[self.db] = file_hash(self.db)
        self.fresh_destination("later-restored")
        self.cli("restore", later, "--sha256", digest)
        hashes[self.db] = file_hash(self.db)
        own = self.source_call()
        self.assertEqual((own["verified"], own["mode"], own["target_revision"]), (True, "later", first_revision + 1))
        observer = ("rounds", "first", "trials", "move-01", "evidence", 0, "observer")
        self.assert_matching_inputs_honor_comparison("later", observer)
        self.assert_cross_source_refusal(first, "later", "/rounds/first/trials/move-01/evidence/0/observer")
        self.assertEqual(hashes, {p: file_hash(p) for p in hashes})


if __name__ == "__main__":
    unittest.main()
