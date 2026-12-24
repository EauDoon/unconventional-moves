"""Enumerate bounded experiment combinations without changing the selected move."""
from __future__ import annotations

from collections import Counter
from itertools import combinations
import unicodedata


def normalized(label):
    return " ".join(unicodedata.normalize("NFKC", label).casefold().split())


def _inclusion_rules(raw, ids):
    """Normalize coverage groups, preserving the direction of implications."""
    result = {}
    for field in ("at_least_one_of", "requires", "serial_before"):
        if field not in raw:
            continue
        entries = raw[field]
        directed = field != "at_least_one_of"
        limit = len(ids) * (len(ids) - 1) if directed else 2**len(ids) - len(ids) - 1
        if not isinstance(entries, list) or len(entries) > limit:
            raise ValueError(f"{field} must be a list of unique entries")
        seen = set()
        for index, entry in enumerate(entries, 1):
            if (not isinstance(entry, list) or not 2 <= len(entry) <= len(ids)
                    or (directed and len(entry) != 2)
                    or any(type(v) is not str or v not in ids for v in entry)
                    or len(set(entry)) != len(entry)):
                size = "two" if directed else "at least two"
                raise ValueError(f"{field} entry {index} must name {size} distinct known IDs")
            key = tuple(entry if directed else sorted(entry))
            if key in seen:
                raise ValueError(f"duplicate {field} entry {index}")
            seen.add(key)
        result[field] = [list(group) for group in sorted(seen)]
    return result


def _minute_pools(pools, ids):
    if not isinstance(pools, list) or len(pools) >= 2 ** len(ids):
        raise ValueError("minute_pools must list unique move groups")
    seen = set()
    result = []
    for index, pool in enumerate(pools, 1):
        if not isinstance(pool, dict) or set(pool) != {"ids", "max_minutes"}:
            raise ValueError(f"minute pool {index} requires ids and max_minutes")
        members, limit = pool["ids"], pool["max_minutes"]
        if (not isinstance(members, list) or not 1 <= len(members) <= len(ids)
                or any(not isinstance(k, str) or k not in ids for k in members)
                or len(set(members)) != len(members)):
            raise ValueError(f"minute pool {index} needs distinct known move IDs")
        key = tuple(sorted(members))
        if key in seen:
            raise ValueError(f"duplicate minute pool {index}")
        if type(limit) is not int or not 0 <= limit <= 7 * 2880:
            raise ValueError(f"invalid minute limit for pool {index}")
        seen.add(key)
        result.append({"ids": list(key), "max_minutes": limit})
    return result


def _coverage_rules(raw, ids):
    result = {}
    for key in ("group_limits", "distinct_representatives"):
        if key not in raw:
            continue
        groups = raw[key]
        distinct = key == "distinct_representatives"
        limit = len(ids) if distinct else 2 ** len(ids) - 1
        if not isinstance(groups, list) or len(groups) > limit:
            raise ValueError(f"{key} must list at most {limit} groups")
        seen = set()
        result[key] = []
        for i, group in enumerate(groups, 1):
            if not distinct and (not isinstance(group, dict) or
                                 group.keys() - {"ids", "min_moves", "max_moves"} or
                                 not ({"min_moves", "max_moves"} & group.keys())):
                raise ValueError(f"group_limits entry {i} needs ids and a count limit")
            members = group if distinct else group.get("ids")
            if (not isinstance(members, list) or not members or len(members) > len(ids)
                    or any(type(k) is not str or k not in ids for k in members)
                    or len(set(members)) != len(members)):
                raise ValueError(f"{key} group {i} needs distinct known IDs")
            ordered = tuple(sorted(members))
            if ordered in seen:
                raise ValueError(f"duplicate {key} group {i}")
            seen.add(ordered)
            if distinct:
                result[key].append(list(ordered))
            else:
                low, high = group.get("min_moves", 0), group.get("max_moves", len(members))
                if type(low) is not int or type(high) is not int or not 0 <= low <= high <= len(members):
                    raise ValueError(f"group_limits entry {i} has invalid count limits")
                result[key].append({"ids": list(ordered), "min_moves": low, "max_moves": high})
    return result


