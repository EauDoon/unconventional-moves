#!/usr/bin/env python3
"""Local authoring and review utilities. Never execute the proposed moves."""
from __future__ import annotations

import argparse
import csv
import io
import html
import hashlib
import json
import math
import re
import sys
import unicodedata
from collections.abc import Callable
from pathlib import Path
from decimal import Decimal, Inexact, localcontext
from datetime import date, timedelta
from urllib.parse import urlsplit

try:
    from .validate_plan import (MAX_PLAN_BYTES, MOVE_FIELDS, has_visible_text, load_plan_json, read_json_file,
                                read_regular_bytes, validate_experiment,
                                validate_plan_data)
    from .validate_response import LABELS as RESPONSE_LABELS, check_response, idea_fields, parse_response, read_response_file
    from .portfolio import analyze_portfolio
    from .versioning import VersionAction
except ImportError:
    from validate_plan import (MAX_PLAN_BYTES, MOVE_FIELDS, has_visible_text, load_plan_json, read_json_file,
                               read_regular_bytes, validate_experiment,
                               validate_plan_data)
    from validate_response import LABELS as RESPONSE_LABELS, check_response, idea_fields, parse_response, read_response_file
    from portfolio import analyze_portfolio
    from versioning import VersionAction

ROOT = Path(__file__).resolve().parents[1]


def read_plan(path: Path, *, exact_numbers: bool = True) -> dict:
    plan = read_json_file(path, exact_numbers=exact_numbers)
    failures = validate_plan_data(plan)
    if failures:
        raise ValueError("Invalid plan: " + "; ".join(failures))
    return plan


def emit(content: str, output: Path | None) -> None:
    if output is None:
        if hasattr(sys.stdout, 'reconfigure'):
            sys.stdout.reconfigure(encoding='utf-8', errors='strict', newline='\n')
        print(content, end="" if content.endswith("\n") else "\n")
        return
    # Exclusive creation protects existing drafts, symlinks, and input files.
    # A failed write must not leave a partial file that later blocks a retry.
    encoded = content.encode("utf-8")
    handle = output.open("xb")
    try:
        with handle:
            handle.write(encoded)
    except BaseException:
        try:
            output.unlink()
        except OSError:
            pass
        raise


def review_plan(plan: dict) -> dict:
    """Deterministic editorial prompts, not a safety or novelty certification."""
    findings = []
    for field in ("mechanism", "concrete_move", "test_48h"):
        seen = {}
        for move in plan["moves"]:
            normalized = " ".join(move[field].casefold().split())
            if normalized in seen:
                findings.append({"code": "repeated_" + field, "move_id": move["id"],
                                 "related_move_id": seen[normalized],
                                 "message": "Review whether these moves provide distinct learning."})
            else:
                seen[normalized] = move["id"]
    for move in plan["moves"]:
        if not re.search(r"(?i)\b(facts?|sources?|prompt|inferen\w*|speculat\w*|hypothes\w*|assum\w*)\b", move["evidence_status"]):
            findings.append({"code": "evidence_label_unclear", "move_id": move["id"],
                             "message": "Separate supported facts from inference and speculation."})
    if plan["high_stakes"]:
        findings.append({"code": "source_verification_required", "message":
                         "A human must verify source currency, authority, relevance, and consequential boundaries before proceeding."})
    if plan["contract_version"].endswith("v0.1"):
        findings.append({"code": "unstructured_bounds", "message": "Version 0.1 bounds require manual review; version 0.2 adds measurable fields."})
    return {"contract_valid": True, "review_complete": False, "findings": findings,
            "human_checks": ["Do the mechanisms differ in practice?", "Are costs, consent, and rollback realistic?",
                             "Does the success signal measure the goal?", "Does one selected action follow from the stated constraints?"],
            "limitation": "Text checks cannot establish novelty, truth, safety, consent, or likely effectiveness."}


def markdown_text(value: object) -> str:
    """Render user text as a single inert Markdown paragraph."""
    text = " ".join(str(value).split())
    text = re.sub(r"([\\`*_{}\[\]()#+.!|>~:-])", r"\\\1", text)
    return html.escape(text, quote=False)


def move_by_id(plan: dict, move_id: str) -> dict:
    for move in plan["moves"]:
        if move["id"] == move_id:
            return move
    raise ValueError(f"unknown move ID: {move_id}")


def plan_index(plan: dict) -> dict:
    return {"goal": plan["goal"], "contract_version": plan["contract_version"],
            "plan_sha256": plan_digest(plan), "selected_move_id": plan.get("selected_move_id"),
            "moves": [{key: move[key] for key in ("id", "title", "mechanism")} for move in plan["moves"]]}


def contrast_moves(plan: dict, first_id: str, second_id: str) -> dict:
    if first_id == second_id:
        raise ValueError("choose two distinct move IDs")
    first, second = (move_by_id(plan, key) for key in (first_id, second_id))
    rows = [{"field": key, "first": first[key], "second": second[key]}
            for key in ("title", "mechanism", "concrete_move", "why_overlooked", "test_48h",
                        "success_signal", "stop_condition", "bounds", "evidence_status")]
    if "experiment" in first:
        for key in sorted(first["experiment"]):
            rows.append({"field": "experiment." + key, "first": first["experiment"][key],
                         "second": second["experiment"][key]})
    return {"plan_sha256": plan_digest(plan), "first_id": first_id, "second_id": second_id,
            "selected_move_id": plan.get("selected_move_id"), "fields": rows}


def review_worksheet(plan: dict, review: dict) -> str:
    lines = ["# Portfolio review worksheet", "", markdown_text(plan["goal"]), "",
             "Plan SHA-256: " + plan_digest(plan), "", "## Findings", ""]
    for item in review["findings"]:
        context = " / ".join(markdown_text(item[key]) for key in ("move_id", "related_move_id") if key in item)
        lines.append("- " + markdown_text(item["message"]) + (" (" + context + ")" if context else ""))
    if not review["findings"]:
        lines.append("The editorial check raised no findings.")
    lines.extend(["", "## Human checks", ""])
    lines.extend("- [ ] " + question for question in review["human_checks"])
    lines.extend(["", review["limitation"], ""])
    return "\n".join(lines)


def render_plan(plan: dict) -> str:
    lines = ["# Unconventional Moves plan", "", markdown_text(plan["goal"]), "",
             "Declared plan only. Human review is required before any experiment.", ""]
    for move in plan["moves"]:
        lines.extend(["## " + markdown_text(move["id"]) + ": " + markdown_text(move["title"]), ""])
        for field in ("mechanism", "concrete_move", "why_overlooked", "test_48h", "success_signal", "stop_condition", "evidence_status", "bounds"):
            lines.extend(["**" + field.replace("_", " ").capitalize() + ":** " + markdown_text(move[field]), ""])
        if "experiment" in move:
            for field, value in move["experiment"].items():
                lines.extend(["**Experiment " + field.replace("_", " ") + ":** " + markdown_text(value), ""])
    lines.extend(["## Sources", ""])
    if not plan["sources"]:
        lines.extend(["None supplied. This is not verification of factual claims.", ""])
    for source in plan["sources"]:
        lines.extend(["- " + " | ".join(markdown_text(source[field]) for field in ("title", "publisher", "date", "url", "supports") if field in source)])
    if "selected_move_id" in plan:
        lines.extend(["", "**Declared selected move:** " + markdown_text(plan["selected_move_id"]), "",
                      "Selection records no verified chooser or approval. Check that the free-text priority describes this move; semantic alignment is not validated."])
    lines.extend(["", "**Prioritized action:** " + markdown_text(plan["prioritized_action"]), ""])
    return "\n".join(lines) + "\n"


def render_html(plan: dict) -> str:
    def escape(value):
        return html.escape(str(value), quote=True)
    selected = plan.get("selected_move_id")
    sections, navigation = [], []
    for index, move in enumerate(plan["moves"], 1):
        anchor = "move-" + str(index)
        chosen = move["id"] == selected
        navigation.append(f'<a href="#{anchor}">{index:02d} {escape(move["title"])}' + (" (declared selection)" if chosen else "") + '</a>')
        fields = "".join(f'<dt>{escape(key.replace("_", " ").title())}</dt><dd>{escape(move[key])}</dd>'
                         for key in ("mechanism", "concrete_move", "why_overlooked", "test_48h", "success_signal", "stop_condition", "evidence_status", "bounds"))
        experiment = ""
        if "experiment" in move:
            rows = "".join(f'<dt>{escape(key.replace("_", " ").title())}</dt><dd>{escape(value)}</dd>' for key, value in move["experiment"].items())
            experiment = '<details open><summary>Declared experiment and rollback</summary><dl>' + rows + '</dl></details>'
        sections.append(f'<article id="{anchor}"><p class="eyebrow">Approach {index:02d}' + (" / Declared selection" if chosen else "") +
                        f'</p><h2>{escape(move["title"])}</h2><p class="identity">{escape(move["id"])}</p><dl>{fields}</dl>{experiment}<a class="back" href="#top">Back to overview</a></article>')
    sources = "".join('<li>' + escape(" | ".join(str(source[key]) for key in ("title", "publisher", "date", "url", "supports") if key in source)) + '</li>' for source in plan["sources"])
    priority = '<section aria-label="Recorded priority"><h2>Recorded priority</h2>'
    if selected is not None:
        priority += '<p>Declared selected move: ' + escape(selected) + '</p><p>Selection records no verified chooser or approval. Check that the free-text priority describes this move; semantic alignment is not validated.</p>'
    priority += '<p>' + escape(plan["prioritized_action"]) + '</p></section>'
    css = '''body{margin:0;background:#f3f5f8;color:#172337;font:17px/1.6 system-ui,sans-serif}main{max-width:1060px;margin:auto;padding:40px 24px}h1{font-size:clamp(2rem,5vw,3.4rem);line-height:1.15;margin:12px 0}h2{font-size:1.6rem;line-height:1.25}h3{font-size:1.1rem}.eyebrow{font-size:.78rem;text-transform:uppercase;letter-spacing:.12em;font-weight:700;color:#35567b}.notice{border-left:4px solid #bd7c22;background:#fff5e1;padding:16px 20px}.identity{font:13px/1.6 ui-monospace,monospace;color:#526073;overflow-wrap:anywhere}nav{display:grid;gap:8px;margin:24px 0}a{color:#174d85;text-underline-offset:4px}nav a{padding:10px 14px;border:1px solid #cbd3df;background:white;border-radius:5px}a:focus-visible,summary:focus-visible{outline:3px solid #9b4e05;outline-offset:4px}article{background:white;border:1px solid #dce2ea;border-radius:10px;padding:28px;margin:24px 0;scroll-margin-top:16px}dl{display:grid;grid-template-columns:180px 1fr;gap:12px 20px}dt{font-weight:650}dd{margin:0;white-space:pre-wrap;overflow-wrap:anywhere}summary{cursor:pointer;font-weight:700;padding:10px 0}details{border-top:1px solid #dce2ea;margin-top:22px}.back{display:inline-block;margin-top:18px}li{overflow-wrap:anywhere}footer{padding-top:20px;border-top:1px solid #cbd3df}section p{overflow-wrap:anywhere}@media(max-width:600px){main{padding:24px 16px}article{padding:20px}dl{grid-template-columns:1fr;gap:4px}dd{margin-bottom:14px}}@media print{body{background:white;font-size:11pt}main{max-width:none;padding:0}nav,.back{display:none}article{break-inside:avoid;border-radius:0}details{display:block}a{color:inherit}}'''
    return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'"><title>Unconventional Moves / Review</title><style>' + css + '</style></head><body><main id="top"><header><p class="eyebrow">Unconventional Moves / Offline review</p><h1>A considered next move.</h1><p>' + escape(plan["goal"]) + '</p><p class="identity">Plan SHA-256: ' + plan_digest(plan) + '</p><p class="notice"><strong>Human review required.</strong> No action is started or approved. Claims, consent, measurement, and rollback still need review.' + (' High-stakes plan: current reliable sources require human verification.' if plan["high_stakes"] else '') + '</p></header><nav aria-label="Approaches">' + ''.join(navigation) + '</nav>' + ''.join(sections) + '<footer><h2>Declared sources</h2><p>No source was opened or verified by this report.</p><ul>' + (sources or '<li>None supplied.</li>') + '</ul><p>Comparison, novelty, safety, and effectiveness remain matters for human review. This offline report contains no execution or account controls.</p></footer>' + priority + '</main></body></html>\n'


