"""Append-only corrections to reported values and adjudications of affected decisions."""
from __future__ import annotations

import argparse
import json
import math
from decimal import Decimal

try:
    from . import moves, study
    from .validate_plan import stored_float
except ImportError:
    import moves
    import study
    from validate_plan import stored_float


def check_number(value):
    study.require(value is None or type(value) is int or (type(value) is float and math.isfinite(value)),
                  "measurement must be a finite JSON number or null")
    return value


def number_argument(raw):
    try:
        return check_number(json.loads(raw, parse_float=stored_float))
    except (ValueError, RecursionError) as exc:
        raise argparse.ArgumentTypeError("expected a losslessly storable finite JSON number or null") from exc


def same_value(first, second):
    if first is None or second is None:
        return first is second
    return Decimal(str(first)) == Decimal(str(second))


def effective_evidence(trial):
    amendments = trial.get("amendments", [])
    if not amendments:
        return trial["evidence"]
    latest = {record["evidence_id"]: record["after"] for record in amendments}
    return [{**entry, "observed_value": latest.get(entry["id"], entry["observed_value"])} for entry in trial["evidence"]]


def mark_reviewed(trial):
    if trial.get("amendments"):
        trial["review_amendment_count"] = len(trial["amendments"])


def current_review(trial):
    reviews = trial.get("adjudications")
    if reviews:
        return {key: reviews[-1][key] for key in ("by", "decision", "reason")}
    return trial["review"]


def decision_cut(trial):
    reviews = trial.get("adjudications")
    return reviews[-1]["amendment_count"] if reviews else trial.get("review_amendment_count", 0)


def pending_reviews(state, round_key):
    pending = []
    visited = set()
    while round_key is not None:
        study.require(round_key not in visited, "round lineage contains a cycle")
        visited.add(round_key)
        rnd = study.round_for(state, round_key)
        for move, trial in rnd["trials"].items():
            count = len(trial.get("amendments", []))
            if trial["review"] and decision_cut(trial) < count:
                pending.append({"round": round_key, "move": move, "amendment_count": count})
        round_key = rnd["parent"]
    return pending


def descendants(state, round_key):
    children = {rnd["parent"]: key for key, rnd in state["rounds"].items()}
    result = []
    seen = {round_key}
    while round_key in children:
        round_key = children[round_key]
        study.require(round_key not in seen, "round lineage contains a cycle")
        seen.add(round_key)
        result.append(round_key)
    return result


def check_advance(trial, experiment, minimum, measured, latest):
    study.require(trial["stop"] is None and trial["start"] is not None
                  and measured >= minimum and moves.target_reached(experiment, latest),
                  "advance requires sufficient measurements, latest target met, and no stop")


def validate_lineage(trial, experiment=None, min_measurements=None, descendants=None):
    """Replay amendments and test each retained decision at its original evidence cut."""
    amendments = trial.get("amendments", [])
    reviews = trial.get("adjudications", [])
    study.require(isinstance(amendments, list) and isinstance(reviews, list), "invalid trial correction history")
    baseline_cut = study.integer(trial.get("review_amendment_count", 0), "review amendment count", 0, len(amendments))
    decisions = {}
    if trial["review"]:
        decisions[baseline_cut] = trial["review"]["decision"]
    else:
        study.require("review_amendment_count" not in trial and not reviews, "trial has no original review")
    previous = baseline_cut
    previous_descendants = []
    for review in reviews:
        study.fields(review, "amendment_count decision by reason reference affected_descendants", "adjudication")
        for key in ("by", "reason", "reference"):
            study.label(review[key], key)
        affected = review["affected_descendants"]
        study.require(isinstance(affected, list), "invalid affected descendant rounds")
        for key in affected:
            study.label(key, "descendant round")
        study.require(len(set(affected)) == len(affected), "duplicate affected descendant")
        study.require(affected[:len(previous_descendants)] == previous_descendants,
                      "adjudication lost an existing descendant round")
        previous_descendants = affected
        if descendants is not None:
            study.require(affected == descendants[:len(affected)], "invalid affected descendant lineage")
        study.require(review["decision"] in ("advance", "iterate", "retire"), "invalid adjudicated decision")
        cut = study.integer(review["amendment_count"], "adjudication amendment count", previous + 1, len(amendments))
        decisions[cut] = review["decision"]
        previous = cut

    values = {entry["id"]: entry["observed_value"] for entry in trial["evidence"]}
    latest_id = trial["evidence"][-1]["id"] if trial["evidence"] else None
    measured = sum(value is not None for value in values.values())
    for cut in range(len(amendments) + 1):
        if cut:
            amend = amendments[cut - 1]
            study.fields(amend, "evidence_id before after by reason reference", "amendment")
            for key in ("evidence_id", "by", "reason", "reference"):
                study.label(amend[key], key)
            entry_id = amend["evidence_id"]
            before, after = check_number(amend["before"]), check_number(amend["after"])
            study.require(entry_id in values and same_value(values[entry_id], before), "broken evidence correction chain")
            study.require(not same_value(before, after), "correction must change the reported value")
            measured += (after is not None) - (before is not None)
            values[entry_id] = after
        if experiment is not None and decisions.get(cut) == "advance":
            check_advance(trial, experiment, min_measurements, measured, values.get(latest_id))


