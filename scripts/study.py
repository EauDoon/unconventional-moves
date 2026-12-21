"""Offline portfolio trials, bounded by the design recorded before the first trial opens."""
from __future__ import annotations

import json
import os
import sqlite3
import stat
import sys
import tempfile
from contextlib import closing
from decimal import Decimal, localcontext
from itertools import combinations
from pathlib import Path

try:
    from .validate_plan import stored_float
    from . import (moves, study_archive, study_checkpoints, study_corrections, study_effect, study_exchange,
                   study_requests, study_return_audit, study_review_plan, study_source_stress, study_sources)
except ImportError:
    from validate_plan import stored_float
    import moves
    import study_archive
    import study_checkpoints
    import study_effect
    import study_corrections
    import study_exchange
    import study_sources
    import study_requests
    import study_return_audit
    import study_review_plan
    import study_source_stress


APP_ID = 0x554D5332
STORE_VERSION = 1
LINEAGE_STORE_VERSION = 2
MAX_STATE = 16 * 1024 * 1024
MAX_REVISION = 2**63 - 1
LIMITATION = ("Observations, identities, consent and sources are self-reported. "
              "A recorded decision offers no evidence of causality or authority to act.")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def label(value, name):
    require(isinstance(value, str) and len(value) <= 2048 and moves.has_visible_text(value),
            f"{name} must contain visible text, up to 2048 characters")
    return value


def integer(value, name, low, high):
    require(type(value) is int and low <= value <= high,
            f"{name} must be an integer between {low} and {high}")
    return value


def fields(value, keys, name):
    require(isinstance(value, dict) and set(value) == set(keys.split()),
            f"{name} requires exactly these fields: {keys}")


def snapshot(state, path):
    plan = moves.read_plan(path, exact_numbers=True)
    moves.selected_move(plan)
    digest = moves.plan_digest(plan)
    state["plans"][digest] = plan
    return digest


def payload(state):
    encoded = moves.canonical_json(state)
    require(len(encoded) <= MAX_STATE, "portfolio workspace exceeds 16 MiB")
    return encoded


def create_workspace(path, plan):
    state = {"plans": {}, "rounds": {}}
    state["initial_plan"] = snapshot(state, plan)
    return publish_workspace(path, state, 1)


def store_version(state):
    return LINEAGE_STORE_VERSION if "fork" in state or "reconciliations" in state else STORE_VERSION


def publish_workspace(path, state, revision):
    integer(revision, "workspace revision", 1, MAX_REVISION)
    fd, name = tempfile.mkstemp(prefix=".moves-study-", dir=path.parent)
    os.close(fd)
    try:
        with closing(sqlite3.connect(name)) as db, db:
            db.execute(f"PRAGMA application_id = {APP_ID}")
            db.execute(f"PRAGMA user_version = {store_version(state)}")
            db.execute("CREATE TABLE workspace (id INTEGER PRIMARY KEY CHECK(id=1), "
                       "revision INTEGER NOT NULL, state TEXT NOT NULL)")
            db.execute("INSERT INTO workspace VALUES (1, ?, ?)", (revision, payload(state)))
        # Publish the complete database only if the destination is still absent.
        os.link(name, path)
    finally:
        os.unlink(name)
    return {"revision": revision, "plan_sha256": state["initial_plan"]}


def round_for(state, key):
    require(key in state["rounds"], "unknown round")
    return state["rounds"][key]


def validate_design(spec):
    fields(spec, "question method min_measurements max_minutes max_active exposure", "design")
    for name in ("question", "method"):
        label(spec[name], name)
    integer(spec["min_measurements"], "min_measurements", 1, 100)
    integer(spec["max_minutes"], "max_minutes", 1, 7 * 2880)
    integer(spec["max_active"], "max_active", 1, 7)
    require(spec["exposure"] in ("self_only", "consenting_participants"), "unknown exposure policy")


def design(state, args):
    key = label(args.round, "round")
    require(key not in state["rounds"], "round already exists")
    spec = moves.read_json_file(args.design)
    validate_design(spec)
    parent = getattr(args, "parent", None)
    reason = None
    if parent is None:
        require(not state["rounds"], "use revise to link subsequent rounds to a reviewed round")
        digest = state["initial_plan"]
    else:
        previous = round_for(state, parent)
        require_current(state, parent)
        require(all(r["parent"] != parent for r in state["rounds"].values()),
                "this round already has a successor")
        require(previous["trials"] and all(t["review"] for t in previous["trials"].values()),
                "review all parent trials before revising")
        reason = label(args.reason, "revision rationale")
        digest = snapshot(state, args.plan) if args.plan else previous["plan_sha256"]
    state["rounds"][key] = {"plan_sha256": digest, "design": spec, "trials": {},
                            "frozen": False, "parent": parent, "revision_reason": reason}
    return {"round": key, "plan_sha256": digest, "parent": parent}


