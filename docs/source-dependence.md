# Check whether a decision depends on one source

Three qualifying hours on a card can come from one notebook. Before relying
on an effect rule, ask whether its conclusion still holds if that notebook
is unavailable. The source-group map lets a reviewer declare which labels
share an origin. A stress report withholds each group in turn, then any
groups the reviewer selects together. All scheduled hours remain in the
denominator.

Check `first_interval_conflicts` before relying on the result. For each of
`reference` and `followup`, the report gives the first interval where active
minutes exceed elapsed minutes, or `null` if none was found. Withholding
a source changes how much evidence supports the effect. It leaves the
trial clock unchanged.

## Review a returned and corrected reading

Complete the [historical return audit](audit-source-return.md) first. In its
final revision-17 study, one of three scheduled hours meets the rule and
two fall below it. The third-hour reading went from zero to four and back
to zero, with the most recent amendment citing Fictional notebook B.

From the checkout or extracted package root, start a fresh POSIX shell.
Generate the map before deciding which labels belong together.

```sh
set -e
cd effect-example
study() { python ../scripts/moves_cli.py study source-review.sqlite "$@"; }
field() { python -c 'import json,pathlib,sys; print(json.loads(pathlib.Path(sys.argv[1]).read_bytes())[sys.argv[2]])' "$1" "$2"; }
R=$(field rule-receipt.json sha256)
study source-map rule.json --sha256 "$R" --schedule clocks.json --baseline baseline.json --output source-groups.json > source-map-receipt.json
python - <<'PY'
import hashlib
import json
from pathlib import Path

draft = json.loads(Path("source-groups.json").read_bytes())
# For this fictional scenario the third card and its recount belong to
# one notebook. The second card belongs to another source.
aliases = {"Synthetic card second-3.json": "third notebook",
           "Fictional notebook B": "third notebook",
           "Synthetic card second-2.json": "second notebook"}
for item in draft["assignments"]:
    if item["source"] in aliases:
        item["group"] = aliases[item["source"]]
with Path("reviewed-groups.json").open("x", encoding="utf-8") as out:
    json.dump(draft, out, indent=2)
with Path("reviewed-groups.sha256").open("x", encoding="ascii") as out:
    print(hashlib.sha256(Path("reviewed-groups.json").read_bytes()).hexdigest(), file=out)
PY
G=$(cat reviewed-groups.sha256)
study source-stress rule.json --sha256 "$R" --schedule clocks.json --baseline baseline.json --groups reviewed-groups.json --groups-sha256 "$G" --withhold "third notebook" --withhold "second notebook" --output dependency-review.json
python - <<'PY'
import json
from pathlib import Path

r = json.loads(Path("dependency-review.json").read_bytes())
solo = next(row for row in r["leave_one_out"] if row["group"] == "third notebook")
assert r["baseline"]["status"] == "threshold_unreachable"
assert solo["affected_hours"] == ["3"] and solo["bounds"]["upper"] == 2
assert r["joint"]["affected_hours"] == ["2", "3"]
assert r["joint"]["status"] == "unresolved" and r["joint"]["bounds"]["upper"] == 3
print(r["baseline"]["bounds"], solo["bounds"], r["joint_witness"]["groups"])
PY
```

The decision originally ruled out two qualifying hours. With the third
notebook withheld, the bound is one to two. That source alone can change
the conclusion. The reviewer can now identify the exact original card and
latest recount to check before relying on the negative result. Withholding
both notebooks widens the bound to one to three.

Aliasing can also reveal a dependency missed by individual labels. In a
three-hour study requiring two qualifying hours, suppose all three qualify.
If the first two depend on different labels for the same notebook, either
label withheld alone leaves two qualifying hours. Withhold the shared
notebook and only one qualifying hour is established. The upper count
stays at three.

## Interpret the worklist

- Each classifiable hour depends on the original source on **both** sides.
  When a reading has amendments, it also depends on the reference in its
  latest effective amendment. The original observation supplies the clock.
  The latest amendment supplies the amended number, even if the number
  returned to its original value. To investigate previous amendments use
  the historical audit. Source labels are compared exactly, including case.
- If a withheld group appears anywhere in an hour's support, that hour
  becomes unknown once. A previously qualifying hour reduces the lower
  count. A previously below-threshold hour increases the upper count.
  Hours already missing, null or ambiguous stay unknown. Sources present
  only on those hours or outside the schedule have no definite result to
  withdraw and are absent from the map.
- `sensitive_groups` lists the groups whose individual withdrawal changes
  the conclusion. Each `leave_one_out` entry includes its contributing labels
  and affected hours. The joint case can change a decision even when none
  of its individual groups does. The `joint_witness` shrinks the selected
  set in sorted group-name order until every remaining group is necessary
  for that example. Other witnesses can exist or contain fewer groups.
- A blocked rule stays blocked, including after a stop or pending
  adjudication. Withholding a source is a hypothetical review operation.
  It changes no reading or decision in the study. The grouping is a human
  declaration. It does not establish source authenticity, statistical
  independence, or a causal effect.

## Retain the review

Keep the reviewed map and its exact digest, the rule, original clock schedule,
rule baseline, current study archive and archive receipt. Keep the report,
which records the study revision, map and rule digests and the joint group
names. Record the reasons for grouping aliases alongside the review. Restore
the archived study elsewhere and repeat the command to reproduce the same
scenarios. A changed map needs its new digest. A changed study needs a
fresh map and another review of its source assignments. Existing 2.7.0
studies and rule files are directly usable in version 2.8.0. See the
[fresh-process acceptance tests](../tests/test_study_source_stress.py).
