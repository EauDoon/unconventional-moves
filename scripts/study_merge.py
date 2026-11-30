"""Reconcile appended correction histories from two validated copies of a study."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256

try:
    from . import moves, study, study_corrections
except ImportError:
    import moves
    import study
    import study_corrections


SIDES = ("left", "right")
ROW_FIELDS = "id round move evidence_id base left right"
AMENDMENT_FIELDS = "ordinal evidence_id before after by reason reference"


def checkpoint_id(round_key, move_id, evidence_id):
    address = moves.canonical_json([round_key, move_id, evidence_id]).encode("ascii")
    return "checkpoint-" + sha256(address).hexdigest()


def _matches(base, fork, skipped, location):
    """Compare all metadata, including distinctions such as true versus 1."""
    keys = (base.keys() | fork.keys()) - {skipped}
    for key in sorted(keys):
        if key not in base or key not in fork or moves.canonical_json(base[key]) != moves.canonical_json(fork[key]):
            raise ValueError(f"{location}: {key} changed; only appended corrections can be reconciled")


def _fork_changes(base, fork, side):
    _matches(base, fork, "rounds", side)
    rounds = base["rounds"]
    study.require(rounds.keys() == fork["rounds"].keys(), f"{side}: rounds were added or removed")
    changes = {}
    for round_key, rnd in rounds.items():
        other_round = fork["rounds"][round_key]
        location = f"{side} round {round_key!r}"
        _matches(rnd, other_round, "trials", location)
        trials = rnd["trials"]
        study.require(trials.keys() == other_round["trials"].keys(), f"{location}: trials were added or removed")
        for move, trial in trials.items():
            other = other_round["trials"][move]
            location = f"{side} round {round_key!r} trial {move!r}"
            _matches(trial, other, "amendments", location)
            originals = trial.get("amendments", [])
            records = other.get("amendments", [])
            count = len(originals)
            study.require(len(records) >= count and
                          moves.canonical_json(records[:count]) == moves.canonical_json(originals),
                          f"{location}: the base amendment history must be an exact prefix")
            for ordinal, record in enumerate(records[count:], start=count + 1):
                key = (round_key, move, record["evidence_id"])
                changes.setdefault(key, []).append({**record, "ordinal": ordinal})
    return changes


def _conflict(left, right):
    return bool(left and right and not study_corrections.same_value(left[-1]["after"], right[-1]["after"]))


def _values(trial, count):
    values = {entry["id"]: entry["observed_value"] for entry in trial["evidence"]}
    for entry in trial.get("amendments", [])[:count]:
        values[entry["evidence_id"]] = entry["after"]
    return values


def plan_merge(base, left, right):
    """Plan a merge from validated study states with branch-only envelopes removed."""
    forks = {side: _fork_changes(base, fork, side) for side, fork in zip(SIDES, (left, right))}
    proposal = {"changes": [], "conflicts": []}
    previous_trial = None
    for address in sorted(forks["left"].keys() | forks["right"].keys()):
        round_key, move, evidence_id = address
        if address[:2] != previous_trial:
            trial = base["rounds"][round_key]["trials"][move]
            values = _values(trial, len(trial.get("amendments", [])))
            previous_trial = address[:2]
        trails = {side: forks[side].get(address, []) for side in SIDES}
        row = {"id": checkpoint_id(*address), "round": round_key, "move": move,
               "evidence_id": evidence_id, "base": values[evidence_id], **trails}
        collection = "conflicts" if _conflict(trails["left"], trails["right"]) else "changes"
        proposal[collection].append(row)
    return proposal


def _resolutions(entries):
    study.require(isinstance(entries, list), "resolutions must be a list")
    by_id = {}
    for entry in entries:
        study.fields(entry, "id choice by reason reference", "resolution")
        for key in ("id", "by", "reason", "reference"):
            study.label(entry[key], f"resolution {key}")
        study.require(entry["choice"] in ("left", "right", "base"), "resolution choice must be left, right or base")
        study.require(entry["id"] not in by_id, "duplicate conflict resolution")
        by_id[entry["id"]] = entry["choice"]
    return by_id


def _inspect(proposal, resolutions):
    """Validate the standalone proposal and recover all selected records in source order."""
    study.fields(proposal, "changes conflicts", "merge proposal")
    choices = _resolutions(resolutions)
    groups = {}
    for collection in ("changes", "conflicts"):
        rows = proposal[collection]
        study.require(isinstance(rows, list), "proposal changes and conflicts must be lists")
        previous = None
        for row in rows:
            study.fields(row, ROW_FIELDS, "checkpoint proposal")
            round_key = study.label(row["round"], "round")
            move = row["move"]
            study.require(isinstance(move, str) and moves.has_visible_text(move), "invalid move ID")
            evidence_id = study.label(row["evidence_id"], "evidence ID")
            address = (round_key, move, evidence_id)
            study.require(row["id"] == checkpoint_id(*address), "conflict or change ID does not match its checkpoint")
            study.require(previous is None or previous < address, "proposal rows are repeated or out of order")
            previous = address
            group = groups.setdefault((round_key, move), {"values": {}, "ordinals": {"left": set(), "right": set()},
                                                          "chosen": {"left": [], "right": []}})
            study.require(evidence_id not in group["values"], "checkpoint appears twice in the proposal")
            base_value = study_corrections.check_number(row["base"])
            group["values"][evidence_id] = base_value
            for side in SIDES:
                trail = row[side]
                study.require(isinstance(trail, list), "each source trail must be a list")
                value, prior_ordinal = base_value, 0
                ordinals = group["ordinals"][side]
                for event in trail:
                    study.fields(event, AMENDMENT_FIELDS, "source amendment")
                    for key in ("by", "reason", "reference"):
                        study.label(event[key], f"source amendment {key}")
                    study.require(event["evidence_id"] == evidence_id, "source amendment addresses another checkpoint")
                    ordinal = event["ordinal"]
                    study.require(type(ordinal) is int and ordinal > prior_ordinal and ordinal not in ordinals,
                                  "source amendment ordinals must be positive, unique and ordered")
                    prior_ordinal = ordinal
                    ordinals.add(ordinal)
                    before = study_corrections.check_number(event["before"])
                    after = study_corrections.check_number(event["after"])
                    study.require(study_corrections.same_value(value, before)
                                  and not study_corrections.same_value(before, after), "broken source correction trail")
                    value = after
            study.require(row["left"] or row["right"], "checkpoint proposal has no correction")
            conflict = _conflict(row["left"], row["right"])
            study.require(conflict == (collection == "conflicts"), "incorrect conflict classification")
            if conflict:
                study.require(row["id"] in choices, "a resolution is required for each conflict")
                chosen = choices.pop(row["id"])
            else:
                chosen = "left" if row["left"] else "right"
            if chosen != "base":
                group["chosen"][chosen].extend(row[chosen])
    study.require(not choices, "resolution names an unknown conflict")
    return groups


def _ordered(group):
    return [{key: value for key, value in event.items() if key != "ordinal"}
            for side in SIDES for event in sorted(group["chosen"][side], key=lambda record: record["ordinal"])]


def selected_amendments(proposal, resolutions):
    """Return ordinary amendments keyed by (round, move), left first in source order."""
    return {key: _ordered(group) for key, group in _inspect(proposal, resolutions).items()}


def _base_trial(state, key, group, count=None):
    round_key, move = key
    rnd = study.round_for(state, round_key)
    study.require(move in rnd["trials"], "proposal refers to an unknown trial")
    trial = rnd["trials"][move]
    history = trial.get("amendments", [])
    if count is None:
        count = len(history)
    else:
        study.integer(count, "base amendment count", 0, len(history))
    values = _values(trial, count)
    for evidence_id, claimed in group["values"].items():
        study.require(evidence_id in values and moves.canonical_json(claimed) == moves.canonical_json(values[evidence_id]),
                      "proposal checkpoint base value differs from the study")
    for ordinals in group["ordinals"].values():
        if ordinals:
            study.require(min(ordinals) == count + 1 and max(ordinals) == count + len(ordinals),
                          "source amendment ordinals do not continue from the base")
    return trial


def apply_merge(base, proposal, resolutions):
    """Return a fresh state. Only genuine selected amendments extend the base."""
    groups = _inspect(proposal, resolutions)
    merged = deepcopy(base)
    for key, group in groups.items():
        trial = _base_trial(merged, key, group)
        additions = _ordered(group)
        if additions:
            trial.setdefault("amendments", []).extend(additions)
    return merged


def validate_saved_merge(state, proposal, resolutions, bases):
    """Recheck the archived alternatives, resolution, and applied trial-history slices."""
    groups = _inspect(proposal, resolutions)
    study.require(isinstance(bases, list), "merge bases must be a list")
    for entry in bases:
        study.fields(entry, "round move amendment_count", "trial merge base")
        study.require(isinstance(entry["round"], str) and isinstance(entry["move"], str), "invalid base trial")
        key = (entry["round"], entry["move"])
        study.require(key in groups, "unknown or duplicate base trial")
        group = groups.pop(key)
        count = entry["amendment_count"]
        study.require(type(count) is int, "base amendment count must be an integer")
        trial = _base_trial(state, key, group, count)
        chosen = _ordered(group)
        actual = trial.get("amendments", [])[count:count + len(chosen)]
        study.require(moves.canonical_json(actual) == moves.canonical_json(chosen),
                      "applied corrections differ from the saved resolution")
    study.require(not groups, "missing trial merge base")