def amend(trial, args):
    original = next((e for e in trial["evidence"] if e["id"] == args.evidence_id), None)
    study.require(original is not None, "unknown evidence ID in trial")
    before, after = check_number(args.expected_value), check_number(args.value)
    study.require(not same_value(before, after), "correction must change the reported value")
    record = {"evidence_id": args.evidence_id, "before": before, "after": after,
              **{key: study.label(getattr(args, key), key) for key in ("by", "reason", "reference")}}
    history = trial.get("amendments", [])
    value = original["observed_value"]
    retry = None
    for index, old in enumerate(history, start=1):
        if old["evidence_id"] == args.evidence_id:
            value = old["after"]
            if (all(old[key] == record[key] for key in ("by", "reason", "reference"))
                    and same_value(old["before"], before) and same_value(value, after)):
                retry = index
    if retry is not None:
        return {"amendment": retry, "effective_value": value}, False
    study.require(same_value(value, before), "expected value differs from current evidence")
    # Preserve the stored numeric spelling for audit even if the CLI used an equivalent literal.
    record["before"] = value
    trial.setdefault("amendments", []).append(record)
    return {"amendment": len(trial["amendments"]), "effective_value": after}, True


def adjudicate(state, rnd, trial, args):
    study.require(trial["review"] is not None, "adjudication requires a previous review")
    count = len(trial.get("amendments", []))
    if args.through is not None:
        study.require(args.through == count, "amendment count changed")
    fields = {key: study.label(getattr(args, key), key) for key in ("by", "reason", "reference")}
    fields["decision"] = args.decision
    latest = trial.get("adjudications", [])
    if latest and latest[-1]["amendment_count"] == count and all(latest[-1][k] == v for k, v in fields.items()):
        return latest[-1], False
    study.require(decision_cut(trial) < count, "no corrected evidence awaits adjudication")
    if args.decision == "advance":
        blockers = pending_reviews(state, args.round)
        study.require(not any(b["round"] != args.round for b in blockers),
                      "adjudicate the ancestor round first")
        plan = state["plans"][rnd["plan_sha256"]]
        experiment = moves.move_by_id(plan, args.move)["experiment"]
        entries = effective_evidence(trial)
        study.require_feasible_interval(study.first_interval_conflict(entries))
        check_advance(trial, experiment, rnd["design"]["min_measurements"],
                      sum(e["observed_value"] is not None for e in entries), entries[-1]["observed_value"])
    record = {**fields, "amendment_count": count, "affected_descendants": descendants(state, args.round)}
    trial.setdefault("adjudications", []).append(record)
    return record, True


def correct(state, args):
    rnd = study.round_for(state, args.round)
    trial = rnd["trials"].get(args.move)
    study.require(trial is not None, "unknown trial")
    if args.operation == "correct":
        receipt, changed = amend(trial, args)
    else:
        receipt, changed = adjudicate(state, rnd, trial, args)
    return {"round": args.round, "move": args.move, **receipt,
            "pending_adjudications": pending_reviews(state, args.round)}, changed


def register(subs):
    correction = subs.add_parser("correct", help="append a sourced correction to a checkpoint's observed value")
    adjudication = subs.add_parser("adjudicate", help="reconsider a reviewed trial using corrected evidence")
    for parser in (correction, adjudication):
        parser.add_argument("round")
        parser.add_argument("move")
        parser.add_argument("--by", required=True)
        parser.add_argument("--reason", required=True)
        parser.add_argument("--reference", required=True)
    correction.add_argument("evidence_id")
    correction.add_argument("--expected-value", required=True, type=number_argument)
    correction.add_argument("--value", required=True, type=number_argument)
    adjudication.add_argument("decision", choices=("advance", "iterate", "retire"))
    adjudication.add_argument("--through", type=int, help="require this exact count of amendments")
