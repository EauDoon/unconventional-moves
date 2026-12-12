"""Compare one move at declared elapsed hours in two adjacent local study rounds."""
from __future__ import annotations

import hashlib
import hmac
import re
from collections import defaultdict
from decimal import Decimal, localcontext
from pathlib import Path

try:
    from . import moves, study, study_archive, study_corrections
    from .validate_plan import MAX_PLAN_BYTES, load_plan_json, read_regular_bytes, stored_float
except ImportError:
    import moves
    import study
    import study_archive
    import study_corrections
    from validate_plan import MAX_PLAN_BYTES, load_plan_json, read_regular_bytes, stored_float


COMMANDS = ("match-plan", "matched-report")
PLAN_FORMAT = "unconventional-moves/checkpoint-plan-v1"
REPORT_FORMAT = "unconventional-moves/checkpoint-report-v1"


def plain(value):
    text = format(value, "f")
    return (text.rstrip("0").rstrip(".") if "." in text else text) if value else "0"


def hours(values):
    study.require(isinstance(values, list) and 1 <= len(values) <= 100,
                  "choose between 1 and 100 exact elapsed hours")
    result = set()
    for raw in values:
        study.require(isinstance(raw, str) and len(raw) <= 333 and
                      re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]{1,3})?", raw),
                      "elapsed hour must be a nonnegative decimal")
        value = Decimal(raw)
        study.require(value <= 1_000_000 and value.as_tuple().exponent >= -324,
                      "elapsed hour is outside the supported clock range")
        stored_float(raw)
        study.require(value not in result, "duplicate elapsed hour")
        result.add(value)
    return [plain(value) for value in sorted(result)]


def bindings(state, reference, followup, move_id):
    first = study.round_for(state, reference)
    second = study.round_for(state, followup)
    study.require(second["parent"] == reference, "followup must be the immediate successor of reference")
    for rnd in (first, second):
        moves.move_by_id(state["plans"][rnd["plan_sha256"]], move_id)
    return {"initial_plan_sha256": state["initial_plan"],
            "rounds": {key: {"plan_sha256": rnd["plan_sha256"], "design_sha256": moves.plan_digest(rnd["design"])}
                       for key, rnd in ((reference, first), (followup, second))}}


def make_plan(state, revision, args):
    bound = bindings(state, args.reference, args.followup, args.move)
    trial = state["rounds"][args.followup]["trials"].get(args.move)
    protocol = {"format": PLAN_FORMAT, "reference": args.reference, "followup": args.followup, "move": args.move,
                "at_hours": hours(args.at_hour), "bindings": bound, "authored_revision": revision,
                "followup_status_at_authoring": trial["status"] if trial else "unallocated"}
    encoded = moves.canonical_json(protocol) + "\n"
    moves.emit(encoded, args.destination)
    return {"format": PLAN_FORMAT, "sha256": hashlib.sha256(encoded.encode("ascii")).hexdigest(),
            "revision": revision, "at_hours": protocol["at_hours"],
            "followup_status_at_authoring": protocol["followup_status_at_authoring"]}


def read_receipted_json(path, expected, name, *, max_bytes=MAX_PLAN_BYTES):
    study.require(isinstance(expected, str) and re.fullmatch("[a-fA-F0-9]{64}", expected),
                  f"supply the {name}'s SHA-256 receipt")
    raw = read_regular_bytes(path, max_bytes)
    digest = hashlib.sha256(raw).hexdigest()
    study.require(hmac.compare_digest(digest, expected.lower()), f"{name} differs from the supplied SHA-256")
    return load_plan_json(raw.decode("utf-8"), max_bytes=max_bytes), digest


def read_schedule(path, expected):
    protocol, digest = read_receipted_json(path, expected, "comparison plan")
    study.fields(protocol, "format reference followup move at_hours bindings authored_revision followup_status_at_authoring",
                 "comparison plan")
    study.require(protocol["format"] == PLAN_FORMAT, "unsupported comparison plan")
    for field in ("reference", "followup", "move"):
        study.label(protocol[field], field)
    study.require(hours(protocol["at_hours"]) == protocol["at_hours"],
                  "comparison clocks must be distinct, canonical and sorted")
    study.integer(protocol["authored_revision"], "comparison plan revision", 1, study.MAX_REVISION)
    study.require(protocol["followup_status_at_authoring"] in
                  ("unallocated", "allocated", "active", "stopped", "rolled_back", "reviewed"), "invalid authoring status")
    return protocol, digest


def conditions(rnd, move, trial):
    spec = rnd["design"]
    exp = move["experiment"]
    return {"method": spec["method"], "metric": exp["metric"], "direction": exp["direction"],
            "success_signal": move["success_signal"], "stop_condition": move["stop_condition"],
            "declared_bounds": move["bounds"], "duration_hours": exp["duration_hours"],
            "start_within_hours": exp["start_within_hours"], "max_minutes": exp["max_minutes"],
            "move_exposure": exp["exposure"], "round_exposure": spec["exposure"],
            "round_minutes": spec["max_minutes"], "round_active_limit": spec["max_active"],
            "reserved_minutes": trial["minutes"] if trial else None}


