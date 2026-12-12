"""Three-way reviewer handoffs through the CLI and a field-level change-set oracle."""
import copy
import itertools
import json
import unittest

from scripts import study_review_join

try:
    from . import test_study_review_plan as planner
except ImportError:
    import test_study_review_plan as planner


class ReviewJoinTests(unittest.TestCase):
    def setUp(self):
        self.case = planner.ReviewPlannerTests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.create()
        self.initial = json.loads(self.case.sheet.read_bytes())
        self.files = {"base": self.case.sheet}

    def side(self, side, updates):
        data = copy.deepcopy(self.initial)
        for entry in data["entries"]:
            entry.update(updates.get(entry["group"], {}))
        self.files[side] = self.case.save(side + ".json", data)

    def join(self, *extra, ok=True):
        inputs = []
        for side, file in self.files.items():
            inputs.extend(["--" + side + "-sheet", file, "--" + side + "-sha256", planner.fixture.sha(file)])
        return self.case.cli("source-review-join", *self.case.pinned, *inputs, *extra, ok=ok)

    def test_join_names_the_failing_sheet_and_entry_in_file_order(self):
        self.side("left", {"B": {"status": "checked", "reference": "Notebook B"}})
        self.side("right", {"C": {"status": "checked", "reference": "Notebook C"}})
        db = planner.fixture.sha(self.case.db)
        out = self.case.root / "combined.json"
        preview = self.join()
        for index, side in enumerate(("base", "left", "right"), 1):
            with self.subTest(side=side):
                option = "--" + side + "-sha256"
                message = self.join(option, "0" * 64, "--joined-sheet", out, ok=False)
                self.assertIn(side + " sheet", message)
                self.assertIn("differs from the supplied SHA-256", message)
                self.assertFalse(out.exists())
                sheet = json.loads(self.files[side].read_bytes())
                sheet["entries"].reverse()
                sheet["entries"][index - 1].update(status="checked", reference="")
                bad = self.case.save("incomplete.json", sheet)
                message = self.join("--" + side + "-sheet", bad, option, planner.fixture.sha(bad),
                                    "--joined-sheet", out, ok=False)
                self.assertIn(f"{side} sheet", message)
                self.assertIn(f"entry {index}", message)
                self.assertIn("review reference", message)
                self.assertFalse(out.exists())
                self.assertEqual(planner.fixture.sha(self.case.db), db)
        completed = self.join("--joined-sheet", out)
        self.assertEqual(completed["joined_sha256"], preview["joined_sha256"])
        self.assertEqual(planner.fixture.sha(out), preview["joined_sha256"])

    def test_disjoint_checks_combine_and_relocated_archive_reproduces_receipt(self):
        self.side("left", {"B": {"status": "checked", "reference": "Synthetic notebook B"}})
        self.side("right", {g: {"status": "checked", "reference": "Synthetic notebook " + g} for g in ("C", "D")})
        before = {key: planner.fixture.sha(path) for key, path in self.files.items()}
        original_db = planner.fixture.sha(self.case.db)
        for side in ("left", "right"):
            self.case.sheet = self.files[side]
            self.case.digest = before[side]
            self.assertEqual(self.case.recommendation()["checked_only"]["status"], "unresolved")
        complete = self.case.root / "complete.json"
        audit = self.join("--joined-sheet", complete)
        self.assertTrue(audit["sheet_written"])
        self.assertEqual(audit["inputs"], before)
        self.assertEqual(audit["joined_sha256"], planner.fixture.sha(complete))
        self.case.sheet, self.case.digest = complete, audit["joined_sha256"]
        conclusion = self.case.recommendation("--budget", 0)
        self.assertEqual((conclusion["status"], conclusion["checked_only"]["status"]), ("supported_now", "threshold_met"))
        self.assertEqual(set(conclusion["checked_references"]), {"B", "C", "D"})
        self.assertEqual(before, {key: planner.fixture.sha(path) for key, path in self.files.items()})
        self.assertEqual(planner.fixture.sha(self.case.db), original_db)
        archive = self.case.root / "history.json"
        digest = self.case.cli("archive", "--output", archive)["sha256"]
        self.case.db = self.case.root / "restored.sqlite"
        self.case.cli("restore", archive, "--sha256", digest)
        other = self.case.root / "replayed.json"
        self.assertEqual(self.join("--joined-sheet", other), audit)
        self.assertEqual(complete.read_bytes(), other.read_bytes())
        self.assertEqual(self.case.recommendation("--budget", 0), conclusion)

    def test_crossed_edits_merge_and_competing_claims_require_pinned_choices(self):
        self.side("left", {"A": {"effort": 7}, "B": {"status": "checked", "reference": "Book B"},
                           "C": {"status": "checked", "reference": "Book C"}})
        self.side("right", {"A": {"status": "checked", "reference": "Book A"},
                            "B": {"status": "unavailable", "reference": "Book B missing"},
                            "C": {"status": "checked", "reference": "Other book C"}})
        out = self.case.root / "decision.json"
        preview = self.join()
        self.assertEqual(preview["status"], "conflicts")
        self.assertEqual(preview["first_interval_conflicts"], {"reference": None, "followup": None})
        self.assertIsNone(preview["joined_sha256"])
        self.join("--joined-sheet", out, ok=False)
        self.assertFalse(out.exists())
        choices = preview["choices_template"]
        self.assertEqual([(c["group"], c["field"]) for c in choices["choices"]], [("B", "review"), ("C", "review")])
        for choice in choices["choices"]:
            choice.update(select="right" if choice["group"] == "B" else "base", reason="Synthetic second review")
        resolved = self.case.save("choices.json", choices)
        args = ["--choices", resolved, "--choices-sha256", planner.fixture.sha(resolved)]
        audit = self.join(*args, "--joined-sheet", out)
        entries = {e["group"]: e for e in json.loads(out.read_bytes())["entries"]}
        self.assertEqual((entries["A"]["effort"], entries["A"]["reference"]), (7, "Book A"))
        self.assertEqual((entries["B"]["status"], entries["B"]["reference"]), ("unavailable", "Book B missing"))
        self.assertEqual((entries["C"]["status"], entries["C"]["reference"]), ("available", None))
        self.assertEqual([r["reason"] for r in audit["changes"] if "reason" in r], ["Synthetic second review"] * 2)
        original = out.read_bytes()
        self.join(*args, "--joined-sheet", out, ok=False)
        self.assertEqual(original, out.read_bytes())
        with self.files["left"].open("ab") as edited:
            edited.write(b" ")
        self.assertIn("different sheet join", self.join(*args, ok=False))

    def test_partial_choices_resume_after_restore_without_writing_a_sheet(self):
        self.side("left", {"A": {"effort": 6}, "D": {"effort": 7}})
        self.side("right", {"A": {"effort": 8}, "D": {"effort": 9}})
        template = self.join()["choices_template"]
        draft = copy.deepcopy(template)
        draft["choices"][0].update(select="right", reason="Synthetic estimate")
        path = self.case.save("draft.json", draft)
        args = ["--choices", path, "--choices-sha256", planner.fixture.sha(path)]
        out = self.case.root / "joined.json"
        preview = self.join(*args)
        self.assertEqual(preview["status"], "conflicts")
        self.assertIsNone(preview["joined_sha256"])
        self.assertEqual(preview["choices_template"], draft)
        self.assertEqual(preview["choices_sha256"], planner.fixture.sha(path))
        self.assertEqual([row["selected"] for row in preview["changes"]], ["right", None])
        message = self.join("--joined-sheet", out, ok=False)
        self.assertIn("2 pending choices", message)
        self.assertIn("template position 1 (effort)", message)
        self.assertFalse(out.exists())
        message = self.join(*args, "--joined-sheet", out, ok=False)
        self.assertIn("1 pending choice.", message)
        self.assertIn("template position 2 (effort)", message)
        self.assertFalse(out.exists())
        archive = self.case.root / "archive.json"
        pin = self.case.cli("archive", "--output", archive)["sha256"]
        self.case.db = self.case.root / "relocated.sqlite"
        self.case.cli("restore", archive, "--sha256", pin)
        resumed = self.join(*args)
        self.assertEqual(resumed, preview)
        choices = resumed["choices_template"]
        for position in (1, 2):
            shortened = copy.deepcopy(choices)
            shortened["choices"].pop(position - 1)
            bad = self.case.save("short.json", shortened)
            message = self.join("--choices", bad, "--choices-sha256", planner.fixture.sha(bad),
                                "--joined-sheet", out, ok=False)
            self.assertIn(f"template position {position} (effort)", message)
            self.assertFalse(out.exists())
        for reverse, position in ((False, 2), (True, 1)):
            unfinished = copy.deepcopy(choices)
            unfinished["choices"][1]["select"] = "base"
            if reverse:
                unfinished["choices"].reverse()
            bad = self.case.save("unfinished.json", unfinished)
            message = self.join("--choices", bad, "--choices-sha256", planner.fixture.sha(bad),
                                "--joined-sheet", out, ok=False)
            self.assertIn(f"review choice {position}", message)
            self.assertIn("select and reason", message)
            self.assertFalse(out.exists())
        choices["choices"][1].update(select="base", reason="Keep original estimate")
        complete = self.case.save("complete.json", choices)
        receipt = self.join("--choices", complete, "--choices-sha256", planner.fixture.sha(complete),
                            "--joined-sheet", out)
        self.assertEqual(receipt["joined_sha256"], planner.fixture.sha(out))
        self.assertEqual(receipt["changes"][0]["reason"], "Synthetic estimate")
        self.assertEqual(receipt["choices_template"], template)

    def test_cost_conflict_wrong_scope_bad_receipts_missing_or_duplicate_choices(self):
        self.side("left", {"A": {"effort": 6}, "D": {"effort": 7}})
        self.side("right", {"A": {"effort": 8}, "D": {"effort": 9}})
        template = self.join()["choices_template"]
        self.assertEqual([r["field"] for r in template["choices"]], ["effort", "effort"])
        out = self.case.root / "unwritten.json"
        for kind in ("omitted", "duplicate", "bad-side", "blank", "bad-digest"):
            doc = copy.deepcopy(template)
            for row in doc["choices"]:
                row.update(select="left", reason="Synthetic estimate")
            if kind == "omitted":
                doc["choices"].pop()
            elif kind == "duplicate":
                doc["choices"][1] = doc["choices"][0]
            elif kind == "bad-side":
                doc["choices"][0]["select"] = "automatic"
            elif kind == "blank":
                doc["choices"][0]["reason"] = "  "
            file = self.case.save("choice.json", doc)
            pin = "f" * 64 if kind == "bad-digest" else planner.fixture.sha(file)
            self.join("--choices", file, "--choices-sha256", pin, "--joined-sheet", out, ok=False)
            self.assertFalse(out.exists())
        self.join("--left-sha256", "0" * 64, "--joined-sheet", out, ok=False)
        self.assertFalse(out.exists())
        bad = copy.deepcopy(self.initial)
        bad["state_sha256"] = "0" * 64
        self.files["right"] = self.case.save("wrong-state.json", bad)
        self.assertIn("another revision", self.join("--joined-sheet", out, ok=False))
        self.assertFalse(out.exists())


class ChangeSetOracleTests(unittest.TestCase):
    def test_all_changed_values_and_cross_field_combinations(self):
        reviews = [("available", None), ("checked", "Synthetic source"), ("unavailable", "Synthetic gap")]
        values = list(itertools.product((1, 2, 3), reviews))
        for base, left, right in itertools.product(values, repeat=3):
            sides = dict(zip(("base", "left", "right"), (base, left, right)))
            sheets = {side: {"X": {"effort": effort, "status": review[0], "reference": review[1]}}
                      for side, (effort, review) in sides.items()}
            changes = {c["field"]: c for c in study_review_join.compare_entries(sheets)}
            for i, field in enumerate(("effort", "review")):
                distinct = {v[i] for v in (left, right)} - {base[i]}
                if not distinct:
                    self.assertNotIn(field, changes)
                elif len(distinct) == 2:
                    self.assertIsNone(changes[field]["selected"])
                else:
                    side = changes[field]["selected"]
                    selection = left if side == "both" else sides[side]
                    self.assertEqual(selection[i], distinct.pop())
