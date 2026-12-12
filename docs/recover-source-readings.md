# Retrieve missing source readings for an unresolved rule

When a practical-effect decision is unresolved, check whether existing source
cards can answer the outstanding question. Some hours have a single recorded
checkpoint whose measurement is null. Other hours have no checkpoint or
several competing readings. The latter remain unknown in the original rule,
but retrieving a value for a single card cannot resolve them.

The local reviewer receipt includes `first_interval_conflicts` for the
reference and followup trials. Each entry is null or identifies the first
pair of cards whose active minutes exceed the elapsed time. Recovering a
measurement can meet the threshold while that timing conflict still blocks
advancement. These details stay out of the reader's request packet.

## Replay a source return

Complete the [practical-effect example](practical-effect.md) first. Its
initial archive captures the study before the fictional card was corrected.
From the checkout or package root, run these commands in a fresh POSIX shell.
The example restores a separate copy for the source review.

```sh
set -e
cd effect-example
field() { python -c 'import json,pathlib,sys; print(json.loads(pathlib.Path(sys.argv[1]).read_bytes())[sys.argv[2]])' "$1" "$2"; }
study() { python ../scripts/moves_cli.py study source-review.sqlite "$@"; }
study restore initial-study.json --sha256 "$(field initial-study-receipt.json sha256)"
R=$(field rule-receipt.json sha256)
study evidence-queue rule.json --sha256 "$R" --schedule clocks.json --baseline baseline.json --output cards.json > reviewer-receipt.json
P=$(field reviewer-receipt.json sha256)
python - <<'PY'
import json
from pathlib import Path

receipt = json.loads(Path("reviewer-receipt.json").read_bytes())
packet = json.loads(Path("cards.json").read_bytes())
assert receipt["bounds"]["lower"] == 1 and receipt["bounds"]["upper"] == 2
assert receipt["paths"]["meet"]["minimum_records"] == 1
assert receipt["paths"]["exclude"]["minimum_records"] == 1
cell = packet["requests"][0]["records"][0]
assert cell["round"] == "second" and cell["evidence_id"] == "clock-3"
# In this alternate fictional record, the original card shows a measured zero.
reading = {key: cell[key] for key in ("round", "move", "evidence_id")}
reading.update(value=0, by="Card reader", reason="Transcribed the previously blank entry",
               reference="Fictional original practice card three")
with Path("reading-return.json").open("x", encoding="utf-8") as dest:
    json.dump({"packet_sha256": receipt["sha256"], "returns": [reading]}, dest)
PY
study evidence-return cards.json --sha256 "$P" --records reading-return.json --rule rule.json --schedule clocks.json --baseline baseline.json > import-receipt.json
python -c 'import hashlib,pathlib; print(hashlib.sha256(pathlib.Path("import-receipt.json").read_bytes()).hexdigest())' > import-receipt.sha256
study effect-report rule.json --sha256 "$R" --schedule clocks.json --baseline baseline.json --output after-return.json
python - <<'PY'
import json
from pathlib import Path

r = json.loads(Path("after-return.json").read_bytes())
assert r["status"] == "threshold_unreachable"
assert r["bounds"]["lower"] == r["bounds"]["upper"] == 1
reading = r["checkpoints"][2]["followup"]["readings"][0]
assert reading["raw_value"] is None and reading["effective_value"] == 0
print(r["status"], r["bounds"], reading["amendments"][-1]["reference"])
PY
```

## Use the reviewer receipt

The decision still covers all originally scheduled hours. Suppose the current
lower and upper counts are L and U, and the rule requires K. Reaching the
threshold needs K minus L additional qualifying hours. Excluding it needs
U minus K plus one additional below-threshold hours. These paths describe
different possible returns. Neither predicts what the source will say.

- A scheduled hour is recoverable through this workflow only if both sides
  have exactly one eligible checkpoint, and at least one of those checkpoints
  has a missing effective value. If both are missing, both original cards
  must provide numbers before that hour can count.
- The ordered packet asks for the fewest cells first, then the earlier elapsed
  hour. Both paths use this same order. The receipt gives the minimum number
  of records and the needed hours for each possible path. Two cells may refer
  to the same physical notebook. The count measures evidence cells, without
  estimating the time, cost or likelihood of obtaining them.
- When too few recoverable hours remain for a path, its minimum is null.
  Unrecoverable hours still contribute to U. A resolved or blocked rule, or
  a study in which neither path can settle the rule by recovering cards,
  produces an empty request list. Use the receipt to see why.
- These are conditional minima with all other recorded values held fixed.
  A mixture of favorable and unfavorable answers can require more cells
  or leave the result unresolved. Authentic source availability and
  human adjudication are separate requirements.

## Collect and import

Give the reader the request packet and its SHA-256. Keep the effect rule
and reviewer receipt with the reviewer. The packet includes round, move,
elapsed hour, evidence ID and the source label. It omits measurement values,
targets, thresholds and decision paths. A revealing source label or ID, or
access to the separate rule and receipt, can disclose the context. This
separation neither ensures statistical blinding nor authenticates a source.

Return only the measured values actually found, with who transcribed them,
a reason and a reference. Known zero is a measurement. Omit a cell if its
source is unavailable. An empty return leaves the study as it is and does
not need an import. The command accepts a nonempty subset and regenerates
the packet against the rule, schedule, baseline and current study inside the
write transaction. Each accepted record adds one sourced correction and
advances the revision by one. A failure commits none of the batch. Keep
the returned file and its receipt alongside the archived study for checking.

After any edit, generate a fresh packet. If two readers used the same
snapshot, the first successful import makes the other packet stale. Inspect
the dossier before repeating a return whose response was interrupted. A
reviewed trial with corrected evidence may need `adjudicate` before the
rule can give a conclusion again. An archive restored at the same revision
with identical state can use the original packet and receipts. Version
2.6.0 retains the SQLite and archive formats used by version 2.5.0.

To check the retained import after subsequent amendments, follow the
[historical return audit](audit-source-return.md).
