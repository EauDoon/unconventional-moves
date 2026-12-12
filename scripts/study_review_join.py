"""Three-way join of reviewer-declared edits to a shared source review sheet."""
from __future__ import annotations

import hashlib
from pathlib import Path

try:
    from . import moves, study, study_checkpoints
except ImportError:
    import moves
    import study
    import study_checkpoints


SIDES = ("base", "left", "right")
FORMAT = "unconventional-moves/source-review-join-v1"


def compare_entries(sheets):
    """Return changed fields, keeping each review status and reference together."""
    changes = []
    for group in sorted(sheets["base"]):
        for field in ("effort", "review"):
            values = {}
            for side in SIDES:
                entry = sheets[side][group]
                values[side] = entry["effort"] if field == "effort" else {
                    "status": entry["status"], "reference": entry["reference"]}
            base, left, right = (values[side] for side in SIDES)
            if left == right == base:
                continue
            if left == right:
                selected = "both"
            elif left == base:
                selected = "right"
            elif right == base:
                selected = "left"
            else:
                selected = None
            changes.append({"group": group, "field": field, **values, "selected": selected})
    return changes


def read_choices(args, proposal_sha, conflicts):
    study.require(bool(args.choices) == bool(args.choices_sha256), "supply the choice file and its SHA-256 together")
    if not args.choices:
        return {}, None
    document, digest = study_checkpoints.read_receipted_json(args.choices, args.choices_sha256, "review choices",
                                                            max_bytes=2 * study.MAX_STATE)
    study.fields(document, "proposal_sha256 choices", "review choices")
    study.require(document["proposal_sha256"] == proposal_sha, "choices belong to a different sheet join")
    rows = document["choices"]
    study.require(isinstance(rows, list), "review choices must be a list")
    result = {}
    seen = {}
    for position, row in enumerate(rows, 1):
        name = f"review choice {position}"
        study.fields(row, "group field select reason", name)
        key = (study.label(row["group"], f"{name} group"), study.label(row["field"], f"{name} field"))
        study.require(key in conflicts, f"{name} does not match a conflict")
        if key in seen:
            raise ValueError(f"{name} duplicates review choice {seen[key]}")
        seen[key] = position
        if row["select"] is None and row["reason"] is None:
            continue
        study.require(row["select"] is not None and row["reason"] is not None,
                      f"{name} requires select and reason together or both null")
        study.require(row["select"] in SIDES, f"{name} must select base, left or right")
        study.label(row["reason"], f"{name} reason")
        result[key] = row
    if len(seen) != len(conflicts):
        missing = len(conflicts) - len(seen)
        noun = "choice" if missing == 1 else "choices"
        for position, key in enumerate(sorted(conflicts), 1):
            if key not in seen:
                raise ValueError(f"{missing} missing review {noun}. Restore template position {position} "
                                 f"({key[1]}) from the original choices template.")
    return result, digest


def join(args, binding, sheets, digests, *, report_format=FORMAT, custody=None):
    changes = compare_entries(sheets)
    context = {} if custody is None else {"custody": custody}
    proposal_sha = moves.plan_digest({"format": report_format, "sheet_binding": binding, "inputs": digests, **context})
    conflicts = {(row["group"], row["field"]) for row in changes if row["selected"] is None}
    choices, choice_sha = read_choices(args, proposal_sha, conflicts)
    result = {g: dict(row) for g, row in sheets["base"].items()}
    for row in changes:
        key = (row["group"], row["field"])
        if key in choices:
            choice = choices[key]
            row.update(selected=choice["select"], reason=choice["reason"])
        selected = row["selected"]
        if selected is None:
            continue
        value = row["left"] if selected == "both" else row[selected]
        entry = result[row["group"]]
        if row["field"] == "effort":
            entry["effort"] = value
        else:
            entry.update(value)

    pending = sorted(conflicts - choices.keys())
    # Preserve completed receipts' blank templates. Only drafts carry choices forward.
    draft = choices if pending else {}
    template = {"proposal_sha256": proposal_sha,
                "choices": [draft.get((group, field), {"group": group, "field": field, "select": None, "reason": None})
                            for group, field in sorted(conflicts)]}
    output_sha = None
    if not pending:
        sheet = {**binding, "entries": [result[group] for group in sorted(result)]}
        encoded = moves.canonical_json(sheet) + "\n"
        output_sha = hashlib.sha256(encoded.encode("ascii")).hexdigest()
        if args.joined_sheet is not None:
            moves.emit(encoded, args.joined_sheet)
    return {**context, "format": report_format, "revision": binding["revision"], "state_sha256": binding["state_sha256"],
            "rule_sha256": binding["rule_sha256"], "groups_sha256": binding["groups_sha256"], "inputs": digests,
            "proposal_sha256": proposal_sha, "choices_sha256": choice_sha, "changes": changes,
            "choices_template": template, "status": "conflicts" if pending else "joined",
            "joined_sha256": output_sha, "sheet_written": args.joined_sheet is not None and not pending}


def register(subs):
    parser = subs.add_parser("source-review-join", help="combine two source review sheets against their declared base")
    for name in SIDES:
        parser.add_argument("--" + name + "-sheet", type=Path, required=True)
        parser.add_argument("--" + name + "-sha256", required=True)
    choice_arguments(parser)
    return parser


def choice_arguments(parser):
    parser.add_argument("--choices", type=Path,
                        help="proposal-bound choices for each conflict (leave select and reason null while pending)")
    parser.add_argument("--choices-sha256")
    parser.add_argument("--joined-sheet", type=Path, help="write the completed v1 sheet to a new path")
