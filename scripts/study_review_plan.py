"""Plan additional source checks to support a definite decision with checked records alone."""
from __future__ import annotations

import hashlib
from pathlib import Path

try:
    from . import moves, study, study_checkpoints, study_effect, study_review_dispatch, study_review_join, study_source_stress
except ImportError:
    import moves
    import study
    import study_checkpoints
    import study_effect
    import study_review_dispatch
    import study_review_join
    import study_source_stress


COMMANDS = ("source-review-sheet", "source-review-plan", "source-review-join", *study_review_dispatch.COMMANDS)
SHEET = "unconventional-moves/source-review-sheet-v1"
REPORT = "unconventional-moves/source-review-plan-v1"


def validate_values(entry):
    study.integer(entry["effort"], "additional review effort", 1, 2**31 - 1)
    study.require(entry["status"] in ("available", "checked", "unavailable"), "invalid review status")
    if entry["reference"] is not None or entry["status"] == "checked":
        study.label(entry["reference"], "review reference")


def entries_for(document, binding, names):
    study.fields(document, "format revision state_sha256 rule_sha256 groups_sha256 entries", "source review sheet")
    study.require(moves.canonical_json({k: document[k] for k in binding}) == moves.canonical_json(binding),
                  "sheet belongs to another revision, study, rule or source map")
    entries = document["entries"]
    study.require(isinstance(entries, list) and len(entries) == len(names), "list every group exactly once")
    result = {}
    for index, entry in enumerate(entries, 1):
        try:
            study.fields(entry, "group effort status reference", "review entry")
            name = study.label(entry["group"], "group")
            study.require(name in names and name not in result, "unknown or duplicate group")
            validate_values(entry)
        except ValueError as exc:
            raise ValueError(f"entry {index}: {exc}") from exc
        result[name] = entry
    return result


def optimize(needs, required, prices, limit):
    """Minimize cost of the union of complete hour supports. Multiplicity counts hours."""
    def cost(groups):
        return sum(prices[g] for g in groups)

    def covered(groups):
        return sum(support <= groups for support in needs)

    patterns = sorted(set(needs), key=lambda s: (cost(s), sorted(s)))
    best = frozenset()
    while covered(best) < required:
        missing = [pattern - best for pattern in patterns if not pattern <= best]
        best |= min(missing, key=lambda s: (cost(s), sorted(s)))
    # Remove checks made unnecessary by later choices in this feasible proposal.
    for group in sorted(best, key=lambda g: (-prices[g], g)):
        if covered(best - {group}) >= required:
            best = best - {group}
    upper = cost(best)

    # Any supporting choice must pay at least the required-th cheapest individual
    # hour cost; those costs cannot be summed because groups may be shared.
    lower = sorted(cost(s) for s in needs)[required - 1]
    suffix = [frozenset() for _ in range(len(patterns) + 1)]
    for i in reversed(range(len(patterns))):
        suffix[i] = suffix[i + 1] | patterns[i]
    pending = [(0, frozenset(), 0, lower)]
    visited = 0
    while pending and visited < limit:
        index, chosen, spent, floor = pending.pop()
        visited += 1
        if floor >= upper or spent >= upper:
            continue
        if covered(chosen) >= required:
            best, upper = chosen, spent
            continue
        if index == len(patterns):
            continue
        reachable = chosen | suffix[index]
        remaining_costs = sorted(cost(s - chosen) for s in needs if s <= reachable)
        if len(remaining_costs) < required:
            continue
        floor = max(floor, spent + remaining_costs[required - 1])
        if floor >= upper:
            continue
        pattern = patterns[index]
        pending.append((index + 1, chosen, spent, floor))
        if not pattern <= chosen:
            added = cost(pattern - chosen)
            pending.append((index + 1, chosen | pattern, spent + added, max(floor, spent + added)))
    # Every positive-cost optimum is the union of the supports of its secured
    # hours. Unsearched branches keep their inherited valid lower bounds.
    lower = min([upper] + [node[3] for node in pending])
    return sorted(best), {"lower": lower, "upper": upper, "proven": lower == upper}, visited