def _representatives(groups, ids, assigned=()):
    """Find one distinct assignment in input group order, backtracking on conflicts."""
    if len(assigned) == len(groups):
        return list(assigned)
    if len(groups) <= len(ids):
        for move in groups[len(assigned)]:
            if move in ids and move not in assigned:
                found = _representatives(groups, ids, assigned + (move,))
                if found is not None:
                    return found
    return None


def _workload_rules(raw, ceilings):
    """A team uses part of trial effort. Setup is extra work outside the trials."""
    result = {}
    for key in ("team_workloads", "shared_setup"):
        if key not in raw:
            continue
        entries = raw[key]
        if not isinstance(entries, list) or len(entries) >= 2 ** len(ceilings):
            raise ValueError(f"{key} needs a bounded list of assignments")
        result[key] = []
        seen = set()
        for i, entry in enumerate(entries, 1):
            team = key == "team_workloads"
            fields = {"minutes", "max_minutes"} if team else {"ids", "minutes"}
            if not isinstance(entry, dict) or set(entry) != fields:
                raise ValueError(f"invalid {key} entry {i}")
            if team:
                charges, limit = entry["minutes"], entry["max_minutes"]
                if (not isinstance(charges, dict) or not charges
                        or any(k not in ceilings or type(v) is not int or not 1 <= v <= ceilings[k]
                               for k, v in charges.items())
                        or type(limit) is not int or not 0 <= limit <= 7 * 2880):
                    raise ValueError(f"invalid assigned minutes or limit for team {i}")
                identity = tuple(sorted(charges.items()))
                item = {"minutes": dict(identity), "max_minutes": limit}
            else:
                ids, minutes = entry["ids"], entry["minutes"]
                if (not isinstance(ids, list) or not ids or len(ids) > len(ceilings)
                        or any(type(k) is not str or k not in ceilings for k in ids)
                        or len(set(ids)) != len(ids) or type(minutes) is not int or not 1 <= minutes <= 2880):
                    raise ValueError(f"invalid shared setup {i}")
                identity = tuple(sorted(ids))
                item = {"ids": list(identity), "minutes": minutes}
            if identity in seen:
                raise ValueError(f"duplicate {key} entry {i}")
            seen.add(identity)
            result[key].append(item)
    return result


def _rules(raw, ceilings):
    ids = set(ceilings)
    if not isinstance(raw, dict):
        raise ValueError("portfolio rules must be an object")
    allowed = {"max_minutes", "min_moves", "max_moves", "min_mechanisms", "exposure",
               "max_finish_hours", "required", "excluded", "incompatible",
               "at_least_one_of", "requires", "max_participant_moves", "minute_pools",
               "group_limits", "distinct_representatives", "team_workloads", "shared_setup",
               "available_after_hours", "serial", "serial_gap_hours", "serial_before"}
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
    extra = _inclusion_rules(raw, ids)
    if "available_after_hours" in raw:
        extra["available_after_hours"] = integer("available_after_hours", 0, 0, 48)
    if "serial" in raw:
        if type(raw["serial"]) is not bool:
            raise ValueError("serial must be a boolean")
        extra["serial"] = raw["serial"]
    if ("serial_gap_hours" in raw or "serial_before" in raw) and not extra.get("serial"):
        raise ValueError("serial_gap_hours and serial_before require serial to be true")
    if "serial_gap_hours" in raw:
        extra["serial_gap_hours"] = integer("serial_gap_hours", 0, 0, 48)
    extra.update(_coverage_rules(raw, ids))
    extra.update(_workload_rules(raw, ceilings))
    setup_bound = sum(item["minutes"] for item in extra.get("shared_setup", []))
    if "minute_pools" in raw:
        extra["minute_pools"] = _minute_pools(raw["minute_pools"], ids)
    if "max_participant_moves" in raw:
        extra["max_participant_moves"] = integer("max_participant_moves", 0, 0, len(ids))
    return {**extra, "max_minutes": integer("max_minutes", None, 0, 7 * 2880 + setup_bound),
            "min_moves": minimum, "max_moves": integer("max_moves",len(ids),minimum,len(ids)),
            "min_mechanisms": integer("min_mechanisms",1,1,len(ids)), "exposure": exposure,
            "max_finish_hours": integer("max_finish_hours",96,1,96),
            "required": required, "excluded": excluded, "incompatible": [list(p) for p in sorted(pairs)]}