def allocate(rnd, move, args):
    require(not rnd["frozen"], "allocations are frozen after the first trial starts")
    cap = integer(args.minutes, "allocation", 1, move["experiment"]["max_minutes"])
    require(rnd["design"]["exposure"] != "self_only" or move["experiment"]["exposure"] == "self_only",
            "participant exposure exceeds round policy")
    reserved = sum(t["minutes"] for k, t in rnd["trials"].items() if k != args.move)
    require(reserved + cap <= rnd["design"]["max_minutes"], "allocation exceeds round budget")
    rnd["trials"][args.move] = {"minutes": cap, "status": "allocated", "start": None, "evidence": [],
                                "stop": None, "rollback": None, "review": None}
    return {"move": args.move, "reserved": cap, "round_remaining": rnd["design"]["max_minutes"] - reserved - cap}


def exact_minutes(values):
    amounts = [Decimal(str(value)) for value in values]
    with localcontext() as ctx:
        ctx.prec = moves._exact_precision(*amounts)
        return sum(amounts, Decimal(0))


def require_current(state, key):
    require(not study_corrections.pending_reviews(state, key),
            "adjudicate pending evidence corrections before advancing this round")


def round_capacity(rnd):
    """Use the same reservations and occupancy for reports and the start gate."""
    occupied, pending, committed = [], [], []
    for move_id, trial in sorted(rnd["trials"].items()):
        status = trial["status"]
        if status in ("active", "stopped"):
            occupied.append(move_id)
        if status == "stopped":
            pending.append(move_id)
        actual = trial["evidence"][-1]["active_minutes"] if trial["evidence"] else 0
        if status in ("active", "stopped", "allocated"):
            actual = max(actual, trial["minutes"])
        committed.append(actual)
    total = exact_minutes(committed)
    remaining = exact_minutes([rnd["design"]["max_minutes"], total.copy_negate()])
    limit = rnd["design"]["max_active"]
    blockers = []
    if len(occupied) >= limit:
        blockers.append("active_limit")
    if remaining < 0:
        blockers.append("round_budget")
    return {"max_active": limit, "occupied_by": occupied, "pending_rollback": pending,
            "free_slots": limit - len(occupied), "committed_minutes": format(total, "f"),
            "remaining_minutes": format(remaining, "f"), "blockers": blockers}


def start(rnd, plan, move, trial, args):
    require(trial["status"] == "allocated", "only an allocated trial can start")
    blockers = round_capacity(rnd)["blockers"]
    require("active_limit" not in blockers, "round active-trial limit reached")
    require("round_budget" not in blockers, "recorded overrun leaves insufficient budget")
    owner = label(args.owner, "trial owner")
    if move["experiment"]["exposure"] == "consenting_participants":
        label(args.consent, "participant consent reference")
    if plan["high_stakes"]:
        label(args.verification, "current source review reference")
    delay = integer(args.after_hours, "hours since round opened", 0, move["experiment"]["start_within_hours"])
    if args.consent is not None:
        label(args.consent, "consent reference")
    if args.verification is not None:
        label(args.verification, "verification reference")
    rnd["frozen"] = True
    trial["start"] = {"owner": owner, "consent_reference": args.consent,
                      "source_review_reference": args.verification, "after_hours": delay}
    trial["status"] = "active"


def interval_conflict(previous, entry):
    hours, minutes = Decimal(str(entry["elapsed_hours"])), Decimal(str(entry["active_minutes"]))
    prior_hours = Decimal(str(previous["elapsed_hours"]))
    prior_minutes = Decimal(str(previous["active_minutes"]))
    with localcontext() as context:
        context.prec = moves._exact_precision(hours, prior_hours, minutes, prior_minutes)
        active = minutes - prior_minutes
        elapsed = (hours - prior_hours) * 60
        if active > elapsed:
            return {"from_id": previous["id"], "to_id": entry["id"],
                    "active_minutes": format(active.normalize(), "f"),
                    "elapsed_minutes": format(elapsed.normalize(), "f")}
    return None