def partial_plan(decisive, checked, prices, budget, limit):
    """Maximize supported hours, breaking ties by additional effort."""
    needs = [(hour, groups - checked) for hour, groups in decisive]

    def cost(groups):
        return sum(prices[g] for g in groups)

    # Paying for a group outside the union of supported hours cannot help.
    # Duplicates matter for coverage, but need only one search branch.
    patterns = sorted({s for _, s in needs if s and cost(s) <= budget},
                      key=lambda s: (cost(s), sorted(s)))
    best = patterns[0] if patterns else frozenset()
    hours = [hour for hour, s in needs if s <= best]
    spent = cost(best)
    pending = [(0, frozenset())] if patterns else []
    visited = 0
    while pending and visited < limit:
        index, groups = pending.pop()
        visited += 1
        amount = cost(groups)
        covered = [hour for hour, s in needs if s <= groups]
        if (len(covered), -amount) > (len(hours), -spent):
            best, hours, spent = groups, covered, amount
        if index == len(patterns):
            continue
        pending.append((index + 1, groups))
        larger = groups | patterns[index]
        if larger != groups and cost(larger) <= budget:
            pending.append((index + 1, larger))
    return {"review_groups": sorted(best), "effort": spent, "supporting_hours": hours,
            "proven": not pending, "search_nodes": visited}


def plan(report, rows, ledger, budget, limit):
    names = set(ledger)
    checked = {g for g in names if ledger[g]["status"] == "checked"}
    unavailable = {g for g in names if ledger[g]["status"] == "unavailable"}
    original = study_source_stress.scenario(report, rows, set())
    current = study_source_stress.scenario(report, rows, names - checked)
    possible = study_source_stress.scenario(report, rows, unavailable)
    answer = {"baseline": original, "checked_only": current, "all_available_checked": possible,
              "checked_groups": sorted(checked), "unavailable_groups": sorted(unavailable),
              "budget": budget, "budget_status": None, "cost": None, "review_groups": [],
              "after_recommended": None, "support_goal": None, "supporting_hours": [], "search_nodes": 0, "max_nodes": limit}
    status = original["status"]
    if status in ("blocked", "unresolved"):
        return {**answer, "status": "blocked" if status == "blocked" else "undecided"}
    required = report["rule"]["required"]
    classification = "meets"
    if status == "threshold_unreachable":
        required = len(rows) - required + 1
        classification = "below"
    answer["support_goal"] = {"classification": classification, "hours_needed": required}
    decisive = [(row["elapsed_hours"], frozenset(row["groups"])) for row in rows
                if row["classification"] == classification and unavailable.isdisjoint(row["groups"])]
    prices = {g: e["effort"] for g, e in ledger.items()}
    if possible["status"] != status:
        if budget is not None:
            answer["partial_plan"] = partial_plan(decisive, checked, prices, budget, limit)
        return {**answer, "status": "insufficient_available"}
    if current["status"] == status:
        selected, bounds, visited = [], {"lower": 0, "upper": 0, "proven": True}, 0
        outcome = "supported_now"
    else:
        needs = [support - checked for _, support in decisive]
        selected, bounds, visited = optimize(needs, required, prices, limit)
        outcome = "optimal" if bounds["proven"] else "bounded"
    prospective = checked.union(selected)
    if budget is not None:
        if bounds["upper"] <= budget:
            answer["budget_status"] = "within_budget"
        elif bounds["lower"] > budget:
            answer["budget_status"] = "over_budget"
            answer["partial_plan"] = partial_plan(decisive, checked, prices, budget, limit - visited)
        else:
            answer["budget_status"] = "undetermined"
    return {**answer, "status": outcome, "cost": bounds, "review_groups": selected, "search_nodes": visited,
            "after_recommended": study_source_stress.scenario(report, rows, names - prospective),
            "supporting_hours": [hour for hour, support in decisive if support <= prospective]}


def read_sheet(path, expected, binding, names):
    document, digest = study_checkpoints.read_receipted_json(path, expected, "source review sheet",
                                                             max_bytes=2 * study.MAX_STATE)
    return entries_for(document, binding, names), digest