def _alternative_diagnostics(feasible, move_ids, selected):
    """Describe feasible-set structure without relaxing a constraint or picking a winner."""
    memberships = [set(row["ids"]) for row in feasible]
    participation = [
        {"move_id": move_id, "feasible_sets": sum(move_id in ids for ids in memberships)}
        for move_id in move_ids
    ]
    pair_counts = [
        {"pair": [left, right], "feasible_sets": sum({left, right} <= ids for ids in memberships)}
        for left, right in combinations(move_ids, 2)
    ]
    # An inclusion-minimal feasible set has no proper feasible subset.
    minimal = [row["ids"] for row, ids in zip(feasible, memberships)
               if not any(other < ids for other in memberships)]
    mandatory = sorted(set.intersection(*memberships)) if memberships else []
    # Keep both witnesses and slack changes for directly interchangeable single moves.
    swaps = []
    for i, left in enumerate(memberships):
        for j in range(i + 1, len(memberships)):
            right = memberships[j]
            if len(left) == len(right) and len(left ^ right) == 2:
                swaps.append({"from_ids": feasible[i]["ids"], "to_ids": feasible[j]["ids"],
                              "replace": next(iter(left - right)), "with": next(iter(right - left)),
                              "minute_delta": feasible[j]["active_minutes_ceiling"] - feasible[i]["active_minutes_ceiling"]})
    # Compare at a matched breadth target so lower effort cannot mean silently dropping a mechanism.
    selection = []
    for breadth in sorted({r["distinct_mechanisms"] for r in feasible}):
        item = {"at_least_mechanisms": breadth}
        for flag, label in ((True, "with_selected"), (False, "without_selected")):
            candidates = [r for r in feasible if (selected in r["ids"]) == flag and r["distinct_mechanisms"] >= breadth]
            cost = min((r["active_minutes_ceiling"] for r in candidates), default=None)
            item[label] = {"minimum_minutes": cost,
                           "witnesses": [r["ids"] for r in candidates if r["active_minutes_ceiling"] == cost]}
        selection.append(item)
    return {"participation": participation, "pair_coexistence": pair_counts,
            "minimal_blocking_losses": _minimal_hitting_sets(memberships),
            "mandatory_among_feasible": mandatory, "inclusion_minimal_sets": minimal,
            "one_move_swaps": swaps, "selection_comparison": selection}


def _time_tradeoffs(candidates, rules):
    """Find minimal increases to the two time limits, keeping every other rule."""
    witnesses = {}
    for row in candidates:
        hours = max(0, row["latest_individual_finish_hours"] - rules["max_finish_hours"])
        minutes = max(0, row["active_minutes_ceiling"] - rules["max_minutes"])
        witnesses.setdefault((hours, minutes), []).append(row["ids"])

    # In deadline order, keep a change only if it saves more active time
    # than every earlier option. Equal changes share all their witnesses.
    tradeoffs = []
    best_minutes = None
    for hours, minutes in sorted(witnesses):
        if best_minutes is None or minutes < best_minutes:
            tradeoffs.append({"additional_finish_hours_needed": hours,
                              "additional_minutes_needed": minutes,
                              "witnesses": witnesses[hours, minutes]})
            best_minutes = minutes
    return tradeoffs


def _minimal_hitting_sets(groups):
    """Smallest by inclusion, touching every group. The input is bounded by plan size or rule count."""
    if not groups or not all(groups):
        return []
    fields = sorted(set().union(*groups))
    conflicts = []
    for size in range(1, len(fields) + 1):
        for group in combinations(fields, size):
            if any(set(found).issubset(group) for found in conflicts):
                continue
            if all(not members.isdisjoint(group) for members in groups):
                conflicts.append(list(group))
    return conflicts