def side(state, key, move_id, schedule):
    rnd = state["rounds"][key]
    move = moves.move_by_id(state["plans"][rnd["plan_sha256"]], move_id)
    trial = rnd["trials"].get(move_id)
    grouped = defaultdict(list)
    planned = set(schedule)
    entries = trial["evidence"] if trial else []
    amendments = defaultdict(list)
    for change in (trial or {}).get("amendments", []):
        amendments[change["evidence_id"]].append(change)
    for entry in entries:
        chain = amendments[entry["id"]]
        reading = {field: entry[field] for field in ("id", "observer", "source", "active_minutes")}
        effective = chain[-1]["after"] if chain else entry["observed_value"]
        reading.update(raw_value=entry["observed_value"], effective_value=effective, amendments=chain)
        grouped[Decimal(str(entry["elapsed_hours"]))].append(reading)
    stop = trial["stop"] if trial else None
    stop_clock = None
    if stop and entries:
        last = entries[-1]
        # An evidence ID may literally be "manual". Only an intake boundary timestamps a stop.
        if moves.outcome_stop_reasons(move["experiment"], last) or last["active_minutes"] >= trial["minutes"]:
            stop_clock = Decimal(str(last["elapsed_hours"]))
    info = {"round": key, "trial_status": trial["status"] if trial else "unallocated",
            "start": trial["start"] if trial else None, "stop": stop,
            "stop_elapsed_hours": plain(stop_clock) if stop_clock is not None else None,
            "decision": study_corrections.current_review(trial) if trial else None,
            "pending_adjudications": study_corrections.pending_reviews(state, key),
            "conditions": conditions(rnd, move, trial), "baseline": move["experiment"]["baseline"],
            "target": move["experiment"]["target"], "concrete_move": move["concrete_move"],
            "total_observations": len(entries),
            "first_interval_conflict": study.first_interval_conflict(entries),
            "off_schedule": [{"elapsed_hours": plain(clock), "evidence_ids": [r["id"] for r in readings]}
                             for clock, readings in grouped.items() if clock not in planned]}
    checkpoints = []
    last_clock = Decimal(str(entries[-1]["elapsed_hours"])) if entries else None
    for clock in schedule:
        readings = grouped.get(clock, [])
        if stop_clock is not None and clock >= stop_clock:
            status = "stop_boundary" if clock == stop_clock else "after_stop"
        elif clock >= move["experiment"]["duration_hours"]:
            status = "outside_window"
        elif trial is None or trial["start"] is None:
            status = "not_started"
        elif len(readings) > 1:
            status = "multiple_at_clock"
        elif readings:
            status = "measured" if readings[0]["effective_value"] is not None else "unmeasured"
        elif stop and stop_clock is None and (last_clock is None or clock > last_clock):
            status = "manual_stop_time_unknown"
        else:
            status = "no_checkpoint"
        checkpoints.append({"status": status, "readings": readings})
    return info, checkpoints


def matched(state, revision, protocol, digest):
    reference, followup, move_id = (protocol[k] for k in ("reference", "followup", "move"))
    study.require(protocol["bindings"] == bindings(state, reference, followup, move_id),
                  "comparison plan differs from these round designs or plan snapshots")
    study.require(protocol["authored_revision"] <= revision, "workspace predates the comparison plan")
    schedule = [Decimal(h) for h in protocol["at_hours"]]
    left, first = side(state, reference, move_id, schedule)
    right, second = side(state, followup, move_id, schedule)
    differences = [k for k, v in left["conditions"].items() if v != right["conditions"][k]]
    rows = []
    pairs = 0
    for clock, a, b in zip(protocol["at_hours"], first, second):
        delta = None
        if not differences and a["status"] == b["status"] == "measured":
            x = Decimal(str(a["readings"][0]["effective_value"]))
            y = Decimal(str(b["readings"][0]["effective_value"]))
            with localcontext() as ctx:
                ctx.prec = moves._exact_precision(x, y)
                delta = plain(y - x)
            pairs += 1
        rows.append({"elapsed_hours": clock, "reference": a, "followup": b, "delta_exact": delta})
    return {"format": REPORT_FORMAT, "revision": revision, "plan_sha256": digest,
            "authored_revision": protocol["authored_revision"],
            "followup_status_at_authoring": protocol["followup_status_at_authoring"],
            "move": move_id, "reference": left, "followup": right, "condition_differences": differences,
            "checkpoints": rows, "planned_checkpoints": len(rows), "paired_checkpoints": pairs,
            "scope": "Followup minus reference at the same reported elapsed hour. Active time and conditions are self-reported. "
                     "The plan receipt identifies a file, not a timestamp or shared study identity. "
                     "Matched readings do not establish a causal effect, independent samples or authority to act."}


def run(state, revision, args):
    study_archive.validate_state(state, revision)
    if args.operation == "match-plan":
        return make_plan(state, revision, args)
    protocol, digest = read_schedule(args.protocol, args.sha256)
    return matched(state, revision, protocol, digest)


def register(subs):
    plan = subs.add_parser("match-plan", help="save a receipt-bound schedule for adjacent rounds")
    plan.add_argument("reference")
    plan.add_argument("followup")
    plan.add_argument("move")
    plan.add_argument("--at-hour", action="append", required=True, help="exact elapsed hour; repeat for each checkpoint")
    plan.add_argument("--output", dest="destination", type=Path, required=True)
    report = subs.add_parser("matched-report", help="compare corrected readings at a saved schedule's exact hours")
    report.add_argument("protocol", type=Path)
    report.add_argument("--sha256", required=True)
    report.add_argument("--output", type=Path)
