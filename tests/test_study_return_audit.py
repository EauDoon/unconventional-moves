"""Independent retained-file replay through real, fresh CLI processes."""
import hashlib
import json
import subprocess
import sys
import unittest

try:
    from . import test_study, test_study_requests as fixtures
except ImportError:
    import test_study
    import test_study_requests as fixtures


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ReturnAuditTests(unittest.TestCase):
    setUp = fixtures.RequestTests.setUp
    save = fixtures.RequestTests.save
    cli = fixtures.RequestTests.cli
    setup_round = fixtures.RequestTests.setup_round
    allocate = fixtures.RequestTests.allocate
    start = fixtures.RequestTests.start
    review = fixtures.RequestTests.review
    observe = fixtures.RequestTests.observe
    open_next = fixtures.RequestTests.open_next
    save_schedule = fixtures.RequestTests.save_schedule
    prepare = fixtures.RequestTests.prepare
    make = fixtures.RequestTests.make
    fixture = fixtures.RequestTests.fixture
    queue = fixtures.RequestTests.queue
    cell = fixtures.RequestTests.cell
    return_args = fixtures.RequestTests.return_args

    def prepare_return(self):
        self.fixture()
        self.queue()
        self.before = self.root / "prior.json"
        self.prior = self.cli("archive", "--output", self.before)
        self.cells = [self.cell("next", "b3", 0), self.cell("first", "a3", 3), self.cell("next", "b2", 4)]
        self.packet_receipt = self.root / "import-receipt.json"
        args = self.return_args(self.cells)
        self.returns = self.root / "returns.json"
        raw = subprocess.check_output([sys.executable, str(test_study.CLI), "study", str(self.db), *map(str, args)])
        self.packet_receipt.write_bytes(raw)
        self.receipt = json.loads(raw)
        self.rh = sha(self.packet_receipt)

    def audit(self, ok=True, output=None, before_sha=None):
        cmd = [sys.executable, test_study.CLI, "study", self.db, "audit-return", self.before, self.packet,
               self.returns, "--before-sha256", before_sha or self.prior["sha256"], "--receipt", self.packet_receipt,
               "--receipt-sha256", self.rh, "--rule", self.rule, "--schedule", self.schedule, "--baseline", self.baseline]
        if output:
            cmd.extend(["--output", output])
        p = subprocess.run(list(map(str, cmd)), capture_output=True)
        self.assertEqual(p.returncode, 0 if ok else 1, (p.stdout, p.stderr))
        return json.loads(output.read_bytes() if output else p.stdout)

    def test_restored_interval_conflict_stays_with_reviewer_through_return(self):
        self.setup_round()
        self.allocate()
        self.start()
        self.observe("first", "ref", 1, 2)
        self.review(decision="iterate")
        self.cli("revise", "first", "next", self.save("next.json", self.design), "--reason", "Repeat")
        self.prepare(1)
        self.make(required=1)
        self.open_next()
        self.observe("next", "A", 0.2, 0, active_minutes=2)
        self.observe("next", "B", 0.3, 2, active_minutes=8)
        self.observe("next", "C", 1, None, active_minutes=9)
        self.packet = self.root / "control.json"
        control, normal = self.queue()

        # Older archives allowed seven active minutes in a six-minute interval.
        self.before = self.root / "prior.json"
        self.cli("archive", "--output", self.before)
        legacy = json.loads(self.before.read_bytes())
        legacy["state"]["rounds"]["next"]["trials"]["move-01"]["evidence"][1]["active_minutes"] = 9
        self.before = self.save("legacy.json", legacy)
        self.db = self.root / "restored.sqlite"
        self.prior = {"sha256": sha(self.before)}
        self.cli("restore", self.before, "--sha256", self.prior["sha256"])
        self.packet = self.root / "cards.json"
        receipt, packet = self.queue()
        self.assertEqual(packet["requests"], normal["requests"])
        self.assertEqual(receipt["paths"], control["paths"])
        self.assertEqual(set(packet), {"format", "revision", "state_sha256", "rule_sha256", "requests"})

        returned = self.cli(*self.return_args([self.cell("next", "C", 4)]))
        self.returns = self.root / "returns.json"
        self.packet_receipt = self.save("import.json", returned)
        self.rh = sha(self.packet_receipt)
        audit = self.audit()
        self.assertEqual(audit["before"]["status"], "unresolved")
        self.assertEqual(audit["at_import"]["status"], "threshold_met")
        self.assertEqual(control["first_interval_conflicts"], {"reference": None, "followup": None})
        conflicts = {"reference": None, "followup": {"from_id": "A", "to_id": "B",
                                                     "active_minutes": "7", "elapsed_minutes": "6"}}
        self.assertEqual(receipt["first_interval_conflicts"], conflicts)
        self.assertEqual(set(returned), {"revision", "applied", "packet_sha256", "returns_sha256"})
        for stage in ("before", "at_import", "current"):
            self.assertEqual(audit[stage]["first_interval_conflicts"], conflicts)

        args = [self.rule, "--sha256", self.rsha, "--schedule", self.schedule, "--baseline", self.baseline]
        groups = self.root / "groups.json"
        mapping = self.cli("source-map", *args, "--output", groups)
        args.extend(["--groups", groups, "--groups-sha256", mapping["sha256"]])
        sheet = self.root / "sheet.json"
        self.cli("source-review-sheet", *args, "--output", sheet)
        draft = json.loads(sheet.read_bytes())
        for entry in draft["entries"]:
            entry.update(status="checked", reference="Checked " + entry["group"])
        checked = self.save("checked.json", draft)
        stress = self.cli("source-stress", *args, "--withhold", draft["entries"][0]["group"])
        plan = self.cli("source-review-plan", *args, "--sheet", checked, "--sheet-sha256", sha(checked), "--budget", 0)
        self.assertEqual(stress["first_interval_conflicts"], conflicts)
        self.assertEqual((stress["baseline"]["status"], stress["joint"]["status"]), ("threshold_met", "unresolved"))
        self.assertEqual(plan["first_interval_conflicts"], conflicts)
        self.assertEqual((plan["status"], plan["cost"]["upper"]), ("supported_now", 0))
        self.check_timing_during_join(args, sheet, checked, conflicts)
        self.assertIn("from A to B", self.cli("review", "next", "move-01", "advance",
                                             "--by", "Reviewer", "--reason", "Repeat", ok=False))

    def check_timing_during_join(self, args, sheet, checked, conflicts):
        alternative = json.loads(sheet.read_bytes())
        alternative["entries"][0].update(status="unavailable", reference="Missing notebook")
        other = self.save("other.json", alternative)
        join = ["source-review-join", *args, "--base-sheet", sheet, "--base-sha256", sha(sheet),
                "--left-sheet", checked, "--left-sha256", sha(checked), "--right-sheet", other, "--right-sha256", sha(other)]
        preview = self.cli(*join)
        self.assertEqual(preview["status"], "conflicts")
        self.assertEqual(preview["first_interval_conflicts"], conflicts)
        choices = preview["choices_template"]
        self.assertEqual(set(choices), {"proposal_sha256", "choices"})
        choices["choices"][0].update(select="left", reason="Notebook located")
        pick = self.save("choice.json", choices)
        out = self.root / "joined.json"
        result = self.cli(*join, "--choices", pick, "--choices-sha256", sha(pick), "--joined-sheet", out)
        self.assertEqual(result["first_interval_conflicts"], conflicts)
        self.assertEqual(result["proposal_sha256"], preview["proposal_sha256"])
        self.assertEqual(json.loads(out.read_bytes()), json.loads(checked.read_bytes()))

    def test_three_cell_batch_exact_later_and_restore(self):
        self.prepare_return()
        before_hashes = {p: sha(p) for p in (self.returns, self.packet_receipt, self.packet, self.rule,
                                              self.schedule, self.before, self.baseline, self.db)}
        r = self.audit()
        self.assertEqual([r["mode"], r["verified"], r["before"]["status"], r["at_import"]["status"]],
                         ["exact", True, "unresolved", "blocked"])
        self.assertEqual(r["current"], r["at_import"])
        self.assertEqual(r["target_revision"], self.prior["revision"] + 3)
        self.assertEqual([row["disposition"] for row in r["records"]], ["retained"] * 3)
        self.assertEqual([row["imported_amendment"]["ordinal"] for row in r["records"]], [1, 1, 2])
        self.assertEqual({p: sha(p) for p in before_hashes}, before_hashes)
        self.cli("adjudicate", "first", "move-01", "iterate", "--through", 1, "--by", "Reviewer",
                 "--reason", "Read corrected record", "--reference", "Review card")
        for card, a, b in [("b3", 0, "null"), ("b3", "null", 0), ("b2", 4, 1)]:
            self.cli("correct", "next", "move-01", card, "--expected-value", a, "--value", b, "--by", "Reader",
                     "--reason", "Later recount", "--reference", "Later card")
        r = self.audit(output=self.root / "audit.json")
        self.assertEqual(r["mode"], "later")
        self.assertEqual(r["import_revision"], self.receipt["revision"])
        self.assertEqual([x["disposition"] for x in r["records"]], ["restored_value", "retained", "superseded"])
        self.assertEqual([x["later_amendment_count"] for x in r["records"]], [2, 0, 1])
        self.assertEqual([a["ordinal"] for a in r["records"][0]["later_amendments"]], [3, 4])
        self.assertEqual(r["records"][2]["current_value"], 1)
        archive = self.root / "later.json"
        h = self.cli("archive", "--output", archive)["sha256"]
        self.db = self.root / "relocated.sqlite"
        self.cli("restore", archive, "--sha256", h)
        self.assertEqual(r, self.audit())

    def test_genuine_competing_attribution_fails_at_specific_history_path(self):
        self.prepare_return()
        original_db = self.db
        self.db = self.root / "alternative.sqlite"
        self.cli("restore", self.before, "--sha256", self.prior["sha256"])
        self.cells[0]["reference"] = "Different cited card"
        competing = self.cli(*self.return_args(self.cells))
        self.assertEqual(competing["revision"], self.receipt["revision"])
        self.packet_receipt = self.save("alternate-receipt.json", competing)
        self.rh = sha(self.packet_receipt)
        self.assertTrue(self.audit()["verified"])
        self.db = original_db
        r = self.audit(ok=False, output=self.root / "mismatch.json")
        self.assertEqual(r["status"], "history_mismatch")
        self.assertIn("/rounds/next/trials/move-01/amendments/0/reference", [d["path"] for d in r["differences"]])
        self.assertNotIn("records", r)
        self.assertNotIn("current", r)

    def test_reformatted_returns_need_their_own_receipt_and_preimport_target_is_earlier(self):
        self.prepare_return()
        original = self.returns.read_bytes()
        self.returns.write_bytes(original + b"\n")
        r = self.audit(ok=False)
        self.assertEqual(r["status"], "receipt_mismatch")
        self.assertNotIn("records", r)
        self.returns.write_bytes(original)
        self.db = self.root / "not-yet.sqlite"
        self.cli("restore", self.before, "--sha256", self.prior["sha256"])
        earlier = self.audit(ok=False)
        self.assertEqual(earlier["mode"], "earlier")
        self.assertNotIn("records", earlier)

    def test_all_external_inputs_are_bound_and_receipt_coordinates_are_validated(self):
        self.prepare_return()
        for source in (self.rule, self.packet, self.schedule, self.baseline, self.before, self.packet_receipt):
            with self.subTest(source=source):
                raw = source.read_bytes()
                source.write_bytes(raw + b" ")
                report = self.audit(ok=False)
                self.assertFalse(report["verified"])
                self.assertNotIn("records", report)
                source.write_bytes(raw)
        for key, new in [("revision", self.receipt["revision"] + 1), ("applied", 1), ("applied", True)]:
            with self.subTest(key=key, value=new):
                self.packet_receipt = self.save("different.json", {**self.receipt, key: new})
                self.rh = sha(self.packet_receipt)
                self.assertFalse(self.audit(ok=False)["verified"])

    def test_two_receipted_returns_to_one_cell_use_their_own_ordinals(self):
        self.prepare_return()
        original_returns = self.root / "original-returns.json"
        self.returns.rename(original_returns)
        originals = (self.before, self.prior, self.packet, original_returns, self.packet_receipt, self.rh)
        self.cli("adjudicate", "first", "move-01", "iterate", "--through", 1, "--by", "Reader",
                 "--reason", "Confirmed", "--reference", "Review note")
        self.cli("correct", "next", "move-01", "b2", "--expected-value", 4, "--value", "null",
                 "--by", "Reader", "--reason", "Recheck", "--reference", "Opened another review")
        self.before = self.root / "later-before.json"
        self.prior = self.cli("archive", "--output", self.before)
        self.packet = self.root / "later-packet.json"
        self.queue()
        later_cell = {**self.cell("next", "b2", 4), "reference": "Fictional repeat check"}
        self.packet_receipt = self.save("new-receipt.json", self.cli(*self.return_args([later_cell])))
        self.rh = sha(self.packet_receipt)
        second = self.audit()["records"][0]
        self.assertEqual((second["disposition"], second["imported_amendment"]["ordinal"]), ("retained", 4))
        self.before, self.prior, self.packet, self.returns, self.packet_receipt, self.rh = originals
        first = self.audit()["records"][2]
        self.assertEqual((first["disposition"], first["imported_amendment"]["ordinal"]), ("restored_value", 2))
        self.assertEqual(first["current_value"], second["current_value"])

    def test_identical_manual_corrections_demonstrate_the_audit_scope(self):
        self.prepare_return()
        actual = self.cli("dossier")
        self.db = self.root / "manual.sqlite"
        self.cli("restore", self.before, "--sha256", self.prior["sha256"])
        for cell in self.cells:
            self.cli("correct", cell["round"], cell["move"], cell["evidence_id"], "--expected-value", "null",
                     "--value", cell["value"], "--by", cell["by"], "--reason", cell["reason"],
                     "--reference", cell["reference"])
        self.assertEqual(self.cli("dossier"), actual)
        self.assertTrue(self.audit()["verified"])
