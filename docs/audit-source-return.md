# Audit a source return after later corrections

A reader returned a missing card value. A later study still shows the same
number. Was it retained throughout, corrected to a different value, or
corrected away and then restored? Replay the original import and trace its
specific amendments. The audit also shows the effect-rule decision before
the import, immediately afterwards and at the current study revision.

Each decision includes `first_interval_conflicts` for both trials, including
intervals outside the scheduled hours. A threshold can be met while a timing
conflict still prevents advancement. Check the card IDs and minute counts
in the decision for the revision you are reviewing.

## Retain the inputs

At collection time, retain the pre-import study archive and its SHA-256,
the issued packet, original return file, effect rule, schedule and rule
baseline archive. The **pre-import archive** is the workspace immediately
before `evidence-return`. The **rule baseline** is the earlier unopened
followup workspace used to file the effect rule. Each has a different job.

Save the successful `evidence-return` output as a file and record its SHA-256
independently. The receipt gives the resulting revision, number of applied
records, and hashes of the exact packet and reader-return bytes. The packet
pins the rule, which pins the schedule and rule baseline. Keep these files
with your source records. The audit uses local files and never opens the
source references.

## Replay the worked example

Complete [the source-return example](recover-source-readings.md) first.
It leaves the pre-import revision 14, the retained inputs and the revision-15
target in `effect-example`. Start a fresh POSIX shell at the checkout or
package root. These commands use the digests saved by the example.

```sh
set -e
cd effect-example
field() { python -c 'import json,pathlib,sys; print(json.loads(pathlib.Path(sys.argv[1]).read_bytes())[sys.argv[2]])' "$1" "$2"; }
B=$(field initial-study-receipt.json sha256)
H=$(cat import-receipt.sha256)
study() { python ../scripts/moves_cli.py study source-review.sqlite "$@"; }
audit() {
  study audit-return initial-study.json cards.json "$1" --before-sha256 "$B" --receipt "$2" --receipt-sha256 "$3" --rule rule.json --schedule clocks.json --baseline baseline.json --output "$4"
}
audit reading-return.json import-receipt.json "$H" exact-audit.json
study correct second move-01 clock-3 --expected-value 0 --value 4 --by reader --reason "First recount" --reference "Fictional notebook A"
study correct second move-01 clock-3 --expected-value 4 --value 0 --by reader --reason "Final recount" --reference "Fictional notebook B"
audit reading-return.json import-receipt.json "$H" later-audit.json
python - <<'PY'
import json
from pathlib import Path

exact = json.loads(Path("exact-audit.json").read_bytes())
later = json.loads(Path("later-audit.json").read_bytes())
assert exact["verified"] and exact["mode"] == "exact"
assert later["verified"] and later["mode"] == "later"
row = later["records"][0]
assert (later["import_revision"], later["target_revision"]) == (15, 17)
assert row["disposition"] == "restored_value" and row["later_amendment_count"] == 2
assert row["returned_value"] == row["current_value"] == 0
print(later["before"]["status"], later["at_import"]["status"], later["current"]["status"])
PY
```

The import moved the rule from unresolved to unreachable. The final decision
is also unreachable, but the audit shows that two later amendments intervened.
A `retained` reading has no later amendment for that same cell. A
`superseded` reading has a different current value, including a withdrawal
to null. A `restored_value` has later amendments and finishes at the original
imported numeric value. Ordinals count amendments within that trial. An
amendment to a different cell does not supersede this reading.

## Try a discrepancy with the same numeric result

Continue in the same shell. Recreate the return in a second restored study
with a different fictional source citation and capture its genuine import
receipt. Verify those materials against the original target.

```sh
python - <<'PY'
import json
from pathlib import Path

returned = json.loads(Path("reading-return.json").read_bytes())
returned["returns"][0]["reference"] = "Different fictional citation"
with Path("alternate-return.json").open("x", encoding="utf-8") as dest:
    json.dump(returned, dest)
PY
alt() { python ../scripts/moves_cli.py study alternative.sqlite "$@"; }
alt restore initial-study.json --sha256 "$B"
alt evidence-return cards.json --sha256 "$(field reviewer-receipt.json sha256)" --records alternate-return.json --rule rule.json --schedule clocks.json --baseline baseline.json > alternate-receipt.json
A=$(python -c 'import hashlib,pathlib;print(hashlib.sha256(pathlib.Path("alternate-receipt.json").read_bytes()).hexdigest())')
if audit alternate-return.json alternate-receipt.json "$A" discrepancy.json; then exit 1; fi
python - <<'PY'
import json
from pathlib import Path

result = json.loads(Path("discrepancy.json").read_bytes())
assert not result["verified"] and result["status"] == "history_mismatch"
assert any(d["path"].endswith("/amendments/0/reference") for d in result["differences"])
assert "records" not in result
PY
```

## Interpret the evidence

- At the import revision, the audit compares the entire reconstructed state.
  At a later revision, it checks the immutable historical records, including
  the original amendments in order, while allowing subsequent valid edits.
  It then describes later amendments from the target. Verifying a later
  return requires that return's own inputs.
- A discrepancy returns a nonzero status and can write a fresh JSON report.
  Confirmed records and decision summaries are emitted only after a match.
  An audit reads the target and source inputs without changing them. To pin
  the current target revision as well, put `--expected N` before `audit-return`.
- A passing result establishes consistency with those files. Separate
  manual corrections can produce an identical study, so the audit cannot
  establish which command was originally executed or prove an atomic event,
  external timestamp, reader identity, or truth of the source citation.
  Computing a digest from files retrieved today identifies today's bytes.
  Independent historical verification needs the corresponding retained
  evidence. A digest alone cannot reconstruct a missing file.
- Version 2.7.0 accepts original 2.6.0 workspaces, source packets, return
  files and successful import receipts without a format migration. See
  [the CLI acceptance cases](../tests/test_study_return_audit.py).
