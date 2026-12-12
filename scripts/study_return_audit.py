"""Replay one externally receipted source return and trace its readings through a later study."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace

try:
    from . import moves, study, study_anchors, study_archive, study_checkpoints, study_corrections, study_effect, study_requests
except ImportError:
    import moves
    import study
    import study_anchors
    import study_archive
    import study_checkpoints
    import study_corrections
    import study_effect
    import study_requests


FORMAT = "unconventional-moves/return-audit-v1"
SCOPE = ("This audit checks whether the supplied bytes reproduce the amendments retained by the target study. "
         "The files do not authenticate a reader, establish an external time, or distinguish an "
         "identical history produced by another route. Later changes are reported from the target study.")


def trace_readings(state, positions):
    """Positions are one-based amendment ordinals from replay of this batch."""
    trials = defaultdict(dict)
    for (rnd, move, card), position in positions.items():
        trials[(rnd, move)][card] = position
    rows = {}
    for (rnd, move), cards in trials.items():
        trial = state["rounds"][rnd]["trials"][move]
        observations = {entry["id"]: entry for entry in trial["evidence"] if entry["id"] in cards}
        trails = defaultdict(list)
        for ordinal, change in enumerate(trial["amendments"], start=1):
            card = change["evidence_id"]
            if card in cards and ordinal >= cards[card]:
                trails[card].append({"ordinal": ordinal, **change})
        for card, trail in trails.items():
            imported = trail[0]
            later = trail[1:]
            value = trail[-1]["after"]
            disposition = "retained"
            if later:
                disposition = "restored_value" if study_corrections.same_value(value, imported["after"]) else "superseded"
            observation = observations[card]
            rows[(rnd, move, card)] = {"round": rnd, "move": move, "evidence_id": card,
                                       "elapsed_hours": observation["elapsed_hours"], "source": observation["source"],
                                       "original_value": observation["observed_value"], "imported_amendment": imported,
                                       "returned_value": imported["after"], "current_value": value,
                                       "later_amendments": later, "later_amendment_count": len(later),
                                       "disposition": disposition}
    return [rows[key] for key in positions]


def audit(state, revision, args):
    report = {"format": FORMAT, "verified": False, "target_revision": revision, "scope": SCOPE}
    stage = "target_invalid"
    try:
        study_archive.validate_state(state, revision)
        stage = "import_receipt_rejected"
        receipt, digest = study_checkpoints.read_receipted_json(args.receipt, args.receipt_sha256, "import receipt")
        study.fields(receipt, "revision applied packet_sha256 returns_sha256", "import receipt")
        import_revision = study.integer(receipt["revision"], "import revision", 1, study.MAX_REVISION)
        study.integer(receipt["applied"], "applied count", 1, 200)
        report.update(receipt_sha256=digest, import_revision=import_revision)
        stage = "before_archive_rejected"
        before = study_archive.read_archive(args.before, args.before_sha256)
        report["before_revision"] = before["revision"]
        report["before_sha256"] = args.before_sha256.lower()
        stage = "return_replay_rejected"
        replay_args = SimpleNamespace(packet=args.packet, sha256=receipt["packet_sha256"], records=args.records,
                                      rule=args.rule, schedule=args.schedule, baseline=args.baseline)
        # read_archive creates a detached copy. Replaying into it does not write any file.
        historical = before["state"]
        applied, positions, prior, inputs = study_requests.replay_returns(historical, before["revision"], replay_args)
        replayed_revision = study.integer(before["revision"] + len(positions), "replayed revision", 1, study.MAX_REVISION)
        study_archive.validate_state(historical, replayed_revision)
        stage = "receipt_mismatch"
        study.require(moves.canonical_json(receipt) == moves.canonical_json({"revision": replayed_revision, **applied}),
                      "replay differs from the supplied import receipt")
        stage = "history_mismatch"
        comparison = study_anchors.compare_target(historical, replayed_revision, state, revision)
        report.update(mode=comparison["mode"], differences=comparison["differences"], truncated=comparison["truncated"])
        if not comparison["matches"]:
            return {**report, "status": stage}
        stage = "decision_replay_rejected"
        then = study_requests.reviewer_decision(study_effect.evaluate_at(historical, import_revision, inputs))
        now = then if revision == import_revision else study_requests.reviewer_decision(
            study_effect.evaluate_at(state, revision, inputs))
        before_decision = {key: prior[key] for key in then}
        report.update(records=trace_readings(state, positions), before=before_decision, at_import=then, current=now,
                      inputs={**applied, "rule_sha256": inputs.digest, "schedule_sha256": inputs.schedule_sha256,
                              "baseline_sha256": inputs.rule["baseline_sha256"]})
    except (OSError, UnicodeError, ValueError, TypeError, KeyError, RecursionError, OverflowError) as exc:
        return {**report, "status": stage, "message": str(exc)}
    return {**report, "status": "verified", "verified": True}


def register(subs):
    parser = subs.add_parser("audit-return", help="replay a retained source-return receipt and trace later amendments")
    parser.add_argument("before", type=Path, help="study archive immediately before the return")
    parser.add_argument("packet", type=Path)
    parser.add_argument("records", type=Path, help="original reader return file")
    parser.add_argument("--before-sha256", required=True)
    parser.add_argument("--receipt", type=Path, required=True, help="saved evidence-return output")
    parser.add_argument("--receipt-sha256", required=True)
    parser.add_argument("--rule", type=Path, required=True)
    parser.add_argument("--schedule", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--output", type=Path)
