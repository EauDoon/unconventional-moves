"""Enumerate bounded experiment combinations without changing the selected move."""
from __future__ import annotations

from collections import Counter
from itertools import combinations
import unicodedata


def normalized(label):
    return " ".join(unicodedata.normalize("NFKC", label).casefold().split())


def _rules(raw, ids):
    if not isinstance(raw, dict):
        raise ValueError("portfolio rules must be an object")
    allowed = {"max_minutes", "min_moves", "max_moves", "min_mechanisms", "exposure",
               "max_finish_hours", "required", "excluded", "incompatible"}
    if raw.keys() - allowed:
        raise ValueError("unrecognized portfolio rule")
    def integer(key, default, low, high):
        value = raw.get(key, default)
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"{key} must be an integer from {low} to {high}")
        return value
    def checked_ids(key):
        values = raw.get(key, [])
        if (not isinstance(values, list) or len(values)>len(ids)
                or any(type(v) is not str or v not in ids for v in values)
                or len(set(values)) != len(values)):
            raise ValueError(f"{key} must contain unique, known move IDs")
        return sorted(values)
    minimum = integer("min_moves", 1, 1, len(ids))
    incompatible = raw.get("incompatible", [])
    if not isinstance(incompatible, list) or len(incompatible) > len(ids)*(len(ids)-1)//2:
        raise ValueError("incompatible must be a list of unique pairs")
    pairs = set()
    for pair in incompatible:
        if (not isinstance(pair, list) or len(pair) != 2 or
                any(type(v) is not str or v not in ids for v in pair) or pair[0] == pair[1]):
            raise ValueError("incompatible pairs must name two different known IDs")
        key = tuple(sorted(pair))
        if key in pairs:
            raise ValueError("duplicate incompatible pair")
        pairs.add(key)
    exposure = raw.get("exposure", "self_only")
    if exposure not in ("self_only","consenting_participants"):
        raise ValueError("exposure must be self_only or consenting_participants")
    required, excluded = checked_ids("required"), checked_ids("excluded")
    if set(required) & set(excluded):
        raise ValueError("the same move is both required and excluded")
    return {"max_minutes": integer("max_minutes", None, 0, 7*2880),
            "min_moves": minimum, "max_moves": integer("max_moves",len(ids),minimum,len(ids)),
            "min_mechanisms": integer("min_mechanisms",1,1,len(ids)), "exposure": exposure,
            "max_finish_hours": integer("max_finish_hours",96,1,96),
            "required": required, "excluded": excluded, "incompatible": [list(p) for p in sorted(pairs)]}


def analyze_portfolio(plan, raw_rules):
    if plan.get("contract_version") != "unconventional-moves/v0.2":
        raise ValueError("portfolio requires a v0.2 plan with declared experiment bounds")
    moves = sorted(plan["moves"], key=lambda m:m["id"])
    rules = _rules(raw_rules, {m["id"] for m in moves})
    feasible, nonbudget_candidates, exclusions = [], [], Counter()
    for count in range(1,len(moves)+1):
        for subset in combinations(moves, count):
            ids = [m["id"] for m in subset]
            exp = [m["experiment"] for m in subset]
            effort = sum(e["max_minutes"] for e in exp)
            breadth = len({normalized(m["mechanism"]) for m in subset})
            horizon = max(e["start_within_hours"]+e["duration_hours"] for e in exp)
            flags = []
            if not rules["min_moves"] <= count <= rules["max_moves"]: flags.append("move_count")
            if breadth < rules["min_mechanisms"]: flags.append("mechanism_floor")
            if not set(rules["required"]) <= set(ids): flags.append("required_missing")
            if set(rules["excluded"]) & set(ids): flags.append("excluded_present")
            if any(a in ids and b in ids for a,b in rules["incompatible"]): flags.append("incompatible_pair")
            if horizon > rules["max_finish_hours"]: flags.append("individual_finish_bound")
            if rules["exposure"] == "self_only" and any(e["exposure"] != "self_only" for e in exp):
                flags.append("participant_exposure")
            row = {"ids":ids, "move_count":count, "distinct_mechanisms":breadth,
                   "active_minutes_ceiling":effort, "latest_individual_finish_hours":horizon,
                   "includes_selected":plan["selected_move_id"] in ids}
            if not flags: nonbudget_candidates.append(row)
            if effort > rules["max_minutes"]: flags.append("effort_budget")
            if flags: exclusions.update(flags)
            else: feasible.append({**row,"unused_minutes":rules["max_minutes"]-effort})

    # All non-dominated ties survive. No utility weights or estimated effectiveness.
    def dominates(a,b):
        return (a["distinct_mechanisms"] >= b["distinct_mechanisms"]
                and a["active_minutes_ceiling"] <= b["active_minutes_ceiling"]
                and (a["distinct_mechanisms"] > b["distinct_mechanisms"]
                     or a["active_minutes_ceiling"] < b["active_minutes_ceiling"]))
    frontier = [r["ids"] for r in feasible if not any(dominates(s,r) for s in feasible)]
    breakpoints = []
    for breadth in sorted({r["distinct_mechanisms"] for r in nonbudget_candidates}):
        options = [r for r in nonbudget_candidates if r["distinct_mechanisms"] >= breadth]
        minimum = min(r["active_minutes_ceiling"] for r in options)
        breakpoints.append({"at_least_mechanisms":breadth,"minimum_minutes":minimum,
                            "additional_minutes_needed":max(0,minimum-rules["max_minutes"]),
                            "witnesses":[r["ids"] for r in options if r["active_minutes_ceiling"]==minimum]})
    return {"format":"unconventional-moves.portfolio/v1", "rules":rules,
            "examined":2**len(moves)-1,"feasible_count":len(feasible),
            "feasible":feasible,"frontier":frontier,"budget_breakpoints":breakpoints,
            "exclusion_counts":dict(sorted(exclusions.items())),
            "limitation":"Alternative planning sets, not a schedule or instructions to run more than the selected move. "
            "Effort sums declared ceilings. Individual finish bounds do not model interference or shared calendars. "
            "Exclusion counts overlap. Labels do not establish independent mechanisms, evidence, consent, or safety."}
