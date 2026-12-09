"""A replayed join anchors the chosen and unchosen histories at later workspace revisions."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import moves
import study_anchors as anchors
import study_archive as archive
import study_exchange as exchange
import study_merge as merge

try:
    from . import test_study_reconcile as forks
except ImportError:
    import test_study_reconcile as forks


class AnchorTests(unittest.TestCase):
    def setUp(self):
        examples = ROOT / "examples"
        plan = json.loads((examples / "bounded-plan.json").read_text(encoding="utf-8"))
        self.digest = moves.plan_digest(plan)
        self.design = json.loads((examples / "study-design.json").read_text(encoding="utf-8"))
        self.evidence = json.loads((examples / "study-evidence.json").read_text(encoding="utf-8"))
        self.round = "baseline/~A"
        self.move = "move-01"
        trial = {"minutes": 10, "status": "reviewed",
                 "start": {"owner": "learner", "after_hours": 0, "consent_reference": None,
                           "source_review_reference": None},
                 "stop": None, "rollback": None, "review": {"decision": "iterate", "by": "owner", "reason": "repeat"},
                 "evidence": [self.evidence]}
        self.base = {"initial_plan": self.digest, "plans": {self.digest: plan},
                     "rounds": {self.round: self.make_round({self.move: trial})}}
        left, right = deepcopy(self.base), deepcopy(self.base)
        self.trial(left)["amendments"] = [self.correction(2, 3, "left")]
        self.trial(right)["amendments"] = [self.correction(2, 0, "right")]
        proposal = merge.plan_merge(self.base, left, right)
        inputs = {"base": {"sha256": "0" * 64, "revision": 6},
                  "left": {"sha256": "1" * 64, "revision": 8, "name": "L"},
                  "right": {"sha256": "2" * 64, "revision": 8, "name": "R"}}
        decisions = [{"id": proposal["conflicts"][0]["id"], "choice": "left", "by": "reviewer",
                      "reason": "reread card", "reference": "private record"}]
        self.join, self.revision, _ = exchange.rebuild_join({"state": self.base, "revision": 6},
                                                             inputs, proposal, decisions)

    def make_round(self, trials, parent=None):
        return {"trials": trials, "plan_sha256": self.digest, "design": self.design, "parent": parent,
                "revision_reason": "fresh week" if parent is not None else None, "frozen": bool(trials)}

    def trial(self, state):
        return state["rounds"][self.round]["trials"][self.move]

    def correction(self, before, after, by):
        return {"evidence_id": self.evidence["id"], "before": before, "after": after,
                "by": by, "reference": "card", "reason": "recount"}

    def compare(self, current, *, later=1):
        return anchors.compare_target(self.join, self.revision, current, self.revision + later)

    def test_draft_reservations_can_change_while_frozen_reservations_and_trial_set_are_anchored(self):
        draft = self.make_round({}, parent=self.round)
        draft["trials"][self.move] = {"minutes": 8, "status": "allocated", "start": None, "stop": None,
                                      "rollback": None, "review": None, "evidence": []}
        self.join["rounds"]["next"] = draft
        self.revision += 2
        for minutes in (None, 5):
            next_state = deepcopy(self.join)
            reservations = next_state["rounds"]["next"]["trials"]
            if minutes is None:
                reservations.clear()
            else:
                reservations[self.move]["minutes"] = minutes
            archive.validate_state(next_state, self.revision + 1)
            self.assertTrue(self.compare(next_state)["matches"])
        revised = deepcopy(self.join)
        self.trial(revised)["minutes"] = 9
        original_round = revised["rounds"][self.round]
        original_round["trials"]["move-02"] = {
            **deepcopy(draft["trials"][self.move]), "status": "reviewed",
            "review": {"decision": "retire", "by": "owner", "reason": "unavailable"},
        }
        archive.validate_state(revised, self.revision + 2)
        report = self.compare(revised, later=2)
        self.assertIn({"path": "/rounds/baseline~1~0A/trials/move-01/minutes", "kind": "changed"},
                      report["differences"])
        self.assertIn({"path": "/rounds/baseline~1~0A/trials/move-02", "kind": "unexpected"},
                      report["differences"])

    def test_new_originals_cannot_be_inserted_after_a_historical_review(self):
        revised = deepcopy(self.join)
        self.trial(revised)["evidence"].append({**self.evidence, "id": "late-original"})
        archive.validate_state(revised, self.revision + 1)
        self.assertFalse(self.compare(revised)["matches"])
        self.assertTrue(self.compare(deepcopy(self.join), later=0)["matches"])

    def test_new_adjudication_and_successor_are_allowed_but_earlier_review_cut_is_fixed(self):
        revised = deepcopy(self.join)
        self.trial(revised)["adjudications"] = [{"amendment_count": 1, "decision": "iterate",
                                                "by": "owner", "reason": "recount", "reference": "review",
                                                "affected_descendants": []}]
        revised["rounds"]["next"] = self.make_round({}, parent=self.round)
        archive.validate_state(revised, self.revision + 2)
        self.assertTrue(self.compare(revised, later=2)["matches"])
        # The original review preceded the correction. Giving it a later cut
        # retroactively changes what the first reviewer was recorded as seeing.
        revised = deepcopy(self.join)
        self.trial(revised)["review_amendment_count"] = 1
        archive.validate_state(revised, self.revision + 1)
        self.assertFalse(self.compare(revised)["matches"])

    def test_new_receipts_cannot_predate_already_known_amendments_or_descendants(self):
        self.join["rounds"]["next"] = self.make_round({}, parent=self.round)
        self.trial(self.join)["amendments"].append(self.correction(3, 4, "operator"))
        self.revision += 2
        revised = deepcopy(self.join)
        self.trial(revised)["adjudications"] = [{"amendment_count": 1, "decision": "iterate",
                                                "by": "owner", "reason": "recount", "reference": "review",
                                                "affected_descendants": []}]
        archive.validate_state(revised, self.revision + 1)
        missing = {d["path"].split("/")[-1] for d in self.compare(revised)["differences"]}
        self.assertEqual(missing, {"amendment_count", "affected_descendants"})

    def test_new_original_review_cannot_be_backdated_across_known_amendments(self):
        before = deepcopy(self.base)
        trial = self.trial(before)
        trial.update(status="active", review=None, amendments=[self.correction(2, 3, "operator")])
        archive.validate_state(before, 7)
        after = deepcopy(before)
        self.trial(after).update(status="reviewed", review={"decision": "iterate", "by": "owner", "reason": "retest"})
        archive.validate_state(after, 8)
        self.assertFalse(anchors.compare_target(before, 7, after, 8)["matches"])
        self.trial(after)["review_amendment_count"] = 1
        self.assertTrue(anchors.compare_target(before, 7, after, 8)["matches"])

    def test_exact_comparison_preserves_json_scalar_types_and_signed_zero(self):
        for old, new, kind in ((0, False, "type"), (1, 1.0, "type"), (0.0, -0.0, "changed")):
            with self.subTest(old=old, new=new):
                report = anchors.compare_target({"x": old}, 1, {"x": new}, 1)
                self.assertEqual(report["differences"], [{"path": "/x", "kind": kind}])
        self.assertEqual(self.compare(self.join, later=-1)["mode"], "earlier")
        self.assertEqual(anchors.compare_target({}, True, {}, 1)["mode"], "invalid")

    def test_diff_limit_is_exact_and_oversized_pointer_identifies_a_real_ancestor(self):
        for extra in (0, 5):
            size = anchors.MAX_DIFFERENCES + extra
            report = anchors.compare_target({"a": [0] * size}, 1, {"a": [1] * size}, 1)
            self.assertEqual(len(report["differences"]), anchors.MAX_DIFFERENCES)
            self.assertEqual(report["truncated"], bool(extra))
        label = "x" * (anchors.MAX_PATH_BYTES + 1)
        detail = anchors.compare_target({"list": {label: 1}}, 1, {"list": {label: 2}}, 1)["differences"][0]
        self.assertEqual(detail["path"], "/list")
        self.assertTrue(detail["path_truncated"])
        self.assertEqual(len(detail["path_sha256"]), 64)


class IndependentAnchorTests(unittest.TestCase):
    def test_unchosen_source_reference_is_compared_at_exact_and_later_revisions(self):
        study = forks.ReconciliationTests()
        self.addCleanup(study.doCleanups)
        study.setUp()
        study.make_base()
        left = study.edit_branch("left", "card-02", 3, 0)
        sources = [study.base, left]
        histories = []
        for name in ("morning", "evening"):
            study.fresh_destination(name + "-right")
            study.cli("fork", study.base[0], "--sha256", study.base[1], "--name", "right")
            study.cli("correct", "first", "move-01", "card-02", "--expected-value", 3, "--value", 2,
                      "--by", "right reviewer", "--reason", "Recounted the record", "--reference", name + " notebook")
            right = study.archive(name + "-source")
            sources.append(right)
            args = study.merge_args(left, right)
            study.fresh_destination(name + "-join")
            proposal = study.cli("reconcile-plan", *args)
            decisions = study.save(name + "-decision.json", {"proposal_sha256": proposal["proposal_sha256"],
                                                             "resolutions": [study.decide(proposal, "left")]})
            study.cli("reconcile", *args, "--decisions", decisions)
            exact_archive = study.archive(name + "-exact")
            exact = archive.read_archive(*exact_archive)
            study.cli("adjudicate", "first", "move-01", "iterate", "--by", "editor",
                      "--reason", "Review the correction", "--reference", "review notes")
            later = archive.read_archive(*study.archive(name + "-later"))
            self.assertEqual(later["revision"], exact["revision"] + 1)
            histories.append((exact_archive, exact, later))

        self.assertEqual(histories[0][1]["revision"], histories[1][1]["revision"])
        reference_path = ("reconciliations", 0, "proposal", "conflicts", 0, "right", 0, "reference")
        right_digest_path = ("reconciliations", 0, "inputs", "right", "sha256")
        compare_field = anchors._Comparison.exact
        for index, (exact_archive, exact, later) in enumerate(histories):
            own_source = archive.read_archive(*exact_archive)
            other = histories[1 - index][1]
            for target, mode in ((exact, "exact"), (later, "later")):
                with self.subTest(history=index, mode=mode):
                    compared = {}

                    def observe(comparison, expected, actual, path):
                        if path in (reference_path, right_digest_path):
                            compared[path] = (expected, actual)
                        return compare_field(comparison, expected, actual, path)

                    with patch.object(anchors._Comparison, "exact", observe):
                        own = anchors.compare_target(own_source["state"], own_source["revision"],
                                                     target["state"], target["revision"])
                    self.assertEqual((own["matches"], own["mode"], own["differences"]), (True, mode, []))
                    receipt = own_source["state"]["reconciliations"][0]
                    right_digest = receipt["inputs"]["right"]["sha256"]
                    reference = receipt["proposal"]["conflicts"][0]["right"][0]["reference"]
                    self.assertEqual(compared, {right_digest_path: (right_digest, right_digest),
                                                reference_path: (reference, reference)})
                    crossed = anchors.compare_target(other["state"], other["revision"],
                                                     target["state"], target["revision"])
                    self.assertFalse(crossed["matches"])
                    self.assertEqual(crossed["mode"], mode)
                    self.assertIn({"path": "/reconciliations/0/proposal/conflicts/0/right/0/reference",
                                   "kind": "changed"}, crossed["differences"])
        for path, digest in sources:
            archive.read_archive(path, digest)


if __name__ == "__main__":
    unittest.main()
