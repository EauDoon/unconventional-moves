# Bring two independent measurement reviews back together

Use a named fork when two reviewers need separate editable copies of the
same study. Each reviewer records sourced corrections to measurements that
already exist in the base archive. A third person previews their differences,
resolves disagreements, and publishes a new editable workspace. Keep each
source archive and its externally recorded receipt.

## Worked example

Start from the synthetic `practice.sqlite` produced by the
[two-trial walkthrough](portfolio-study.md). Run these POSIX shell commands
in the checkout or extracted package. The work goes into a fresh directory.
The Python CLI takes the same arguments on Windows.

```sh
set -e
mkdir review-example
cd review-example
study() { python ../scripts/moves_cli.py study "$@"; }
sha() { python -c 'import json,sys,pathlib; print(json.loads(pathlib.Path(sys.argv[1]).read_bytes())["sha256"])' "$1"; }

study ../practice.sqlite archive --output base.json > base-receipt.json
B=$(sha base-receipt.json)
study fern.sqlite fork base.json --sha256 "$B" --name fern
study reed.sqlite fork base.json --sha256 "$B" --name reed
study fern.sqlite correct week-1 move-01 card-01 --expected-value 2 --value 1 --by Fern --reason "One start missed the window." --reference "Synthetic card scan F."
study reed.sqlite correct week-1 move-01 card-01 --expected-value 2 --value 0 --by Reed --reason "Both starts appeared late." --reference "Synthetic card scan R."
study fern.sqlite archive --output left.json > left-receipt.json
study reed.sqlite archive --output right.json > right-receipt.json
L=$(sha left-receipt.json)
R=$(sha right-receipt.json)
review() {
  operation=$1
  shift
  study joined.sqlite "$operation" base.json left.json right.json --base-sha256 "$B" --left-sha256 "$L" --right-sha256 "$R" "$@"
}
review reconcile-plan --output proposal.json
```

Open `proposal.json`. The two values for `card-01` create one conflict.
Each source trail includes the observer's correction metadata and its order
within the original trial. Examine the underlying evidence. For this
fictional exercise, the reviewer chooses Fern's count of one:

```sh
python - <<'PY'
import json
from pathlib import Path

proposal = json.loads(Path("proposal.json").read_bytes())
decisions = proposal["decisions_template"]
assert len(decisions["resolutions"]) == 1
decisions["resolutions"][0].update(
    choice="left", by="Case reviewer",
    reason="The first start was in the window on the dated synthetic card.",
    reference="Synthetic reconciliation note 1",
)
with Path("decisions.json").open("x", encoding="utf-8") as stream:
    json.dump(decisions, stream, indent=2)
PY
review reconcile --decisions decisions.json > join-decision-receipt.json
study joined.sqlite compare week-1
study joined.sqlite adjudicate week-1 move-01 iterate --through 1 --by "Case reviewer" --reason "The corrected count missed target." --reference "Synthetic reconciliation note 1"
study joined.sqlite dossier --output final-review.json
study joined.sqlite archive --output joined.json > joined-receipt.json
study reopened.sqlite restore joined.json --sha256 "$(sha joined-receipt.json)"
```

The dossier keeps the original measurement of two, the accepted correction
to one, the alternative count of zero, both source references, the original
advance decision, and the later iterate decision. The restoring reviewer can
continue from the final revision. A new export of the joined workspace can
serve as the base for another pair of reviews.

## Read the proposal

- Different checkpoint IDs merge independently, including corrections to
  different checkpoints on the same trial.
- When both copies reach the same numeric value, the proposal preserves both
  trails. The left trail supplies the effective measurement. This prevents a
  double count. A missing value and a measured zero differ.
- When final values differ, choose `left`, `right`, or `base` once per
  conflict. Supply who chose, their reason, and a reference. Choosing
  `base` keeps the recorded value and retains both alternatives in the
  reconciliation receipt.
- A unique checkpoint ID identifies the same conflict across previews. A
  proposal digest binds the exact three input receipts and all proposed
  changes. Prepare a fresh decision file if a source archive changes.
- Previewing writes no database. Applying creates a fresh destination only
  after validation. Pending evidence adjudications, historical stops,
  rollback records, and original decisions survive the join.

## Compatibility and scope

Version 2.2.0 reads ordinary workspaces and v1 archives from version 2.1.0.
Forks and reconciled studies use SQLite schema 2 and archive format v2.
Use 2.2.0 or newer for those records. A normal restore retains the identity
of its source fork. To create two review identities, fork the same original
or reconciled base twice with distinct names.

Reconciliation accepts corrections to reported measurements. A new round,
a changed allocation, a new observation, or an adjudication performed
independently in a fork requires separate review. The CLI refuses to combine
those changes. Keep that fork for continued work. All files are local and
plaintext. Receipts bind the bytes supplied; they do not establish who made
an observation or whether a correction is true.


Keep the source archive receipts and the join decision receipt separately
from the editable study. To replay this specific join later, follow
[verify a historical reconciliation](verify-study-sources.md).
