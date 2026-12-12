"""Portable, data-only archives of an editable study. Never import SQLite or path entries."""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import tempfile
from pathlib import Path
from types import SimpleNamespace

try:
    from . import moves, study, study_corrections, study_exchange
    from .validate_plan import load_plan_json, read_regular_bytes, validate_plan_data
except ImportError:
    import moves
    import study
    import study_corrections
    import study_exchange
    from validate_plan import load_plan_json, read_regular_bytes, validate_plan_data

FORMAT = "unconventional-moves/study-archive-v1"
LINEAGE_FORMAT = "unconventional-moves/study-archive-v2"
MAX_ENVELOPE = 1024
TRIAL_KEYS = set("minutes status start evidence stop rollback review".split())
LINEAGE_KEYS = {"amendments", "review_amendment_count", "adjudications"}


def validate_trial(plan, rnd, move, saved, descendants):
    check = study.require
    check(isinstance(saved, dict) and TRIAL_KEYS <= saved.keys() <= TRIAL_KEYS | LINEAGE_KEYS,
          "invalid trial fields")
    trial = {"status": "allocated", "evidence": [], "stop": None, "review": None, "start": None,
             "rollback": None, "minutes": study.integer(saved["minutes"], "reservation", 1, move["experiment"]["max_minutes"])}
    spec = rnd["design"]
    check(spec["exposure"] != "self_only" or move["experiment"]["exposure"] == "self_only",
          "trial exceeds the round exposure policy")
    events = 1
    opening = saved["start"]
    if opening is not None:
        study.fields(opening, "owner consent_reference source_review_reference after_hours", "trial start")
        args = SimpleNamespace(owner=opening["owner"], consent=opening["consent_reference"],
                               verification=opening["source_review_reference"], after_hours=opening["after_hours"])
        study.start({"design": spec, "trials": {move["id"]: trial}}, plan, move, trial, args)
        events += 1
    check(isinstance(saved["evidence"], list), "invalid evidence history")
    indexed = {}
    for entry in saved["evidence"]:
        check(study.record_evidence(move, trial, entry, existing=indexed, replay=True),
              "duplicate archived evidence")
        indexed[entry["id"]] = entry
        events += 1
    stop = saved["stop"]
    if stop is not None and trial["stop"] is None:
        study.fields(stop, "source reasons", "manual stop")
        check(trial["status"] == "active" and stop["source"] == "manual"
              and isinstance(stop["reasons"], list) and len(stop["reasons"]) == 1, "invalid manual stop")
        study.label(stop["reasons"][0], "stop reason")
        trial["status"], trial["stop"] = "stopped", stop
        events += 1
    check(trial["stop"] == stop, "recorded stop disagrees with the evidence")
    if saved["rollback"] is not None:
        check(trial["status"] == "stopped", "rollback requires a stop")
        study.fields(saved["rollback"], "by action reference", "rollback")
        for key, value in saved["rollback"].items():
            study.label(value, key)
        trial["status"] = "rolled_back"
        events += 1
    review = saved["review"]
    if review is not None:
        study.fields(review, "by decision reason", "review")
        study.label(review["by"], "reviewer")
        study.label(review["reason"], "review reason")
        check(review["decision"] in ("advance", "iterate", "retire"), "unknown review decision")
        check(trial["status"] in ("allocated", "active", "rolled_back"), "cannot review before rollback")
        check(trial["status"] != "allocated" or review["decision"] == "retire", "unstarted trial was advanced")
        trial["status"] = "reviewed"
        events += 1
    check(trial["status"] == saved["status"], "trial status disagrees with its history")
    study_corrections.validate_lineage(saved, move["experiment"], spec["min_measurements"], descendants)
    return events + len(saved.get("amendments", [])) + len(saved.get("adjudications", []))


