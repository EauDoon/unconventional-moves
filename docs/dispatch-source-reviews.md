# Issue two reviews from an identifiable starting sheet

Before two reviewers begin, save a dispatch naming their slots and the
digest of their common starting sheet. Each return records only the fields
its reviewer changed. The collector rebuilds each review against the pinned
base and carries completed checks into a normal v1 review sheet.

Choose distinct labels for the two slots. Typing José with a separate
accent mark still counts as José. If two people share a name, include a
team or an initial. Templates retain the exact spelling you supplied.
Existing dispatches can still be collected.

In the collection preview and final receipt, check `first_interval_conflicts`
for each trial. A timing conflict can still prevent advancement after the
reviewers agree. The dispatch, return templates and joined sheet omit
these coordinator warnings.

Use the [review budget example](source-review-plan.md) first. In its
revision-17 study, the sheet already documents one completed notebook.
Three more groups could support the original negative decision. This
synthetic handoff assigns those checks to two readers.

```sh
set -e
cd effect-example
digest() { python -c 'import hashlib,pathlib,sys; print(hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest())' "$1"; }
field() { python -c 'import json,pathlib,sys; print(json.loads(pathlib.Path(sys.argv[1]).read_bytes())[sys.argv[2]])' "$1" "$2"; }
source_review() {
  operation=$1
  shift
  python ../scripts/moves_cli.py study source-review.sqlite "$operation" rule.json --sha256 "$(field rule-receipt.json sha256)" --schedule clocks.json --baseline baseline.json --groups reviewed-groups.json --groups-sha256 "$(cat reviewed-groups.sha256)" "$@"
}
B=$(digest priced-checks.json)
source_review source-review-dispatch --base-sheet priced-checks.json --base-sha256 "$B" --left-label "Reader A" --right-label "Reader B" --output dispatch.json > issued.json
D=$(field issued.json dispatch_sha256)
```

Keep `issued.json` with the coordinator's records. Each reader needs a
copy of `dispatch.json`, `priced-checks.json`, the retained digests and
their return template from `issued.json`. They can check the file digests
and edit the JSON offline. They need neither the study database nor the
other reader's return. Every new issuance gets a new dispatch ID, including
a repeat with the same names and starting bytes.

```sh
python - <<'PY'
import hashlib, json
from pathlib import Path

def read(path):
    return json.loads(Path(path).read_bytes())

issued = read("issued.json")
for name, field in [("dispatch.json", "dispatch_sha256"), ("priced-checks.json", "base_sha256")]:
    assert hashlib.sha256(Path(name).read_bytes()).hexdigest() == issued[field]
base = {row["group"]: row for row in read("priced-checks.json")["entries"]}
for side, groups in [("left", ["source-003"]), ("right", ["source-004", "third notebook"])]:
    returned = issued["return_templates"][side]
    for group in groups:
        before = {key: base[group][key] for key in ("status", "reference")}
        returned["edits"].append({"group": group, "field": "review", "before": before,
                                 "after": {"status": "checked", "reference": "Synthetic check of " + group}})
    with Path(side + "-return.json").open("x", encoding="utf-8") as out:
        json.dump(returned, out)
PY
source_review source-review-collect --dispatch dispatch.json --dispatch-sha256 "$D" --base-sheet priced-checks.json --base-sha256 "$B" --left-return left-return.json --left-sha256 "$(digest left-return.json)" --right-return right-return.json --right-sha256 "$(digest right-return.json)" --joined-sheet dispatched-checks.json > collection.json
source_review source-review-plan --sheet dispatched-checks.json --sheet-sha256 "$(field collection.json joined_sha256)" --budget 0 --output dispatched-plan.json
python - <<'PY'
import json
from pathlib import Path

report = json.loads(Path("dispatched-plan.json").read_bytes())
assert report["status"] == "supported_now" and report["cost"]["upper"] == 0
assert report["checked_only"]["status"] == "threshold_unreachable"
PY
```

A return with no changes uses an empty `edits` list. An estimate edit uses
`field` equal to `effort` with an integer before and after. A review edit
always carries the status and reference together. The expected value must
match the original sheet, and each group and field can appear once per
return. If the collector reports a duplicate, compare the two numbered
edits in that return and keep one value for the indicated field. You can
still change both effort and review for the same group. For an unknown
group, copy the group name from the starting sheet. Use `review` for a
status and reference pair. Record a new digest after correcting the return.

If readers changed the same field differently, inspect the preview's
`choices_template` and follow the [documented choice procedure](join-source-reviews.md).
Pass the completed `--choices` and `--choices-sha256` to the same collection.
With unresolved choices, asking for `--joined-sheet` exits unsuccessfully
and leaves the destination unused.

If collection reports a JSON error, open the named return and check the
line and column in the message. Record a new digest for the corrected
return. Keep the other return unchanged.

If collection reports `right return, edit 2`, check the second item of the
right return's `edits` list. Correct the item and rerun collection with the
updated return digest. Keep the original dispatch and starting sheet.

If the slot is wrong, check which file you supplied for each side. If the
reviewer label differs, compare it with the original template for that slot,
including spaces and capitalization. Confirm the assignment before correcting
a typo and recording the updated return digest. A return for another dispatch
requires the matching dispatch and starting sheet.

### Recover a lost return template

If you lose `issued.json` but retain the dispatch, the starting sheet and
their independently recorded digests, recreate the receipt with the same
study inputs. Use the original values of `D` and `B` from the issuance step.

```sh
source_review source-review-templates --dispatch dispatch.json --dispatch-sha256 "$D" --base-sheet priced-checks.json --base-sha256 "$B" > recovered.json
```

The receipt contains both blank templates with the original reviewer names
and dispatch ID. Keep any completed return and use the recovered template
only for the missing slot. This command cannot recover edits. Issuing a
new dispatch would require new returns from both readers.

### Replay a collection

To replay after restoring the study, retain the original dispatch and its
independently kept digest, the starting sheet, both returns and digests,
any choices, and the same rule, schedule and map. A newly issued assignment
requires fresh returns. Existing full-sheet reviews still use
`source-review-join` with their human-declared common base.

The digests establish consistency with the retained files. Reviewer names,
when a review occurred and whether a source was checked remain external
claims. Someone able to replace the entire handoff including the trusted
receipt can create a different consistent record.
