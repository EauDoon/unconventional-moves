"""Evaluate an advance-specified practical change against every scheduled comparison hour."""
from __future__ import annotations

import hashlib
import re
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple

try:
    from . import moves, study, study_anchors, study_archive, study_checkpoints
except ImportError:
    import moves
    import study
    import study_anchors
    import study_archive
    import study_checkpoints


COMMANDS = ("effect-plan", "effect-report")
FORMAT = "unconventional-moves/effect-rule-v1"
REPORT = "unconventional-moves/effect-report-v1"


def minimum(raw):
    study.require(isinstance(raw, str) and len(raw) <= 1024 and
                  re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]{1,4})?", raw),
                  "minimum effect must be a positive decimal")
    value = Decimal(raw)
    study.require(value > 0, "minimum effect must be positive")
    return value


def check_baseline(base, schedule, schedule_sha):
    state = base["state"]
    study.require(not study.round_for(state, schedule["followup"])["frozen"],
                  "the followup round must still be unopened at rule authoring")
    report = study_checkpoints.matched(state, base["revision"], schedule, schedule_sha)
    ref, follow = report["reference"], report["followup"]
    study.require(ref["start"] and ref["decision"] and not ref["stop"],
                  "the reference trial must have started and been reviewed without a stop")
    study.require(not follow["pending_adjudications"], "adjudicate pending evidence before planning")
    differences = report["condition_differences"]
    if follow["trial_status"] == "unallocated":
        differences = [field for field in differences if field != "reserved_minutes"]
    study.require(not differences, "reference and followup have incompatible comparison conditions")
    duration = Decimal(str(ref["conditions"]["duration_hours"]))
    study.require(all(Decimal(h) < duration for h in schedule["at_hours"]),
                  "all decision clocks must precede the trial duration boundary")


def rule_plan(state, revision, args):
    schedule, schedule_sha = study_checkpoints.read_schedule(args.protocol, args.sha256)
    archive = study_archive.read_archive(args.baseline, args.baseline_sha256)
    same = study_anchors.compare_target(archive["state"], archive["revision"], state, revision)
    study.require(same["mode"] == "exact" and same["matches"], "baseline must equal the current study revision and state")
    check_baseline(archive, schedule, schedule_sha)
    minimum(args.minimum_effect)
    study.integer(args.required, "required successful hours", 1, len(schedule["at_hours"]))
    rule = {"format": FORMAT, "baseline_sha256": args.baseline_sha256.lower(), "schedule_sha256": schedule_sha,
            "baseline_revision": revision, "minimum_effect": args.minimum_effect, "required": args.required}
    raw = moves.canonical_json(rule) + "\n"
    moves.emit(raw, args.destination)
    return {**rule, "sha256": hashlib.sha256(raw.encode("ascii")).hexdigest()}


def first_interval_conflicts(report):
    """Keep trial timing warnings visible when summarizing a decision for reviewers."""
    return {side: report[side]["first_interval_conflict"] for side in ("reference", "followup")}


def conclusion(hits, unknown, required, planned, blockers):
    if blockers:
        return "blocked", None
    bounds = {"lower": hits, "upper": hits + unknown, "required": required, "planned": planned}
    if hits >= required:
        return "threshold_met", bounds
    if hits + unknown < required:
        return "threshold_unreachable", bounds
    return "unresolved", bounds


