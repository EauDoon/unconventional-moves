import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.moves import read_plan
from scripts.portfolio import analyze_portfolio

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "examples/bounded-plan.json"


class PortfolioTests(unittest.TestCase):
    def setUp(self):
        self.plan = read_plan(PLAN)

    def test_enumeration_budget_frontier_and_witness_ties(self):
        r = analyze_portfolio(self.plan, {"max_minutes": 7})
        self.assertEqual(r["examined"],31)
        self.assertEqual({tuple(x["ids"]) for x in r["feasible"]},
                         {("move-04",),("move-05",),("move-04","move-05")})
        self.assertEqual(r["frontier"],[["move-04"],["move-04","move-05"]])
        self.assertEqual(r["exclusion_counts"], {"effort_budget":28})
        b = r["budget_breakpoints"]
        self.assertEqual([(v["minimum_minutes"],v["additional_minutes_needed"]) for v in b],
                         [(2,0),(7,0),(27,20),(52,45),(92,85)])
        self.plan["moves"][4]["experiment"]["max_minutes"]=2
        tie = analyze_portfolio(self.plan, {"max_minutes":2})
        self.assertEqual(tie["frontier"], [["move-04"],["move-05"]])

    def test_semantic_constraints_and_overlap(self):
        self.plan["moves"][0]["experiment"]["exposure"]="consenting_participants"
        self.plan["moves"][3]["mechanism"] = '  '+self.plan["moves"][4]["mechanism"].upper()+' '
        rules={"max_minutes":100,"min_moves":2,"max_moves":2,"min_mechanisms":2,
               "required":["move-04"],"excluded":["move-02"],"incompatible":[["move-04","move-03"]]}
        r=analyze_portfolio(self.plan,rules)
        self.assertEqual(r["feasible"],[])
        self.assertFalse(r["budget_breakpoints"])
        self.assertEqual(set(r["exclusion_counts"]), {"move_count","mechanism_floor","required_missing",
            "excluded_present","incompatible_pair","participant_exposure"})
        self.assertFalse(analyze_portfolio(self.plan,{"max_minutes":100,"max_finish_hours":1})["feasible"])

    def test_fail_closed_rules(self):
        for rule in ({"max_minutes":True},{"foo":3},{"max_minutes":1,"excluded":["missing"]},
                     {"max_minutes":1,"incompatible":[["move-01","move-01"]]},
                     {"max_minutes":1,"required":["move-01"],"excluded":["move-01"]},
                     {"max_minutes":1,"min_moves":4,"max_moves":3}):
            with self.assertRaises(ValueError): analyze_portfolio(self.plan,rule)
        with self.assertRaises(ValueError): analyze_portfolio(read_plan(ROOT/"examples/example-plan.json"),{"max_minutes":1})

    def test_cli_schema_exclusive_output_and_shim_bad_path(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d,"report.json")
            args=[sys.executable,str(ROOT/"scripts/moves_cli.py"),"portfolio",str(PLAN),
                  "--rules",str(ROOT/"examples/portfolio-rules.json"),"--output",str(out)]
            p=subprocess.run(args,capture_output=True);self.assertEqual(p.returncode,0,p.stderr)
            r=json.loads(out.read_text(encoding="utf-8"));self.assertEqual(r["feasible_count"],3)
            self.assertEqual(len(r["plan_sha256"]),64)
            self.assertNotEqual(subprocess.run(args,capture_output=True).returncode,0)
            fail=subprocess.run([sys.executable,str(ROOT/"scripts/moves_cli.py"),"index","z"*400],
                                capture_output=True,text=True,cwd=d)
            self.assertNotEqual(fail.returncode,0);self.assertNotIn("Traceback",fail.stderr)
