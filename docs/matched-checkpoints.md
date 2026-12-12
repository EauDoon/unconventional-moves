# Compare a move at the same elapsed hours in two rounds

A reviewer has a corrected measurement from a completed trial and wants to
know how the same move was observed in its successor. If the first trial
last reported at hour one and its successor at hour five, subtracting their
last readings answers a different question. Save the hours to compare, retain
the plan receipt, and request one row per scheduled hour.

## Try the worked comparison

Complete [the historical verification walkthrough](verify-study-sources.md)
first. It leaves a fictional `review-example/joined.sqlite` study at revision
15. Its first-round card at one hour originally reported two and was corrected
to one. The successor round exists and has no allocated trials. Start a fresh
POSIX shell at the root of the checkout or extracted package.

```sh
set -e
cd review-example
study() { python ../scripts/moves_cli.py study joined.sqlite "$@"; }

study match-plan week-1 week-2 move-01 --at-hour 1 --at-hour 3 --at-hour 5 --output clocks.json > clocks-receipt.json
H=$(python -c 'import json,pathlib; print(json.loads(pathlib.Path("clocks-receipt.json").read_bytes())["sha256"])')
study allocate week-2 move-01 10
study start week-2 move-01 --owner "Synthetic reader" --after-hours 2
python - <<'PY'
import json
from pathlib import Path

example = json.loads(Path("../examples/study-evidence.json").read_bytes())
for hour, minutes, reading in [(1, 2, 0), (3, 3, None), (5, 4, 11)]:
    record = dict(example, id=f"follow-{hour}", elapsed_hours=hour, active_minutes=minutes,
                  observed_value=reading, source=f"Fictional successor card {hour}")
    with Path(f"follow-{hour}.json").open("x", encoding="utf-8") as output:
        json.dump(record, output)
PY
for h in 1 3 5; do study observe week-2 move-01 "follow-$h.json"; done
study matched-report clocks.json --sha256 "$H" --output matched.json
python - <<'PY'
import json
from pathlib import Path

r = json.loads(Path("matched.json").read_bytes())
for row in r["checkpoints"]:
    print(row["elapsed_hours"], row["reference"]["status"], row["followup"]["status"], row["delta_exact"])
assert r["paired_checkpoints"] == 1
assert [row["delta_exact"] for row in r["checkpoints"]] == ["-1", None, None]
PY
```

At hour one the successor reported zero. Its difference from the corrected
one is minus one. The hour-three row pairs an absent observation with an
explicit null. The hour-five row has an eleven but no reference reading.
The report retains all three scheduled rows and the original correction's
reason and reference. The latest values of one and eleven do not form a pair.

## Save and reuse a schedule

- Name a reference round, its immediate successor, and a move ID present in
  both plan snapshots. Choose one to 100 distinct elapsed hours using repeated
  `--at-hour` arguments. Each clock starts at that trial's recorded opening.
  A later start relative to its round does not shift these clocks.
- The schedule records the study's initial plan digest, both round names,
  plan and design digests, authoring revision, and the successor trial's
  recorded status at authoring. Save it before followup observations if you
  want to choose hours in advance. Retrospective plans are supported. The
  receipt identifies exact file bytes. It cannot prove when someone wrote
  them, who wrote them, or whether two workspaces with identical designs
  share an independent study identity.
- Keep the schedule and receipt alongside the study archive. Restore the
  archive elsewhere and rerun the same schedule. Later observations and
  corrections change the report. Preserve each report and its revision
  if you need to compare successive interpretations. Use `study DB --expected
  N matched-report ...` to require a particular current revision. Both
  commands leave the database unchanged and require fresh output paths.
- To verify a reconciliation contributing to a reading, use its independently
  retained source files and [historical verification](verify-study-sources.md).
  A matched report carries the accepted amendment chain and pending review
  references. The dossier holds the full reconciliation, including unchosen
  alternatives.

## Read a row

| Status | What the study recorded |
| --- | --- |
| `measured` | One checkpoint at this exact hour has a numeric effective reading, including zero. |
| `unmeasured` | One checkpoint exists but its effective reading is null. |
| `no_checkpoint` | No checkpoint was recorded at the requested hour. |
| `multiple_at_clock` | Several checkpoints share the hour. All are displayed. |
| `not_started` | The trial has no recorded opening. |
| `stop_boundary`, `after_stop` | A recorded observation triggered a time limit, stop or consent boundary at or before this hour. A boundary reading remains visible. |
| `manual_stop_time_unknown` | The manual stop has no recorded clock and the requested hour is beyond the last observation, or there were no observations. |
| `outside_window` | The declared duration ended at or before this hour. |

A delta requires a single measured reading on both sides and equivalent
declared methods, metric, direction, success signal, stop condition, bounds,
start and duration limits, exposure, individual and round time limits,
active-trial ceilings and reservations. Inspect `condition_differences` and
each side's `conditions` to see which declarations differ. Exact text must
match. Every row preserves the available readings even when a delta is
withheld. Each side also lists observations outside the schedule.

Check `first_interval_conflict` on both `reference` and `followup` before
using the comparison for a new decision. It identifies the first pair of
observations where additional active minutes exceed elapsed minutes, even
if both observations fall outside the schedule. A null value means no such
interval was found. The report keeps the measured differences visible.

`delta_exact` is the decimal value of followup minus reference. An elapsed-hour
match may involve different active minutes, interventions, starting levels,
targets, or people. Read those details before drawing a conclusion. A signed
difference describes these two reported readings. It cannot establish efficacy,
independence, equal exposure or a reason to continue a stopped trial.

## Existing workspaces and numeric precision

Version 2.4.0 uses the existing SQLite and portable archive formats. New study
measurements, amendment values and archive imports reject a decimal token if
the stored number would represent a different decimal value. For example,
`1.0000000000000001` hours was previously saved as `1.0`; the new intake
refuses it. `1.00` hours has the same reported decimal value as one and is
accepted. Whole-number JSON literals retain integer precision. An earlier
study stores only its parsed numbers. Recovering more precise original
measurements from those records requires separately retained source evidence.
See the [CLI acceptance cases](../tests/test_study_checkpoints.py).
