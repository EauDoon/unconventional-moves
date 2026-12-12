# Combine two reviewers' source checks

Two reviewers can check different groups from the same review sheet. Either
copy on its own can leave the effect decision unresolved. Use
`source-review-join` to combine their work, inspect disagreements and produce
one sheet accepted by `source-review-plan`. The study stays at its original
revision throughout.

Inspect `first_interval_conflicts` before resolving competing claims. The
preview and joined receipt show the first interval in each trial where
active minutes exceed elapsed minutes, or `null` if none was found.
Selecting a source claim leaves the recorded timing unchanged.

Retain the exact starting sheet before sending copies to the reviewers.
Record its digest and each returned file's digest. The command checks all
three against the current study, rule and source map. Older v1 sheets have
no parent or reviewer identity field. The people exchanging them establish
the common starting point and the attribution of each copy. For a new
assignment, [issue a dispatch](dispatch-source-reviews.md) to bind each
return to a retained starting sheet before work begins.

## Complete the outstanding checks

Start after the [review budget example](source-review-plan.md) at revision 17.
In that example three groups are outstanding. The following synthetic handoff
assigns one group to the first reviewer and two to the second. From the
package root, run the blocks in one POSIX shell.

```sh
set -e
cd effect-example
study() { python ../scripts/moves_cli.py study source-review.sqlite "$@"; }
digest() { python -c 'import hashlib,pathlib,sys; print(hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest())' "$1"; }
source_rule() {
  operation=$1
  shift
  study "$operation" rule.json --sha256 "$(digest rule.json)" --schedule clocks.json --baseline baseline.json --groups reviewed-groups.json --groups-sha256 "$(digest reviewed-groups.json)" "$@"
}
python - <<'PY'
import json
from pathlib import Path

for side, groups in (("left", ["source-003"]), ("right", ["source-004", "third notebook"])):
    sheet = json.loads(Path("priced-checks.json").read_bytes())
    for row in sheet["entries"]:
        if row["group"] in groups:
            row.update(status="checked", reference=f"Synthetic {side} review of {row['group']}")
    with Path(side + "-checks.json").open("x", encoding="utf-8") as out:
        json.dump(sheet, out)
PY
join_sheets() {
  right=$1
  shift
  source_rule source-review-join --base-sheet priced-checks.json --base-sha256 "$(digest priced-checks.json)" --left-sheet left-checks.json --left-sha256 "$(digest left-checks.json)" --right-sheet "$right" --right-sha256 "$(digest "$right")" "$@"
}
join_sheets right-checks.json --joined-sheet combined.json > join-receipt.json
source_rule source-review-plan --sheet combined.json --sheet-sha256 "$(digest combined.json)" --budget 0 --output completed-review.json
python - <<'PY'
import json
from pathlib import Path

report = json.loads(Path("completed-review.json").read_bytes())
assert report["status"] == "supported_now" and report["cost"]["upper"] == 0
assert report["checked_only"]["status"] == "threshold_unreachable"
PY
```

The joined sheet gives the next reviewer the actual references to inspect.
A shared check counts once. The existing rule, missing observations, stop
conditions and adjudication requirements still determine what the evidence
can support.

## Resolve competing claims

A reviewer might report a notebook was unavailable when the other reviewer
marked it checked. Preserve both claims and ask which has documentary
support. The following alternative return adds such a disagreement for
`source-003`.

```sh
python - <<'PY'
import json
from pathlib import Path

sheet = json.loads(Path("right-checks.json").read_bytes())
row = next(entry for entry in sheet["entries"] if entry["group"] == "source-003")
row.update(status="unavailable", reference="Synthetic missing-notebook report")
with Path("different-checks.json").open("x", encoding="utf-8") as out:
    json.dump(sheet, out)
PY
join_sheets different-checks.json > conflict-review.json
python - <<'PY'
import json
from pathlib import Path

preview = json.loads(Path("conflict-review.json").read_bytes())
assert preview["status"] == "conflicts" and preview["joined_sha256"] is None
choices = preview["choices_template"]
choice, = choices["choices"]
choice.update(select="right", reason="Synthetic check log confirms the notebook was unavailable")
with Path("review-choices.json").open("x", encoding="utf-8") as out:
    json.dump(choices, out)
PY
join_sheets different-checks.json --choices review-choices.json --choices-sha256 "$(digest review-choices.json)" --joined-sheet resolved-checks.json > resolved-receipt.json
source_rule source-review-plan --sheet resolved-checks.json --sheet-sha256 "$(digest resolved-checks.json)" --output resolved-plan.json
python - <<'PY'
import json
from pathlib import Path

report = json.loads(Path("resolved-plan.json").read_bytes())
assert report["checked_only"]["status"] == "unresolved"
assert report["status"] == "insufficient_available"
PY
```

If a sheet fails validation, the error identifies the base, left or right
sheet. For an entry error, count from 1 in that file's `entries` list.
For example, `right sheet: entry 2` points to the second entry even if
the other reviewer saved the groups in a different order. After correcting
a sheet, check its new digest before repeating the join.

An effort estimate can change independently of a review. Each review status
and its reference travel together, including two different citations for
the same status. Identical edits combine automatically. A conflict requires
one `base`, `left` or `right` choice and a reason for each competing
field. The output records all three values and the selected side. With
`--joined-sheet`, outstanding conflicts return a nonzero exit status,
leave the requested path unused and keep the comparison on standard output.
Standard error reports how many choices remain and where to start. Count
from 1 in the returned template, even if you reordered the saved draft.
A preview without that option still succeeds with pending choices.

### Resume a partial review

For either `source-review-join` or `source-review-collect`, keep every
conflicting row in `choices_template`. Fill `select` and `reason` together
for each decision. Leave both values `null` for a pending decision. Save
the template and preview it using `--choices` and `--choices-sha256`.

If a choice is invalid, count from 1 in the saved file's `choices` array.
For example, `review choice 2 duplicates review choice 1` means the
second entry repeats the first group and field. Check it against the
template, correct the entry, then recompute the file digest.

If a choice is missing, the message gives the number missing and the
first missing position in the original template, counting from 1. Preview
the same inputs without `--choices` or `--choices-sha256` to get that
template. Copy the indicated entry into your draft, keep completed rows,
and update the digest before resuming.

While any choice is pending, the preview keeps completed decisions and
reasons in `choices_template`. It reports `conflicts` and a null
`joined_sha256`. Save that template to resume, update the digest after
each edit, and request `--joined-sheet` once every choice is complete.
The completed receipt records the decisions in `changes` and returns a
fresh blank template.

Keep the three original sheets, choices if used, join receipt, resulting
sheet, rule inputs and corresponding study archive. The proposal binds the
ordered input digests and study context. Reformatting or exchanging the
returns requires reviewing a new proposal. The same files work after
restoring the same archive in a fresh directory. References and rationales
remain reviewer declarations.
