"""Issue and collect source review edits against a starting sheet pinned before review."""
from __future__ import annotations

import hashlib
import re
import unicodedata
import uuid
from pathlib import Path

try:
    from . import moves, study, study_checkpoints, study_review_join
except ImportError:
    import moves
    import study
    import study_checkpoints
    import study_review_join


DISPATCH = "unconventional-moves/source-review-dispatch-v1"
RETURN = "unconventional-moves/source-review-return-v1"
COLLECTION = "unconventional-moves/source-review-collection-v1"
SLOTS = ("left", "right")
COMMANDS = ("source-review-dispatch", "source-review-collect", "source-review-templates")


def labels(names, *, issuing=False):
    study.fields(names, "left right", "reviewer slots")
    left, right = (study.label(names[slot], "reviewer label").strip().casefold() for slot in SLOTS)
    # Compare canonical spellings for new assignments. Keep existing dispatches collectible.
    if issuing:
        left, right = (unicodedata.normalize("NFC", name) for name in (left, right))
    study.require(left != right, "use distinct reviewer labels")
    return names


def issue(args, binding, base_sha):
    reviewers = labels({"left": args.left_label, "right": args.right_label}, issuing=True)
    document = {**binding, "format": DISPATCH, "base_sha256": base_sha, "dispatch_id": uuid.uuid4().hex,
                "reviewers": reviewers}
    encoded = moves.canonical_json(document) + "\n"
    digest = hashlib.sha256(encoded.encode("ascii")).hexdigest()
    moves.emit(encoded, args.destination)
    return template_receipt(document, digest)


def template_receipt(document, digest):
    reviewers = document["reviewers"]
    templates = {slot: {"format": RETURN, "dispatch_sha256": digest, "slot": slot,
                        "reviewer": reviewers[slot], "edits": []} for slot in SLOTS}
    return {"dispatch_sha256": digest, "dispatch_id": document["dispatch_id"], "base_sha256": document["base_sha256"],
            "return_templates": templates}


def apply_edit(edit, base, entries, seen, number):
    study.fields(edit, "group field before after", "source review edit")
    group = study.label(edit["group"], "group")
    field = study.label(edit["field"], "field")
    study.require(group in base, "group is not on the starting sheet")
    study.require(field in ("effort", "review"), "field must be effort or review")
    key = (group, field)
    if key in seen:
        raise ValueError(f"duplicates edit {seen[key]} ({field})")
    seen[key] = number
    row = base[group]
    before = row["effort"] if field == "effort" else {"status": row["status"], "reference": row["reference"]}
    study.require(moves.canonical_json(before) == moves.canonical_json(edit["before"]),
                  "expected before-value differs from the starting sheet")
    after = edit["after"]
    if field == "effort":
        entries[group]["effort"] = after
    else:
        study.fields(after, "status reference", "returned review claim")
        entries[group].update(after)
    return entries[group]


def returned_entries(document, dispatch_sha, slot, reviewer, base, validate_values):
    study.fields(document, "format dispatch_sha256 slot reviewer edits", "source review return")
    study.require(document["format"] == RETURN, "unexpected return format")
    study.require(document["dispatch_sha256"] == dispatch_sha, "belongs to another dispatch")
    study.require(document["slot"] == slot, "assigned to another slot")
    study.require(document["reviewer"] == reviewer,
                  "reviewer label differs from the original template, check source-review-templates")
    edits = document["edits"]
    study.require(isinstance(edits, list) and len(edits) <= 2 * len(base), "invalid source review edit list")
    entries = {name: dict(row) for name, row in base.items()}
    seen = {}
    for number, edit in enumerate(edits, start=1):
        try:
            validate_values(apply_edit(edit, base, entries, seen, number))
        except ValueError as exc:
            raise ValueError(f"edit {number}: {exc}") from exc
    return list(entries.values())


def read_dispatch(args, binding, base_sha):
    document, digest = study_checkpoints.read_receipted_json(args.dispatch, args.dispatch_sha256, "source review dispatch")
    study.fields(document, "format revision state_sha256 rule_sha256 groups_sha256 base_sha256 dispatch_id reviewers",
                 "source review dispatch")
    reviewers = labels(document["reviewers"])
    dispatch_id = document["dispatch_id"]
    study.require(isinstance(dispatch_id, str) and re.fullmatch("[0-9a-f]{32}", dispatch_id), "invalid dispatch ID")
    expected = {**binding, "format": DISPATCH, "base_sha256": base_sha, "dispatch_id": dispatch_id,
                "reviewers": reviewers}
    study.require(moves.canonical_json(document) == moves.canonical_json(expected),
                  "dispatch does not match the supplied starting sheet or study context")
    return document, digest


def collect(args, binding, base, base_sha, validate, validate_values):
    document, digest = read_dispatch(args, binding, base_sha)
    reviewers = document["reviewers"]
    sheets, inputs = {"base": base}, {"base": base_sha}
    for slot in SLOTS:
        try:
            raw, inputs[slot] = study_checkpoints.read_receipted_json(
                getattr(args, slot + "_return"), getattr(args, slot + "_sha256"),
                "source review return", max_bytes=2 * study.MAX_STATE)
            entries = returned_entries(raw, digest, slot, reviewers[slot], base, validate_values)
            sheets[slot] = validate({**binding, "entries": entries}, binding, set(base))
        except ValueError as exc:
            raise ValueError(f"{slot} return, {exc}") from exc
    custody = {"dispatch_sha256": digest, "dispatch_id": document["dispatch_id"], "reviewers": reviewers}
    return study_review_join.join(args, binding, sheets, inputs, report_format=COLLECTION, custody=custody)


def register(subs):
    dispatch = subs.add_parser(COMMANDS[0], help="assign two return slots against a pinned starting sheet")
    dispatch.add_argument("--left-label", required=True)
    dispatch.add_argument("--right-label", required=True)
    dispatch.add_argument("--output", dest="destination", type=Path, required=True)
    collect = subs.add_parser(COMMANDS[1], help="combine returns bound to the same source review dispatch")
    templates = subs.add_parser(COMMANDS[2], help="recover blank return templates from the original dispatch")
    for parser in (collect, templates):
        parser.add_argument("--dispatch", type=Path, required=True)
        parser.add_argument("--dispatch-sha256", required=True)
    for slot in SLOTS:
        collect.add_argument("--" + slot + "-return", type=Path, required=True)
        collect.add_argument("--" + slot + "-sha256", required=True)
    study_review_join.choice_arguments(collect)
    for parser in (dispatch, collect, templates):
        parser.add_argument("--base-sheet", type=Path, required=True)
        parser.add_argument("--base-sha256", required=True)
    return dispatch, collect, templates