def canonical_json(value: object) -> str:
    """Use the same parsed JSON representation for revision diffs and bindings."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def plan_digest(plan: dict) -> str:
    return hashlib.sha256(canonical_json(plan).encode("utf-8")).hexdigest()


def selected_move(plan: dict) -> dict:
    if plan["contract_version"] != "unconventional-moves/v0.2":
        raise ValueError("experiment workflow requires a version 0.2 plan")
    return next(move for move in plan["moves"] if move["id"] == plan["selected_move_id"])


def experiment_card(plan: dict) -> dict:
    move = selected_move(plan)
    return {"contract_version": "unconventional-moves/card-v0.1", "plan_sha256": plan_digest(plan),
            "state": "human_review_required", "goal": plan["goal"], "move_id": move["id"],
            "concrete_move": move["concrete_move"], "success_signal": move["success_signal"],
            "stop_condition": move["stop_condition"], "experiment": move["experiment"],
            "high_stakes": plan["high_stakes"],
            "review_before_start": ["Confirm actual consent and authority.", "Verify baseline and measurement method.",
                                    "Check current sources when high stakes.", "Confirm rollback and downside limits."],
            "limitation": "This card grants no authority and does not start, schedule, or execute a test."}


OUTCOME_FIELDS = {"contract_version", "plan_sha256", "move_id", "observed_value", "elapsed_hours", "active_minutes", "stop_triggered", "consent_confirmed", "notes"}


def render_card(plan: dict) -> str:
    card = experiment_card(plan)
    lines = ["# Experiment review card", "", "Human review required. No test has been started.", ""]
    for field in ("plan_sha256", "goal", "move_id", "concrete_move", "success_signal", "stop_condition", "high_stakes"):
        lines.append("- **" + field.replace("_", " ").title() + ":** " + markdown_text(str(card[field])))
    lines.extend(["", "## Declared experiment", ""])
    for field, value in card["experiment"].items():
        lines.append("- **" + field.replace("_", " ").title() + ":** " + markdown_text(str(value)))
    lines.extend(["", "## Review before starting", ""])
    lines.extend("- [ ] " + markdown_text(item) for item in card["review_before_start"])
    lines.extend(["", "Source claims: " + str(len(plan["sources"])) + " supplied; none verified by this card.", "", card["limitation"], "",
                  "The move ID is the declared selection, not verified human approval. Check that the free-text priority describes this move; semantic alignment is not validated.", "",
                  "**Recorded first step and reason:** " + markdown_text(plan["prioritized_action"]), ""])
    return "\n".join(lines)


def target_reached(experiment: dict, observed: int | float | None) -> bool | None:
    if observed is None:
        return None
    value, target = Decimal(str(observed)), Decimal(str(experiment["target"]))
    return value >= target if experiment["direction"] == "increase" else value <= target


def evaluate_outcome(plan: dict, outcome: object, *, move_id: str | None = None) -> dict:
    move = selected_move(plan) if move_id is None else move_by_id(plan, move_id)
    return _review_bound_outcome(outcome, move, plan_digest(plan), plan["high_stakes"])


def _review_bound_outcome(outcome: object, move: dict, digest: str, high_stakes: bool) -> dict:
    if not isinstance(outcome, dict) or set(outcome) != OUTCOME_FIELDS:
        raise ValueError("outcome must contain exactly the documented fields")
    if outcome["contract_version"] != "unconventional-moves/outcome-v0.1":
        raise ValueError("unsupported outcome contract")
    if outcome["plan_sha256"] != digest or outcome["move_id"] != move["id"]:
        raise ValueError("outcome does not match the current plan revision and selected move; retain old records with their original plan and use observation-draft for this revision")
    experiment = move["experiment"]
    reasons = outcome_stop_reasons(experiment, outcome)
    observed = outcome["observed_value"]
    target_met = target_reached(experiment, observed)
    return {"plan_sha256": digest, "move_id": move["id"], "target_met": target_met,
            "measurement": measurement_context(experiment, observed),
            "decision": "stop_and_review" if reasons else "review_observation", "reasons": reasons,
            "source_verification_required": high_stakes,
            "limitation": "Self-reported observations do not establish causation or general effectiveness. No result authorizes continuation or expansion."}


def outcome_stop_reasons(experiment: dict, outcome: dict) -> list[str]:
    """Validate a reported measurement and return its binding stop conditions."""
    for field in ("observed_value", "elapsed_hours", "active_minutes"):
        value = outcome[field]
        if value is None and field == "observed_value":
            continue
        if type(value) not in (int, float) or (type(value) is float and not math.isfinite(value)):
            raise ValueError(f"outcome {field} must be finite numeric data")
        if field != "observed_value" and not 0 <= value <= 1_000_000:
            raise ValueError(f"outcome {field} must be between zero and one million")
    for field in ("stop_triggered", "consent_confirmed"):
        if type(outcome[field]) is not bool:
            raise ValueError(f"outcome {field} must be boolean")
    if not isinstance(outcome["notes"], str) or not has_visible_text(outcome["notes"]):
        raise ValueError("outcome notes must describe the observation and limitations")
    if Decimal(str(outcome["active_minutes"])) > Decimal(str(outcome["elapsed_hours"])) * 60:
        raise ValueError("outcome active minutes cannot exceed elapsed time")
    reasons = []
    if outcome["stop_triggered"]:
        reasons.append("declared_stop_condition_triggered")
    if outcome["active_minutes"] >= experiment["max_minutes"]:
        reasons.append("active_time_limit_reached")
    if outcome["elapsed_hours"] >= experiment["duration_hours"]:
        reasons.append("experiment_window_ended")
    if experiment["exposure"] == "consenting_participants" and not outcome["consent_confirmed"]:
        reasons.append("consent_not_confirmed")
    return reasons


def _exact_precision(*numbers: Decimal) -> int:
    """Significant digits that keep sums, differences, and products by 60 exact.

    Each finite operand occupies digit positions from its exponent (lowest) to
    exponent + digits - 1 (highest). The result needs the combined range of all
    operands, not the widest single operand: with 28 digits, 2e-5 - 1e30 rounds
    to -1e30, so a progress fraction displays 1 while the exact target
    comparison says the target was not met. Four extra digits cover a carry and
    the two digits of a factor of 60, and keep a quotient that is not exactly 1
    distinguishable from 1.
    """
    highs, lows = [], []
    for number in numbers:
        if not number.is_finite():
            continue
        _sign, digits, exponent = number.as_tuple()
        highs.append(exponent + len(digits) - 1)
        lows.append(exponent)
    if not highs:
        return 28
    return max(28, max(highs) - min(lows) + 4)


def _legacy_precision(*numbers: Decimal) -> int:
    """The progress precision of 0.2.0: at least 28 digits, and at least each
    finite operand's digit count plus the size of its exponent."""
    precision = 28
    for number in numbers:
        if number.is_finite():
            _sign, digits, exponent = number.as_tuple()
            precision = max(precision, len(digits) + abs(exponent))
    return precision


def _working_precision(legacy: int, operands: tuple[Decimal, ...], steps: Callable[[], object]) -> int:
    """The precision 0.2.0 used, widened only where it rounds an exact step.

    verify-handoff recomputes every derived string and requires an exact match,
    so an inexact quotient must keep the precision it was first written with.
    When that precision rounds a difference or product in steps(), the earlier
    output was wrong, and the combined range of the operands is used instead.
    """
    with localcontext() as context:
        context.prec = legacy
        context.clear_flags()
        steps()
        if not context.flags[Inexact]:
            return legacy
    return max(legacy, _exact_precision(*operands))


def measurement_context(experiment: dict, observed: int | float | None) -> dict:
    result = {key: experiment[key] for key in ("metric", "baseline", "target", "direction")}
    result.update(observed_value=observed, change_from_baseline=None, progress_fraction=None)
    if observed is not None:
        operands = tuple(Decimal(str(number)) for number in (experiment["baseline"], experiment["target"], observed))
        baseline, target, value = operands
        with localcontext() as context:
            context.prec = _working_precision(_legacy_precision(*operands), operands,
                                              lambda: (value - baseline, target - baseline))
            change, span = value - baseline, target - baseline
            fraction = change / span
            if fraction == 1 and change != span:
                # A rounded quotient must not claim that the observed value is the target.
                context.prec = max(context.prec, _exact_precision(*operands))
                fraction = change / span
            result["change_from_baseline"] = str(change)
            result["progress_fraction"] = str(fraction)
    return result


def _selection_switch(before, after):
    if not before.get("selected_move_id") or not after.get("selected_move_id"):
        return None
    if before["selected_move_id"] == after["selected_move_id"]:
        return None
    left, right = selected_move(before), selected_move(after)

    def choice(move):
        return {"move_id": move["id"], "stop_condition": move["stop_condition"],
                "experiment": move["experiment"]}

    return {"before": choice(left), "after": choice(right),
            "time_delta": {key: right["experiment"][key] - left["experiment"][key]
                           for key in ("start_within_hours", "duration_hours", "max_minutes")}}


def _support_changes(before, after):
    def groups(plan):
        claims = {}
        for index, row in enumerate(plan["sources"], 1):
            documents = claims.setdefault(row["supports"], {})
            documents.setdefault(_citation_url_key(row["url"]), []).append(index)
        return claims

    old, new = groups(before), groups(after)
    changes = []
    for claim in dict.fromkeys([*old, *new]):
        left, right = old.get(claim, {}), new.get(claim, {})
        if left.keys() != right.keys():
            changes.append({"supports": claim,
                            "removed": [indices for url, indices in left.items() if url not in right],
                            "added": [indices for url, indices in right.items() if url not in left],
                            "retained_documents": len(left.keys() & right.keys())})
    return changes


def compare_plans(before: dict, after: dict) -> dict:
    old = {move["id"]: move for move in before["moves"]}
    new = {move["id"]: move for move in after["moves"]}
    changed = []
    for move_id in sorted(old.keys() & new.keys()):
        fields = []
        for field in sorted(old[move_id].keys() | new[move_id].keys()):
            left, right = old[move_id].get(field), new[move_id].get(field)
            if canonical_json(left) != canonical_json(right):
                if field == "experiment" and isinstance(left, dict) and isinstance(right, dict):
                    fields.extend({"field": "experiment." + key, "before": left.get(key), "after": right.get(key)}
                                  for key in sorted(left.keys() | right.keys())
                                  if canonical_json(left.get(key)) != canonical_json(right.get(key)))
                else:
                    fields.append({"field": field, "before": left, "after": right})
        if fields:
            changed.append({"move_id": move_id, "changes": fields})
    metadata = [{"field": field, "before": before.get(field), "after": after.get(field)}
                for field in sorted((before.keys() | after.keys()) - {"moves"})
                if canonical_json(before.get(field)) != canonical_json(after.get(field))]
    triggers = []
    for item in metadata:
        if item["field"] in {"selected_move_id", "high_stakes", "sources", "goal", "prioritized_action", "contract_version"}:
            triggers.append({"move_id": None, "field": item["field"], "reason": "review_context_changed"})
    for move in changed:
        for item in move["changes"]:
            field = item["field"]
            if field == "experiment" or field.startswith("experiment.") or field in {"mechanism", "concrete_move", "why_overlooked", "test_48h",
                                                          "bounds", "stop_condition", "success_signal", "evidence_status"}:
                reason = "experiment_or_review_condition_changed"
                old_value, new_value = item["before"], item["after"]
                if (field in {"experiment.max_minutes", "experiment.duration_hours", "experiment.start_within_hours"}
                        and type(old_value) is int and type(new_value) is int and new_value > old_value):
                    reason = "declared_time_bound_expanded"
                triggers.append({"move_id": move["move_id"], "field": field, "reason": reason})
    for move_id in sorted(old.keys() ^ new.keys()):
        triggers.append({"move_id": move_id, "field": "move", "reason": "move_added_or_removed"})
    # A reorder is a change in the relative order of moves kept in both
    # revisions. Adding or removing a move is reported separately above.
    move_order_changed = [move_id for move_id in old if move_id in new] != [move_id for move_id in new if move_id in old]
    return {"before_sha256": plan_digest(before), "after_sha256": plan_digest(after),
            "added_move_ids": sorted(new.keys() - old.keys()), "removed_move_ids": sorted(old.keys() - new.keys()),
            "selection_switch": _selection_switch(before, after),
            "support_changes": _support_changes(before, after),
            "move_order_changed": move_order_changed, "changed_moves": changed, "metadata_changes": metadata,
            "review_triggers": triggers, "observation_binding_changed": plan_digest(before) != plan_digest(after),
            "limitation": "A changed plan needs renewed review. Differences do not establish improvement."}