def run(state, revision, args):
    report, rows, sources, binding = study_source_stress.source_context(state, revision, args)
    groups, map_hash = study_source_stress.read_groups(args, binding, sources)
    binding = {**binding, "format": SHEET, "groups_sha256": map_hash}
    names = set(groups.values())
    if args.operation == "source-review-sheet":
        entries = [{"group": g, "effort": 1, "status": "available", "reference": None} for g in sorted(names)]
        raw = moves.canonical_json({**binding, "entries": entries}) + "\n"
        moves.emit(raw, args.destination)
        return {"revision": revision, "sha256": hashlib.sha256(raw.encode("ascii")).hexdigest(),
                "groups_sha256": map_hash, "group_count": len(names)}
    # Timing belongs on coordinator reports, outside the sheet and proposal bindings.
    timing = study_effect.first_interval_conflicts(report)
    if args.operation in study_review_dispatch.COMMANDS:
        base, digest = read_sheet(args.base_sheet, args.base_sha256, binding, names)
        if args.operation == "source-review-dispatch":
            return study_review_dispatch.issue(args, binding, digest)
        if args.operation == "source-review-templates":
            document, dispatch_sha = study_review_dispatch.read_dispatch(args, binding, digest)
            return study_review_dispatch.template_receipt(document, dispatch_sha)
        receipt = study_review_dispatch.collect(args, binding, base, digest, entries_for, validate_values)
        return {**receipt, "first_interval_conflicts": timing}
    if args.operation == "source-review-join":
        sheets, digests = {}, {}
        for side in study_review_join.SIDES:
            try:
                sheets[side], digests[side] = read_sheet(
                    getattr(args, side + "_sheet"), getattr(args, side + "_sha256"), binding, names)
            except (OSError, ValueError) as exc:
                raise ValueError(f"{side} sheet: {exc}") from exc
        receipt = study_review_join.join(args, binding, sheets, digests)
        return {**receipt, "first_interval_conflicts": timing}
    ledger, sheet_hash = read_sheet(args.sheet, args.sheet_sha256, binding, names)
    limit = study.integer(args.max_nodes, "search node limit", 0, 100000)
    if args.budget is not None:
        study.integer(args.budget, "effort budget", 0, study.MAX_REVISION)
    study_source_stress.bind_rows(rows, groups)
    result = plan(report, rows, ledger, args.budget, limit)
    labels = {}
    for source, group in sorted(groups.items()):
        labels.setdefault(group, []).append(source)
    return {**binding, "format": REPORT, "sheet_sha256": sheet_hash, **result,
            "first_interval_conflicts": timing,
            "worklist": [{**ledger[g], "sources": labels[g]} for g in result["review_groups"]],
            "checked_references": {g: ledger[g]["reference"] for g in result["checked_groups"]},
            "scope": "Costs are additional reviewer-declared effort units. Only groups marked checked count toward "
                     "the current assessment. The worklist is conditional on checking the sources and accepting "
                     "their recorded values. No check is executed and no study evidence is changed."}


def register(subs):
    sheet = subs.add_parser("source-review-sheet", help="prepare a source availability and review effort sheet")
    sheet.add_argument("--output", dest="destination", type=Path, required=True)
    planner = subs.add_parser("source-review-plan", help="find additional source checks sufficient to support the rule")
    planner.add_argument("--sheet", type=Path, required=True)
    planner.add_argument("--sheet-sha256", required=True)
    planner.add_argument("--budget", type=int, help="available additional effort in the sheet's units")
    planner.add_argument("--max-nodes", type=int, default=10000, help="branch search limit (0 to 100000)")
    planner.add_argument("--output", type=Path)
    join = study_review_join.register(subs)
    for parser in (sheet, planner, join, *study_review_dispatch.register(subs)):
        parser.add_argument("rule", type=Path)
        parser.add_argument("--sha256", required=True, help="effect rule receipt")
        parser.add_argument("--schedule", type=Path, required=True)
        parser.add_argument("--baseline", type=Path, required=True)
        parser.add_argument("--groups", type=Path, required=True)
        parser.add_argument("--groups-sha256", required=True)
