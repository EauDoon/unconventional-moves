"""Stress a predeclared effect decision by withholding groups of supporting source records."""
from __future__ import annotations

import hashlib
from collections import defaultdict
from pathlib import Path

try:
    from . import moves, study, study_archive, study_checkpoints, study_effect
except ImportError:
    import moves
    import study
    import study_archive
    import study_checkpoints
    import study_effect


COMMANDS = ("source-map", "source-stress")
MAP_FORMAT = "unconventional-moves/source-group-map-v1"
REPORT_FORMAT = "unconventional-moves/source-stress-v1"


def dependencies(report):
    rows = []
    sources = set()
    for checkpoint in report["checkpoints"]:
        support = {}
        if checkpoint["classification"] != "unresolved":
            for side in ("reference", "followup"):
                reading = checkpoint[side]["readings"][0]
                labels = {"original_source": reading["source"]}
                if reading["amendments"]:
                    labels["latest_correction_reference"] = reading["amendments"][-1]["reference"]
                sources.update(labels.values())
                support[side] = {"evidence_id": reading["id"], **labels}
        rows.append({"elapsed_hours": checkpoint["elapsed_hours"], "classification": checkpoint["classification"],
                     "improvement_exact": checkpoint["improvement_exact"], "support": support})
    return rows, sources


def assignments(document, binding, sources):
    study.fields(document, "format revision state_sha256 rule_sha256 assignments", "source group map")
    study.require(moves.canonical_json({key: document[key] for key in binding}) == moves.canonical_json(binding),
                  "group map belongs to another revision, study state or rule")
    entries = document["assignments"]
    study.require(isinstance(entries, list) and len(entries) == len(sources),
                  "assign every supporting source label exactly once")
    groups = {}
    for entry in entries:
        study.fields(entry, "source group", "source assignment")
        source = study.label(entry["source"], "source")
        study.require(source in sources and source not in groups, "unknown or duplicate supporting source")
        groups[source] = study.label(entry["group"], "group")
    return groups


def scenario(report, rows, withheld):
    hits = 0
    unknown = 0
    affected = []
    for row in rows:
        if not withheld.isdisjoint(row["groups"]):
            affected.append(row["elapsed_hours"])
            unknown += 1
        elif row["classification"] == "unresolved":
            unknown += 1
        elif row["classification"] == "meets":
            hits += 1
    status, bounds = study_effect.conclusion(hits, unknown, report["rule"]["required"], len(rows), report["blockers"])
    return {"status": status, "bounds": bounds, "affected_hours": affected, "blockers": report["blockers"]}


def bind_rows(rows, source_groups):
    for row in rows:
        row["groups"] = sorted({source_groups[label] for reading in row["support"].values()
                                for field, label in reading.items() if field != "evidence_id"})


def stress(report, rows, source_groups, chosen):
    labels_by_group = defaultdict(list)
    for source, group in sorted(source_groups.items()):
        labels_by_group[group].append(source)
    groups = sorted(labels_by_group)
    study.require(len(chosen) == len(set(chosen)) and set(chosen) <= set(groups),
                  "supply distinct group names from the saved group map")
    bind_rows(rows, source_groups)
    original = scenario(report, rows, set())
    solo = [{"group": group, "sources": labels_by_group[group], **scenario(report, rows, {group})} for group in groups]
    withheld = set(chosen)
    joint = {"groups": sorted(withheld), **scenario(report, rows, withheld)}
    witness = None
    if joint["status"] != original["status"]:
        # Withdrawing more groups only removes known pairs. Once unresolved,
        # a previously definite conclusion stays unresolved for every superset.
        minimal = set(withheld)
        for group in sorted(withheld):
            trial = minimal - {group}
            if scenario(report, rows, trial)["status"] == joint["status"]:
                minimal = trial
        witness = {"groups": sorted(minimal), **scenario(report, rows, minimal)}
    return {"baseline": original, "leave_one_out": solo, "joint": joint, "joint_witness": witness,
            "sensitive_groups": [case["group"] for case in solo if case["status"] != original["status"]],
            "checkpoints": rows}


def source_context(state, revision, args):
    study_archive.validate_state(state, revision)
    report = study_effect.rule_report(state, revision, args)
    rows, sources = dependencies(report)
    binding = {"format": MAP_FORMAT, "revision": revision, "state_sha256": moves.plan_digest(state),
               "rule_sha256": report["rule_sha256"]}
    return report, rows, sources, binding


def read_groups(args, binding, sources):
    document, digest = study_checkpoints.read_receipted_json(args.groups, args.groups_sha256, "source group map",
                                                             max_bytes=2 * study.MAX_STATE)
    groups = assignments(document, binding, sources)
    return groups, digest


def run(state, revision, args):
    report, rows, sources, binding = source_context(state, revision, args)
    if args.operation == "source-map":
        entries = [{"source": label, "group": f"source-{index:03}"} for index, label in enumerate(sorted(sources), 1)]
        raw = moves.canonical_json({**binding, "assignments": entries}) + "\n"
        moves.emit(raw, args.destination)
        return {"revision": revision, "sha256": hashlib.sha256(raw.encode("ascii")).hexdigest(),
                "supporting_labels": len(entries), "rule_sha256": report["rule_sha256"]}

    groups, digest = read_groups(args, binding, sources)
    return {"format": REPORT_FORMAT, "revision": revision, "state_sha256": binding["state_sha256"],
            "rule_sha256": report["rule_sha256"], "groups_sha256": digest,
            "reference": report["reference"]["round"], "followup": report["followup"]["round"], "move": report["move"],
            "minimum_effect": report["rule"]["minimum_effect"], "direction": report["direction"],
            "first_interval_conflicts": study_effect.first_interval_conflicts(report),
            **stress(report, rows, groups, args.withhold),
            "scope": "A withheld group removes the definite classification of each affected scheduled hour. "
                     "Grouping and source labels are reviewer declarations. Measurement conditions, stops, "
                     "and adjudication gates remain in force. These scenarios do not establish independence or truth."}


def register(subs):
    draft = subs.add_parser("source-map", help="prepare an editable grouping of sources supporting matched readings")
    draft.add_argument("--output", dest="destination", type=Path, required=True)
    review = subs.add_parser("source-stress", help="reassess an effect rule with supporting source groups withheld")
    review.add_argument("--groups", type=Path, required=True)
    review.add_argument("--groups-sha256", required=True, help="expected digest of the reviewed group map")
    review.add_argument("--withhold", action="append", default=[], metavar="GROUP", help="repeat for a joint scenario")
    review.add_argument("--output", type=Path)
    for parser in (draft, review):
        parser.add_argument("rule", type=Path)
        parser.add_argument("--sha256", required=True, help="effect rule receipt")
        parser.add_argument("--schedule", type=Path, required=True)
        parser.add_argument("--baseline", type=Path, required=True)
