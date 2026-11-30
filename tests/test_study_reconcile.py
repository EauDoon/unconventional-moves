"""Reconcile separately edited portfolios through the public CLI in fresh processes."""
import hashlib
import json
import unittest

try:
    from . import test_study as fixture
except ImportError:
    import test_study as fixture


class ReconciliationTests(unittest.TestCase):
    setUp = fixture.StudyTests.setUp
    save = fixture.StudyTests.save
    cli = fixture.StudyTests.cli
    setup_round = fixture.StudyTests.setup_round
    allocate = fixture.StudyTests.allocate
    start = fixture.StudyTests.start
    checkpoint = fixture.StudyTests.checkpoint
    review = fixture.StudyTests.review

    def archive(self, name):
        path = self.root / (name + ".json")
        receipt = self.cli("archive", "--output", path)
        self.assertEqual(receipt["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
        return path, receipt["sha256"]

    def make_base(self, stopped=False):
        self.setup_round()
        self.allocate()
        self.start()
        self.checkpoint()
        self.checkpoint(id="card-02", observed_value=3, elapsed_hours=2, active_minutes=6)
        self.correct("card-01", 2, 4, "original")
        if stopped:
            self.cli("stop", "first", "move-01", "--reason", "Participant withdrew")
            self.cli("rollback", "first", "move-01", "--by", "learner", "--action", "Removed card", "--reference", "log")
        self.review(decision="retire" if stopped else "advance")
        self.cli("revise", "first", "next", fixture.DESIGN, "--reason", "Follow up after review")
        self.original = self.cli("dossier")["rounds"]["first"]["trials"]["move-01"]
        self.base = self.archive("base")
        self.branch_db = {}
        for name in ("left", "right"):
            self.db = self.root / (name + ".sqlite")
            self.cli("fork", self.base[0], "--sha256", self.base[1], "--name", name)
            self.branch_db[name] = self.db

    def correct(self, evidence, before, after, source):
        value = "null" if after is None else str(after)
        self.cli("correct", "first", "move-01", evidence, "--expected-value", before, "--value", value,
                 "--by", source + " reviewer", "--reason", "Recount recorded on " + source,
                 "--reference", source + " notebook")

    def edit_branch(self, name, evidence, before, after):
        self.db = self.branch_db[name]
        self.correct(evidence, before, after, name)
        return self.archive(name)

    def merge_args(self, left, right, base=None):
        base = self.base if base is None else base
        return [base[0], left[0], right[0], "--base-sha256", base[1],
                "--left-sha256", left[1], "--right-sha256", right[1]]

    def fresh_destination(self, name="joined"):
        self.db = self.root / (name + ".sqlite")
        self.assertFalse(self.db.exists())

    def decide(self, proposal, choice):
        self.assertEqual(len(proposal["conflicts"]), 1)
        return {"id": proposal["conflicts"][0]["id"], "choice": choice, "by": "arbiter",
                "reason": "Compared the contemporaneous records", "reference": "resolution sheet"}

    def test_disjoint_amendments_to_one_trial_survive_restart_and_restore(self):
        self.make_base(stopped=True)
        left = self.edit_branch("left", "card-01", 4, 5)
        right = self.edit_branch("right", "card-02", 3, None)
        args = self.merge_args(left, right)
        self.fresh_destination()
        report = self.cli("reconcile-plan", *args)
        report_file = self.root / "proposal.json"
        self.cli("reconcile-plan", *args, "--output", report_file)
        self.assertEqual(json.loads(report_file.read_bytes()), report)
        self.assertEqual(report["conflicts"], [])
        self.assertEqual(len(report["changes"]), 2)
        self.assertFalse(self.db.exists())
        self.cli("reconcile", *args)
        joined = self.cli("dossier")
        trial = joined["rounds"]["first"]["trials"]["move-01"]
        for field in ("evidence", "review", "stop", "rollback"):
            self.assertEqual(trial[field], self.original[field])
        amendments = {entry["evidence_id"]: entry["after"] for entry in trial["amendments"]}
        self.assertEqual(amendments, {"card-01": 5, "card-02": None})
        self.assertEqual(trial["amendments"][0], self.original["amendments"][0])
        row = joined["comparisons"]["first"]["trials"][0]
        self.assertEqual((row["latest"], row["measurements"]), (None, 1))
        self.assertTrue(joined["comparisons"]["next"]["pending_adjudications"])
        self.assertEqual(len(joined["reconciliations"]), 1)
        saved = self.archive("joined")
        self.fresh_destination("restored")
        self.cli("restore", saved[0], "--sha256", saved[1])
        self.assertEqual(self.cli("dossier"), joined)
        self.cli("adjudicate", "first", "move-01", "advance", "--by", "reviewer", "--reason", "Retest",
                 "--reference", "sheet", ok=False)
        self.cli("adjudicate", "first", "move-01", "retire", "--by", "reviewer", "--reason", "Honor stop",
                 "--reference", "sheet")
        self.assertEqual(self.cli("compare", "next")["pending_adjudications"], [])

    def test_conflict_supports_each_explicit_choice_and_retains_both_sources(self):
        self.make_base()
        left = self.edit_branch("left", "card-02", 3, 0)
        right = self.edit_branch("right", "card-02", 3, 2)
        args = self.merge_args(left, right)
        self.fresh_destination()
        proposal = self.cli("reconcile-plan", *args)
        self.assertEqual(proposal, self.cli("reconcile-plan", *args))
        self.cli("reconcile", *args, ok=False)
        self.assertFalse(self.db.exists())
        for choice, expected in (("left", 0), ("right", 2), ("base", 3)):
            with self.subTest(choice=choice):
                self.fresh_destination("chosen-" + choice)
                answer = self.decide(proposal, choice)
                decisions = self.save("decisions.json", {"proposal_sha256": proposal["proposal_sha256"],
                                                         "resolutions": [answer]})
                self.cli("reconcile", *args, "--decisions", decisions)
                before = self.cli("dossier")
                self.cli("reconcile", *args, "--decisions", decisions, ok=False)
                self.assertEqual(before, self.cli("dossier"))
                self.assertEqual(before["comparisons"]["first"]["trials"][0]["latest"], expected)
                log = before["reconciliations"][-1]
                self.assertEqual(log["proposal_sha256"], proposal["proposal_sha256"])
                self.assertEqual(log["resolutions"], [answer])
                kept = log["proposal"]["conflicts"][0]
                self.assertEqual((kept["round"], kept["move"], kept["evidence_id"], kept["base"]),
                                 ("first", "move-01", "card-02", 3))
                self.assertEqual([(kept[side][0]["after"], kept[side][0]["reference"])
                                  for side in ("left", "right")], [(0, "left notebook"), (2, "right notebook")])
                for path, digest in (self.base, left, right):
                    self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)

    def test_equal_final_measurements_retain_different_source_trails(self):
        self.make_base()
        self.db = self.branch_db["left"]
        self.correct("card-02", 3, 8, "left-first")
        self.correct("card-02", 8, 1, "left-last")
        left = self.archive("left")
        right = self.edit_branch("right", "card-02", 3, 1)
        args = self.merge_args(left, right)
        self.fresh_destination()
        proposal = self.cli("reconcile-plan", *args)
        self.assertEqual(proposal["conflicts"], [])
        self.cli("reconcile", *args)
        dossier = self.cli("dossier")
        self.assertEqual(dossier["comparisons"]["first"]["trials"][0]["latest"], 1)
        change = dossier["reconciliations"][-1]["proposal"]["changes"][0]
        self.assertEqual([(r["before"], r["after"], r["reference"]) for r in change["left"]],
                         [(3, 8, "left-first notebook"), (8, 1, "left-last notebook")])
        self.assertLess(change["left"][0]["ordinal"], change["left"][1]["ordinal"])
        self.assertEqual([(r["before"], r["after"], r["reference"]) for r in change["right"]],
                         [(3, 1, "right notebook")])
        self.assertEqual(dossier["rounds"]["first"]["trials"]["move-01"]["review"], self.original["review"])

    def test_incomplete_stale_duplicate_and_invalid_decisions_publish_nothing(self):
        self.make_base()
        left = self.edit_branch("left", "card-01", 4, 6)
        right = self.edit_branch("right", "card-01", 4, 7)
        args = self.merge_args(left, right)
        self.fresh_destination()
        proposal = self.cli("reconcile-plan", *args)
        answer = self.decide(proposal, "right")
        for records in ([], [answer, answer], [dict(answer, choice="both")], [dict(answer, id="unknown")],
                        [dict(answer, reason="")], [dict(answer, reference="")]):
            with self.subTest(records=records):
                bad = self.save("decision.json", {"proposal_sha256": proposal["proposal_sha256"],
                                                  "resolutions": records})
                self.cli("reconcile", *args, "--decisions", bad, ok=False)
                self.assertFalse(self.db.exists())
        decisions = self.save("decision.json", {"proposal_sha256": proposal["proposal_sha256"],
                                                "resolutions": [answer]})
        self.db = self.branch_db["left"]
        self.correct("card-02", 3, 9, "follow-up")
        new_left = self.archive("left-later")
        self.fresh_destination()
        updated = self.merge_args(new_left, right)
        amended = self.cli("reconcile-plan", *updated)
        self.assertNotEqual(amended["proposal_sha256"], proposal["proposal_sha256"])
        self.assertEqual(amended["conflicts"][0]["id"], answer["id"])
        self.cli("reconcile", *updated, "--decisions", decisions, ok=False)
        self.assertFalse(self.db.exists())

    def test_hashes_and_fork_origins_are_checked_before_output(self):
        self.make_base()
        left = self.edit_branch("left", "card-01", 4, 5)
        right = self.edit_branch("right", "card-02", 3, 2)
        self.fresh_destination()
        # Same state, same revision, different bytes: this is not the forks' base receipt.
        rewritten = self.root / "other-base.json"
        rewritten.write_text(json.dumps(json.loads(self.base[0].read_bytes()), indent=2), encoding="utf-8")
        equivalent = (rewritten, hashlib.sha256(rewritten.read_bytes()).hexdigest())
        for args in (self.merge_args(left, right, equivalent),
                     self.merge_args((left[0], "0" * 64), right),
                     self.merge_args(left, left),
                     self.merge_args(self.base, right)):
            self.cli("reconcile-plan", *args, ok=False)
            self.cli("reconcile", *args, ok=False)
            self.assertFalse(self.db.exists())
        self.cli("fork", self.base[0], "--sha256", "0" * 64, "--name", "untrusted", ok=False)
        self.assertFalse(self.db.exists())
        # A restored fork is a continuation of that branch even after distinct edits.
        self.cli("restore", left[0], "--sha256", left[1])
        self.correct("card-02", 3, 8, "continuation")
        continued = self.archive("continued")
        self.fresh_destination("self-join")
        self.cli("reconcile", *self.merge_args(left, continued), ok=False)
        self.assertFalse(self.db.exists())

    def test_rehashed_receipt_cannot_change_the_chosen_history_or_relabel_the_archive(self):
        self.make_base()
        left = self.edit_branch("left", "card-02", 3, 0)
        right = self.edit_branch("right", "card-02", 3, 2)
        args = self.merge_args(left, right)
        self.fresh_destination()
        plan = self.cli("reconcile-plan", *args)
        answer = plan["decisions_template"]
        answer["resolutions"] = [self.decide(plan, "right")]
        self.cli("reconcile", *args, "--decisions", self.save("decisions.json", answer))
        path, _ = self.archive("joined")
        raw = path.read_bytes()
        self.db = self.root / "tampered.sqlite"
        for bad in ("choice", "base_count", "format"):
            with self.subTest(bad=bad):
                document = json.loads(raw)
                record = document["state"]["reconciliations"][0]
                if bad == "choice":
                    record["resolutions"][0]["choice"] = "left"
                elif bad == "base_count":
                    record["bases"][0]["amendment_count"] = 0
                else:
                    document["format"] = "unconventional-moves/study-archive-v1"
                path.write_bytes(json.dumps(document).encode())
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                self.cli("restore", path, "--sha256", digest, ok=False)
                self.assertFalse(self.db.exists())

    def test_noncorrection_changes_on_a_fork_are_not_discarded(self):
        self.make_base()
        left = self.edit_branch("left", "card-01", 4, 5)
        self.db = self.branch_db["right"]
        self.cli("allocate", "next", "move-02", 3)
        right = self.archive("right")
        fork_report = self.cli("dossier")
        self.fresh_destination()
        args = self.merge_args(left, right)
        self.cli("reconcile-plan", *args, ok=False)
        self.cli("reconcile", *args, ok=False)
        self.assertFalse(self.db.exists())
        self.db = self.branch_db["right"]
        self.assertEqual(self.cli("dossier"), fork_report)


if __name__ == "__main__":
    unittest.main()