def first_interval_conflict(entries):
    for index in range(1, len(entries)):
        conflict = interval_conflict(entries[index - 1], entries[index])
        if conflict:
            return conflict
    return None


def require_feasible_interval(conflict):
    if conflict:
        raise ValueError("active-time increase exceeds the elapsed interval from "
                         f"{conflict['from_id']} to {conflict['to_id']} "
                         f"({conflict['active_minutes']} active minutes in {conflict['elapsed_minutes']} elapsed minutes)")


def record_evidence(move, trial, entry, *, existing=None, replay=False):
    fields(entry, "id observer source observed_value elapsed_hours active_minutes stop_triggered consent_confirmed notes",
           "evidence")
    for name in ("id", "observer", "source", "notes"):
        label(entry[name], name)
    if existing is None:
        existing = {item["id"]: item for item in trial["evidence"]}
    if entry["id"] in existing:
        require(moves.canonical_json(entry) == moves.canonical_json(existing[entry["id"]]), "conflicting evidence ID")
        return False
    require(trial["status"] == "active", "evidence intake is closed for this trial")
    reasons = moves.outcome_stop_reasons(move["experiment"], entry)
    if trial["evidence"]:
        previous = trial["evidence"][-1]
        require(all(entry[key] >= previous[key] for key in ("elapsed_hours", "active_minutes")),
                "cumulative hours and minutes cannot decrease")
        # Older archives allowed intervals that were only checked cumulatively.
        if not replay:
            require_feasible_interval(interval_conflict(previous, entry))
    if entry["active_minutes"] >= trial["minutes"]:
        reasons.append("allocated_minutes_reached")
    trial["evidence"].append(entry)
    if reasons:
        trial["status"] = "stopped"
        trial["stop"] = {"reasons": reasons, "source": entry["id"]}
    return True


def result_for(trial, move):
    entries = study_corrections.effective_evidence(trial)
    latest = entries[-1]["observed_value"] if entries else None
    card = move["experiment"]
    measured = sum(entry["observed_value"] is not None for entry in entries)
    met = moves.target_reached(card, latest)
    return {"move": move["id"], "title": move["title"], "metric": card["metric"], "direction": card["direction"],
            "baseline": card["baseline"], "target": card["target"], "latest": latest, "target_met": met,
            "measurements": measured, "observations": len(entries), "minutes_reserved": trial["minutes"],
            "minutes_used": entries[-1]["active_minutes"] if entries else 0, "status": trial["status"],
            "first_interval_conflict": first_interval_conflict(entries),
            "stop": trial["stop"], "decision": study_corrections.current_review(trial)}


def budget_recovery(rnd, capacity):
    """Find minimal retirements that cover a deficit and leave a reservation."""
    if "round_budget" not in capacity["blockers"]:
        return None
    balance = Decimal(capacity["remaining_minutes"])
    reserved = {key: trial["minutes"] for key, trial in sorted(rnd["trials"].items())
                if trial["status"] == "allocated"}
    options = []
    # At most seven moves. Positive reservations mean that checking each
    # one-move restoration suffices to exclude all nonminimal choices.
    for count in range(1, len(reserved)):
        for group in combinations(reserved, count):
            released = sum(reserved[key] for key in group)
            remaining = exact_minutes([balance, released])
            if remaining < 0 or any(remaining >= reserved[key] for key in group):
                continue
            options.append({"retire": list(group), "keep": [key for key in reserved if key not in group],
                            "released_minutes": released, "remaining_minutes": format(remaining, "f")})
    after_all = exact_minutes([balance, sum(reserved.values())])
    return {"options": options, "shortfall_after_all_retired": format(max(Decimal(0), after_all.copy_negate()), "f"),
            "limitation": "Budget only. No trial changed. Check occupied slots, rollbacks and all start requirements."}


def compare(state, key):
    rnd = round_for(state, key)
    plan = state["plans"][rnd["plan_sha256"]]
    trials = rnd["trials"]
    rows = [result_for(trials[m["id"]], m) for m in plan["moves"] if m["id"] in trials]
    pairs = []
    for left, right in combinations(rows, 2):
        matched = left["metric"] == right["metric"] and left["direction"] == right["direction"]
        both = left["latest"] is not None and right["latest"] is not None
        pairs.append({"moves": [left["move"], right["move"]], "matched_declared_metric": matched,
                      "observed_values": [left["latest"], right["latest"]] if matched and both else None})
    total = exact_minutes(r["minutes_used"] for r in rows)
    capacity = round_capacity(rnd)
    return {"question": rnd["design"]["question"], "method": rnd["design"]["method"],
            "min_measurements": rnd["design"]["min_measurements"], "trials": rows, "pairs": pairs,
            "capacity": capacity, "budget_recovery": budget_recovery(rnd, capacity),
            "round_budget": rnd["design"]["max_minutes"], "minutes_used": int(total) if total == int(total) else float(total),
            "minutes_used_exact": format(total, "f"), "pending_adjudications": study_corrections.pending_reviews(state, key),
            "limitation": LIMITATION}


