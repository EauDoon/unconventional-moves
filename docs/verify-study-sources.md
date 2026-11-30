# Verify a historical reconciliation

A restored study can be internally consistent and still disagree with a reviewer's
original records. To check one reconciliation, use the independently retained base,
both reviewers' archive files, their SHA-256 receipts, and the decision file used
to resolve any conflicts. The CLI rebuilds the join from those inputs. It checks
the selected revision and reports where the current study differs.

## Verify and recover

First complete the [two-reviewer walkthrough](reconcile-studies.md). In that
example the join happened at revision 14. A later adjudication moved the study
to revision 15. Start a fresh POSIX shell in the checkout or extracted package.
These commands use the fictional files from that walkthrough.

```sh
set -e
cd review-example
study() { python ../scripts/moves_cli.py study "$@"; }
field() { python -c 'import json,pathlib,sys; print(json.loads(pathlib.Path(sys.argv[1]).read_bytes())[sys.argv[2]])' "$1" "$2"; }

B=$(field base-receipt.json sha256)
L=$(field left-receipt.json sha256)
R=$(field right-receipt.json sha256)
D=$(field join-decision-receipt.json decision_sha256)
N=$(field join-decision-receipt.json revision)
audit() {
  operation=$1
  shift
  study joined.sqlite "$operation" base.json left.json right.json --base-sha256 "$B" --left-sha256 "$L" --right-sha256 "$R" --merge-revision "$N" "$@"
}

audit verify-sources --decisions decisions.json --decisions-sha256 "$D" --output independent-report.json
audit recover-verified --decisions decisions.json --decisions-sha256 "$D" --destination at-join.sqlite
study at-join.sqlite dossier --output at-join-dossier.json
```

The report has `verified: true`, `mode: "later"`, `merge_revision: 14`,
`replayed_revision: 14`, and `target_revision: 15`. The recovered copy
contains the original reconciliation and the pending review that existed
at revision 14. It excludes the later adjudication. The revision-15 source
database and all input files remain untouched. An exact-revision target
uses `mode: "exact"` and compares the entire state.

The SHA-256 of the reconstructed state identifies its canonical JSON bytes.
It is separate from both the database file hash and the portable archive
hash. A new report or recovered database needs a fresh output path. To pin
the target snapshot as well, place `--expected N` between the target database
and the command, using its current revision.

## Try a conflicting source

The following exercise supplies a different fictional reviewer note while
keeping the same numerical choice. It computes that test file's digest so the
CLI can read it and compare its contents. Use separately retained receipts for
actual verification.

```sh
python - <<'PY'
import hashlib
import json
from pathlib import Path

decisions = json.loads(Path("decisions.json").read_bytes())
decisions["resolutions"][0]["reference"] = "Alternative synthetic notebook"
raw = json.dumps(decisions, indent=2).encode()
with Path("alternative-decision.json").open("xb") as out:
    out.write(raw)
with Path("alternative-decision.sha256").open("x", encoding="utf-8") as out:
    print(hashlib.sha256(raw).hexdigest(), file=out)
PY
ALT=$(cat alternative-decision.sha256)
if audit verify-sources --decisions alternative-decision.json --decisions-sha256 "$ALT" --output discrepancy.json; then
  exit 1
fi
python -c 'import json,pathlib; r=json.loads(pathlib.Path("discrepancy.json").read_bytes()); assert r["status"]=="history_mismatch" and any(d["path"].endswith("/reference") for d in r["differences"])'
```

The nonzero exit identifies the mismatch. The JSON report is still available
for review. It lists JSON Pointer paths and difference kinds, up to 32
entries, without copying the observation text into the report. A wrong digest
or missing conflict decision instead reports an input rejection.
`recover-verified` only publishes a new database after a matching replay.

## What the evidence supports

- The three archive receipts bind exact source bytes. The proposal is rebuilt
  from those sources, including alternatives the reviewer did not select.
  Conflicts require the separate decision file and its recorded byte digest.
  For an uncontested join, both decision arguments can be omitted.
- The comparison checks the decision's substance, including who recorded it,
  the rationale, and the reference. A digest does not establish identity or
  truth. Version 2.3.0 adds the independent-file digest to the join's printed
  receipt. For a version 2.2.0 join, use the digest retained with the decision
  file at the time. If original sources or receipts are unavailable, their
  independent verification remains open.
- On a later study, the comparison checks the original plan snapshots, frozen
  allocations, retained evidence and decisions, stop and rollback records, and
  prior reconciliation receipts. Subsequent evidence, adjudications and
  successor rounds can coexist with matching historical records. Draft
  allocations that were still adjustable can differ.
- The report covers the selected join and its retained records. To verify an
  earlier join inherited in the common base, use that earlier generation's
  three archives and decision file. Later local actions need their own evidence.

## Acceptance case

Before this workflow existed, the released two-reviewer example restored a
revision-15 archive whose unchosen reference had been changed and whose
internal digests had been recomputed. The independently retained right-hand
archive still contained the original reference. The acceptance test recreates
that discrepancy, requires its precise path in the report, and checks that
recovery leaves the destination absent. A genuine historical replay reopens
at the selected revision and supports subsequent independent editing. See
the [fresh-process acceptance suite](../tests/test_study_sources.py).