def handoff_bundle(plan: dict, observation: object = None) -> dict:
    bundle = {"contract_version": "unconventional-moves/handoff-v0.1", "plan": plan,
              "plan_sha256": plan_digest(plan), "card": experiment_card(plan), "review": review_plan(plan),
              "observation": observation, "outcome_review": None if observation is None else evaluate_outcome(plan, observation)}
    if len((json.dumps(bundle, indent=2) + "\n").encode("utf-8")) > MAX_PLAN_BYTES:
        raise ValueError("handoff exceeds the supported JSON byte limit")
    return bundle


class HandoffMismatch(ValueError):
    """A handoff whose stored digest or derived fields differ from a recomputation.

    ``mismatches`` lists every differing leaf as path, change (changed,
    missing, or unexpected), the bundle value, and the recomputed value.
    """

    def __init__(self, message: str, mismatches: list[dict]):
        super().__init__(message)
        self.mismatches = mismatches


MISMATCH_PATHS_SHOWN = 5


def _same_json(left: object, right: object) -> bool:
    # The serialization the whole-bundle comparison uses: 1 and 1.0 differ.
    return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(right, sort_keys=True, allow_nan=False)


def _path_segment(key: str) -> str:
    return "." + key if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key) else "[" + json.dumps(key) + "]"


def handoff_differences(bundle: object, expected: object, path: str = "") -> list[dict]:
    """Every differing leaf between a stored bundle and its recomputation, in a stable order."""
    if isinstance(bundle, dict) and isinstance(expected, dict):
        found = []
        for key in sorted(bundle.keys() | expected.keys()):
            child = (path + _path_segment(key)).lstrip(".")
            if key not in bundle:
                found.append({"path": child, "change": "missing", "recomputed": expected[key]})
            elif key not in expected:
                found.append({"path": child, "change": "unexpected", "bundle": bundle[key]})
            else:
                found.extend(handoff_differences(bundle[key], expected[key], child))
        return found
    if isinstance(bundle, list) and isinstance(expected, list):
        found = []
        for index in range(max(len(bundle), len(expected))):
            child = f"{path}[{index}]"
            if index >= len(bundle):
                found.append({"path": child, "change": "missing", "recomputed": expected[index]})
            elif index >= len(expected):
                found.append({"path": child, "change": "unexpected", "bundle": bundle[index]})
            else:
                found.extend(handoff_differences(bundle[index], expected[index], child))
        return found
    if _same_json(bundle, expected):
        return []
    return [{"path": path or "(root)", "change": "changed", "bundle": bundle, "recomputed": expected}]


def _mismatch_from(prefix: str, found: list[dict]) -> HandoffMismatch:
    shown = ", ".join(item["path"] for item in found[:MISMATCH_PATHS_SHOWN])
    more = len(found) - MISMATCH_PATHS_SHOWN
    return HandoffMismatch(prefix + ": " + shown + (f" and {more} more" if more > 0 else ""), found)


def _mismatch(prefix: str, bundle: dict, expected: dict) -> HandoffMismatch:
    return _mismatch_from(prefix, handoff_differences(bundle, expected) or [
        {"path": "(root)", "change": "changed", "bundle": bundle, "recomputed": expected}])


PLAN_DIGEST_MISMATCH = ("handoff plan_sha256 does not match the plan; the plan or its stored digest "
                        "was changed after the bundle was written")


def _check_plan_digest(bundle: dict) -> None:
    """Refuse a bundle whose plan and stored digest disagree, naming each plan-derived difference.

    plan_sha256 comes first, then every differing card and review path
    recomputed from the stored plan. The observation review is not recomputed:
    each record is bound to the plan digest it was written against.
    """
    recomputed = plan_digest(bundle["plan"])
    if bundle["plan_sha256"] == recomputed:
        return
    found = [{"path": "plan_sha256", "change": "changed", "bundle": bundle["plan_sha256"], "recomputed": recomputed}]
    try:
        derived = {"card": experiment_card(bundle["plan"]), "review": review_plan(bundle["plan"])}
    except ValueError:
        derived = {}
    found.extend(handoff_differences({key: bundle[key] for key in derived}, derived))
    raise _mismatch_from(PLAN_DIGEST_MISMATCH, found)


def mismatch_report(bundle: dict, mismatch: HandoffMismatch) -> dict:
    return {"consistent": False, "contract_version": bundle.get("contract_version"), "failure": str(mismatch),
            "mismatches": mismatch.mismatches,
            "regenerate": "Rebuild with handoff from the source plan and observations; do not edit records.",
            "limitation": "Paths name where the stored bundle differs from a recomputation. They do not say "
                          "which side is correct, who changed it, or whether any record is true."}


def verify_handoff(bundle: object) -> dict:
    if isinstance(bundle, dict) and bundle.get("contract_version") == "unconventional-moves/handoff-v0.2":
        fields = {"contract_version", "plan", "plan_sha256", "card", "review", "observations", "observations_sha256", "timeline_review"}
        if set(bundle) != fields or validate_plan_data(bundle["plan"]):
            raise ValueError("unsupported timeline handoff structure or invalid plan")
        _check_plan_digest(bundle)
        selected_move(bundle["plan"])
        try:
            review_timeline(bundle["plan"], bundle["observations"])
        except ValueError as exc:
            raise ValueError("handoff observations are invalid: " + str(exc)) from exc
        expected = timeline_handoff(bundle["plan"], bundle["observations"])
        if not _same_json(bundle, expected):
            raise _mismatch("timeline handoff digest or derived review does not match its contents", bundle, expected)
        return {"consistent": True, "plan_sha256": expected["plan_sha256"], "move_id": expected["card"]["move_id"],
                "checkpoint_count": len(bundle["observations"]), "human_review_required": True,
                "limitation": "Internal consistency only. An unsigned bundle does not authenticate authorship, completeness, factual truth, consent, or approval."}
    fields = {"contract_version", "plan", "plan_sha256", "card", "review", "observation", "outcome_review"}
    if not isinstance(bundle, dict) or set(bundle) != fields or bundle["contract_version"] != "unconventional-moves/handoff-v0.1":
        raise ValueError("unsupported handoff structure")
    if validate_plan_data(bundle["plan"]):
        raise ValueError("handoff contains an invalid plan")
    _check_plan_digest(bundle)
    selected_move(bundle["plan"])
    if bundle["observation"] is not None:
        try:
            evaluate_outcome(bundle["plan"], bundle["observation"])
        except ValueError as exc:
            raise ValueError("handoff observation is invalid: " + str(exc)) from exc
    expected = handoff_bundle(bundle["plan"], bundle["observation"])
    if not _same_json(bundle, expected):
        raise _mismatch("handoff digest or derived review does not match its contents", bundle, expected)
    return {"consistent": True, "plan_sha256": expected["plan_sha256"], "move_id": expected["card"]["move_id"],
            "observation_present": bundle["observation"] is not None, "human_review_required": True,
            "limitation": "Internal consistency only. Unsigned local bundle; authorship, factual truth, consent, and approval are not authenticated."}


def timeline_handoff(plan: dict, observations: object) -> dict:
    bundle = {"contract_version": "unconventional-moves/handoff-v0.2", "plan": plan,
              "plan_sha256": plan_digest(plan), "card": experiment_card(plan), "review": review_plan(plan),
              "observations": observations, "observations_sha256": plan_digest({"observations": observations}),
              "timeline_review": review_timeline(plan, observations)}
    if len((json.dumps(bundle, indent=2) + "\n").encode("utf-8")) > MAX_PLAN_BYTES:
        raise ValueError("timeline handoff exceeds the supported JSON byte limit")
    return bundle


def unpack_handoff(bundle: object, output_dir: Path) -> dict:
    """Restore verified source records for review, never approve continuation."""
    verification = verify_handoff(bundle)
    plan = bundle["plan"]
    if bundle["contract_version"] == "unconventional-moves/handoff-v0.2":
        observations = bundle["observations"]
    else:
        observations = [] if bundle["observation"] is None else [bundle["observation"]]
    timeline = review_timeline(plan, observations) if observations else None
    report = {"source_contract_version": bundle["contract_version"],
              "plan_sha256": verification["plan_sha256"], "move_id": verification["move_id"],
              "checkpoint_count": len(observations), "human_review_required": True,
              "decision": timeline["decision"] if timeline else "human_review_required",
              "reasons": timeline["reasons"] if timeline else [],
              "first_stop_checkpoint": timeline["first_stop_checkpoint"] if timeline else None,
              "observations_after_stop": timeline["observations_after_stop"] if timeline else False,
              "timeline_review": timeline,
              "limitation": "Only supplied records were restored. Internal consistency does not establish "
                            "completeness, authorship, factual truth, consent, approval, or permission to continue."}
    records = {"plan.json": plan, "checkpoints.json": observations,
               "handoff.json": bundle, "resume-review.json": report}
    # Validate and encode everything before creating the destination. Preserve
    # parsed JSON numbers and strings; never rebind observations to a new plan.
    files = {}
    for name, value in records.items():
        encoded = (json.dumps(value, indent=2, allow_nan=False) + "\n").encode("utf-8")
        if len(encoded) > MAX_PLAN_BYTES:
            raise ValueError("restored " + name + " exceeds the supported JSON byte limit")
        files[name] = encoded
    files["README.md"] = ("# Restored experiment records\n\n"
        "Decision: " + report["decision"] + "\n\n"
        "Supplied checkpoints: " + str(len(observations)) + "\n\n"
        "Human review is required. Unpacking starts no test and grants no approval or consent.\n\n"
        "- `handoff.json` retains the verified source bundle; keep it as the original record.\n"
        "- `plan.json` retains the exact parsed plan revision and selected move.\n"
        "- `checkpoints.json` retains every supplied observation in order, including notes, missing values, and zeros.\n"
        "- `resume-review.json` recomputes the full timeline and persistent stop reasons. Read it before further work.\n\n"
        "Use the repository or extracted package CLI with paths to these files. Review a nonempty history "
        "with `timeline`, `limits`, or `debrief`. An empty history means no observations were supplied; "
        "it is not evidence that no earlier activity occurred.\n\n"
        "For a later reported checkpoint, use `observation-draft` with this plan, fill in actual "
        "cumulative times and honest observations, then use `record` with `--history` pointing to "
        "this checkpoints file and a fresh `--output` path. Do not copy only the latest observation "
        "or reset cumulative times. Earlier stops remain active even when later entries clear their flags.\n\n"
        "Keep revisions separate: use `select` or edit a copy, then `compare` and prepare a new card "
        "and observation draft. Keep this history with its original plan; never rewrite its digest. "
        "Selection and revision do not approve another trial.\n\n" + report["limitation"] + "\n").encode("utf-8")
    # mkdir is exclusive, including existing empty directories and symlinks.
    # Use fixed filenames only; no authored content controls output paths.
    output_dir.mkdir()
    created = []
    try:
        for name, encoded in files.items():
            path = output_dir / name
            with path.open("xb") as handle:
                created.append(path)
                handle.write(encoded)
    except BaseException:
        # Clean only files this invocation created. Never remove unrelated files
        # that another process may have added to the directory.
        for path in reversed(created):
            try:
                path.unlink()
            except OSError:
                pass
        try:
            output_dir.rmdir()
        except OSError:
            pass
        raise
    return report