def _review_options(rnd, comparison):
    """Preview one move at a time. Keep stored comparisons and decisions unchanged."""
    options = {}
    for row in comparison["trials"]:
        key, status = row["move"], row["status"]
        needed = max(0, comparison["min_measurements"] - row["measurements"])
        action, decisions, blockers = None, [], []
        if status == "allocated":
            action, decisions = "retire", ["retire"]
            blockers.append("unstarted")
        elif status == "stopped":
            action = "rollback"
            blockers.append("rollback_pending")
        elif status in ("active", "rolled_back"):
            action, decisions = "review", ["iterate", "retire"]
            if row["stop"] is not None:
                blockers.append("stop_recorded")
            if comparison["pending_adjudications"]:
                blockers.append("pending_adjudication")
            if row["first_interval_conflict"] is not None:
                blockers.append("interval_conflict")
            if needed:
                blockers.append("insufficient_measurements")
            if not row["target_met"]:
                blockers.append("unmeasured_latest" if row["latest"] is None else "target_missed")
            if not blockers:
                decisions.insert(0, "advance")
        else:
            blockers.append("reviewed")

        projected = released = None
        if action:
            new_status = "rolled_back" if action == "rollback" else "reviewed"
            changed = dict(rnd["trials"][key], status=new_status)
            projected = round_capacity(dict(rnd, trials={**rnd["trials"], key: changed}))
            saved = exact_minutes([comparison["capacity"]["committed_minutes"],
                                   Decimal(projected["committed_minutes"]).copy_negate()])
            released = format(saved, "f")
        options[key] = {"next_action": action, "decisions": decisions, "advance_blockers": blockers,
                        "needed_measurements": needed, "released_minutes": released, "capacity_after": projected}
    return options


def _capacity_recovery(rnd, capacity):
    """Find minimal closing actions that leave a reserved trial with time and a slot."""
    reserved = {key for key, trial in rnd["trials"].items() if trial["status"] == "allocated"}
    if not reserved or not capacity["blockers"]:
        return []
    trials = rnd["trials"]
    actions = {"active": "review", "stopped": "rollback", "allocated": "retire"}
    keys = sorted(key for key, trial in trials.items() if trial["status"] in actions)
    results, sufficient = [], []
    # At most seven trials. Test smaller groups first so every sufficient subset is known.
    for count in range(1, len(keys)):
        for group in combinations(keys, count):
            keep = reserved.difference(group)
            if not keep or any(done.issubset(group) for done in sufficient):
                continue
            projected = trials.copy()
            steps = {"review": [], "rollback": [], "retire": []}
            for key in group:
                action = actions[trials[key]["status"]]
                steps[action].append(key)
                status = "rolled_back" if action == "rollback" else "reviewed"
                projected[key] = dict(trials[key], status=status)
            after = round_capacity(dict(rnd, trials=projected))
            if not after["blockers"]:
                sufficient.append(set(group))
                results.append({**steps, "keep": sorted(keep), "capacity_after": after})
    return results


