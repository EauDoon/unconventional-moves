"""Budgeted review through the public CLI plus a small independent solver oracle."""
import itertools
import json
import random
import unittest

try:
    from . import test_study_source_stress as fixture
except ImportError:
    import test_study_source_stress as fixture

from scripts import study_review_plan


class ReviewPlannerTests(unittest.TestCase):
    setUp = fixture.SourceStressTests.setUp
    cli = fixture.SourceStressTests.cli
    save = fixture.SourceStressTests.save
    setup_round = fixture.SourceStressTests.setup_round
    allocate = fixture.SourceStressTests.allocate
    start = fixture.SourceStressTests.start
    review = fixture.SourceStressTests.review
    observe = fixture.SourceStressTests.observe
    open_next = fixture.SourceStressTests.open_next
    save_schedule = fixture.SourceStressTests.save_schedule
    prepare = fixture.SourceStressTests.prepare
    make = fixture.SourceStressTests.make
    map = fixture.SourceStressTests.map
    group = fixture.SourceStressTests.group

    def create(self, values=(12, 12, 12), hours=(1, 2, 3)):
        self.setup_round()
        self.allocate()
        self.start()
        for hour, src in enumerate(("A", "B", "B"), 1):
            self.observe("first", "a" + str(hour), hour, 10, source=src)
        self.review(decision="iterate")
        self.cli("revise", "first", "next", self.save("next.json", self.design), "--reason", "Synthetic repeat")
        self.prepare(*hours)
        self.make("2", 2)
        self.open_next()
        for hour, (src, val) in enumerate(zip(("A", "C", "D"), values), 1):
            self.observe("next", "b" + str(hour), hour, val, source=src)
        self.common = [self.rule, "--sha256", self.rsha, "--schedule", self.schedule, "--baseline", self.baseline]
        self.group(self.map())
        self.pinned = [*self.common, "--groups", self.source_map, "--groups-sha256", self.map_sha]
        self.draft_sheet()

    def draft_sheet(self, name="template.json"):
        path = self.root / name
        receipt = self.cli("source-review-sheet", *self.pinned, "--output", path)
        self.assertEqual(receipt["sha256"], fixture.sha(path))
        self.template = json.loads(path.read_bytes())
        self.price_sheet()

    def price_sheet(self, checked=(), unavailable=()):
        parsed = json.loads(json.dumps(self.template))
        for item in parsed["entries"]:
            name = item["group"]
            item["effort"] = {"A": 3, "B": 4, "C": 1, "D": 1}[name]
            if name in checked:
                item.update(status="checked", reference="Checked " + name)
            if name in unavailable:
                item.update(status="unavailable", reference="Unavailable " + name)
        self.sheet = self.save("effort-sheet.json", parsed)
        self.digest = fixture.sha(self.sheet)

    def recommendation(self, *args, ok=True):
        return self.cli("source-review-plan", *self.pinned, "--sheet", self.sheet, "--sheet-sha256", self.digest,
                        *args, ok=ok)

    def test_reviewing_shared_groups_beats_cheapest_individual_hours(self):
        self.create()
        before = fixture.sha(self.db)
        r = self.recommendation("--budget", 6)
        self.assertEqual(r["status"], "optimal")
        self.assertEqual(r["cost"], {"lower": 6, "upper": 6, "proven": True})
        self.assertEqual((r["review_groups"], r["supporting_hours"]), (["B", "C", "D"], ["2", "3"]))
        self.assertEqual(r["checked_only"]["status"], "unresolved")
        self.assertEqual(r["after_recommended"]["status"], "threshold_met")
        self.assertEqual(r["budget_status"], "within_budget")
        self.assertEqual(self.recommendation("--budget", 5)["budget_status"], "over_budget")
        self.assertEqual(fixture.sha(self.db), before)

    def test_partial_plan_keeps_the_required_worklist_and_evidence_separate(self):
        self.create()
        before = fixture.sha(self.db)
        result = self.recommendation("--budget", 5)
        self.assertEqual(result["review_groups"], ["B", "C", "D"])
        self.assertEqual(result["budget_status"], "over_budget")
        plan = result["partial_plan"]
        self.assertEqual((plan["review_groups"], plan["effort"], plan["supporting_hours"]), (["A"], 3, ["1"]))
        self.assertTrue(plan["proven"])
        self.assertEqual(self.recommendation("--budget", 2)["partial_plan"]["supporting_hours"], [])
        self.assertNotIn("partial_plan", self.recommendation("--budget", 6))
        bounded = self.recommendation("--budget", 4, "--max-nodes", 0)["partial_plan"]
        self.assertFalse(bounded["proven"])
        self.assertEqual(bounded["search_nodes"], 0)
        self.price_sheet(checked=["A"], unavailable=["B"])
        limited = self.recommendation("--budget", 0)
        self.assertEqual(limited["status"], "insufficient_available")
        self.assertEqual(limited["partial_plan"]["supporting_hours"], ["1"])
        self.assertEqual(limited["partial_plan"]["review_groups"], [])
        self.assertIsNone(limited["after_recommended"])
        self.assertEqual(fixture.sha(self.db), before)

    def test_negative_certificate_retains_missing_hour_in_denominator(self):
        self.create(values=(0, 0, 0), hours=(1, 2, 3, 4))
        r = self.recommendation("--budget", 8)
        self.assertEqual(r["support_goal"], {"classification": "below", "hours_needed": 3})
        self.assertEqual(r["cost"]["upper"], 9)
        self.assertEqual(r["budget_status"], "over_budget")
        self.assertEqual(r["after_recommended"]["bounds"]["upper"], 1)
        self.price_sheet(unavailable=["C"])
        limited = self.recommendation()
        self.assertEqual(limited["status"], "insufficient_available")
        self.assertIsNone(limited["cost"])
        self.assertIsNone(limited["after_recommended"])
        self.assertEqual(limited["all_available_checked"]["status"], "unresolved")

    def test_checked_references_and_unavailable_alternatives_change_incremental_cost(self):
        self.create()
        self.price_sheet(checked=["B"], unavailable=["D"])
        r = self.recommendation()
        self.assertEqual(r["review_groups"], ["A", "C"])
        self.assertEqual(r["cost"]["upper"], 4)
        self.assertEqual(r["checked_references"], {"B": "Checked B"})
        self.price_sheet(checked=["A", "B", "C"], unavailable=["D"])
        r = self.recommendation("--budget", 0)
        self.assertEqual((r["status"], r["review_groups"], r["cost"]["upper"]), ("supported_now", [], 0))
        self.assertEqual(r["checked_only"]["status"], r["baseline"]["status"])
        self.assertEqual(r["first_interval_conflicts"], {"reference": None, "followup": None})

    def test_bounded_search_never_claims_uncertain_budget_or_optimum(self):
        self.create()
        r = self.recommendation("--max-nodes", 0, "--budget", 6)
        self.assertEqual(r["status"], "bounded")
        self.assertEqual(r["cost"], {"lower": 5, "upper": 8, "proven": False})
        self.assertEqual(r["budget_status"], "undetermined")
        self.assertEqual(r["after_recommended"]["status"], "threshold_met")
        self.assertEqual(self.recommendation("--max-nodes", 0, "--budget", 8)["budget_status"], "within_budget")
        self.assertEqual(self.recommendation("--max-nodes", 0, "--budget", 4)["budget_status"], "over_budget")

    def test_relocated_restore_matches_and_new_revision_cannot_reuse_sheet(self):
        self.create()
        r = self.recommendation()
        archive = self.root / "snapshot.json"
        h = self.cli("archive", "--output", archive)["sha256"]
        self.db = self.root / "restored.sqlite"
        self.cli("restore", archive, "--sha256", h)
        self.assertEqual(self.recommendation(), r)
        self.cli("stop", "next", "move-01", "--reason", "Synthetic halt")
        destination = self.root / "rejected.json"
        self.recommendation("--output", destination, ok=False)
        self.assertFalse(destination.exists())
        self.group(self.map("stopped-map.json"))
        self.pinned = [*self.common, "--groups", self.source_map, "--groups-sha256", self.map_sha]
        self.draft_sheet("stopped-sheet.json")
        stopped = self.recommendation()
        self.assertEqual(stopped["status"], "blocked")
        self.assertIsNone(stopped["cost"])
        self.assertIn("followup_stopped", stopped["checked_only"]["blockers"])

    def test_inconclusive_baseline_cannot_be_certified(self):
        self.create(values=(None, 0, 12))
        r = self.recommendation()
        self.assertEqual(r["status"], "undecided")
        self.assertIsNone(r["after_recommended"])
        self.assertFalse(r["review_groups"])

    def test_bad_effort_unattributed_check_wrong_binding_and_unpinned_edits_fail(self):
        self.create()
        dest = self.root / "uncreated.json"
        for mode in ("effort", "bool", "checked", "binding", "duplicate", "pin"):
            data = json.loads(json.dumps(self.template))
            if mode == "effort":
                data["entries"][0]["effort"] = -1
            elif mode == "bool":
                data["entries"][0]["effort"] = True
            elif mode == "checked":
                data["entries"][0]["status"] = "checked"
            elif mode == "duplicate":
                data["entries"][0] = data["entries"][1]
            else:
                data["groups_sha256"] = "0" * 64
            self.sheet = self.save("changed.json", data)
            self.digest = "f" * 64 if mode == "pin" else fixture.sha(self.sheet)
            self.recommendation("--output", dest, ok=False)
            self.assertFalse(dest.exists())