def _serial_pairs(plan, fits, earliest, max_minutes):
    """Screen two distinct experiments sharing one uninterrupted time slot."""
    pairs = []
    for first in fits:
        a = move_by_id(plan, first)["experiment"]
        second_start = earliest + a["duration_hours"]
        for second in fits:
            if second == first:
                continue
            b = move_by_id(plan, second)["experiment"]
            minutes = a["max_minutes"] + b["max_minutes"]
            # Both full declared windows have already passed every ceiling.
            if minutes <= max_minutes and second_start <= b["start_within_hours"]:
                pairs.append({"move_ids": [first, second], "start_hours": [earliest, second_start],
                              "finish_hours": second_start + b["duration_hours"], "max_minutes": minutes})
    return pairs


def screen_moves(plan: dict, max_minutes: int, exposure: str,
                 max_start_hours: int | None = None, max_duration_hours: int | None = None,
                 max_finish_hours: int | None = None, *, available_after_hours: int | None = None,
                 serial_pairs: bool = False) -> dict:
    selected_move(plan)
    if type(max_minutes) is not int or not 1 <= max_minutes <= 2880:
        raise ValueError("maximum active minutes must be an integer from 1 to 2880")
    if exposure not in {"self_only", "consenting_participants"}:
        raise ValueError("unsupported exposure ceiling")
    for value, minimum in ((max_start_hours, 0), (max_duration_hours, 1), (available_after_hours, 0)):
        if value is not None and (type(value) is not int or not minimum <= value <= 48):
            raise ValueError("start and duration ceilings must be integer hours within the supported 48-hour bounds")
    fits, excluded = [], []
    if max_finish_hours is not None and (type(max_finish_hours) is not int or not 1 <= max_finish_hours <= 96):
        raise ValueError("finish ceiling must be an integer from 1 to 96 hours")
    finish_windows = []
    for move in plan["moves"]:
        experiment, reasons = move["experiment"], []
        if experiment["max_minutes"] > max_minutes:
            reasons.append("active_time_exceeds_ceiling")
        if exposure == "self_only" and experiment["exposure"] != "self_only":
            reasons.append("participants_outside_ceiling")
        if available_after_hours is not None and experiment["start_within_hours"] < available_after_hours:
            reasons.append("start_window_closed")
        if max_start_hours is not None and experiment["start_within_hours"] > max_start_hours:
            reasons.append("start_window_exceeds_ceiling")
        if max_duration_hours is not None and experiment["duration_hours"] > max_duration_hours:
            reasons.append("duration_exceeds_ceiling")
        if max_finish_hours is not None:
            duration = experiment["duration_hours"]
            latest_start = experiment["start_within_hours"]
            finish = latest_start + duration
            latest_start_to_fit = min(latest_start, max_finish_hours - duration)
            finish_status = "fits"
            if finish > max_finish_hours:
                reasons.append("latest_finish_exceeds_ceiling")
                finish_status = "earlier_start_needed" if latest_start_to_fit >= 0 else "duration_exceeds_deadline"
            availability = {}
            if available_after_hours is not None:
                availability["available_start_range"] = (
                    [available_after_hours, latest_start_to_fit]
                    if available_after_hours <= latest_start_to_fit else None)
                availability["hours_too_late"] = (max(0, available_after_hours - latest_start_to_fit)
                                                  if latest_start_to_fit >= 0 else None)
            finish_windows.append({**availability, "move_id": move["id"], "latest_finish_hours": finish,
                                   "hours_to_spare": max_finish_hours - finish, "finish_status": finish_status,
                                   "latest_start_to_fit_hours": latest_start_to_fit if latest_start_to_fit >= 0 else None})
        if reasons:
            excluded.append({"move_id": move["id"], "reasons": reasons})
        else:
            fits.append(move["id"])
    options = {}
    if available_after_hours is not None:
        options["available_after_hours"] = available_after_hours
    if serial_pairs:
        options["serial_pairs"] = _serial_pairs(plan, fits, available_after_hours or 0, max_minutes)
    return {**options, "plan_sha256": plan_digest(plan), "max_minutes": max_minutes, "exposure_ceiling": exposure,
            **({"max_finish_hours": max_finish_hours, "finish_windows": finish_windows} if max_finish_hours is not None else {}),
            "max_start_hours": max_start_hours, "max_duration_hours": max_duration_hours,
            "matching_move_ids": fits, "excluded": excluded, "selected_move_id": plan["selected_move_id"],
            "selected_within_constraints": plan["selected_move_id"] in fits,
            "limitation": "Original order retained. Declared constraints only; no ranking, consent verification, safety certification, or automatic selection."}


def iso_date(value: str) -> date:
    # ASCII digits only: in a str pattern, \d also matches other Unicode digits.
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("date must use YYYY-MM-DD")
    return date.fromisoformat(value)


def bounded_int(low: int, high: int):
    """argparse type for an ASCII integer within inclusive bounds (exit code 2)."""
    def parse(value: str) -> int:
        if re.fullmatch(r"[+-]?[0-9]+", value) is None or not low <= int(value) <= high:
            raise argparse.ArgumentTypeError(f"must be an integer from {low} to {high}")
        return int(value)
    parse.__name__ = "integer"
    return parse


def iso_date_argument(value: str) -> str:
    """argparse type for a real YYYY-MM-DD date, kept as the original string."""
    try:
        iso_date(value)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a real date in YYYY-MM-DD form") from None
    return value


def _citation_url_key(value: str) -> str:
    """Group citations that differ only by fragment, host case, default port, or an empty path."""
    parsed = urlsplit(value)
    hostname = parsed.hostname
    if not hostname:
        return parsed._replace(fragment="").geturl()
    host = hostname.lower()
    port = parsed.port
    scheme = parsed.scheme.lower()
    if (scheme == "http" and port == 80) or (scheme == "https" and port == 443):
        port = None
    bracketed = f"[{host}]" if ":" in host else host
    netloc = bracketed if port is None else f"{bracketed}:{port}"
    # For http(s), a bare host names the same resource as the host plus "/".
    path = "/" if scheme in {"http", "https"} and not parsed.path else parsed.path
    return parsed._replace(scheme=scheme, netloc=netloc, path=path, fragment="").geturl()


def _publisher_key(source: dict) -> str:
    visible = "".join(c for c in source.get("publisher", "") if unicodedata.category(c) != "Cf")
    return " ".join(unicodedata.normalize("NFC", visible).casefold().split())


def _publisher_coverage(plan, current, reference, duration, max_age_days, minimum):
    groups = {}
    for row in current:
        key = _publisher_key(plan["sources"][row["source"] - 1])
        if key:
            groups.setdefault(key, []).append(row)
    # Each named publisher lasts through its youngest current citation.
    # The Nth longest lifetime is the last day with N distinct labels.
    remaining = {key: max_age_days - min(row["age_days"] for row in group)
                 for key, group in groups.items()}
    lifetimes = sorted(remaining.values(), reverse=True)
    last_day = lifetimes[minimum - 1] if len(lifetimes) >= minimum else -1
    first_shortfall = None
    if last_day < duration:
        first_shortfall = (reference + timedelta(days=last_day + 1)).isoformat()
    positions = {key: [row["source"] for row in group] for key, group in groups.items()}
    coverage = {"minimum": minimum, "at_start": len(groups), "at_end": sum(days >= duration for days in lifetimes),
                "first_below_minimum": first_shortfall, "source_groups_at_start": list(positions.values())}

    # Removing one of the N longest-lived labels promotes the next label.
    # A tie at the cutoff or a shortfall already present cannot move the date.
    backup = lifetimes[minimum] if len(lifetimes) > minimum else -1
    losses = {}
    if backup < min(last_day, duration):
        earlier = (reference + timedelta(days=backup + 1)).isoformat()
        for key, days in remaining.items():
            if days >= last_day:
                losses[key] = {"sources": positions[key], "baseline": first_shortfall, "without_publisher": earlier}
    return coverage, losses


def source_review_window(plan: dict, sources: list, reference: date, through: date, max_age_days: int,
                         min_publishers: int | None = None) -> dict:
    """Project the age of citations already within the threshold on the reference date."""
    if min_publishers is not None and (type(min_publishers) is not int or min_publishers < 1):
        raise ValueError("minimum publishers must be a positive integer")
    duration = (through - reference).days
    if duration < 0:
        raise ValueError("review-through must be on or after as-of")
    claims, labels = {}, {}
    for source, audit in zip(plan["sources"], sources):
        claims.setdefault(source["supports"], []).append(audit)
        if min_publishers is not None and audit["status"] == "within_declared_threshold":
            labels.setdefault(_publisher_key(source), source.get("publisher", ""))
    rows, losses = [], {}
    for claim, citations in claims.items():
        current = [row for row in citations if row["status"] == "within_declared_threshold"]
        at_end = [row["source"] for row in current if row["age_days"] + duration <= max_age_days]
        first_uncovered = None
        if not at_end:
            # If none qualify today, review now. Otherwise the youngest citation ages out last.
            days_left = max((max_age_days - row["age_days"] for row in current), default=-1)
            first_uncovered = (reference + timedelta(days=days_left + 1)).isoformat()
        item = {"supports": claim, "sources": [row["source"] for row in citations],
                "within_at_start": [row["source"] for row in current], "within_at_end": at_end,
                "first_uncovered": first_uncovered}
        if min_publishers is not None:
            item["publisher_coverage"], impacts = _publisher_coverage(
                plan, current, reference, duration, max_age_days, min_publishers)
            for key, impact in impacts.items():
                loss = losses.setdefault(key, {"publisher": labels[key], "impacts": []})
                loss["impacts"].append({"claim": len(rows) + 1, **impact})
        rows.append(item)
    result = {"through": through.isoformat(), "claims": rows}
    if min_publishers is not None:
        result["single_publisher_losses"] = list(losses.values())
    return result