def edit(state, args):
    op = args.operation
    if op in ("correct", "adjudicate"):
        return study_corrections.correct(state, args)
    if op in ("design", "revise"):
        return design(state, args), True
    rnd = round_for(state, args.round)
    plan = state["plans"][rnd["plan_sha256"]]
    move = moves.move_by_id(plan, args.move)
    if op == "allocate":
        return allocate(rnd, move, args), True
    trial = rnd["trials"].get(args.move)
    require(trial is not None, "allocate this move first")
    changed = True
    if op == "unallocate":
        require(not rnd["frozen"], "allocation changes are frozen")
        del rnd["trials"][args.move]
        return {"round": args.round, "released": args.move, "minutes": trial["minutes"]}, True
    if op == "start":
        require_current(state, args.round)
        start(rnd, plan, move, trial, args)
    elif op == "observe":
        changed = record_evidence(move, trial, moves.read_json_file(args.evidence, exact_numbers=True))
    elif op == "stop":
        require(trial["status"] == "active", "only an active trial can stop")
        trial["stop"] = {"reasons": [label(args.reason, "stop reason")], "source": "manual"}
        trial["status"] = "stopped"
    elif op == "rollback":
        require(trial["status"] == "stopped", "rollback requires a stopped trial")
        trial["rollback"] = {"by": label(args.by, "rollback owner"), "action": label(args.action, "actual rollback"),
                             "reference": label(args.reference, "rollback reference")}
        trial["status"] = "rolled_back"
    elif op == "review":
        require(trial["status"] in ("allocated", "active", "rolled_back"), "trial is closed or rollback is pending")
        if trial["status"] == "allocated":
            require(args.decision == "retire", "an unstarted trial can only be retired")
        if args.decision == "advance":
            require_current(state, args.round)
            result = result_for(trial, move)
            require_feasible_interval(result["first_interval_conflict"])
            require(trial["stop"] is None and result["target_met"] and
                    result["measurements"] >= rnd["design"]["min_measurements"],
                    "advance requires sufficient measurements, latest target met, and no stop")
        trial["review"] = {"by": label(args.by, "reviewer"), "decision": args.decision,
                           "reason": label(args.reason, "decision rationale")}
        study_corrections.mark_reviewed(trial)
        trial["status"] = "reviewed"
        rnd["frozen"] = True
    return {"round": args.round, "move": args.move, "status": trial["status"],
            "observations": len(trial["evidence"])}, changed


def operate(args):
    path = args.workspace
    if args.operation in ("fork", "reconcile-plan", "reconcile"):
        require(args.expected is None, "supply the source archive receipts for this operation")
        return study_exchange.run(args)
    if args.operation == "restore":
        require(args.expected is None, "restore needs a fresh workspace")
        return study_archive.restore(path, args.archive, args.sha256)
    if args.operation == "init":
        require(args.expected is None, "init creates a new workspace and accepts no expected revision")
        return create_workspace(path, args.plan)
    require(stat.S_ISREG(path.lstat().st_mode), "workspace must be a regular local database")
    reading = args.operation in ("dossier", "compare", "archive", "evidence-queue", "audit-return",
                                 *study_review_plan.COMMANDS, *study_source_stress.COMMANDS, *study_sources.COMMANDS,
                                 *study_checkpoints.COMMANDS, *study_effect.COMMANDS)
    uri = path.resolve().as_uri() + ("?mode=ro" if reading else "?mode=rw")
    with closing(sqlite3.connect(uri, uri=True, timeout=10)) as db, db:
        db.execute("PRAGMA trusted_schema=OFF")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        require(db.execute("PRAGMA application_id").fetchone()[0] == APP_ID and
                version in (STORE_VERSION, LINEAGE_STORE_VERSION),
                "unsupported portfolio workspace")
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 2 * MAX_STATE)
        db.execute("BEGIN" if reading else "BEGIN IMMEDIATE")
        row = db.execute("SELECT revision,state FROM workspace WHERE id=1").fetchone()
        require(row is not None and isinstance(row[1], str) and len(row[1]) <= MAX_STATE, "invalid workspace")
        revision, raw = row
        state = json.loads(raw, parse_float=stored_float)
        require(version == store_version(state), "workspace schema differs from its recorded lineage")
        if args.expected is not None:
            require(args.expected == revision, f"workspace revision changed to {revision}")
        if args.operation in study_review_plan.COMMANDS:
            db.commit()
            return study_review_plan.run(state, revision, args)
        if args.operation in study_source_stress.COMMANDS:
            db.commit()
            return study_source_stress.run(state, revision, args)
        if args.operation == "audit-return":
            db.commit()
            return study_return_audit.audit(state, revision, args)
        if args.operation == "evidence-queue":
            db.commit()
            return study_requests.queue(state, revision, args)
        if args.operation in study_effect.COMMANDS:
            db.commit()
            return study_effect.run(state, revision, args)
        if args.operation in study_checkpoints.COMMANDS:
            db.commit()
            return study_checkpoints.run(state, revision, args)
        if args.operation in study_sources.COMMANDS:
            # The audit operates on one captured revision. Release the read lock
            # before reading the separate, potentially large source files.
            db.commit()
            return study_sources.audit(state, revision, args)
        if args.operation == "archive":
            return study_archive.export(state, revision, args.destination)
        if args.operation == "dossier":
            return {"format": "unconventional-moves/study-dossier-v1", "revision": revision,
                    "plans": state["plans"], "rounds": state["rounds"],
                    **{key: state[key] for key in ("fork", "reconciliations") if key in state},
                    "comparisons": {k: compare(state, k) for k in state["rounds"]}, "limitation": LIMITATION}
        if args.operation == "compare":
            report = compare(state, args.round)
            rnd = round_for(state, args.round)
            return {"revision": revision, **report, "review_options": _review_options(rnd, report),
                    "capacity_recovery": _capacity_recovery(rnd, report["capacity"])}
        if args.operation == "evidence-return":
            result, changes = study_requests.apply_returns(state, revision, args)
        else:
            result, changes = edit(state, args)
        if changes:
            revision = integer(revision + changes, "workspace revision", 1, MAX_REVISION)
            db.execute("UPDATE workspace SET state=?, revision=? WHERE id=1", (payload(state), revision))
        return {"revision": revision, **result}