def validate_state(state, revision):
    check = study.require
    study.integer(revision, "workspace revision", 1, study.MAX_REVISION)
    required = {"initial_plan", "plans", "rounds"}
    check(isinstance(state, dict) and required <= state.keys() <= required | {"fork", "reconciliations"},
          "invalid study state fields")
    study.payload(state)
    plans, rounds = state["plans"], state["rounds"]
    check(isinstance(plans, dict) and isinstance(rounds, dict) and isinstance(state["initial_plan"], str)
          and state["initial_plan"] in plans, "invalid study plans or rounds")
    for digest, plan in plans.items():
        check(isinstance(plan, dict) and plan.get("contract_version") == "unconventional-moves/v0.2",
              "archive requires measured v0.2 plans")
        check(not validate_plan_data(plan) and moves.plan_digest(plan) == digest, "invalid archived plan or digest")
    children = {}
    used_plans = {state["initial_plan"]}
    for key, rnd in rounds.items():
        study.label(key, "round")
        study.fields(rnd, "plan_sha256 design trials frozen parent revision_reason", "archived round")
        study.validate_design(rnd["design"])
        check(isinstance(rnd["trials"], dict) and type(rnd["frozen"]) is bool, "invalid trial collection")
        digest = rnd["plan_sha256"]
        check(isinstance(digest, str) and digest in plans, "round references a missing plan")
        used_plans.add(digest)
        parent = rnd["parent"]
        check(parent is None or isinstance(parent, str) and parent in rounds, "round references a missing parent")
        check(parent not in children, "round lineage branches")
        children[parent] = key
        if parent is None:
            check(rnd["revision_reason"] is None and digest == state["initial_plan"], "invalid initial round")
        else:
            study.label(rnd["revision_reason"], "revision reason")
    check(used_plans == plans.keys(), "unreferenced plan snapshot")
    order = []
    key = children.get(None)
    # At most one child per parent means a cycle cannot be reached from the root.
    while key is not None:
        order.append(key)
        key = children.get(key)
    check(len(order) == len(rounds), "round lineage is disconnected or cyclic")
    minimum_revision = 1
    for i, key in enumerate(order):
        rnd = rounds[key]
        plan = plans[rnd["plan_sha256"]]
        spec = rnd["design"]
        trials = rnd["trials"]
        minimum_revision += 1
        for move_id, trial in trials.items():
            move = moves.move_by_id(plan, move_id)
            descendants = order[i + 1:] if isinstance(trial, dict) and trial.get("adjudications") else None
            minimum_revision += validate_trial(plan, rnd, move, trial, descendants)
        check(sum(t["minutes"] for t in trials.values()) <= spec["max_minutes"], "round is overallocated")
        check(sum(t["status"] in ("active", "stopped") for t in trials.values()) <= spec["max_active"],
              "round exceeds its active capacity")
        check(rnd["frozen"] == any(t["start"] is not None or t["review"] is not None for t in trials.values()),
              "round freeze disagrees with trial history")
        if key in children:
            check(trials and all(t["review"] is not None for t in trials.values()), "successor has an unreviewed parent")
    check(revision >= minimum_revision, "revision predates the recorded actions")
    study_exchange.validate_history(state, revision)


def archive_format(state):
    return LINEAGE_FORMAT if "fork" in state or "reconciliations" in state else FORMAT


def export(state, revision, destination):
    validate_state(state, revision)
    version = archive_format(state)
    encoded = (moves.canonical_json({"format": version, "revision": revision, "state": state}) + "\n").encode("ascii")
    fd, temporary = tempfile.mkstemp(prefix=".moves-archive-", dir=destination.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, destination)
    finally:
        os.unlink(temporary)
    return {"format": version, "revision": revision, "sha256": hashlib.sha256(encoded).hexdigest(),
            "bytes": len(encoded)}


def read_archive(source, expected):
    study.require(re.fullmatch("[0-9a-fA-F]{64}", expected), "supply the 64-character SHA-256 archive receipt")
    limit = study.MAX_STATE + MAX_ENVELOPE
    raw = read_regular_bytes(source, limit)
    study.require(hmac.compare_digest(hashlib.sha256(raw).hexdigest(), expected.lower()),
                  "archive digest differs from the supplied receipt")
    data = load_plan_json(raw.decode("utf-8"), max_bytes=limit, exact_numbers=True)
    study.fields(data, "format revision state", "archive")
    study.require(data["format"] in (FORMAT, LINEAGE_FORMAT), "unsupported archive format")
    validate_state(data["state"], data["revision"])
    study.require(data["format"] == archive_format(data["state"]), "archive format disagrees with its lineage")
    return data


def restore(destination, source, expected):
    data = read_archive(source, expected)
    return study.publish_workspace(destination, data["state"], data["revision"])


def register(subs):
    archive = subs.add_parser("archive", help="write a portable editable snapshot and print its SHA-256 receipt")
    archive.add_argument("--output", dest="destination", type=Path, required=True)
    restore_parser = subs.add_parser("restore", help="restore a verified archive into a fresh workspace")
    restore_parser.add_argument("archive", type=Path)
    restore_parser.add_argument("--sha256", required=True, help="expected SHA-256 from the archive receipt")