class SolverTests(unittest.TestCase):
    def test_partial_support_matches_every_affordable_source_subset(self):
        rng = random.Random(71)
        for _ in range(100):
            prices = {g: rng.randrange(1, 8) for g in "abcde"}
            needs = [(str(i), frozenset(rng.sample(list(prices), rng.randrange(4)))) for i in range(6)]
            budget = rng.randrange(14)
            checked = {"a"}
            candidates = []
            for size in range(len(prices) + 1):
                for subset in itertools.combinations(prices, size):
                    spent = sum(prices[g] for g in subset)
                    if spent <= budget:
                        candidates.append((sum(s <= checked.union(subset) for _, s in needs), -spent))
            report = study_review_plan.partial_plan(needs, checked, prices, budget, 10000)
            self.assertTrue(report["proven"])
            paid = set(report["review_groups"])
            self.assertFalse(paid & checked)
            self.assertEqual(report["effort"], sum(prices[g] for g in paid))
            self.assertEqual(report["supporting_hours"], [h for h, s in needs if s <= checked | paid])
            self.assertEqual((len(report["supporting_hours"]), -report["effort"]), max(candidates))

    def test_solutions_and_bounds_against_exhaustive_source_subsets(self):
        rng = random.Random(31)
        for _ in range(180):
            names = list("abcdef")
            prices = {g: rng.randrange(1, 12) for g in names}
            needs = [frozenset(rng.sample(names, rng.randrange(4))) for _ in range(rng.randrange(2, 9))]
            required = rng.randrange(1, len(needs) + 1)
            feasible = []
            for size in range(len(names) + 1):
                for combination in itertools.combinations(names, size):
                    group_set = set(combination)
                    if sum(s <= group_set for s in needs) >= required:
                        feasible.append(sum(prices[g] for g in combination))
            expected = min(feasible)
            for limit in (0, 3, 10000):
                groups, costs, visited = study_review_plan.optimize(needs, required, prices, limit)
                self.assertLessEqual(visited, limit)
                self.assertLessEqual(costs["lower"], expected)
                self.assertGreaterEqual(costs["upper"], expected)
                self.assertGreaterEqual(sum(n <= set(groups) for n in needs), required)
                self.assertEqual(costs["upper"], sum(prices[g] for g in groups))
                self.assertEqual(costs["proven"], costs["lower"] == costs["upper"])
                if limit == 10000:
                    self.assertEqual((costs["lower"], costs["upper"]), (expected, expected))