def register(commands):
    parser = commands.add_parser("study", help="Run an offline portfolio study across measured moves and rounds")
    parser.add_argument("workspace", type=Path, help="local SQLite workspace file")
    parser.add_argument("--expected", type=int, help="require this workspace revision before proceeding")
    subs = parser.add_subparsers(dest="operation", required=True)
    study_archive.register(subs)
    study_exchange.register(subs)
    study_sources.register(subs)
    study_checkpoints.register(subs)
    study_effect.register(subs)
    study_requests.register(subs)
    study_return_audit.register(subs)
    study_source_stress.register(subs)
    study_review_plan.register(subs)
    study_corrections.register(subs)
    init = subs.add_parser("init", help="create a workspace from a validated v0.2 plan")
    init.add_argument("plan", type=Path)
    for name, help_text in (("design", "preregister the first round"), ("revise", "design a successor to a reviewed round")):
        p = subs.add_parser(name, help=help_text)
        if name == "revise":
            p.add_argument("parent")
            p.add_argument("--reason", required=True)
            p.add_argument("--plan", type=Path, help="optional replacement v0.2 plan")
        p.add_argument("round")
        p.add_argument("design", type=Path)
    for name, help_text in (("allocate", "reserve minutes for a move"), ("unallocate", "release a draft reservation"),
                            ("start", "record opening a trial"),
                            ("observe", "record a sourced checkpoint"), ("stop", "halt an active trial"),
                            ("rollback", "record how a stopped trial was unwound"), ("review", "record a human decision")):
        p = subs.add_parser(name, help=help_text)
        p.add_argument("round")
        p.add_argument("move")
        if name == "allocate":
            p.add_argument("minutes", type=int)
        elif name == "start":
            p.add_argument("--owner", required=True)
            p.add_argument("--after-hours", type=int, required=True, help="reported delay since round opening")
            p.add_argument("--consent", help="reference for declared participant consent")
            p.add_argument("--verification", help="current source review reference for high-stakes plans")
        elif name == "observe":
            p.add_argument("evidence", type=Path)
        elif name == "stop":
            p.add_argument("--reason", required=True)
        elif name == "rollback":
            for key in ("by", "action", "reference"):
                p.add_argument("--" + key, required=True)
        elif name == "review":
            p.add_argument("decision", choices=("advance", "iterate", "retire"))
            p.add_argument("--by", required=True)
            p.add_argument("--reason", required=True)
    subs.add_parser("compare", help="compare recorded trials within one round").add_argument("round")
    subs.add_parser("dossier", help="export all round designs, evidence, comparisons and decisions").add_argument("--output", type=Path)


def run(args):
    try:
        report = operate(args)
        moves.emit(json.dumps(report, indent=2, ensure_ascii=True, allow_nan=False), getattr(args, "output", None))
    except (sqlite3.Error, OSError, UnicodeError, ValueError, OverflowError, RecursionError, KeyError, TypeError) as exc:
        print("FAIL " + json.dumps(str(exc), ensure_ascii=True)[1:-1], file=sys.stderr)
        return 1
    if args.operation in ("source-review-join", "source-review-collect") and args.joined_sheet and not report["sheet_written"]:
        choices = report["choices_template"]["choices"]
        pending = [(index, row["field"]) for index, row in enumerate(choices, 1) if row["select"] is None]
        position, field = pending[0]
        noun = "choice" if len(pending) == 1 else "choices"
        print(f"FAIL Joined sheet not written. {len(pending)} pending {noun}. "
              f"Complete select and reason at template position {position} ({field}).", file=sys.stderr)
        return 1
    return 1 if args.operation in (*study_sources.COMMANDS, "audit-return") and not report["verified"] else 0