def _draft_ids(draft, moves):
    if (not isinstance(draft, list) or not draft or not all(isinstance(item, str) for item in draft)
            or len(set(draft)) != len(draft) or not set(draft) <= {move["id"] for move in moves}):
        raise ValueError("draft must contain unique, known move IDs")
    return sorted(draft)


def _draft_review(draft, feasible, violations):
    """Find all nearest feasible sets, charging one edit per addition or removal."""
    proposed = set(draft)
    distance = min((len(proposed.symmetric_difference(row["ids"])) for row in feasible), default=None)
    alternatives = []
    for row in feasible:
        ids = set(row["ids"])
        if len(proposed ^ ids) == distance:
            alternatives.append({"ids": row["ids"], "remove": sorted(proposed - ids),
                                 "add": sorted(ids - proposed), "unused_minutes": row["unused_minutes"]})
    return {"ids": draft, "minimum_edits": distance, "alternatives": alternatives, "violations": violations}


def _restorations(feasible, lost):
    """Group witnesses by the lost moves they need, omitting redundant restorations."""
    choices = {}
    for row in feasible:
        missing = tuple(sorted(lost.intersection(row["ids"])))
        choices.setdefault(missing, []).append(row["ids"])
    return [{"restore": list(group), "witnesses": choices[group]}
            for group in sorted(choices, key=lambda keys: (len(keys), keys))
            if group and not any(set(other) < set(group) for other in choices)]


def _combined_tradeoffs(candidates, lost, rules):
    """Keep mixed remedies only when no simpler option covers the same losses and limits."""
    groups = {}
    for row in candidates:
        restore = tuple(key for key in row["ids"] if key in lost)
        hours = max(0, row["latest_individual_finish_hours"] - rules["max_finish_hours"])
        minutes = max(0, row["active_minutes_ceiling"] - rules["max_minutes"])
        groups.setdefault((restore, hours, minutes), []).append(row["ids"])

    result = []
    for key in sorted(groups, key=lambda item: (len(item[0]), *item)):
        restore, hours, minutes = key
        if not restore or not (hours or minutes):
            continue  # Single remedies already have their own lists, but can dominate mixed ones.
        if any(other != key and set(other[0]).issubset(restore)
               and other[1] <= hours and other[2] <= minutes for other in groups):
            continue
        result.append({"restore": list(restore), "additional_finish_hours_needed": hours,
                       "additional_minutes_needed": minutes, "witnesses": groups[key]})
    return result


def _disjoint_backup(candidates, budget):
    """Two alternatives, never simultaneous. Only the overall minute limit can change."""
    minimum = None
    witnesses = []
    for left, right in combinations(candidates, 2):
        if not set(left["ids"]).isdisjoint(right["ids"]):
            continue
        cost = max(left["active_minutes_ceiling"], right["active_minutes_ceiling"])
        if minimum is None or cost < minimum:
            minimum, witnesses = cost, []
        if cost == minimum:
            witnesses.append([left["ids"], right["ids"]])
    return {"minimum_minutes": minimum, "witnesses": witnesses,
            "additional_minutes_needed": None if minimum is None else max(0, minimum - budget)}


def _backup_pairs(feasible):
    """Minimize shared moves, then the effort needed for either alternative."""
    best, pairs = None, []
    for left, right in combinations(feasible, 2):
        a, b = set(left["ids"]), set(right["ids"])
        if a <= b or b <= a:
            continue
        cost = max(left["active_minutes_ceiling"], right["active_minutes_ceiling"])
        score = (len(a & b), cost)
        if best is None or score < best:
            best, pairs = score, []
        if score == best:
            pairs.append({"shared": sorted(a & b), "plans": [left["ids"], right["ids"]],
                          "minimum_minutes": cost})
    return pairs


def _team_relief(options):
    """Keep all incomparable increases, grouping alternative sets at each point."""
    return [{"additional_minutes": list(gaps), "witnesses": options[gaps]}
            for gaps in sorted(options)
            if not any(other != gaps and all(a <= b for a, b in zip(other, gaps))
                       for other in options)]