def _review_schedule(claims, reference, capacity, unavailable=(), extra_reviews=None):
    """Book the earliest open slots in deadline order, breaking ties by claim order."""
    extra = extra_reviews or {}
    deadlines = []
    for index, row in enumerate(claims, 1):
        due = row.get("publisher_coverage", {}).get("first_below_minimum", row["first_uncovered"])
        if due is not None:
            deadlines.append((due, index))
    booked = minimum = 0
    reviews = []
    closed = sorted(unavailable)
    skipped = added = 0
    offers = iter(sorted(extra.items()))
    offer = next(offers, None)
    current = reference
    used = 0
    relief, blocked = {}, []
    for count, (due, index) in enumerate(sorted(deadlines), 1):
        deadline = date.fromisoformat(due)
        while skipped < len(closed) and closed[skipped] <= deadline:
            skipped += 1
        while offer and offer[0] <= deadline:
            added += offer[1]
            offer = next(offers, None)
        days = (deadline - reference).days + 1 - skipped
        # A deadline before the first open day cannot be met at any capacity.
        if not days:
            minimum = None
        elif minimum is not None:
            minimum = max(minimum, (count - added + days - 1) // days)
        slot = None
        if booked < days * capacity + added:
            while current in unavailable or used == capacity + extra.get(current, 0):
                current += timedelta(days=1)
                used = 0
            slot = current.isoformat()
            used += 1
            booked += 1
        elif not days:
            blocked.append(index)
        else:
            # Each missed claim needs one more slot by this deadline.
            # Offer it as late as possible, leaving earlier days unchanged.
            latest = deadline
            while latest in unavailable:
                latest -= timedelta(days=1)
            relief[latest] = relief.get(latest, 0) + 1
        reviews.append({"claim": index, "due": due, "review_on": slot})
    result = {"reviews_per_day": capacity, "minimum_daily_capacity": minimum,
              "unscheduled": len(reviews) - booked, "reviews": reviews}
    def dated_slots(slots):
        return [{"date": day.isoformat(), "count": n} for day, n in sorted(slots.items())]

    if extra:
        result["extra_reviews"] = dated_slots(extra)
    result["recovery"] = {"extra_reviews": dated_slots(relief), "blocked_claims": blocked}
    if closed:
        result["unavailable_on"] = [day.isoformat() for day in closed]
    return result


def audit_sources(plan: dict, as_of: str, max_age_days: int, review_through: str | None = None,
                  min_publishers: int | None = None, *, without_document=(), reviews_per_day=None,
                  unavailable_on=(), without_publisher=(), extra_reviews=()) -> dict:
    reference = iso_date(as_of)
    if type(max_age_days) is not int or not 0 <= max_age_days <= 36500:
        raise ValueError("max age must be an integer from 0 to 36500 days")
    sources, urls, publishers = [], {}, {}
    for index, source in enumerate(plan["sources"], 1):
        url_key = _citation_url_key(source["url"])
        urls.setdefault(url_key, []).append(index)
        publisher_key = _publisher_key(source)
        if publisher_key:
            publishers.setdefault(publisher_key, []).append(index)
        declared = source.get("date", "")
        age, status = None, "date_missing"
        if declared:
            try:
                age = (reference - iso_date(declared)).days
                status = "future_date" if age < 0 else "older_than_threshold" if age > max_age_days else "within_declared_threshold"
            except ValueError:
                status = "date_invalid"
        sources.append({"source": index, "title": source["title"], "declared_date": declared or None,
                        "age_days": age, "status": status})
    report = {"plan_sha256": plan_digest(plan), "as_of": as_of, "max_age_days": max_age_days,
            "repeated_url_groups": [indices for indices in urls.values() if len(indices) > 1],
            "shared_declared_publisher_groups": [indices for indices in publishers.values() if len(indices) > 1],
            "independence_review_required": any(len(indices) > 1 for indices in [*urls.values(), *publishers.values()]),
            "sources": sources, "sources_absent": not sources, "human_verification_required": True,
            "limitation": "Dates are user-declared. No URL was opened and no publisher, claim, relevance, or actual currency was verified."}
    if reviews_per_day is not None and (type(reviews_per_day) is not int or reviews_per_day < 1):
        raise ValueError("reviews per day must be a positive integer")
    if extra_reviews and not reviews_per_day:
        raise ValueError("extra-reviews requires reviews-per-day")
    if unavailable_on and not reviews_per_day:
        raise ValueError("unavailable-on requires reviews-per-day")
    if review_through is not None or min_publishers is not None or without_document or without_publisher or reviews_per_day:
        through = reference if review_through is None else iso_date(review_through)
        unavailable = {iso_date(day) for day in unavailable_on}
        if any(day < reference or day > through for day in unavailable):
            raise ValueError("unavailable-on must fall inside the review window")

        extra = {}
        for day, count in extra_reviews:
            on = iso_date(day)
            if on < reference or on > through or on in unavailable:
                raise ValueError("extra-reviews requires an open date inside the review window")
            if on in extra or type(count) is not int or count < 1:
                raise ValueError("extra-reviews requires one positive count per date")
            extra[on] = count

        def project(rows):
            window = source_review_window(plan, rows, reference, through, max_age_days, min_publishers)
            if reviews_per_day:
                window["schedule"] = _review_schedule(window["claims"], reference, reviews_per_day, unavailable, extra)
            return window

        report["review_window"] = project(sources)
        if without_document or without_publisher:
            positions = set(without_document)
            if any(type(n) is not int or not 1 <= n <= len(sources) for n in positions):
                raise ValueError("without-document requires an existing one-based source position")
            lost = set()
            for label in without_publisher:
                key = _publisher_key({"publisher": label})
                if key not in publishers:
                    raise ValueError("without-publisher requires a declared publisher label")
                lost.add(key)
                positions.update(publishers[key])
            excluded = {n for group in urls.values() if positions.intersection(group) for n in group}
            # Preserve the original claim order and citation positions even for a complete loss.
            remaining = [dict(row, status="excluded") if row["source"] in excluded else row for row in sources]
            report["document_loss"] = {"excluded_sources": sorted(excluded), **project(remaining)}
            if lost:
                report["document_loss"]["excluded_publishers"] = [
                    plan["sources"][indices[0] - 1]["publisher"] for key, indices in publishers.items() if key in lost]
    return report


def review_timeline(plan: dict, observations: object) -> dict:
    if not isinstance(observations, list) or not 1 <= len(observations) <= 100:
        raise ValueError("timeline requires 1 to 100 cumulative observations")
    move = selected_move(plan)
    digest = plan_digest(plan)
    checkpoints, stop_reasons = [], set()
    previous_hours, previous_minutes, first_stop = -1, -1, None
    for index, observation in enumerate(observations, 1):
        try:
            review = _review_bound_outcome(observation, move, digest, plan["high_stakes"])
        except ValueError as exc:
            raise ValueError(f"{exc} (checkpoint {index})") from exc
        hours, minutes = observation["elapsed_hours"], observation["active_minutes"]
        if hours <= previous_hours or minutes < previous_minutes:
            raise ValueError(f"timeline requires increasing elapsed hours and nondecreasing cumulative active minutes (checkpoint {index})")
        elapsed, active = Decimal(str(hours)), Decimal(str(minutes))
        # The first interval starts at zero; later ones at the previous checkpoint.
        start_hours, start_minutes = Decimal(str(max(0, previous_hours))), Decimal(str(max(0, previous_minutes)))
        with localcontext() as context:
            # 0.2.0 computed checkpoint intervals at 28 digits.
            context.prec = _working_precision(28, (elapsed, active, start_hours, start_minutes, Decimal(60)),
                                              lambda: ((elapsed - start_hours) * 60, active - start_minutes))
            interval_hours = elapsed - start_hours
            interval_minutes = active - start_minutes
            if index > 1 and interval_minutes > interval_hours * 60:
                raise ValueError(f"checkpoint active-time increase exceeds the elapsed interval (checkpoint {index})")
            fraction = str(interval_minutes / (interval_hours * 60)) if interval_hours else None
        stop_reasons.update(review["reasons"])
        if stop_reasons and first_stop is None:
            first_stop = index
        checkpoints.append({"checkpoint": index, "elapsed_hours": hours, "active_minutes": minutes,
                            "interval_hours": str(interval_hours), "interval_active_minutes": str(interval_minutes),
                            "interval_activity_fraction": fraction,
                            "review": review, "after_stop": first_stop is not None and index > first_stop})
        previous_hours, previous_minutes = hours, minutes
    measured = [row for row in checkpoints if row["review"]["target_met"] is not None]
    attained = [row["checkpoint"] for row in measured if row["review"]["target_met"]]
    first_target = attained[0] if attained else None
    lost = [row["checkpoint"] for row in measured
            if first_target is not None and row["checkpoint"] > first_target and not row["review"]["target_met"]]
    return {"plan_sha256": digest, "move_id": move["id"],
            "measurement_summary": {"measured_checkpoints": len(measured),
                "missing_checkpoints": [row["checkpoint"] for row in checkpoints if row["review"]["target_met"] is None],
                "first_target_checkpoint": first_target, "target_lost_checkpoints": lost,
                "latest_checkpoint_target_met": checkpoints[-1]["review"]["target_met"],
                "first_target_after_stop": first_target is not None and first_stop is not None and first_target > first_stop},
            "checkpoints": checkpoints, "first_stop_checkpoint": first_stop,
            "decision": "stop_and_review" if stop_reasons else "review_observations",
            "reasons": sorted(stop_reasons), "observations_after_stop": first_stop is not None and first_stop < len(observations),
            "limitation": "Cumulative self-reports only. Earlier stop conditions remain active; later entries do not authorize continuation."}


def render_debrief(plan: dict, observations: object) -> str:
    timeline = review_timeline(plan, observations)
    limits = review_limits(plan, observations)
    move = selected_move(plan)
    lines = ["# Experiment debrief", "", "Human review required. No continuation or expansion is authorized.", "",
             "Plan SHA-256: " + timeline["plan_sha256"], "", "Goal: " + markdown_text(plan["goal"]), "",
             "Selected move: " + markdown_text(move["id"] + ": " + move["title"]), "",
             "Hypothesis: " + markdown_text(move["experiment"]["hypothesis"]), "",
             "Decision: " + timeline["decision"], "",
             "Stop reasons: " + markdown_text(", ".join(timeline["reasons"]) or "None declared; human review remains required."), "",
             "First stop checkpoint: " + str(timeline["first_stop_checkpoint"]), "",
             "## Measurement coverage", ""]
    for key, value in timeline["measurement_summary"].items():
        lines.extend(["- " + key.replace("_", " ") + ": " + markdown_text(value)])

    first = timeline["first_stop_checkpoint"]
    if first is not None:
        targets = [row["review"]["target_met"] for row in timeline["checkpoints"]]

        def coverage(values):
            return (f"{values.count(True)} met, {values.count(False)} missed, "
                    f"{values.count(None)} unmeasured")

        at_stop = {None: "unmeasured", True: "met", False: "missed"}[targets[first - 1]]
        spent = limits["stop_accounting"]
        lines.extend(["", "## Evidence at the stop", "",
                      "- Before the stop: " + coverage(targets[:first - 1]),
                      "- At the stop: " + at_stop,
                      "- After the stop: " + coverage(targets[first:]),
                      "", f"After the stop, {spent['subsequent_active_minutes']} more active minutes "
                      f"were reported over {spent['subsequent_elapsed_hours']} elapsed hours. "
                      "A later measurement cannot reverse a stop."])

    def reason_list(reasons: set[str]) -> str:
        return ", ".join(reason.replace("_", " ") for reason in sorted(reasons)) or "none"

    active_stops: set[str] = set()
    for row, observation in zip(timeline["checkpoints"], observations):
        review = row["review"]
        new_stops = set(review["reasons"]) - active_stops
        active_stops.update(new_stops)
        target = {None: "unmeasured", True: "met", False: "missed"}[review["target_met"]]
        lines.extend(["", "## Checkpoint " + str(row["checkpoint"]), "",
                      "After earlier stop: " + str(row["after_stop"]), "",
                      "- Target status: " + target,
                      "- New stop reasons: " + reason_list(new_stops),
                      "- Stops in effect: " + reason_list(active_stops)])
        for key in ("elapsed_hours", "active_minutes", "stop_triggered", "consent_confirmed", "notes"):
            lines.extend(["- " + key.replace("_", " ") + ": " + markdown_text(observation[key])])
        for key, value in row["review"]["measurement"].items():
            lines.extend(["- " + key.replace("_", " ") + ": " + markdown_text(value)])
    lines.extend(["", "## Declared bounds and rollback", ""])
    for key, value in limits["bounds"].items():
        lines.extend(["- " + key.replace("_", " ") + ": " + markdown_text(json.dumps(value, sort_keys=True))])
    overlap = limits["time_overlap"]
    lines.extend(["", f"At most {overlap['within_both_minutes']} unused active minutes fit within both limits. "
                  f"{overlap['outside_window_minutes']} fall outside the remaining window. "
                  "All recorded stops still apply."])
    lines.extend(["", "Rollback: " + markdown_text(move["experiment"]["rollback"]), "",
                  "## Declared sources", "", "No source was opened or verified.", ""])
    for source in plan["sources"]:
        lines.append("- " + " | ".join(markdown_text(source[key]) for key in ("title", "publisher", "date", "url", "supports") if key in source))
    if not plan["sources"]:
        lines.append("None supplied.")
    lines.extend(["", "## Human learning review", "",
                  "- What evidence supports or contradicts the hypothesis, including missing measurements?",
                  "- What alternative explanation could account for the reported change?",
                  "- Was rollback completed, and were any effects or consent changes left unresolved?",
                  "- What needs renewed review and actual authority before another separately bounded trial?", "",
                  "Self-reported checkpoints do not establish causation, completeness, or general effectiveness.", ""])
    return "\n".join(lines)


def portfolio_rows(plan: dict) -> list[dict]:
    selected_move(plan)
    return [{"plan_sha256": plan_digest(plan), "move_id": move["id"], "title": move["title"],
             "selected": move["id"] == plan["selected_move_id"], "mechanism": move["mechanism"],
             **{key: move["experiment"][key] for key in ("metric", "baseline", "target", "direction",
                 "start_within_hours", "duration_hours", "max_minutes", "exposure", "rollback")},
             "review_state": "human_review_required"} for move in plan["moves"]]


def spreadsheet_csv(rows: list[dict]) -> str:
    """Export validated rows with inert text cells and explicit empty nulls."""
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    # Spreadsheet text markers keep authored cells inert, including multiline formulas.
    writer.writerows({key: "'" + value if isinstance(value, str) else value for key, value in row.items()} for row in rows)
    return output.getvalue()


def portfolio_csv(plan: dict) -> str:
    return spreadsheet_csv(portfolio_rows(plan))


def timeline_csv(plan: dict, observations: object) -> str:
    """Export the complete validated history, retaining each cumulative stop."""
    timeline = review_timeline(plan, observations)
    rows, stop_reasons = [], set()
    for checkpoint, observation in zip(timeline["checkpoints"], observations):
        review = checkpoint["review"]
        stop_reasons.update(review["reasons"])
        rows.append({"plan_sha256": timeline["plan_sha256"], "move_id": timeline["move_id"],
                     **{key: checkpoint[key] for key in ("checkpoint", "elapsed_hours", "active_minutes",
                         "interval_hours", "interval_active_minutes", "interval_activity_fraction")},
                     **review["measurement"], "measurement_available": observation["observed_value"] is not None,
                     "target_met": review["target_met"], "stop_triggered": observation["stop_triggered"],
                     "consent_confirmed": observation["consent_confirmed"], "after_stop": checkpoint["after_stop"],
                     "decision": "stop_and_review" if stop_reasons else "review_observation",
                     "stop_reasons": "; ".join(sorted(stop_reasons)),
                     "source_verification_required": review["source_verification_required"],
                     "notes": observation["notes"], "review_state": "human_review_required"})
    return spreadsheet_csv(rows)


def _stop_accounting(timeline: dict) -> dict | None:
    first = timeline["first_stop_checkpoint"]
    if first is None:
        return None
    rows = timeline["checkpoints"]
    stop = rows[first - 1]
    triggers = {}
    for row in rows:
        for reason in row["review"]["reasons"]:
            triggers.setdefault(reason, row["checkpoint"])
    result = {"at_stop": {key: stop[key] for key in ("elapsed_hours", "active_minutes")},
              "first_trigger": triggers}
    for field in ("elapsed_hours", "active_minutes"):
        start, end = Decimal(str(stop[field])), Decimal(str(rows[-1][field]))
        with localcontext() as context:
            context.prec = _exact_precision(start, end)
            result["subsequent_" + field] = str(end - start)
    return result


def review_limits(plan: dict, observations: object) -> dict:
    timeline = review_timeline(plan, observations)
    experiment = selected_move(plan)["experiment"]
    latest = observations[-1]
    bounds = {}
    for reported, declared in (("elapsed_hours", "duration_hours"), ("active_minutes", "max_minutes")):
        consumed, maximum = Decimal(str(latest[reported])), Decimal(str(experiment[declared]))
        with localcontext() as context:
            context.prec = _exact_precision(consumed, maximum)
            remaining = str(max(Decimal(0), maximum - consumed))
            overrun = str(max(Decimal(0), consumed - maximum))
        bounds[reported] = {"declared_limit": experiment[declared], "reported": latest[reported],
                            "remaining": remaining, "overrun": overrun,
                            "limit_reached": consumed >= maximum}
    hours = Decimal(bounds["elapsed_hours"]["remaining"])
    minutes = Decimal(bounds["active_minutes"]["remaining"])
    with localcontext() as context:
        context.prec = _exact_precision(hours, minutes, Decimal(60))
        within = min(minutes, hours * 60)
        overlap = {"within_both_minutes": str(within), "outside_window_minutes": str(minutes - within)}
    return {"plan_sha256": timeline["plan_sha256"], "move_id": timeline["move_id"], "bounds": bounds,
            "stop_accounting": _stop_accounting(timeline),
            "time_overlap": overlap,
            "decision": timeline["decision"], "reasons": timeline["reasons"],
            "first_stop_checkpoint": timeline["first_stop_checkpoint"],
            "limitation": "Unused declared bounds are not permission to continue. Earlier stops, actual consent, and human authority still control."}


def _read_history_snapshot(path: Path) -> tuple[str, list]:
    text = read_regular_bytes(path, MAX_PLAN_BYTES).decode("utf-8")
    records = load_plan_json(text, exact_numbers=True)
    if not isinstance(records, list):
        raise ValueError("checkpoint history must be an array")
    return text, records


def _combined_rows(left, right):
    records = {}
    positions = {}
    for side, history in (("left", left), ("right", right)):
        for index, row in enumerate(history, 1):
            hour = row["elapsed_hours"]
            records[hour] = row
            positions.setdefault(hour, {"left": None, "right": None})[side] = index
    hours = sorted(records)
    recovered = [records[hour] for hour in hours]
    return recovered, [positions[hour] for hour in hours]


def _combined_timing(left, right, differences):
    """Check intervals without choosing between conflicting versions of a reading."""
    if any(diff["fields"] for diff in differences):
        return {"status": "conflicting_readings", "interval_conflicts": []}
    rows, sources = _combined_rows(left, right)
    conflicts = []
    for i, (start, end) in enumerate(zip(rows, rows[1:])):
        a, b = (Decimal(str(row["elapsed_hours"])) for row in (start, end))
        x, y = (Decimal(str(row["active_minutes"])) for row in (start, end))
        with localcontext() as context:
            context.prec = _exact_precision(a, b, x, y, Decimal(60))
            change = y - x
            available = (b - a) * 60
            if change < 0 or change > available:
                conflicts.append({"from": sources[i], "to": sources[i + 1],
                                  "decrease_minutes": str(max(Decimal(0), -change)),
                                  "excess_minutes": str(max(Decimal(0), change - available))})
    return {"status": "invalid_interval" if conflicts else "consistent" if rows else "empty",
            "interval_conflicts": conflicts}


def _overlap(left, right):
    # Each export must contribute new readings outside the shared interval.
    if min(len(left), len(right)) < 3:
        return False
    for start in range(1, len(left) - 1):
        if left[start]["elapsed_hours"] == right[0]["elapsed_hours"]:
            size = len(left) - start
            return size < len(right) and _same_json(left[start:], right[:size])
    return False


def _replay_combined(plan, left, right):
    # Each input was checked in order. Cross-copy intervals still need their own replay.
    recovered, sources = _combined_rows(left, right)
    try:
        timeline = review_timeline(plan, recovered)
    except ValueError as exc:
        raise ValueError(f"combined history: {exc}") from exc
    text = json.dumps(recovered, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    if len(text.encode("utf-8")) > MAX_PLAN_BYTES:
        raise ValueError("combined history exceeds the supported JSON byte limit")
    return recovered, sources, timeline, text


def _matching_ends(left, right):
    return (min(len(left), len(right)) >= 2 and _same_json(left[0], right[0])
            and _same_json(left[-1], right[-1]))


def _recovery_preview(plan, left, right, relationship, timing):
    if relationship != "diverged":
        return {"operation": "--save-history", "checkpoints": max(len(left), len(right))}
    if timing["status"] != "consistent":
        return {"operation": None, "reason": timing["status"]}
    if _matching_ends(left, right):
        operation = "--recover-gaps"
    elif _overlap(left, right) or _overlap(right, left):
        operation = "--join-overlap"
    else:
        return {"operation": None, "reason": "insufficient_shared_checkpoints"}
    try:
        rows, _, timeline, _ = _replay_combined(plan, left, right)
    except ValueError as exc:
        return {"operation": None, "reason": str(exc)}
    return {"operation": operation, "checkpoints": len(rows),
            "decision": timeline["decision"], "first_stop_checkpoint": timeline["first_stop_checkpoint"],
            "measurement_summary": timeline["measurement_summary"]}


def reconcile_history(plan: dict, left: list, right: list) -> dict:
    """Compare two ordered observation files bound to one selected experiment."""
    move = selected_move(plan)

    reviews = {}

    def summarize(history: list, side: str) -> dict:
        # An empty restored history has no observation to bind or review.
        try:
            timeline = review_timeline(plan, history) if history else None
        except ValueError as exc:
            raise ValueError(f"{side} history: {exc}") from exc
        reviews[side] = {
            row["elapsed_hours"]: {"target_met": row["review"]["target_met"],
                                   "reasons": row["review"]["reasons"], "after_stop": row["after_stop"]}
            for row in (timeline["checkpoints"] if timeline else [])
        }
        return {"checkpoints": len(history), "observations_sha256": plan_digest({"observations": history}),
                "decision": timeline["decision"] if timeline else "human_review_required",
                "reasons": timeline["reasons"] if timeline else [],
                "first_stop_checkpoint": timeline["first_stop_checkpoint"] if timeline else None,
                "observations_after_stop": timeline["observations_after_stop"] if timeline else False}

    left_summary, right_summary = summarize(left, "left"), summarize(right, "right")
    # The handoff digest distinguishes 1 from 1.0 and includes authored notes.
    def changed_fields(a, b):
        return sorted(key for key in a if not _same_json(a[key], b[key]))

    # Both timelines have strictly increasing times. Alignment does not change the prefix rule.
    left_at = {row["elapsed_hours"]: i for i, row in enumerate(left, 1)}
    right_at = {row["elapsed_hours"]: i for i, row in enumerate(right, 1)}
    elapsed_differences = []
    review_differences = []
    for hour in sorted(left_at.keys() | right_at.keys()):
        a, b = left_at.get(hour), right_at.get(hour)
        if a and b and reviews["left"][hour] != reviews["right"][hour]:
            review_differences.append({"elapsed_hours": hour, "left_checkpoint": a, "right_checkpoint": b,
                                       "left": reviews["left"][hour], "right": reviews["right"][hour]})
        fields = changed_fields(left[a-1], right[b-1]) if a and b else []
        if fields or a is None or b is None:
            elapsed_differences.append({"elapsed_hours": hour, "left_checkpoint": a,
                                        "right_checkpoint": b, "fields": fields})

    common = 0
    difference = None
    for left_record, right_record in zip(left, right):
        fields = changed_fields(left_record, right_record)
        if fields:
            difference = {"checkpoint": common + 1, "fields": fields}
            break
        common += 1
    if difference:
        relationship = "diverged"
    elif len(left) == len(right):
        relationship = "identical"
    elif len(left) > len(right):
        relationship = "left_extends_right"
    else:
        relationship = "right_extends_left"
    timing = _combined_timing(left, right, elapsed_differences)
    return {"plan_sha256": plan_digest(plan), "move_id": move["id"],
            "relationship": relationship, "common_checkpoints": common, "first_difference": difference,
            "combined_timing": timing, "review_differences": review_differences,
            "recovery_preview": _recovery_preview(plan, left, right, relationship, timing),
            "elapsed_differences": elapsed_differences, "left": left_summary, "right": right_summary}


def recover_history(plan: dict, left: list, right: list, output: Path, *, overlap=False) -> dict:
    """Recover explicitly identified copies of one run, then replay before writing."""
    report = reconcile_history(plan, left, right)
    if overlap:
        if not (_overlap(left, right) or _overlap(right, left)):
            raise ValueError("need two or more identical overlapping checkpoints and new rows on both ends")
    elif not _matching_ends(left, right):
        raise ValueError("gap recovery requires matching first and last checkpoints at distinct hours")
    for diff in report["elapsed_differences"]:
        if diff["fields"]:
            raise ValueError(f"conflicting checkpoints at hour {diff['elapsed_hours']}: " + ", ".join(diff["fields"]))

    recovered, sources, timeline, text = _replay_combined(plan, left, right)
    report["recovery"] = {"sources": sources,
                          "observations_sha256": plan_digest({"observations": recovered}),
                          "decision": timeline["decision"], "reasons": timeline["reasons"],
                          "first_stop_checkpoint": timeline["first_stop_checkpoint"],
                          "observations_after_stop": timeline["observations_after_stop"]}
    emit(text, output)
    return report


def append_checkpoint(plan: dict, observation: object, history: object) -> list:
    if not isinstance(history, list):
        raise ValueError("checkpoint history must be an array")
    observations = [*history, observation]
    review_timeline(plan, observations)
    if len((json.dumps(observations, indent=2) + "\n").encode("utf-8")) > MAX_PLAN_BYTES:
        raise ValueError("checkpoint history exceeds the supported JSON byte limit")
    return observations


def observation_draft(plan: dict) -> dict:
    move = selected_move(plan)
    return {"contract_version": "unconventional-moves/outcome-v0.1",
            "plan_sha256": plan_digest(plan), "move_id": move["id"],
            "observed_value": None, "elapsed_hours": 0, "active_minutes": 0,
            "stop_triggered": False, "consent_confirmed": False, "notes": ""}


def select_plan(plan: dict, move_id: str, reason: str, first_step: str) -> dict:
    selected_move(plan)
    if move_id not in {move["id"] for move in plan["moves"]}:
        raise ValueError("move ID must identify an existing move")
    if not has_visible_text(reason) or not has_visible_text(first_step):
        raise ValueError("selection reason and first step must be non-empty")
    revised = json.loads(json.dumps(plan))
    revised["selected_move_id"] = move_id
    revised["prioritized_action"] = f"Selected {move_id}. Reason: {reason.strip()} First step: {first_step.strip()}"
    failures = validate_plan_data(revised)
    if failures:
        raise ValueError("; ".join(failures))
    if len((json.dumps(revised, indent=2) + "\n").encode("utf-8")) > MAX_PLAN_BYTES:
        raise ValueError("selected revision exceeds the supported JSON byte limit")
    return revised


# init copies one complete synthetic example per contract version.
INIT_EXAMPLES = {"v0.1": "examples/example-plan.json", "v0.2": "examples/bounded-plan.json"}
EXPERIMENT_DRAFT = {"hypothesis": "", "metric": "", "baseline": None, "target": None, "direction": None,
                    "start_within_hours": None, "duration_hours": None, "max_minutes": None, "exposure": None,
                    "rollback": ""}


def _require_v01(plan: dict, command: str) -> None:
    if plan["contract_version"] != "unconventional-moves/v0.1":
        raise ValueError(command + " requires a version 0.1 plan")


def experiments_draft(plan: dict) -> dict:
    """An unfilled experiment for every move. It fails promote until a person fills it."""
    _require_v01(plan, "experiments-draft")
    return {move["id"]: dict(EXPERIMENT_DRAFT) for move in plan["moves"]}


def promote_plan(plan: dict, experiments: object, move_id: str, reason: str, first_step: str) -> dict:
    """Write a new version 0.2 revision from declared experiments and one declared selection.

    No number is defaulted or inferred, the input plan is never modified, and
    the selection records no approval.
    """
    _require_v01(plan, "promote")
    if not isinstance(experiments, dict):
        raise ValueError("experiments must be a JSON object keyed by move ID")
    ids = [move["id"] for move in plan["moves"]]
    missing, extra = [i for i in ids if i not in experiments], sorted(set(experiments) - set(ids))
    if missing or extra:
        raise ValueError("experiments must have exactly one entry per plan move ID"
                         + ("; missing: " + ", ".join(missing) if missing else "")
                         + ("; not in the plan: " + ", ".join(extra) if extra else ""))
    failures = [failure for move_key in ids for failure in validate_experiment(experiments[move_key], move_key)]
    if failures:
        raise ValueError("; ".join(failures))
    if move_id not in ids:
        raise ValueError("move ID must identify an existing move")
    if not has_visible_text(reason) or not has_visible_text(first_step):
        raise ValueError("selection reason and first step must be non-empty")
    revised = json.loads(json.dumps(plan))
    revised["contract_version"] = "unconventional-moves/v0.2"
    for move in revised["moves"]:
        move["experiment"] = json.loads(json.dumps(experiments[move["id"]]))
    revised["selected_move_id"] = move_id
    revised["prioritized_action"] = f"Selected {move_id}. Reason: {reason.strip()} First step: {first_step.strip()}"
    failures = validate_plan_data(revised)
    if failures:
        raise ValueError("; ".join(failures))
    if len((json.dumps(revised, indent=2) + "\n").encode("utf-8")) > MAX_PLAN_BYTES:
        raise ValueError("promoted revision exceeds the supported JSON byte limit")
    return revised


# The seven labeled prose fields, in order, after id, title, and mechanism.
RESPONSE_FIELDS = dict(zip(RESPONSE_LABELS, MOVE_FIELDS[3:]))


def import_response(text: str, goal: str, high_stakes: bool = False, sources: object = None) -> dict:
    """Transcribe a structurally valid prose response into a version 0.1 plan.

    Field text is copied, never inferred or verified. The goal comes only from
    the caller, and sources only from declared records: prose citations are
    never parsed into source objects.
    """
    parsed = parse_response(text)
    failures = check_response(parsed, high_stakes)
    if failures:
        raise ValueError("response is not a structurally valid completed plan: " + "; ".join(failures))
    if parsed["sources_lines"] and (sources is None or sources == []):
        raise ValueError("response has a Sources section; supply the declared records with --sources "
                         "(at least one)")
    moves = []
    for idea in parsed["ideas"]:
        fields = idea_fields(idea)
        moves.append({"id": f"move-{idea['number']:02d}", "title": idea["title"], "mechanism": idea["mechanism"],
                      **{RESPONSE_FIELDS[label]: fields[label] for label in RESPONSE_LABELS}})
    plan = {"contract_version": "unconventional-moves/v0.1", "goal": goal, "high_stakes": high_stakes,
            "moves": moves, "prioritized_action": parsed["priorities"][0]["text"],
            "sources": [] if sources is None else sources}
    failures = validate_plan_data(plan)
    if failures:
        raise ValueError("imported plan is invalid: " + "; ".join(failures))
    if len((json.dumps(plan, indent=2) + "\n").encode("utf-8")) > MAX_PLAN_BYTES:
        raise ValueError("imported plan exceeds the supported JSON byte limit")
    return plan


class InputUnavailable(Exception):
    """An input file could not be opened, read, or decoded as UTF-8."""


def _read_input(reader, path: Path):
    """Separate input failures from output failures in CLI diagnostics."""
    try:
        return reader(path)
    except (OSError, UnicodeError) as exc:
        raise InputUnavailable from exc


def _read_reconciliation_input(path: Path, side: str) -> tuple[str, list]:
    try:
        return _read_input(_read_history_snapshot, path)
    except InputUnavailable as exc:
        raise ValueError(f"{side} history: input file is unavailable or not UTF-8") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"{side} history: invalid JSON at line {exc.lineno}, column {exc.colno}") from exc
    except ValueError as exc:
        raise ValueError(f"{side} history: {exc}") from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action=VersionAction)
    commands = parser.add_subparsers(dest="command", required=True)
    try:
        from . import study
    except ImportError:
        import study
    study.register(commands)
    debrief = commands.add_parser("debrief", help="Render observations, stop history, and learning questions as inert Markdown")
    debrief.add_argument("plan", type=Path)
    debrief.add_argument("observations", type=Path)
    debrief.add_argument("--output", type=Path)
    table = commands.add_parser("table", help="Export comparable declared experiment rows without ranking")
    table.add_argument("plan", type=Path)
    table.add_argument("--format", choices=["json", "csv"], default="json")
    table.add_argument("--output", type=Path)
    record = commands.add_parser("record", help="Append an observation to a new validated checkpoint file")
    record.add_argument("plan", type=Path)
    record.add_argument("observation", type=Path)
    record.add_argument("--history", type=Path)
    record.add_argument("--output", type=Path, required=True)
    reconcile = commands.add_parser("reconcile-history", help="Compare two personal checkpoint histories before resuming")
    reconcile.add_argument("plan", type=Path)
    reconcile.add_argument("left", type=Path)
    reconcile.add_argument("right", type=Path)
    save = reconcile.add_mutually_exclusive_group()
    save.add_argument("--save-history", type=Path, metavar="NEW_FILE",
                      help="copy the longer compatible history, or the left file if identical")
    save.add_argument("--join-overlap", type=Path, metavar="NEW_FILE",
                      help="join same-run exports with two or more consecutive matching tail and head readings")
    save.add_argument("--recover-gaps", type=Path, metavar="NEW_FILE",
                      help="fill interior gaps in two copies of the same run with identical first and last readings")
    init = commands.add_parser("init", help="Copy a complete synthetic language-practice plan for editing")
    init.add_argument("--contract", choices=sorted(INIT_EXAMPLES), default="v0.2",
                      help="v0.2 (default) copies the bounded experiment example; v0.1 copies the free-text example")
    init.add_argument("--output", type=Path, required=True)
    expdraft = commands.add_parser("experiments-draft",
                                   help="Prepare an unfilled experiment for every move of a v0.1 plan, for promote")
    expdraft.add_argument("plan", type=Path)
    expdraft.add_argument("--output", type=Path, required=True)
    promote = commands.add_parser(
        "promote", help="Write a new v0.2 revision of a v0.1 plan from filled experiments and one declared "
                        "selection; no number is defaulted and no approval is established",
        description="Add a declared experiment to every move of a version 0.1 plan, record one selected move "
                    "with a reason and first step, and write the result as a new version 0.2 revision. Every "
                    "move needs a real experiment: if any baseline is unknown, stay in version 0.1.")
    promote.add_argument("plan", type=Path)
    promote.add_argument("--experiments", type=Path, required=True,
                         help="a JSON object mapping every move ID to its experiment, as experiments-draft writes it")
    promote.add_argument("--move-id", required=True)
    promote.add_argument("--reason", required=True)
    promote.add_argument("--first-step", required=True)
    promote.add_argument("--output", type=Path, required=True)
    imported = commands.add_parser(
        "import-response", help="Transcribe a structurally valid prose response into a new v0.1 plan for review; "
                                "nothing in it is verified",
        description="Copy each idea's title, mechanism, and seven labeled fields into a new version 0.1 plan, "
                    "with IDs move-01 onward. The response must pass the structural response check first. The "
                    "plan is a transcription for review: no claim in it is verified, the goal comes only from "
                    "--goal, and sources come only from --sources, never from prose citations.")
    imported.add_argument("response", type=Path, help="the saved Markdown response")
    imported.add_argument("--goal", required=True, help="the plan goal in your words; it is never inferred from the response")
    imported.add_argument("--high-stakes", action="store_true",
                          help="mark the plan high stakes; the response then needs a Sources section and --sources")
    imported.add_argument("--sources", type=Path, metavar="SOURCES.json",
                          help="a JSON array of declared source records; at least one is required when the "
                               "response has a Sources section")
    imported.add_argument("--output", type=Path, required=True)
    select = commands.add_parser("select", help="Record a declared selection and first step in a new revision; no approval is established")
    select.add_argument("plan", type=Path)
    select.add_argument("--move-id", required=True)
    select.add_argument("--reason", required=True)
    select.add_argument("--first-step", required=True)
    select.add_argument("--output", type=Path, required=True)
    draft = commands.add_parser("observation-draft", help="Prepare an unfilled observation bound to this revision")
    draft.add_argument("plan", type=Path)
    draft.add_argument("--output", type=Path, required=True)
    timeline = commands.add_parser("timeline", help="Review cumulative checkpoints with persistent stop conditions")
    timeline.add_argument("plan", type=Path)
    timeline.add_argument("observations", type=Path)
    timeline.add_argument("--format", choices=["json", "csv"], default="json")
    timeline.add_argument("--output", type=Path)
    limits = commands.add_parser("limits", help="Review remaining bounds and overruns across checkpoint history")
    limits.add_argument("plan", type=Path)
    limits.add_argument("observations", type=Path)
    limits.add_argument("--output", type=Path)
    sources = commands.add_parser("sources", help="Audit declared source dates without network access")
    sources.add_argument("plan", type=Path)
    sources.add_argument("--as-of", type=iso_date_argument, required=True)
    sources.add_argument("--max-age-days", type=bounded_int(0, 36500), required=True)
    sources.add_argument("--review-through", type=iso_date_argument,
                         help="show when each declared claim loses all currently in-window citations through this date")
    sources.add_argument("--min-publishers", type=int,
                         help="check this publisher minimum per claim and show the effect of losing each publisher")
    sources.add_argument("--without-document", type=int, action="append", default=[], metavar="N",
                         help="project loss of a source and all citations sharing its URL, repeat for joint loss")
    sources.add_argument("--without-publisher", action="append", default=[], metavar="LABEL",
                         help="replan without a declared publisher and matching documents (repeatable)")
    sources.add_argument("--unavailable-on", type=iso_date_argument, action="append", default=[], metavar="DATE",
                         help="exclude a date from both review schedules (repeatable)")
    sources.add_argument("--reviews-per-day", type=int,
                         help="schedule one review per claim with a projected shortfall")
    sources.add_argument("--extra-reviews", nargs=2, metavar=("DATE", "COUNT"), action="append", default=[],
                         help="add review slots on one open date, once per date")
    sources.add_argument("--output", type=Path)
    screen = commands.add_parser("screen", help="Shortlist declared bounds without ranking or selecting moves")
    screen.add_argument("plan", type=Path)
    screen.add_argument("--max-minutes", type=bounded_int(1, 2880), required=True)
    screen.add_argument("--exposure", choices=["self_only", "consenting_participants"], required=True)
    screen.add_argument("--max-start-hours", type=bounded_int(0, 48))
    screen.add_argument("--max-duration-hours", type=bounded_int(1, 48))
    screen.add_argument("--max-finish-hours", type=bounded_int(1, 96),
                        help="require the latest declared start plus duration to fit within this many hours from now")
    screen.add_argument("--available-after-hours", type=bounded_int(0, 48),
                        help="exclude windows that close before this first available hour")
    screen.add_argument("--serial-pairs", action="store_true",
                        help="list ordered pairs of matches run back to back within the shared minute budget")
    screen.add_argument("--output", type=Path)
    handoff = commands.add_parser("handoff", help="Bundle the plan and derived review for offline handoff")
    handoff.add_argument("plan", type=Path)
    handoff_data = handoff.add_mutually_exclusive_group()
    handoff_data.add_argument("--observation", type=Path)
    handoff_data.add_argument("--timeline", type=Path)
    handoff.add_argument("--output", type=Path, required=True)
    verify = commands.add_parser(
        "verify-handoff", help="Recompute a handoff's internal consistency",
        description="Validate the plan and observations in a handoff and recompute every digest and derived "
                    "field. A mismatch names the first differing paths; --diff writes every difference as JSON. "
                    "When the plan digest does not match, the differences are the digest and the card and review "
                    "recomputed from the stored plan; observations stay bound to their original digest.")
    verify.add_argument("bundle", type=Path)
    verify.add_argument("--diff", action="store_true",
                        help="on a mismatch, write each differing path with its bundle and recomputed values, "
                             "then exit 1; a consistent bundle's output is unchanged")
    verify.add_argument("--output", type=Path)
    unpack = commands.add_parser("unpack-handoff", help="Verify a handoff and restore its complete supplied history for review")
    unpack.add_argument("bundle", type=Path)
    unpack.add_argument("--output-dir", type=Path, required=True)
    portfolio = commands.add_parser("portfolio", help="Explore bounded alternatives without choosing or executing a portfolio")
    portfolio.add_argument("plan", type=Path)
    portfolio.add_argument("--rules", required=True, type=Path)
    portfolio.add_argument("--draft", action="append", metavar="MOVE_ID",
                           help="Repeat for each proposed move to see failed rules and the fewest additions and removals")
    portfolio.add_argument("--unavailable", action="append", metavar="MOVE_ID",
                           help="Show remaining sets after losing these moves. With --draft, also find the nearest alternatives")
    portfolio.add_argument("--output", type=Path)
    index = commands.add_parser("index", help="List move IDs and mechanisms with their plan digest")
    inspect = commands.add_parser("inspect", help="Read one complete move by ID from a validated plan")
    contrast = commands.add_parser("contrast", help="Compare two alternatives in the same plan field by field")
    for command in (index, inspect, contrast):
        command.add_argument("plan", type=Path)
        command.add_argument("--output", type=Path)
    inspect.add_argument("--move-id", required=True)
    contrast.add_argument("--first", required=True, metavar="ID")
    contrast.add_argument("--second", required=True, metavar="ID")
    review = commands.add_parser("review", help="Flag repeated text and unclear evidence labels for human review")
    review.add_argument("--format", choices=["json", "markdown"], default="json")
    review.add_argument("plan", type=Path)
    review.add_argument("--output", type=Path)
    render = commands.add_parser("render", help="Render a validated plan as inert Markdown or HTML")
    render.add_argument("plan", type=Path)
    render.add_argument("--format", choices=["markdown", "html"], default="markdown")
    render.add_argument("--output", type=Path)
    card = commands.add_parser("card", help="Prepare a review-only card for the selected move")
    card.add_argument("plan", type=Path)
    card.add_argument("--format", choices=["json", "markdown"], default="json")
    card.add_argument("--output", type=Path)
    outcome = commands.add_parser("outcome", help="Compare reported observations with declared bounds")
    outcome.add_argument("plan", type=Path)
    outcome.add_argument("observation", type=Path)
    outcome.add_argument("--output", type=Path)
    compare = commands.add_parser("compare", help="Compare plan revisions using stable move IDs")
    compare.add_argument("before", type=Path)
    compare.add_argument("after", type=Path)
    compare.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.command == "study":
        return study.run(args)

    def plan_input(path: Path) -> dict:
        return _read_input(read_plan, path)

    def json_input(path: Path) -> object:
        return _read_input(read_json_file, path)

    try:
        if args.command == "debrief":
            emit(render_debrief(plan_input(args.plan), json_input(args.observations)), args.output)
        elif args.command == "table":
            plan = plan_input(args.plan)
            emit(portfolio_csv(plan) if args.format == "csv" else json.dumps(portfolio_rows(plan), indent=2) + "\n", args.output)
        elif args.command == "record":
            result = append_checkpoint(plan_input(args.plan), json_input(args.observation),
                                       json_input(args.history) if args.history else [])
            emit(json.dumps(result, indent=2) + "\n", args.output)
        elif args.command == "reconcile-history":
            plan = plan_input(args.plan)
            left_text, left = _read_reconciliation_input(args.left, "left")
            right_text, right = _read_reconciliation_input(args.right, "right")
            if args.recover_gaps or args.join_overlap:
                result = recover_history(plan, left, right, args.recover_gaps or args.join_overlap,
                                         overlap=args.join_overlap is not None)
                emit(json.dumps(result, indent=2) + "\n", None)
                return 0
            result = reconcile_history(plan, left, right)
            if args.save_history and result["relationship"] != "diverged":
                emit(right_text if len(right) > len(left) else left_text, args.save_history)
            emit(json.dumps(result, indent=2) + "\n", None)
            return 1 if result["relationship"] == "diverged" else 0
        elif args.command == "init":
            plan = plan_input(ROOT / INIT_EXAMPLES[args.contract])
            emit(json.dumps(plan, indent=2) + "\n", args.output)
        elif args.command == "experiments-draft":
            emit(json.dumps(experiments_draft(plan_input(args.plan)), indent=2) + "\n", args.output)
        elif args.command == "promote":
            result = promote_plan(plan_input(args.plan), json_input(args.experiments), args.move_id, args.reason,
                                  args.first_step)
            emit(json.dumps(result, indent=2) + "\n", args.output)
        elif args.command == "import-response":
            text = _read_input(read_response_file, args.response)
            declared = json_input(args.sources) if args.sources else None
            emit(json.dumps(import_response(text, args.goal, args.high_stakes, declared), indent=2) + "\n", args.output)
        elif args.command == "handoff":
            plan = plan_input(args.plan)
            if args.timeline:
                result = timeline_handoff(plan, json_input(args.timeline))
            else:
                observation = json_input(args.observation) if args.observation else None
                if args.observation and not isinstance(observation, dict):
                    raise ValueError("supplied observation must be an object; omit --observation for a plan-only handoff")
                result = handoff_bundle(plan, observation)
            emit(json.dumps(result, indent=2) + "\n", args.output)
        elif args.command == "verify-handoff":
            bundle = json_input(args.bundle)
            try:
                result = verify_handoff(bundle)
            except HandoffMismatch as exc:
                if not args.diff:
                    raise
                emit(json.dumps(mismatch_report(bundle, exc), indent=2) + "\n", args.output)
                print("FAIL " + json.dumps(str(exc), ensure_ascii=True)[1:-1], file=sys.stderr)
                return 1
            emit(json.dumps(result, indent=2) + "\n", args.output)
        elif args.command == "unpack-handoff":
            result = unpack_handoff(json_input(args.bundle), args.output_dir)
            emit(json.dumps(result, indent=2) + "\n", None)
        elif args.command == "screen":
            result = screen_moves(plan_input(args.plan), args.max_minutes, args.exposure,
                                  args.max_start_hours, args.max_duration_hours, args.max_finish_hours,
                                  available_after_hours=args.available_after_hours, serial_pairs=args.serial_pairs)
            emit(json.dumps(result, indent=2) + "\n", args.output)
        elif args.command == "sources":
            if any(not re.fullmatch(r"[0-9]+", n) for _, n in args.extra_reviews):
                raise ValueError("extra-reviews requires a positive integer count")
            result = audit_sources(plan_input(args.plan), args.as_of, args.max_age_days,
                                   args.review_through, args.min_publishers,
                                   without_document=args.without_document, reviews_per_day=args.reviews_per_day,
                                   without_publisher=args.without_publisher, unavailable_on=args.unavailable_on,
                                   extra_reviews=[(day, int(n)) for day, n in args.extra_reviews])
            emit(json.dumps(result, indent=2) + "\n", args.output)
        elif args.command == "limits":
            result = review_limits(plan_input(args.plan), json_input(args.observations))
            emit(json.dumps(result, indent=2) + "\n", args.output)
        elif args.command == "timeline":
            plan, observations = plan_input(args.plan), json_input(args.observations)
            content = timeline_csv(plan, observations) if args.format == "csv" else json.dumps(
                review_timeline(plan, observations), indent=2) + "\n"
            emit(content, args.output)
        elif args.command == "observation-draft":
            emit(json.dumps(observation_draft(plan_input(args.plan)), indent=2) + "\n", args.output)
        elif args.command == "select":
            result = select_plan(plan_input(args.plan), args.move_id, args.reason, args.first_step)
            emit(json.dumps(result, indent=2) + "\n", args.output)
        elif args.command == "portfolio":
            plan = plan_input(args.plan)
            report = analyze_portfolio(plan, json_input(args.rules), draft=args.draft, unavailable=args.unavailable)
            emit(json.dumps({"plan_sha256": plan_digest(plan), **report}, indent=2) + "\n", args.output)
        elif args.command == "index":
            emit(json.dumps(plan_index(plan_input(args.plan)), indent=2) + "\n", args.output)
        elif args.command == "inspect":
            emit(json.dumps(move_by_id(plan_input(args.plan), args.move_id), indent=2) + "\n", args.output)
        elif args.command == "contrast":
            result = contrast_moves(plan_input(args.plan), args.first, args.second)
            emit(json.dumps(result, indent=2) + "\n", args.output)
        elif args.command == "review":
            plan = plan_input(args.plan)
            result = review_plan(plan)
            emit(review_worksheet(plan, result) if args.format == "markdown" else json.dumps(result, indent=2) + "\n", args.output)
        elif args.command == "render":
            plan = plan_input(args.plan)
            emit(render_html(plan) if args.format == "html" else render_plan(plan), args.output)
        elif args.command == "card":
            plan = plan_input(args.plan)
            emit(render_card(plan) if args.format == "markdown" else json.dumps(experiment_card(plan), indent=2) + "\n", args.output)
        elif args.command == "outcome":
            result = evaluate_outcome(plan_input(args.plan), json_input(args.observation))
            emit(json.dumps(result, indent=2) + "\n", args.output)
        elif args.command == "compare":
            result = compare_plans(plan_input(args.before), plan_input(args.after))
            emit(json.dumps(result, indent=2) + "\n", args.output)
    except InputUnavailable:
        print("FAIL input file is unavailable or not UTF-8", file=sys.stderr)
        return 1
    except FileExistsError:
        print("FAIL output already exists; choose a new path", file=sys.stderr)
        return 1
    except OSError:
        # Every input read is wrapped above, so this is the report destination.
        print("FAIL output could not be created; choose a writable new path", file=sys.stderr)
        return 1
    except UnicodeError:
        print("FAIL output text could not be encoded as UTF-8", file=sys.stderr)
        return 1
    except json.JSONDecodeError:
        print("FAIL invalid JSON", file=sys.stderr)
        return 1
    except ValueError as exc:
        print("FAIL " + json.dumps(str(exc), ensure_ascii=True)[1:-1], file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
