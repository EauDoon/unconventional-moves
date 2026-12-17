"""Exercise prospective reviewer custody using independent full-sheet joins as a comparator."""
import copy
import json
import unittest

try:
    from . import test_study_review_join as legacy
except ImportError:
    import test_study_review_join as legacy


sha = legacy.planner.fixture.sha


class DispatchTests(unittest.TestCase):
    def setUp(self):
        self.old = legacy.ReviewJoinTests()
        self.old.setUp()
        self.addCleanup(self.old.doCleanups)
        self.case = self.old.case
        self.base = self.case.sheet
        self.db_sha = sha(self.case.db)
        self.dispatch, self.receipt = self.issue("dispatch.json")
        self.drafts = copy.deepcopy(self.receipt["return_templates"])
        self.before = {"status": "available", "reference": None}

    def issue(self, name, base=None):
        path = self.case.root / name
        base = base or self.base
        receipt = self.case.cli("source-review-dispatch", *self.case.pinned, "--base-sheet", base,
                                "--base-sha256", sha(base), "--left-label", "Reader A",
                                "--right-label", "Reader B", "--output", path)
        self.assertEqual(sha(path), receipt["dispatch_sha256"])
        return path, receipt

    def collect(self, *extra, base=None, packet=None, ok=True):
        base = base or self.base
        packet = packet or self.dispatch
        opts = []
        for side, raw in self.drafts.items():
            path = self.case.save(side + "-return.json", raw)
            opts += ["--" + side + "-return", path, "--" + side + "-sha256", sha(path)]
        return self.case.cli("source-review-collect", *self.case.pinned, "--base-sheet", base, "--base-sha256",
                             sha(base), "--dispatch", packet, "--dispatch-sha256", sha(packet), *opts, *extra, ok=ok)

    def change(self, side, group, status, reference):
        self.drafts[side]["edits"].append({"group": group, "field": "review", "before": self.before,
                                         "after": {"status": status, "reference": reference}})

    def test_distinct_reviewer_labels_preserve_original_spelling(self):
        path = self.case.root / "names.json"
        decomposed = "Jose\u0301"
        args = ("source-review-dispatch", *self.case.pinned, "--base-sheet", self.base,
                "--base-sha256", sha(self.base), "--output", path)
        for left, right in ((decomposed, "José"), (decomposed, "JOSÉ"), ("ß\u0301", "ss\u0301")):
            error = self.case.cli(*args, "--left-label", left, "--right-label", right, ok=False)
            self.assertIn("distinct reviewer labels", error)
            self.assertFalse(path.exists())
        receipt = self.case.cli(*args, "--left-label", decomposed, "--right-label", "Jose")
        self.drafts = receipt["return_templates"]
        self.assertEqual(self.drafts["left"]["reviewer"], decomposed)
        self.assertEqual(self.collect(packet=path)["custody"]["reviewers"], {"left": decomposed, "right": "Jose"})
        self.assertEqual(self.db_sha, sha(self.case.db))

    def test_restore_templates_keeps_completed_returns_bound_to_the_original_dispatch(self):
        self.change("left", "B", "checked", "Synthetic B")
        self.change("right", "C", "checked", "Synthetic C")
        original = self.case.root / "uninterrupted.json"
        expected = self.collect("--joined-sheet", original)
        left = self.drafts["left"]
        archive = self.case.root / "archive.json"
        pin = self.case.cli("archive", "--output", archive)["sha256"]
        self.case.db = self.case.root / "relocated.sqlite"
        self.case.cli("restore", archive, "--sha256", pin)
        pinned = [self.case.db, self.dispatch, self.base]
        before = [sha(path) for path in pinned]
        args = ("source-review-templates", *self.case.pinned, "--dispatch", self.dispatch,
                "--dispatch-sha256", self.receipt["dispatch_sha256"])
        recovered = self.case.cli(*args, "--base-sheet", self.base, "--base-sha256", sha(self.base))
        self.assertEqual(recovered, self.receipt)
        self.drafts = recovered["return_templates"]
        self.drafts["left"] = left
        self.change("right", "C", "checked", "Synthetic C")
        restored = self.case.root / "recovered.json"
        self.assertEqual(self.collect("--joined-sheet", restored), expected)
        self.assertEqual(restored.read_bytes(), original.read_bytes())
        error = self.case.cli(*args, "--base-sheet", original, "--base-sha256", sha(original), ok=False)
        self.assertIn("starting sheet", error)
        self.assertEqual([sha(path) for path in pinned], before)

    def test_collection_locates_json_errors_in_either_return(self):
        self.change("right", "C", "checked", "Synthetic C")
        original = self.case.root / "original.json"
        expected = self.collect("--joined-sheet", original)
        out = self.case.root / "corrected.json"
        draft = self.case.root / "draft.json"
        draft.write_bytes(b'{\n  "edits": [],\n}')
        with self.assertRaises(json.JSONDecodeError) as syntax:
            json.loads(draft.read_bytes())
        location = f"line {syntax.exception.lineno} column {syntax.exception.colno}"
        for side in ("left", "right"):
            with self.subTest(side=side):
                error = self.collect("--" + side + "-return", draft, "--" + side + "-sha256", sha(draft),
                                     "--joined-sheet", out, ok=False)
                self.assertIn(side + " return", error)
                self.assertIn(location, error)
                self.assertFalse(out.exists())
                self.assertEqual(sha(self.case.db), self.db_sha)
        self.assertEqual(self.collect("--joined-sheet", out), expected)
        self.assertEqual(out.read_bytes(), original.read_bytes())

    def test_collection_identifies_which_return_field_needs_correction(self):
        self.change("right", "C", "checked", "Synthetic C")
        original = self.case.root / "original.json"
        expected = self.collect("--joined-sheet", original)
        out = self.case.root / "corrected.json"
        template = self.receipt["return_templates"]["right"]
        for key, value, message in (
            ("reviewer", "Reader B ", "reviewer label"),
            ("slot", "left", "another slot"),
            ("format", "draft", "return format"),
            ("dispatch_sha256", "0" * 64, "another dispatch"),
        ):
            with self.subTest(field=key):
                self.drafts["right"][key] = value
                error = self.collect("--joined-sheet", out, ok=False)
                self.drafts["right"][key] = template[key]
                self.assertIn("right return", error)
                self.assertIn(message, error)
                self.assertNotIn("Reader", error)
                self.assertFalse(out.exists())
                self.assertEqual(sha(self.case.db), self.db_sha)
        self.assertEqual(self.collect("--joined-sheet", out), expected)
        self.assertEqual(out.read_bytes(), original.read_bytes())

    def test_full_sheet_comparator_restored_receipt_and_checked_decision(self):
        self.change("left", "B", "checked", "Synthetic B")
        self.change("right", "C", "checked", "Synthetic C")
        self.change("right", "D", "checked", "Synthetic D")
        self.old.side("left", {"B": {"status": "checked", "reference": "Synthetic B"}})
        self.old.side("right", {g: {"status": "checked", "reference": "Synthetic " + g} for g in ("C", "D")})
        legacy_output = self.case.root / "legacy-full.json"
        self.old.join("--joined-sheet", legacy_output)
        dest = self.case.root / "new-sheet.json"
        report = self.collect("--joined-sheet", dest)
        self.assertEqual(dest.read_bytes(), legacy_output.read_bytes())
        self.assertEqual(report["joined_sha256"], sha(dest))
        self.assertEqual(report["custody"]["dispatch_sha256"], sha(self.dispatch))
        self.case.sheet, self.case.digest = dest, sha(dest)
        self.assertEqual(self.case.recommendation()["checked_only"]["status"], "threshold_met")
        archive = self.case.root / "archive.json"
        pin = self.case.cli("archive", "--output", archive)["sha256"]
        self.assertEqual(sha(self.case.db), self.db_sha)
        self.case.db = self.case.root / "relocated.sqlite"
        self.case.cli("restore", archive, "--sha256", pin)
        relocated = self.case.root / "replayed.json"
        self.assertEqual(self.collect("--joined-sheet", relocated), report)
        self.assertEqual(dest.read_bytes(), relocated.read_bytes())

    def test_substituted_base_reissue_and_swapped_slots_cannot_materialize(self):
        self.change("left", "B", "checked", "Synthetic B")
        self.change("right", "B", "unavailable", "Synthetic B unavailable")
        self.old.side("left", {"B": {"status": "checked", "reference": "Synthetic B"}})
        self.old.side("right", {"B": {"status": "unavailable", "reference": "Synthetic B unavailable"}})
        self.old.files["base"] = self.old.files["left"]
        self.assertEqual(self.old.join()["status"], "joined")
        out = self.case.root / "not-created.json"
        self.assertIn("starting sheet", self.collect("--joined-sheet", out, base=self.old.files["left"], ok=False))
        other, receipt = self.issue("reissued.json")
        self.assertNotEqual(receipt["dispatch_id"], self.receipt["dispatch_id"])
        self.assertIn("another dispatch", self.collect("--joined-sheet", out, packet=other, ok=False))
        self.drafts["right"], self.drafts["left"] = self.drafts["left"], self.drafts["right"]
        self.assertIn("another slot", self.collect("--joined-sheet", out, ok=False))
        self.assertFalse(out.exists())
        self.assertEqual(self.db_sha, sha(self.case.db))

    def test_competing_returns_preserve_both_claims_and_bound_choices(self):
        self.change("left", "B", "checked", "Synthetic check")
        self.change("right", "B", "unavailable", "Synthetic hold")
        preview = self.collect()
        self.assertEqual(preview["status"], "conflicts")
        self.assertEqual(preview["first_interval_conflicts"], {"reference": None, "followup": None})
        out = self.case.root / "result.json"
        self.collect("--joined-sheet", out, ok=False)
        self.assertFalse(out.exists())
        choices = preview["choices_template"]
        choices["choices"][0].update(select="right", reason="Synthetic check remained incomplete")
        path = self.case.save("resolved.json", choices)
        opts = ["--choices", path, "--choices-sha256", sha(path), "--joined-sheet", out]
        resolved = self.collect(*opts)
        row, = resolved["changes"]
        self.assertEqual([row[s]["reference"] for s in ("left", "right")], ["Synthetic check", "Synthetic hold"])
        self.assertEqual(row["selected"], "right")
        self.assertEqual(next(e for e in json.loads(out.read_bytes())["entries"] if e["group"] == "B")["status"],
                         "unavailable")
        other, receipt = self.issue("new-issue.json")
        for raw in self.drafts.values():
            raw["dispatch_sha256"] = receipt["dispatch_sha256"]
        self.assertIn("different sheet join", self.collect(*opts, packet=other, ok=False))

    def test_partial_choices_require_distinct_complete_rows_or_blank_pairs(self):
        for group in ("B", "C"):
            self.change("left", group, "checked", "Synthetic check")
            self.change("right", group, "unavailable", "Synthetic hold")
        draft = self.collect()["choices_template"]
        draft["choices"][1].update(select="left", reason="Synthetic confirmation")
        path = self.case.save("pending.json", draft)
        args = ["--choices", path, "--choices-sha256", sha(path)]
        preview = self.collect(*args)
        self.assertEqual(preview["choices_template"], draft)
        self.assertEqual(preview["status"], "conflicts")
        out = self.case.root / "unwritten.json"
        reversed_draft = {**draft, "choices": list(reversed(draft["choices"]))}
        saved = self.case.save("reversed.json", reversed_draft)
        message = self.collect("--choices", saved, "--choices-sha256", sha(saved),
                               "--joined-sheet", out, ok=False)
        self.assertIn("1 pending choice.", message)
        self.assertIn("template position 1 (review)", message)
        self.assertFalse(out.exists())
        blank, filled = draft["choices"]
        for rows, issue in (
            ([blank, blank], "review choice 2 duplicates review choice 1"),
            ([blank, filled, blank], "review choice 3 duplicates review choice 1"),
            ([filled], "template position 1 (review)"),
            ([], "2 missing"),
            ([blank, {**filled, "group": "other"}], "review choice 2 does not match a conflict"),
            ([{**blank, "select": "left"}, filled], "review choice 1 requires select and reason"),
            ([{**blank, "reason": "No choice"}, filled], "review choice 1 requires select and reason"),
            ([blank, {**filled, "reason": "  "}], "review choice 2 reason"),
            ([blank, {**filled, "select": "neither"}], "review choice 2 must select"),
        ):
            bad = self.case.save("bad.json", {**draft, "choices": rows})
            message = self.collect("--choices", bad, "--choices-sha256", sha(bad),
                                   "--joined-sheet", out, ok=False)
            self.assertIn(issue, message)
            self.assertFalse(out.exists())
        self.assertEqual(self.db_sha, sha(self.case.db))

    def test_collection_locates_the_return_and_edit_to_correct(self):
        self.change("left", "B", "checked", "Synthetic B")
        self.change("right", "C", "checked", "Synthetic C")
        self.change("right", "D", "checked", "")
        out = self.case.root / "corrected.json"
        right = self.drafts["right"]
        edit = right["edits"][1]
        for mistake, reason in (({}, "review reference"), ({"group": "C"}, "duplicates edit 1 (review)"),
                                ({"before": None}, "before-value"),
                                ({"field": "effort", "before": 1, "after": 0}, "additional review effort")):
            right["edits"][1] = {**edit, **mistake}
            error = self.collect("--joined-sheet", out, ok=False)
            self.assertIn("right return, edit 2", error)
            self.assertIn(reason, error)
            self.assertFalse(out.exists())
        right["edits"][1] = edit
        edit["after"]["reference"] = "Synthetic D"
        self.drafts["left"]["slot"] = "right"
        self.assertIn("left return", self.collect("--joined-sheet", out, ok=False))
        self.assertFalse(out.exists())
        self.drafts["left"]["slot"] = "left"
        self.assertEqual(self.collect("--joined-sheet", out)["joined_sha256"], sha(out))
        self.assertEqual(self.db_sha, sha(self.case.db))

    def test_wrong_expected_values_and_malformed_delta_are_refused(self):
        out = self.case.root / "unused.json"
        edit = {"group": "C", "field": "effort", "before": 1, "after": 7}
        self.drafts["left"]["edits"] = [edit]
        ready = self.collect()
        self.assertEqual((ready["status"], ready["changes"][0]["left"]), ("joined", 7))
        for bad in ([{**edit, "before": True}], [{**edit, "before": 2}], [{**edit, "after": False}],
                    [edit, edit], [{**edit, "group": "ZZ"}], [{"group": "C", "field": "review",
                     "before": self.before, "after": {"status": "checked", "reference": None}}]):
            self.drafts["left"]["edits"] = bad
            self.collect("--joined-sheet", out, ok=False)
            self.assertFalse(out.exists())
        self.drafts["left"]["edits"] = []
        self.collect("--left-sha256", "0" * 64, "--joined-sheet", out, ok=False)
        self.assertFalse(out.exists())
        original = copy.deepcopy(self.drafts["left"])
        self.drafts["left"]["reviewer"] = "Reader B"
        self.collect("--joined-sheet", out, ok=False)
        self.drafts["left"] = original
        self.assertEqual(self.collect()["changes"], [])

    def test_collection_distinguishes_duplicate_edits_from_bad_group_or_field(self):
        self.change("right", "C", "checked", "Synthetic C")
        edits = self.drafts["right"]["edits"]
        edits.append({"group": "C", "field": "effort", "before": 1, "after": 7})
        self.change("right", "D", "checked", "Synthetic D")
        out = self.case.root / "corrected.json"
        for bad, reason in ((edits[0], "duplicates edit 1 (review)"),
                            (edits[1], "duplicates edit 2 (effort)"),
                            ({**edits[0], "group": "ZZ"}, "group is not on the starting sheet"),
                            ({**edits[0], "field": "status"}, "field must be effort or review")):
            with self.subTest(reason=reason):
                edits.append(bad)
                error = self.collect("--joined-sheet", out, ok=False)
                edits.pop()
                self.assertIn("right return, edit 4", error)
                self.assertIn(reason, error)
                self.assertFalse(out.exists())
                self.assertEqual(sha(self.case.db), self.db_sha)
        receipt = self.collect("--joined-sheet", out)
        self.assertEqual(sha(out), receipt["joined_sha256"])
        rows = {row["group"]: row for row in json.loads(out.read_bytes())["entries"]}
        self.assertEqual((rows["C"]["effort"], rows["C"]["reference"]), (7, "Synthetic C"))
        self.assertEqual(rows["D"]["reference"], "Synthetic D")
        self.assertEqual(sha(self.case.db), self.db_sha)
