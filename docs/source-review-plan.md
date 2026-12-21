# Decide which source checks are worth the remaining review effort

A source-dependence report can identify a notebook whose loss changes a
conclusion. The next question is which records to check with the time
available. A review plan asks whether the original conclusion still follows
when every group the reviewer has not checked is treated as unknown.

For example, suppose two qualifying hours are required. The first hour
uses notebook A, costing three effort units. The next two use B+C and B+D.
B costs four units, C and D cost one each. Choosing A and then the
apparently cheapest next hour would cost eight units. Checking B, C and D
costs six and supports two complete hours. A group is charged once even
when several hours or both sides use it.

Even when the plan says `supported_now` at zero additional cost, read
`first_interval_conflicts` for both trials. An interval with more active
minutes than elapsed minutes can still prevent advancement. The report
gives the two observation IDs and both durations, or `null` for a trial
with no conflict.

## Plan the next checks on a restored study

Complete the [source-dependence walkthrough](source-dependence.md) first.
Its revision-17 study needs two of three hours to reach the effect threshold
and has two recorded misses. The reviewer can support the negative decision
by checking every group behind both misses. From the checkout or extracted
package root, start a fresh POSIX shell and use the existing rule and map.

```sh
set -e
cd effect-example
study() { python ../scripts/moves_cli.py study source-review.sqlite "$@"; }
field() { python -c 'import json,pathlib,sys; print(json.loads(pathlib.Path(sys.argv[1]).read_bytes())[sys.argv[2]])' "$1" "$2"; }
digest() { python -c 'import hashlib,pathlib,sys; print(hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest())' "$1"; }
R=$(field rule-receipt.json sha256)
G=$(cat reviewed-groups.sha256)
source_rule() {
  command=$1
  shift
  study "$command" rule.json --sha256 "$R" --schedule clocks.json --baseline baseline.json --groups reviewed-groups.json --groups-sha256 "$G" "$@"
}
source_rule source-review-sheet --output source-checks.json > source-checks-receipt.json
python - <<'PY'
import json
from pathlib import Path

sheet = json.loads(Path("source-checks.json").read_bytes())
for entry in sheet["entries"]:
    if entry["group"] == "second notebook":
        # Fictional prior review. In a real sheet, cite the review you performed.
        entry.update(status="checked", reference="Synthetic review of notebook two")
    elif entry["group"] == "third notebook":
        entry["effort"] = 4
with Path("priced-checks.json").open("x", encoding="utf-8") as output:
    json.dump(sheet, output, indent=2)
PY
S=$(digest priced-checks.json)
source_rule source-review-plan --sheet priced-checks.json --sheet-sha256 "$S" --budget 5 --output review-worklist.json
python - <<'PY'
import json
from pathlib import Path

r = json.loads(Path("review-worklist.json").read_bytes())
assert r["support_goal"] == {"classification": "below", "hours_needed": 2}
assert r["checked_only"]["status"] == "unresolved"
assert r["cost"] == {"lower": 6, "upper": 6, "proven": True}
assert r["budget_status"] == "over_budget"
assert r["supporting_hours"] == ["2", "3"]
assert r["after_recommended"]["status"] == "threshold_unreachable"
for entry in r["worklist"]:
    print(entry["group"], entry["effort"], entry["sources"])
PY
```

Five units cannot cover the remaining checks in this sheet. If the reviewer
has six, the same three proposed groups fit. The checked-only verdict stays
unresolved until the reviewer actually checks the records. If a review reveals
a wrong value, use the study's sourced correction and adjudication workflow.
A source check does not replace a correction.

## Keep track of availability and the review itself

Enter positive integer effort estimates in a common unit, such as five-minute
blocks. Estimates describe checking the entire named group. Use `available`
for work the reviewer could perform, `checked` for completed work with a
nonempty local review reference, or `unavailable` for work that cannot be
performed. Checked groups add zero outstanding effort. Unavailable groups
cannot support the checked-only or proposed result. The declarations and
references are supplied by the reviewer.

The report gives the original rule result, the decision based only on
checked groups, and the best coverage if every available group were checked.
For a definite positive result it needs K complete qualifying hours. For a
definite negative result it needs N minus K plus one complete below-threshold
hours across the original N-hour schedule. Null, absent and ambiguous hours
remain in that schedule. Stopped or pending-adjudication studies remain
blocked, and an undecided original rule receives no worklist.

- `supported_now` means existing checked groups already support the original
  verdict. The remaining cost is zero.
- `insufficient_available` means even checking every available group cannot
  support the original verdict. Inspect the available-only coverage and the
  unavailable groups before undertaking more checks.
- `optimal` means the returned worklist has minimum additional cost under
  the sheet's assumptions. Other worklists can tie.
- `bounded` means search ended with a feasible proposal and a lower bound
  below its cost. Do not describe it as cheapest. A budget at least as large
  as the feasible cost works; a budget below the lower bound cannot work.
  Budgets between those bounds remain undetermined. The optional
  `--max-nodes` parameter caps the branch search from 0 to 100000 nodes,
  default 10000. A larger cap can tighten the bounds.

The planner considers unions of the source groups behind complete hours.
It starts with a feasible worklist and narrows the possible minimum. A
shared source can lower the actual effort compared with checking each hour
separately. Different source groupings, effort estimates or availability
can change the recommendation; the report neither authenticates the records
nor establishes statistical independence.

## What fits before the next review?

When the full plan exceeds a proven budget limit or some necessary
sources are unavailable, supply `--budget` and read `partial_plan`.
It maximizes the number of completely supported hours on the decisive
side of the rule, then minimizes additional effort. It includes hours
already supported by checked groups and charges only for new checks.

In the A, B+C, B+D example, a budget of five can support just one hour.
Checking A costs three, leaving two unused. A budget of two buys no
complete hour. The main worklist still shows what the full decision
would require. A partial plan never marks evidence checked or changes
the conclusion.

Read `review_groups`, `effort` and `supporting_hours` together. When
`proven` is false this is one affordable choice. The search uses only
nodes left under the original limit. If the full plan already fits,
the budget finding is undetermined or no decision can be assessed,
there is no partial plan.

After checking a group, update its status and reference in a **new** sheet,
retain the new digest and rerun the plan. Keep the reviewed map and sheet,
their byte digests, original rule inputs, the study archive and the resulting
worklist together. A clean restore of the same revision reproduces the plan.
If two reviewers updated copies of the same starting sheet, [combine their checks and resolve disagreements](join-source-reviews.md) before rerunning the planner.
A new revision or regrouping needs a new sheet. Version 2.9.0 reads existing
2.8.0 studies and source maps directly. See the [CLI and solver acceptance
cases](../tests/test_study_review_plan.py).