def _serial_slots(subset, clock, gap=0, before=()):
    """Meet start windows on a single workstation with a common release time."""
    def deadline(move):
        experiment = move["experiment"]
        return experiment["start_within_hours"] + experiment["duration_hours"], move["id"]

    # Lawler's rule. Among moves with no remaining successors, the one
    # with the latest finish deadline can go last. A uniform gap adds the
    # same offset to each duration and finish deadline, preserving the order.
    remaining = {move["id"]: move for move in subset}
    reverse = []
    while remaining:
        blocked = {a for a, b in before if b in remaining}
        last = max((m for key, m in remaining.items() if key not in blocked), key=deadline, default=None)
        if last is None:
            return None  # A cycle among the chosen moves.
        reverse.append(remaining.pop(last["id"]))

    slots = []
    for move in reversed(reverse):
        experiment = move["experiment"]
        if clock > experiment["start_within_hours"]:
            return None
        finish = clock + experiment["duration_hours"]
        slots.append({"move_id": move["id"], "start_hours": clock, "finish_hours": finish})
        clock = finish + gap
    return slots


def _loss_impact(moves, feasible, candidates, budget):
    """Preserve the best attainable breadth after each single loss, relaxing only effort."""
    if not feasible:
        return []
    breadth = max(row["distinct_mechanisms"] for row in feasible)
    options = [row for row in candidates if row["distinct_mechanisms"] >= breadth]
    impact = []
    for move in moves:
        remaining = [row for row in options if move["id"] not in row["ids"]]
        cost = min((row["active_minutes_ceiling"] for row in remaining), default=None)
        impact.append({
            "move_id": move["id"], "at_least_mechanisms": breadth,
            "minimum_minutes": cost,
            "additional_minutes_needed": None if cost is None else max(0, cost - budget),
            "witnesses": [row["ids"] for row in remaining if row["active_minutes_ceiling"] == cost],
        })
    return impact


