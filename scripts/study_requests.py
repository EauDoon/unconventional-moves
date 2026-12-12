"""Request existing source records without revealing the desired effect, then import a return."""
from __future__ import annotations

import hashlib
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

try:
    from . import moves, study, study_archive, study_checkpoints, study_corrections, study_effect
    from .validate_plan import load_plan_json, read_regular_bytes
except ImportError:
    import moves
    import study
    import study_archive
    import study_checkpoints
    import study_corrections
    import study_effect
    from validate_plan import load_plan_json, read_regular_bytes


FORMAT = "unconventional-moves/source-requests-v1"


def retrieval_path(needed, requests):
    possible = needed <= len(requests)
    prefix = requests[:needed] if possible else []
    return {"possible": possible, "hours_needed": needed,
            "minimum_records": sum(len(row["records"]) for row in prefix) if possible else None,
            "elapsed_hours": [row["elapsed_hours"] for row in prefix]}


def reviewer_decision(report):
    return {"status": report["status"], "bounds": report["bounds"], "blockers": report["blockers"],
            "first_interval_conflicts": {side: report[side]["first_interval_conflict"]
                                         for side in ("reference", "followup")}}


def packet_from_inputs(state, revision, inputs):
    study_archive.validate_state(state, revision)
    report = study_effect.evaluate_at(state, revision, inputs)
    requests = []
    unavailable = []
    paths = None
    bounds = report["bounds"]
    if report["status"] == "unresolved":
        for row in report["checkpoints"]:
            if row["classification"] != "unresolved":
                continue
            hour = row["elapsed_hours"]
            statuses = {side: row[side]["status"] for side in ("reference", "followup")}
            if any(status not in ("measured", "unmeasured") for status in statuses.values()):
                unavailable.append({"elapsed_hours": hour, **statuses})
                continue
            records = []
            for side, status in statuses.items():
                if status == "unmeasured":
                    reading = row[side]["readings"][0]
                    records.append({"round": report[side]["round"], "move": report["move"],
                                    "evidence_id": reading["id"], "source": reading["source"]})
            requests.append({"elapsed_hours": hour, "records": records})
        requests.sort(key=lambda row: (len(row["records"]), Decimal(row["elapsed_hours"])))
        paths = {"meet": retrieval_path(bounds["required"] - bounds["lower"], requests),
                 "exclude": retrieval_path(bounds["upper"] - bounds["required"] + 1, requests)}
    available_hours = len(requests)
    if paths and not any(path["possible"] for path in paths.values()):
        requests = []
    packet = {"format": FORMAT, "revision": revision, "state_sha256": moves.plan_digest(state),
              "rule_sha256": report["rule_sha256"], "requests": requests}
    receipt = {"revision": revision, **reviewer_decision(report),
               "paths": paths, "recoverable_hours": available_hours, "unrecoverable": unavailable}
    return packet, receipt


def build_packet(state, revision, args, rule_hash):
    return packet_from_inputs(state, revision, study_effect.read_rule_inputs(args, rule_hash))


def queue(state, revision, args):
    packet, receipt = build_packet(state, revision, args, args.sha256)
    raw = moves.canonical_json(packet) + "\n"
    moves.emit(raw, args.destination)
    return {**receipt, "sha256": hashlib.sha256(raw.encode("ascii")).hexdigest()}


def replay_returns(state, revision, args):
    packet, digest = study_checkpoints.read_receipted_json(args.packet, args.sha256, "request packet",
                                                           max_bytes=study.MAX_STATE)
    study.require(isinstance(packet, dict) and packet.get("format") == FORMAT, "unsupported request packet")
    study.require(type(packet.get("revision")) is int and packet["revision"] == revision,
                  "stale packet: reopen the current study and request again")
    inputs = study_effect.read_rule_inputs(args, packet.get("rule_sha256"))
    expected, prior = packet_from_inputs(state, revision, inputs)
    study.require(moves.canonical_json(packet) == moves.canonical_json(expected),
                  "packet does not match the verified rule and current study")
    requested = {(cell["round"], cell["move"], cell["evidence_id"])
                 for row in expected["requests"] for cell in row["records"]}
    raw = read_regular_bytes(args.records, study.MAX_STATE)
    document = load_plan_json(raw.decode("utf-8"), max_bytes=study.MAX_STATE, exact_numbers=True)
    study.fields(document, "packet_sha256 returns", "source returns")
    study.require(document["packet_sha256"] == digest, "returns belong to a different request packet")
    entries = document["returns"]
    study.require(isinstance(entries, list) and 0 < len(entries) <= len(requested), "invalid number of returned records")
    touched = {}
    for entry in entries:
        study.fields(entry, "round move evidence_id value by reason reference", "returned record")
        key = tuple(study.label(entry[field], field) for field in ("round", "move", "evidence_id"))
        study.require(key in requested and key not in touched, "unrequested or duplicate returned record")
        value = study_corrections.check_number(entry["value"])
        study.require(value is not None, "a return needs an actual numeric reading from the source")
        args_for_record = SimpleNamespace(evidence_id=key[2], expected_value=None, value=value,
                                          by=entry["by"], reason=entry["reason"], reference=entry["reference"])
        trial = state["rounds"][key[0]]["trials"][key[1]]
        result, changed = study_corrections.amend(trial, args_for_record)
        study.require(changed, "this correction already appears in the history; review its subsequent amendments")
        touched[key] = result["amendment"]
    # The caller writes the study once in the same SQLite transaction. Advance
    # the revision by the number of recorded amendments for archive replay.
    receipt = {"packet_sha256": digest, "returns_sha256": hashlib.sha256(raw).hexdigest(), "applied": len(touched)}
    return receipt, touched, prior, inputs


def apply_returns(state, revision, args):
    receipt, touched, _, _ = replay_returns(state, revision, args)
    return receipt, len(touched)


def register(subs):
    queue_parser = subs.add_parser("evidence-queue", help="prepare blinded requests for missing values on existing source cards")
    queue_parser.add_argument("rule", type=Path)
    queue_parser.add_argument("--output", dest="destination", type=Path, required=True)
    back = subs.add_parser("evidence-return", help="record an atomic return of sourced readings for a current packet")
    back.add_argument("packet", type=Path)
    back.add_argument("--rule", type=Path, required=True)
    back.add_argument("--records", type=Path, required=True)
    for parser in (queue_parser, back):
        parser.add_argument("--sha256", required=True, help="receipt for the positional file")
        parser.add_argument("--schedule", type=Path, required=True)
        parser.add_argument("--baseline", type=Path, required=True)
