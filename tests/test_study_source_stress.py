"""Source-dependence scenarios exercised through independent CLI processes."""
import hashlib
import itertools
import json
import unittest

try:
    from . import test_study_effect as fixture
except ImportError:
    import test_study_effect as fixture


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class SourceStressTests(unittest.TestCase):
    setUp = fixture.EffectTests.setUp
    cli = fixture.EffectTests.cli
    save = fixture.EffectTests.save
    setup_round = fixture.EffectTests.setup_round
    allocate = fixture.EffectTests.allocate
    start = fixture.EffectTests.start
    review = fixture.EffectTests.review
    observe = fixture.EffectTests.observe
    open_next = fixture.EffectTests.open_next
    save_schedule = fixture.EffectTests.save_schedule
    prepare = fixture.EffectTests.prepare
    make = fixture.EffectTests.make
    report = fixture.EffectTests.report

    def study(self, values=(12, 12, 12), sources=("R1", "R2", "R3"), follow=("A", "B", "C")):
        self.setup_round()
        self.allocate()
        self.start()
        for hour, label in enumerate(sources, 1):
            self.observe("first", f"a{hour}", hour, 10, source=label)
        self.review(decision="iterate")
        self.cli("revise", "first", "next", self.save("v2.json", self.design), "--reason", "Synthetic comparison")
        self.prepare(1, 2, 3)
        self.make("2", 2)
        self.open_next()
        for hour, (value, label) in enumerate(zip(values, follow), 1):
            self.observe("next", f"b{hour}", hour, value, source=label)
        self.common = [self.rule, "--sha256", self.rsha, "--schedule", self.schedule, "--baseline", self.baseline]

    def map(self, name="draft.json"):
        self.source_map = self.root / name
        receipt = self.cli("source-map", *self.common, "--output", self.source_map)
        self.map_sha = receipt["sha256"]
        self.assertEqual(self.map_sha, sha(self.source_map))
        return json.loads(self.source_map.read_bytes())

    def group(self, draft, **aliases):
        for entry in draft["assignments"]:
            entry["group"] = aliases.get(entry["source"], entry["source"])
        self.source_map = self.save("reviewed.json", draft)
        self.map_sha = sha(self.source_map)

    def stress(self, *groups, ok=True, output=None):
        options = [arg for group in groups for arg in ("--withhold", group)]
        if output:
            options.extend(["--output", output])
        return self.cli("source-stress", *self.common, "--groups", self.source_map,
                        "--groups-sha256", self.map_sha, *options, ok=ok)

    def test_aliases_can_hide_shared_dependence_behind_a_favorable_decision(self):
        self.study()
        self.group(self.map())
        base = self.stress("A", "B")
        self.assertFalse(base["sensitive_groups"])
        self.assertEqual(base["baseline"]["status"], "threshold_met")
        self.assertEqual(base["first_interval_conflicts"], {"reference": None, "followup": None})
        self.assertEqual(base["joint"]["status"], "unresolved")
        self.assertEqual(base["joint"]["bounds"], {"planned": 3, "required": 2, "lower": 1, "upper": 3})
        self.assertEqual(base["joint_witness"]["groups"], ["A", "B"])
        self.group(self.map("another-map.json"), A="same book", B="same book")
        joined = self.stress("same book")
        self.assertEqual(joined["sensitive_groups"], ["same book"])
        self.assertEqual(joined["joint"]["affected_hours"], ["1", "2"])
        self.assertEqual(next(row for row in joined["leave_one_out"] if row["group"] == "same book")["sources"], ["A", "B"])

    def test_below_threshold_readings_become_unknown_without_changing_the_denominator(self):
        self.study(values=(0, 0, 0))
        self.group(self.map(), A="book", B="book")
        report = self.stress("book")
        self.assertEqual(report["baseline"]["status"], "threshold_unreachable")
        self.assertEqual(report["baseline"]["bounds"]["upper"], 0)
        self.assertEqual(report["joint"]["bounds"], {"planned": 3, "required": 2, "lower": 0, "upper": 2})
        self.assertEqual(report["joint"]["status"], "unresolved")

    def test_all_withdrawal_subsets_match_independent_table_and_witness_is_minimal(self):
        self.study(values=(12, 1, 12), sources=("A", "B", "C"), follow=("A", "B", "C"))
        self.cli("correct", "next", "move-01", "b2", "--expected-value", 1, "--value", 0, "--by", "Reader",
                 "--reason", "Review", "--reference", "A")
        self.group(self.map())
        table = [({"A"}, True), ({"A", "B"}, False), ({"C"}, True)]
        for size in range(4):
            for groups in itertools.combinations(("A", "B", "C"), size):
                with self.subTest(groups=groups):
                    r = self.stress(*groups)
                    held = set(groups)
                    lost = [i for i, (support, _) in enumerate(table) if support & held]
                    hits = sum(hit for i, (_, hit) in enumerate(table) if i not in lost)
                    self.assertEqual(r["joint"]["affected_hours"], [str(i + 1) for i in lost])
                    self.assertEqual(r["joint"]["bounds"]["lower"], hits)
                    self.assertEqual(r["joint"]["bounds"]["upper"], hits + len(lost))
                    witness = r["joint_witness"]
                    if hits >= 2:
                        self.assertIsNone(witness)
                    else:
                        kept = set(witness["groups"])
                        self.assertLessEqual(kept, held)
                        self.assertLess(sum(hit for support, hit in table if not support & kept), 2)
                        for g in kept:
                            self.assertGreaterEqual(sum(hit for support, hit in table if not support & (kept - {g})), 2)

    def test_latest_correction_depends_on_its_reference_and_original_source(self):
        self.study(values=(12, 12, 0))
        for before, after, origin in [(0, 1, "earlier pages"), (1, 0, "latest pages")]:
            self.cli("correct", "next", "move-01", "b3", "--expected-value", before, "--value", after,
                     "--by", "Reader", "--reason", "Review", "--reference", origin)
        draft = self.map()
        self.assertNotIn("earlier pages", [a["source"] for a in draft["assignments"]])
        self.group(draft)
        r = self.stress("latest pages", "C")
        self.assertEqual(r["joint"]["affected_hours"], ["3"])
        row = r["checkpoints"][2]
        self.assertEqual(row["support"]["followup"], {"evidence_id": "b3", "original_source": "C",
                                                     "latest_correction_reference": "latest pages"})
        self.assertEqual(r["joint"]["status"], "threshold_met")

    def test_stale_bindings_blocked_studies_and_clean_restore(self):
        self.study()
        self.group(self.map())
        earlier = self.stress("A", "B")
        archive = self.root / "state.json"
        h = self.cli("archive", "--output", archive)["sha256"]
        self.db = self.root / "restored.sqlite"
        self.cli("restore", archive, "--sha256", h)
        original_bytes = sha(self.db)
        self.assertEqual(self.stress("A", "B"), earlier)
        self.assertEqual(sha(self.db), original_bytes)
        self.cli("stop", "next", "move-01", "--reason", "Synthetic pause")
        dest = self.root / "stale-report.json"
        self.assertIn("another revision", self.stress("A", "B", output=dest, ok=False))
        self.assertFalse(dest.exists())
        self.group(self.map("stopped-map.json"))
        stopped = self.stress("A", "B")
        self.assertIsNone(stopped["joint"]["bounds"])
        self.assertIn("followup_stopped", stopped["joint"]["blockers"])
        self.assertEqual(stopped["joint"]["status"], "blocked")
        self.assertIsNone(stopped["joint_witness"])

    def test_incomplete_duplicate_foreign_and_unreceipted_maps_fail_without_output(self):
        self.study()
        original = self.map()
        self.source_map.write_bytes(self.source_map.read_bytes() + b" ")
        dest = self.root / "rejected.json"
        self.assertIn("SHA-256", self.stress(ok=False, output=dest))
        for change in ("drop", "duplicate", "unseen", "wrong-study", "blank"):
            draft = json.loads(json.dumps(original))
            rows = draft["assignments"]
            if change == "drop":
                rows.pop()
            elif change == "duplicate":
                rows[1] = rows[0]
            elif change == "unseen":
                rows[0]["source"] = "new"
            elif change == "wrong-study":
                draft["state_sha256"] = "0" * 64
            else:
                rows[0]["group"] = ""
            self.source_map = self.save("bad.json", draft)
            self.map_sha = sha(self.source_map)
            self.stress(output=dest, ok=False)
            self.assertFalse(dest.exists())
        self.group(original)
        self.stress("unknown group", output=dest, ok=False)
        self.stress("A", "A", output=dest, ok=False)
        self.assertFalse(dest.exists())

    def test_null_and_tied_hours_remain_unknown_even_with_repeated_source_labels(self):
        self.study(values=(0, None, 10))
        self.observe("next", "tied", 3, 12, source="another source")
        self.group(self.map())
        r = self.stress("A")
        self.assertEqual(r["baseline"]["bounds"]["upper"], 2)
        self.assertEqual(r["joint"]["bounds"]["upper"], 3)
        self.assertEqual(r["joint"]["affected_hours"], ["1"])
        self.assertEqual([row["groups"] for row in r["checkpoints"]], [["A", "R1"], [], []])

    def test_same_revision_alternative_observations_require_a_new_map(self):
        self.study()
        draft = self.map()
        self.group(draft)
        self.db = self.root / "alternate.sqlite"
        self.cli("restore", self.baseline, "--sha256", self.bsha)
        self.open_next()
        for h, source in enumerate(("A", "B", "C"), 1):
            self.observe("next", f"b{h}", h, 0, source=source)
        alternative = self.report()
        self.assertEqual(alternative["revision"], draft["revision"])
        self.assertEqual(alternative["status"], "threshold_unreachable")
        self.assertIn("another revision, study state or rule", self.stress("A", ok=False))
        self.group(self.map("alternative-map.json"))
        self.assertEqual(self.stress("A", "B")["joint"]["bounds"]["upper"], 2)
