"""Recovery and budget behavior through separate CLI processes."""
import copy
import hashlib
import json
import unittest

try:
    from . import test_study as fixture
except ImportError:
    import test_study as fixture


class ArchiveTests(unittest.TestCase):
    setUp = fixture.StudyTests.setUp
    save = fixture.StudyTests.save
    cli = fixture.StudyTests.cli
    setup_round = fixture.StudyTests.setup_round
    allocate = fixture.StudyTests.allocate
    start = fixture.StudyTests.start
    checkpoint = fixture.StudyTests.checkpoint
    review = fixture.StudyTests.review

    def archived(self):
        path = self.root / "portable.json"
        receipt = self.cli("archive", "--output", path)
        self.assertEqual(receipt["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(receipt["bytes"], path.stat().st_size)
        return path, receipt

    def test_new_advance_checks_legacy_intervals_after_restore_and_correction(self):
        self.setup_round(min_measurements=2)
        self.allocate()
        self.start()
        self.checkpoint(id="A", elapsed_hours=0.2, active_minutes=2, observed_value=0)
        self.checkpoint(id="B", elapsed_hours=0.3, active_minutes=8, observed_value=2)
        path, receipt = self.archived()
        self.db = self.root / "boundary.sqlite"
        self.cli("restore", path, "--sha256", receipt["sha256"])
        self.assertIsNone(self.cli("compare", "first")["trials"][0]["first_interval_conflict"])
        self.review()

        # Earlier study versions accepted seven added minutes in six elapsed minutes.
        legacy = json.loads(path.read_text(encoding="utf-8"))
        trial = legacy["state"]["rounds"]["first"]["trials"]["move-01"]
        trial["evidence"][1]["active_minutes"] = 9
        older = self.save("earlier.json", legacy)
        self.db = self.root / "earlier.sqlite"
        self.cli("restore", older, "--sha256", hashlib.sha256(older.read_bytes()).hexdigest())
        self.checkpoint(id="C", elapsed_hours=0.5, active_minutes=9, observed_value=2)
        before = self.cli("dossier")
        row = self.cli("compare", "first")["trials"][0]
        self.assertTrue(row["target_met"])
        conflict = {"from_id": "A", "to_id": "B", "active_minutes": "7", "elapsed_minutes": "6"}
        self.assertEqual(row["first_interval_conflict"], conflict)
        self.assertEqual(before["comparisons"]["first"]["trials"][0], row)
        detail = "elapsed interval from A to B (7 active minutes in 6 elapsed minutes)"
        self.assertIn(detail, self.review(ok=False))
        self.assertEqual(self.cli("dossier"), before)
        self.review(decision="iterate")
        self.cli("correct", "first", "move-01", "C", "--expected-value", "2", "--value", "3",
                 "--by", "owner", "--reason", "Updated count", "--reference", "card")
        args = ["--through", "1", "--by", "reader", "--reason", "Review", "--reference", "card"]
        corrected = self.cli("dossier")
        error = self.cli("adjudicate", "first", "move-01", "advance", *args, ok=False)
        self.assertEqual(corrected["comparisons"]["first"]["trials"][0]["first_interval_conflict"], conflict)
        self.assertIn(detail, error)
        self.assertEqual(self.cli("dossier"), corrected)
        self.cli("adjudicate", "first", "move-01", "retire", *args)

    def test_restore_preserves_running_and_stopped_trials_and_branches_independently(self):
        self.setup_round(max_active=2)
        self.allocate()
        self.allocate("move-02")
        self.start()
        self.start("move-02")
        self.checkpoint()
        self.checkpoint("move-02", stop_triggered=True)
        original = self.db
        before = self.cli("dossier")
        archive, receipt = self.archived()
        self.cli("archive", "--output", archive, ok=False)
        self.assertEqual(before["revision"], receipt["revision"])
        self.assertEqual(self.cli("dossier"), before)
        self.db = self.root / "recovered with spaces.sqlite"
        restored = self.cli("restore", archive, "--sha256", receipt["sha256"])
        self.assertEqual(restored["revision"], before["revision"])
        self.assertEqual(self.cli("dossier"), before)
        self.review()
        self.review("move-02", "retire", ok=False)
        self.cli("rollback", "first", "move-02", "--by", "owner", "--action", "removed aid", "--reference", "note")
        self.review("move-02", "retire")
        self.cli("revise", "first", "next", fixture.DESIGN, "--reason", "follow the evidence")
        self.assertEqual(self.cli("dossier")["rounds"]["next"]["parent"], "first")
        self.cli("restore", archive, "--sha256", receipt["sha256"], ok=False)
        self.db = original
        self.assertEqual(self.cli("dossier"), before)

    def test_tampered_archives_are_rejected_before_publication_even_with_a_new_checksum(self):
        self.setup_round()
        self.allocate()
        self.start()
        self.checkpoint(stop_triggered=True)
        self.cli("rollback", "first", "move-01", "--by", "owner", "--action", "restored", "--reference", "note")
        self.review(decision="retire")
        self.cli("revise", "first", "next", fixture.DESIGN, "--reason", "fresh design")
        path, receipt = self.archived()
        source = json.loads(path.read_bytes())
        target = self.root / "new.sqlite"
        self.db = target
        self.cli("restore", path, "--sha256", "0" * 64, ok=False)
        self.assertFalse(target.exists())
        mutations = (
            lambda a, r, t: a.update(revision=1),
            lambda a, r, t: a.update(format="unknown"),
            lambda a, r, t: r["next"].update(parent="missing"),
            lambda a, r, t: r["next"].update(parent="next"),
            lambda a, r, t: r["first"].update(frozen=False),
            lambda a, r, t: t.update(minutes=21),
            lambda a, r, t: t.update(status="active"),
            lambda a, r, t: t.update(stop=None),
            lambda a, r, t: t.update(rollback=None),
            lambda a, r, t: t["review"].update(decision="advance"),
            lambda a, r, t: t["evidence"].append(dict(t["evidence"][0])),
            lambda a, r, t: t.update(sql="CREATE TABLE stray (id)"),
            lambda a, r, t: a["state"]["plans"].clear(),
        )
        for index, mutate in enumerate(mutations):
            with self.subTest(index=index):
                data = copy.deepcopy(source)
                rounds = data["state"]["rounds"]
                mutate(data, rounds, rounds["first"]["trials"]["move-01"])
                path.write_text(json.dumps(data), encoding="utf-8")
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                self.cli("restore", path, "--sha256", digest, ok=False)
                self.assertFalse(target.exists())
        path.write_bytes(b'{"format":"x","format":"y"}')
        self.cli("restore", path, "--sha256", hashlib.sha256(path.read_bytes()).hexdigest(), ok=False)
        self.assertEqual(list(self.root.glob(".moves-study-*")), [])

    def test_restore_rejects_symlink_destination_and_oversized_input(self):
        self.cli("init", fixture.PLAN)
        original = self.db
        archive, receipt = self.archived()
        target = self.root / "new.sqlite"
        self.db = target
        huge = self.root / "oversized"
        with huge.open("wb") as fh:
            fh.truncate(16 * 1024**2 + 1025)
        err = self.cli("restore", huge, "--sha256", "0" * 64, ok=False)
        self.assertIn("exceeds", err)
        self.assertFalse(target.exists())
        try:
            target.symlink_to(original)
        except OSError:
            self.skipTest("file symlinks unavailable")
        self.cli("restore", archive, "--sha256", receipt["sha256"], ok=False)
        self.assertTrue(target.is_symlink())
        self.db = original
        self.assertEqual(self.cli("dossier")["revision"], 1)

    def test_restore_supports_workspace_larger_than_a_single_plan(self):
        self.plan["goal"] = "x" * 550000
        self.setup_round(self.save("plan-1.json", self.plan))
        self.allocate()
        self.review(decision="retire")
        self.plan["goal"] = "y" * 550000
        self.cli("revise", "first", "next", fixture.DESIGN, "--plan", self.save("plan-2.json", self.plan),
                 "--reason", "fresh question")
        archive, receipt = self.archived()
        self.assertGreater(receipt["bytes"], 1_000_000)
        self.db = self.root / "large.sqlite"
        self.cli("restore", archive, "--sha256", receipt["sha256"])
        second = self.root / "again.json"
        self.assertEqual(self.cli("archive", "--output", second), receipt)
        self.assertEqual(archive.read_bytes(), second.read_bytes())

    def test_last_sqlite_revision_remains_readable_and_portable(self):
        self.cli("init", fixture.PLAN)
        archive, _ = self.archived()
        envelope = json.loads(archive.read_bytes())
        envelope["revision"] = 2**63 - 2
        raw = json.dumps(envelope).encode()
        archive.write_bytes(raw)
        self.db = self.root / "edge.sqlite"
        self.cli("restore", archive, "--sha256", hashlib.sha256(raw).hexdigest())
        self.assertEqual(self.cli("design", "first", fixture.DESIGN)["revision"], 2**63 - 1)
        last = self.root / "last.json"
        receipt = self.cli("archive", "--output", last)
        self.cli("allocate", "first", "move-01", 4, ok=False)
        self.assertEqual(self.cli("compare", "first")["trials"], [])
        self.db = self.root / "restored-last.sqlite"
        self.cli("restore", last, "--sha256", receipt["sha256"])
        self.assertEqual(self.cli("dossier")["revision"], 2**63 - 1)

    def test_archive_keeps_pending_corrections_and_adjudication_history_editable(self):
        self.setup_round()
        self.allocate()
        self.start()
        self.checkpoint()
        self.review()
        self.cli("revise", "first", "next", fixture.DESIGN, "--reason", "repeat the trial")
        self.cli("correct", "first", "move-01", "card-01", "--expected-value", 2, "--value", "null",
                 "--by", "observer", "--reason", "missing entry", "--reference", "original card")
        original = self.cli("dossier")
        archive, receipt = self.archived()
        self.db = self.root / "restored.sqlite"
        self.cli("restore", archive, "--sha256", receipt["sha256"])
        self.assertEqual(self.cli("dossier"), original)
        self.cli("allocate", "next", "move-01", 5)
        self.cli("start", "next", "move-01", "--owner", "learner", "--after-hours", 0, ok=False)
        self.cli("adjudicate", "first", "move-01", "iterate", "--through", 1, "--by", "reviewer",
                 "--reason", "check the card again", "--reference", "review card")
        self.cli("start", "next", "move-01", "--owner", "learner", "--after-hours", 0)
        second = self.root / "second.json"
        updated = self.cli("archive", "--output", second)
        self.db = self.root / "final.sqlite"
        self.cli("restore", second, "--sha256", updated["sha256"])
        trial = self.cli("dossier")["rounds"]["first"]["trials"]["move-01"]
        self.assertEqual(trial["review"]["decision"], "advance")
        self.assertEqual(trial["amendments"][0]["before"], 2)
        self.assertEqual(trial["adjudications"][0]["affected_descendants"], ["next"])

    def test_decimal_budget_includes_exactly_funded_slot_and_blocks_a_true_overrun(self):
        for consumed, ok, total in ((3.2, True, "13.0"), (3.200000000000001, False, "13.000000000000001")):
            with self.subTest(consumed=consumed):
                self.db = self.root / (str(consumed) + ".sqlite")
                self.setup_round(max_minutes=14)
                for move, cap in (("move-01", 3), ("move-02", 5), ("move-03", 5), ("move-04", 1)):
                    self.allocate(move, cap)
                for move, amount in (("move-02", 4.9), ("move-03", 4.9), ("move-01", consumed)):
                    self.start(move)
                    self.checkpoint(move, active_minutes=amount)
                    if move == "move-01":
                        self.cli("rollback", "first", move, "--by", "tester", "--action", "removed aid", "--reference", "card")
                    self.review(move, "retire")
                self.assertEqual(self.cli("compare", "first")["minutes_used_exact"], total)
                result = self.start("move-04", ok=ok)
                if ok:
                    self.assertEqual(result["status"], "active")
                else:
                    self.assertIn("overrun", result)


if __name__ == "__main__":
    unittest.main()