def analyze_portfolio(plan, raw_rules, *, draft=None, unavailable=None):
    if plan.get("contract_version") != "unconventional-moves/v0.2":
        raise ValueError("portfolio requires a v0.2 plan with declared experiment bounds")
    moves = sorted(plan["moves"], key=lambda m:m["id"])
    rules = _rules(raw_rules, {m["id"]: m["experiment"]["max_minutes"] for m in moves})
    draft_ids = _draft_ids(draft, moves) if draft is not None else None
    if unavailable is not None:
        try:
            unavailable = _draft_ids(unavailable, moves)
        except ValueError as exc:
            raise ValueError("unavailable moves must be unique, known move IDs") from exc
    draft_violations = {}
    feasible, nonbudget_candidates, exclusions, sole_blockers = [], [], Counter(), Counter()
    team_options = {}
    time_candidates = []
    violations = []
    for count in range(1,len(moves)+1):
        for subset in combinations(moves, count):
            ids = [m["id"] for m in subset]
            exp = [m["experiment"] for m in subset]
            setup = sum(item["minutes"] for item in rules.get("shared_setup", [])
                        if not set(item["ids"]).isdisjoint(ids))
            effort = setup + sum(e["max_minutes"] for e in exp)
            breadth = len({normalized(m["mechanism"]) for m in subset})
            horizon = max(e["start_within_hours"]+e["duration_hours"] for e in exp)
            failed = {}
            earliest = rules.get("available_after_hours", 0)
            closed = [m["id"] for m in subset if m["experiment"]["start_within_hours"] < earliest]
            if closed:
                failed["available_after_hours"] = "start_window_closed"
            slots = None
            if rules.get("serial") and not closed:
                slots = _serial_slots(subset, earliest, rules.get("serial_gap_hours", 0), rules.get("serial_before", ()))
                if slots is None:
                    failed["serial"] = "no_serial_order"
            if count < rules["min_moves"]: failed["min_moves"] = "move_count"
            if count > rules["max_moves"]: failed["max_moves"] = "move_count"
            if breadth < rules["min_mechanisms"]: failed["min_mechanisms"] = "mechanism_floor"
            if not set(rules["required"]) <= set(ids): failed["required"] = "required_missing"
            if set(rules["excluded"]) & set(ids): failed["excluded"] = "excluded_present"
            if any(a in ids and b in ids for a,b in rules["incompatible"]):
                failed["incompatible"] = "incompatible_pair"
            if rules["exposure"] == "self_only" and any(e["exposure"] != "self_only" for e in exp):
                failed["exposure"] = "participant_exposure"
            missing_groups = [group for group in rules.get("at_least_one_of", []) if set(group).isdisjoint(ids)]
            missing_pairs = [pair for pair in rules.get("requires", []) if pair[0] in ids and pair[1] not in ids]
            if missing_groups:
                failed["at_least_one_of"] = "unrepresented_group"
            if missing_pairs:
                failed["requires"] = "missing_dependency"
            participants = sum(e["exposure"] == "consenting_participants" for e in exp)
            if participants > rules.get("max_participant_moves", len(moves)):
                failed["max_participant_moves"] = "participant_limit"
            overruns = []
            for pool in rules.get("minute_pools", []):
                used = sum(m["experiment"]["max_minutes"] for m in subset if m["id"] in pool["ids"])
                if used > pool["max_minutes"]:
                    overruns.append({"ids": pool["ids"], "actual": used, "limit": pool["max_minutes"]})
            if overruns:
                failed["minute_pools"] = "pool_overrun"
            workloads = rules.get("team_workloads", [])
            team_minutes = [sum(team["minutes"].get(k, 0) for k in ids) for team in workloads]
            over_capacity = [{"team": i, "actual": used, "limit": team["max_minutes"]}
                             for i, (team, used) in enumerate(zip(workloads, team_minutes), 1)
                             if used > team["max_minutes"]]
            if over_capacity:
                failed["team_workloads"] = "team_overrun"
            missed_limits = []
            for group in rules.get("group_limits", []):
                actual_count = len(set(group["ids"]).intersection(ids))
                if not group["min_moves"] <= actual_count <= group["max_moves"]:
                    missed_limits.append({**group, "actual": actual_count})
            if missed_limits:
                failed["group_limits"] = "group_count"
            representatives = _representatives(rules.get("distinct_representatives", []), ids)
            if representatives is None:
                failed["distinct_representatives"] = "no_distinct_assignment"
            violations.append(set(failed))
            row = {"ids":ids, "move_count":count, "distinct_mechanisms":breadth,
                   "active_minutes_ceiling":effort, "latest_individual_finish_hours":horizon,
                   "includes_selected":plan["selected_move_id"] in ids}
            if slots is not None:
                row["serial_schedule"] = slots
            if workloads:
                row["team_minutes"] = team_minutes
            if rules.get("shared_setup"):
                row["setup_minutes"] = setup
            if representatives:
                row["representatives"] = representatives
            if not failed: time_candidates.append(row)
            if horizon > rules["max_finish_hours"]: failed["max_finish_hours"] = "individual_finish_bound"
            if not failed: nonbudget_candidates.append(row)
            if effort > rules["max_minutes"]: failed["max_minutes"] = "effort_budget"
            if set(failed) == {"team_workloads"}:
                gaps = tuple(max(0, used - team["max_minutes"])
                             for team, used in zip(workloads, team_minutes))
                team_options.setdefault(gaps, []).append(ids)
            flags = list(failed.values())
            if ids == draft_ids:
                # Reuse the actual exclusion decisions, including both time limits.
                actual = {"min_moves": count, "max_moves": count, "min_mechanisms": breadth,
                          "max_finish_hours": horizon, "max_minutes": effort,
                          "max_participant_moves": participants}
                draft_violations = {key: {"actual": value, "limit": rules[key]}
                                    for key, value in actual.items() if key in failed}
                if closed:
                    draft_violations["available_after_hours"] = closed
                if "serial" in failed:
                    draft_violations["serial"] = "no_serial_order"
                if over_capacity:
                    draft_violations["team_workloads"] = over_capacity
                if missed_limits:
                    draft_violations["group_limits"] = missed_limits
                if representatives is None:
                    draft_violations["distinct_representatives"] = [
                        [k for k in group if k in ids] for group in rules["distinct_representatives"]]
                if overruns:
                    draft_violations["minute_pools"] = overruns
                if missing_groups:
                    draft_violations["at_least_one_of"] = missing_groups
                if missing_pairs:
                    draft_violations["requires"] = missing_pairs
                if "required" in failed:
                    draft_violations["required"] = sorted(set(rules["required"]) - set(ids))
                if "excluded" in failed:
                    draft_violations["excluded"] = sorted(set(rules["excluded"]) & set(ids))
                if "incompatible" in failed:
                    draft_violations["incompatible"] = [pair for pair in rules["incompatible"] if set(pair) <= set(ids)]
                if "exposure" in failed:
                    draft_violations["exposure"] = [m["id"] for m in subset if m["experiment"]["exposure"] != "self_only"]
            if len(flags) == 1:
                sole_blockers.update(flags)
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
    extra = {"loss_impact": _loss_impact(moves, feasible, nonbudget_candidates, rules["max_minutes"])}
    if unavailable is not None:
        lost = set(unavailable)
        survivors = [row for row in feasible if lost.isdisjoint(row["ids"])]
        # A previously dominated option can reach the frontier after the loss.
        extra["availability_review"] = {
            "unavailable": unavailable, "feasible_count": len(survivors), "feasible": survivors,
            "frontier": [row["ids"] for row in survivors
                         if not any(dominates(other, row) for other in survivors)],
        }
    if unavailable is not None and draft_ids is not None:
        recovery = _draft_review(draft_ids, survivors, draft_violations)
        remaining = [row for row in time_candidates if lost.isdisjoint(row["ids"])]
        extra["draft_recovery"] = {
            "unavailable": unavailable, "minimum_edits": recovery["minimum_edits"],
            "alternatives": recovery["alternatives"],
            "backup_pairs": _backup_pairs(survivors),
            "disjoint_backup": _disjoint_backup(
                [row for row in nonbudget_candidates if lost.isdisjoint(row["ids"])], rules["max_minutes"]),
            "time_tradeoffs": [] if survivors else _time_tradeoffs(remaining, rules),
            "restorations": [] if survivors else _restorations(feasible, lost),
            "combined_tradeoffs": [] if survivors else _combined_tradeoffs(time_candidates, lost, rules),
        }
    return {"format":"unconventional-moves.portfolio/v1", "rules":rules,
            **extra, "disjoint_backup": _disjoint_backup(nonbudget_candidates, rules["max_minutes"]),
            "backup_pairs": _backup_pairs(feasible),
            "team_relief": [] if feasible else _team_relief(team_options),
            "examined":2**len(moves)-1,"feasible_count":len(feasible),
            "feasible":feasible,"frontier":frontier,"budget_breakpoints":breakpoints,
            "time_tradeoffs": [] if feasible else _time_tradeoffs(time_candidates, rules),
            "non_time_conflicts": _minimal_hitting_sets(violations),
            "exclusion_counts":dict(sorted(exclusions.items())),
            "sole_blocker_counts": dict(sorted(sole_blockers.items())),
            **({"draft_review": _draft_review(draft_ids, feasible, draft_violations)} if draft is not None else {}),
            **_alternative_diagnostics(feasible, [m["id"] for m in moves], plan["selected_move_id"]),
            "limitation":("Serial slots include declared durations and any requested gap between moves. Setup is charged to effort. No execution is authorized. " if rules.get("serial_gap_hours") else
                          "Serial slots cover declared durations only. Setup is charged to effort. No execution is authorized. "
                          if rules.get("serial") else
                          "Alternative planning sets, not a schedule or instructions to run more than the selected move. ") +
            "Effort sums declared ceilings. Individual finish bounds do not model interference or shared calendars. "
            "Exclusion counts overlap. Labels do not establish independent mechanisms, evidence, consent, or safety."}