def apply_rule(rule, report):
    direction = report["reference"]["conditions"]["direction"]
    threshold = minimum(rule["minimum_effect"])
    blockers = list(report["condition_differences"])
    if report["followup"]["start"] is None:
        blockers.append("followup_not_started")
    if report["followup"]["pending_adjudications"]:
        blockers.append("pending_adjudications")
    for side in ("reference", "followup"):
        if report[side]["stop"]:
            blockers.append(side + "_stopped")
    rows = []
    hits = 0
    unknown = 0
    for row in report["checkpoints"]:
        delta = row["delta_exact"]
        gain = None
        classification = "unresolved"
        if delta is None:
            unknown += 1
        else:
            value = Decimal(delta)
            gain = value if direction == "increase" else value.copy_negate()
            if gain >= threshold:
                classification = "meets"
                hits += 1
            else:
                classification = "below"
        rows.append({**row, "improvement_exact": study_checkpoints.plain(gain) if gain is not None else None,
                     "classification": classification})
    status, bounds = conclusion(hits, unknown, rule["required"], len(rows), blockers)
    return {**report, "format": REPORT, "status": status, "bounds": bounds, "blockers": blockers,
            "direction": direction, "rule": rule, "checkpoints": rows,
            "scope": "Counts of planned elapsed hours conditional on current measurements. Each unpaired hour "
                     "could contribute zero or one to the sensitivity bound. These are neither independent trials "
                     "nor probabilities. An open trial may later stop. Receipts establish file contents, not "
                     "external registration time or identity. A human owns any subsequent decision."}


class RuleInputs(NamedTuple):
    rule: dict
    digest: str
    baseline: dict
    schedule: dict
    schedule_sha256: str


def read_rule_inputs(args, expected):
    rule, rule_sha = study_checkpoints.read_receipted_json(args.rule, expected, "effect rule")
    study.fields(rule, "format baseline_sha256 schedule_sha256 baseline_revision minimum_effect required", "effect rule")
    study.require(rule["format"] == FORMAT, "unsupported effect rule")
    base = study_archive.read_archive(args.baseline, rule["baseline_sha256"])
    study.integer(rule["baseline_revision"], "baseline revision", 1, study.MAX_REVISION)
    study.require(base["revision"] == rule["baseline_revision"], "baseline revision differs from effect rule")
    schedule, schedule_sha = study_checkpoints.read_schedule(args.schedule, rule["schedule_sha256"])
    study.integer(rule["required"], "required successful hours", 1, len(schedule["at_hours"]))
    check_baseline(base, schedule, schedule_sha)
    return RuleInputs(rule, rule_sha, base, schedule, schedule_sha)


def evaluate_at(state, revision, inputs):
    rule, rule_sha, base, schedule, schedule_sha = inputs
    retained = study_anchors.compare_target(base["state"], base["revision"], state, revision)
    if not retained["matches"]:
        raise ValueError("current study differs from baseline at " + retained["differences"][0]["path"])
    report = study_checkpoints.matched(state, revision, schedule, schedule_sha)
    return {**apply_rule(rule, report), "rule_sha256": rule_sha}


def rule_report(state, revision, args, *, rule_sha256=None):
    expected = args.sha256 if rule_sha256 is None else rule_sha256
    return evaluate_at(state, revision, read_rule_inputs(args, expected))


def run(state, revision, args):
    study_archive.validate_state(state, revision)
    return rule_plan(state, revision, args) if args.operation == "effect-plan" else rule_report(state, revision, args)


def register(subs):
    plan = subs.add_parser("effect-plan", help="declare a practical-effect rule on an unopened followup round")
    plan.add_argument("protocol", type=Path, help="existing exact-hour comparison plan")
    plan.add_argument("--sha256", required=True, help="comparison plan receipt")
    plan.add_argument("--baseline", type=Path, required=True, help="current study archive")
    plan.add_argument("--baseline-sha256", required=True)
    plan.add_argument("--minimum-effect", required=True, help="positive change in the declared favorable direction")
    plan.add_argument("--required", type=int, required=True, help="minimum number of planned hours meeting the effect")
    plan.add_argument("--output", dest="destination", type=Path, required=True)
    report = subs.add_parser("effect-report", help="bound the number of hours meeting a saved practical-effect rule")
    report.add_argument("rule", type=Path)
    report.add_argument("--sha256", required=True, help="effect rule receipt")
    report.add_argument("--schedule", type=Path, required=True)
    report.add_argument("--baseline", type=Path, required=True)
    report.add_argument("--output", type=Path)
