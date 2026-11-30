"""Named review forks and receipt-bound reconciliation of measurement corrections."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

try:
    from . import moves, study, study_archive, study_merge
    from .validate_plan import load_plan_json, read_regular_bytes
except ImportError:
    import moves
    import study
    import study_archive
    import study_merge
    from validate_plan import load_plan_json, read_regular_bytes


PROPOSAL_FORMAT = "unconventional-moves/reconciliation-v1"
SIDES = ("left", "right")


def digest(value):
    return hashlib.sha256(moves.canonical_json(value).encode("ascii")).hexdigest()


def sha(value):
    study.require(isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value), "invalid saved SHA-256")


def proposal_digest(inputs, proposal):
    return digest({"format": PROPOSAL_FORMAT, "inputs": inputs, "proposal": proposal})


def fork(args):
    source = study_archive.read_archive(args.archive, args.sha256)
    state = source["state"]
    study.require("fork" not in state, "use a restored common base or a reconciled workspace to start a new fork")
    revision = source["revision"] + 1
    state["fork"] = {"name": study.label(args.name, "fork name"), "base_sha256": args.sha256.lower(),
                     "base_revision": source["revision"]}
    receipt = study.publish_workspace(args.workspace, state, revision)
    return {**receipt, "fork": state["fork"]}


def validate_sources(inputs, proposal):
    study.fields(inputs, "base left right", "source archives")
    base = inputs["base"]
    study.fields(base, "sha256 revision", "base archive")
    sha(base["sha256"])
    study.integer(base["revision"], "base revision", 1, study.MAX_REVISION)
    study.fields(proposal, "changes conflicts", "proposal")
    rows = []
    for key in ("changes", "conflicts"):
        study.require(isinstance(proposal[key], list), "invalid proposal rows")
        rows.extend(proposal[key])
    for side in SIDES:
        item = inputs[side]
        study.fields(item, "sha256 revision name", "review archive")
        sha(item["sha256"])
        study.label(item["name"], "fork name")
        study.integer(item["revision"], "fork revision", 1, study.MAX_REVISION)
        count = 0
        for row in rows:
            study.require(isinstance(row, dict) and isinstance(row.get(side), list), "invalid source correction trail")
            count += len(row[side])
        study.require(item["revision"] == base["revision"] + 1 + count,
                      f"{side} revision includes work outside the correction history")
    study.require(inputs["left"]["name"] != inputs["right"]["name"], "choose two differently named review forks")
    study.require(len({inputs[k]["sha256"] for k in inputs}) == 3, "choose three distinct archive receipts")


def load_proposal(args):
    archives = {k: study_archive.read_archive(getattr(args, k), getattr(args, k + "_sha256"))
                for k in ("base", *SIDES)}
    base = archives["base"]
    study.require("fork" not in base["state"], "the common base must be an original or reconciled workspace")
    base_sha = args.base_sha256.lower()
    inputs = {"base": {"sha256": base_sha, "revision": base["revision"]}}
    for side in SIDES:
        archive = archives[side]
        marker = archive["state"].pop("fork", None)
        study.require(marker is not None and marker["base_sha256"] == base_sha and
                      marker["base_revision"] == base["revision"], f"{side} fork does not identify this base archive")
        inputs[side] = {"sha256": getattr(args, side + "_sha256").lower(), "revision": archive["revision"],
                        "name": marker["name"]}
    proposal = study_merge.plan_merge(base["state"], archives["left"]["state"], archives["right"]["state"])
    validate_sources(inputs, proposal)
    return base, inputs, proposal


def validate_history(state, revision):
    history = state.get("reconciliations", [])
    study.require(isinstance(history, list) and (history or "reconciliations" not in state),
                  "invalid reconciliation history")
    previous = 0
    ends = {}
    for item in history:
        study.fields(item, "revision inputs proposal proposal_sha256 resolutions bases", "reconciliation receipt")
        inputs, proposal = item["inputs"], item["proposal"]
        validate_sources(inputs, proposal)
        study.require(item["proposal_sha256"] == proposal_digest(inputs, proposal), "saved proposal digest differs")
        study.require(inputs["base"]["revision"] >= previous, "reconciliation history moves backward")
        chosen = study_merge.selected_amendments(proposal, item["resolutions"])
        study_merge.validate_saved_merge(state, proposal, item["resolutions"], item["bases"])
        for entry in item["bases"]:
            key = (entry["round"], entry["move"])
            start = entry["amendment_count"]
            study.require(start >= ends.get(key, 0), "reconciliation trials overlap earlier accepted changes")
            ends[key] = start + len(chosen[key])
        previous = inputs["base"]["revision"] + 1 + sum(map(len, chosen.values()))
        study.integer(item["revision"], "reconciled revision", 1, revision)
        study.require(item["revision"] == previous, "receipt revision disagrees with accepted changes")
    if "fork" in state:
        marker = state["fork"]
        study.fields(marker, "name base_sha256 base_revision", "fork origin")
        sha(marker["base_sha256"])
        study.label(marker["name"], "fork name")
        study.integer(marker["base_revision"], "fork base revision", max(previous, 1), revision - 1)


def read_decisions(raw, binding):
    document = load_plan_json(raw.decode("utf-8"), max_bytes=study.MAX_STATE)
    study.fields(document, "proposal_sha256 resolutions", "decisions")
    study.require(document["proposal_sha256"] == binding, "decisions belong to a different proposal")
    return document["resolutions"]


def rebuild_join(base, inputs, proposal, resolutions):
    """Rebuild an editable join only from the supplied source archives and resolutions."""
    binding = proposal_digest(inputs, proposal)
    state = study_merge.apply_merge(base["state"], proposal, resolutions)
    chosen = study_merge.selected_amendments(proposal, resolutions)
    accepted = sum(map(len, chosen.values()))
    revision = base["revision"] + accepted + 1
    bases = [{"round": r, "move": m, "amendment_count": len(base["state"]["rounds"][r]["trials"][m].get("amendments", []))}
             for r, m in sorted(chosen)]
    state.setdefault("reconciliations", []).append({"revision": revision, "inputs": inputs, "proposal": proposal,
                                                   "proposal_sha256": binding, "resolutions": resolutions, "bases": bases})
    study_archive.validate_state(state, revision)
    return state, revision, accepted


def run(args):
    if args.operation == "fork":
        return fork(args)
    base, inputs, proposal = load_proposal(args)
    binding = proposal_digest(inputs, proposal)
    if args.operation == "reconcile-plan":
        rows = [{"id": row["id"], "choice": None, "by": "", "reason": "", "reference": ""}
                for row in proposal["conflicts"]]
        template = {"proposal_sha256": binding, "resolutions": rows}
        return {"format": PROPOSAL_FORMAT, "inputs": inputs, "proposal_sha256": binding,
                **proposal, "decisions_template": template}
    resolutions = []
    decision_sha = None
    if args.decisions:
        raw = read_regular_bytes(args.decisions, study.MAX_STATE)
        resolutions = read_decisions(raw, binding)
        decision_sha = hashlib.sha256(raw).hexdigest()
    state, revision, accepted = rebuild_join(base, inputs, proposal, resolutions)
    published = study.publish_workspace(args.workspace, state, revision)
    return {**published, "proposal_sha256": binding, "accepted_amendments": accepted,
            "resolved_conflicts": len(resolutions), "inputs": inputs, "decision_sha256": decision_sha}


def add_source_archives(parser):
    for name in ("base", *SIDES):
        parser.add_argument(name, type=Path)
        parser.add_argument("--" + name + "-sha256", required=True)


def register(subs):
    p = subs.add_parser("fork", help="create a named review copy from a receipt-verified common archive")
    p.add_argument("archive", type=Path)
    p.add_argument("--name", required=True)
    p.add_argument("--sha256", required=True)
    for name, help_text in (("reconcile-plan", "preview correction changes and conflicts without creating a study"),
                            ("reconcile", "join two correction histories into a fresh study")):
        parser = subs.add_parser(name, help=help_text)
        add_source_archives(parser)
        if name == "reconcile-plan":
            parser.add_argument("--output", type=Path, help="optional new JSON proposal file")
        else:
            parser.add_argument("--decisions", type=Path, help="proposal-bound decisions for every conflict")
