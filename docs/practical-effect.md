# Decide whether a change is large enough across planned hours

Before opening the successor round, choose a minimum change worth acting on,
in the metric's units, and how many scheduled hours must reach it. For example,
a reviewer might require **at least two additional starts at two of three
elapsed hours**. A trial with one qualifying hour, one below threshold and
one missing reading leaves the decision open. Treating the missing hour as a
failure or dropping it from the denominator would give a different answer.

## Try it on fictional records

Run the following in a fresh directory within the checkout or extracted
package. From the package root, these POSIX shell commands create that
directory and launch a fresh process for each study operation.

```sh
set -e
mkdir effect-example
cd effect-example
study() { python ../scripts/moves_cli.py study practice.sqlite "$@"; }
field() { python -c 'import json,pathlib,sys; print(json.loads(pathlib.Path(sys.argv[1]).read_bytes())[sys.argv[2]])' "$1" "$2"; }
observe() {
  python - "$1" "$2" "$3" <<'PY'
import json
import sys
from pathlib import Path

hour, value, filename = sys.argv[1:]
entry = json.loads(Path("../examples/study-evidence.json").read_bytes())
entry.update(id=f"clock-{hour}", elapsed_hours=int(hour), active_minutes=int(hour),
             observed_value=json.loads(value), source=f"Synthetic card {filename}")
with Path(filename).open("x", encoding="utf-8") as out:
    json.dump(entry, out)
PY
}
study init ../examples/bounded-plan.json
study design first ../examples/study-design.json
study allocate first move-01 10
study start first move-01 --owner reader --after-hours 0
for h in 1 2 3; do
  observe "$h" 2 "first-$h.json"
  study observe first move-01 "first-$h.json"
done
study review first move-01 iterate --by reviewer --reason "Repeat the synthetic cue trial"
study revise first second ../examples/study-design.json --reason "Use the same measurement rule"

study match-plan first second move-01 --at-hour 1 --at-hour 2 --at-hour 3 --output clocks.json > clocks-receipt.json
study archive --output baseline.json > baseline-receipt.json
study effect-plan clocks.json --sha256 "$(field clocks-receipt.json sha256)" --baseline baseline.json --baseline-sha256 "$(field baseline-receipt.json sha256)" --minimum-effect 2 --required 2 --output rule.json > rule-receipt.json
report() { study effect-report rule.json --sha256 "$(field rule-receipt.json sha256)" --schedule clocks.json --baseline baseline.json --output "$1"; }

study allocate second move-01 10
study start second move-01 --owner reader --after-hours 0
observe 1 4 second-1.json
observe 2 3 second-2.json
observe 3 null second-3.json
for h in 1 2 3; do study observe second move-01 "second-$h.json"; done
report initial.json
study archive --output initial-study.json > initial-study-receipt.json
study correct second move-01 clock-3 --expected-value null --value 4 --by reader --reason "Late transcription from the original fictional card" --reference "Card three"
report amended.json
study stop second move-01 --reason "Fictional stop after the last reading"
report stopped.json
python - <<'PY'
import json
from pathlib import Path

for name in ("initial", "amended", "stopped"):
    result = json.loads(Path(name + ".json").read_bytes())
    print(name, result["status"], result["bounds"], result["blockers"])
PY
```

The first report gives `unresolved` with lower and upper counts of 1 and 2.
After the correction, both bounds are 2 and the result is `threshold_met`.
The stop blocks the conclusion despite those earlier qualifying readings.
Each report retains the study revision, rule digest, original readings and
accepted correction chains. Use `--expected N` before the operation to pin
the current workspace revision.

A trial can meet this measurement threshold while its recorded times prevent
a new advance. Check `first_interval_conflict` on each side of the report.
It includes the checkpoint IDs and the active and elapsed minutes between
them. A correction to a measurement leaves these times unchanged.

## What the rule decides

The reference and followup must be adjacent rounds with the same move and
compatible measurement and stop conditions. The reference trial must have an
opening and a review without a stop. Choose the rule while the whole successor
round is still unfrozen. If its reservation is still empty, allocate the same
minutes before starting. Choose exact elapsed hours inside both trial windows.
Keep the baseline archive, clock plan, effect rule and their receipts. A file
receipt establishes which bytes were supplied. A person could reconstruct a
rule using an old baseline after viewing later results. A claim of advance
registration therefore requires separately retained, contemporaneous evidence.

For each scheduled hour with one eligible reading per side, the CLI compares
the exact decimal improvement with the inclusive minimum. For an increasing
metric improvement is followup minus reference. For a decreasing metric it
is reference minus followup. A measured zero participates normally. Null,
absent and ambiguous checkpoints remain unresolved. Inspect the readings,
method, exposure and off-schedule evidence in the report.

| Status | Interpretation at this revision |
| --- | --- |
| `threshold_met` | The observed qualifying count already reaches the required count. |
| `threshold_unreachable` | Even counting every unresolved hour favorably leaves too few qualifying hours. |
| `unresolved` | Assigning different outcomes to the unresolved hours can change the decision. |
| `blocked` | An unopened followup trial, a stop, an outstanding adjudication, or incompatible conditions prevent this assessment. Read the blockers and individual rows. |

The lower bound counts observed qualifying hours. The upper bound adds every
unresolved scheduled hour to that count. This is a sensitivity analysis over
unknown outcomes, including hours that may never be measurable. Repeated
clock readings from one trial are dependent. These counts do not estimate
effectiveness across people, provide statistical confidence, or authorize a
rollout. Later corrections or a stop can change the result. Human review
remains necessary to advance, iterate or retire a trial.

Version 2.5.0 adds two read-only study commands. Existing SQLite workspaces,
v1/v2 archives and 2.4.0 clock plans can be used directly. Restore the
baseline and current study in separate locations if desired. Evaluation
checks the original historical records against the current study, including
the retained reference evidence. Identical copies of the same retained
history cannot be distinguished by these local files. See the
[CLI tests](../tests/test_study_effect.py) and the
[matched-hour comparison](matched-checkpoints.md). To retrieve a missing reading
from an existing card, use the initial archive in
[the source-return example](recover-source-readings.md).
