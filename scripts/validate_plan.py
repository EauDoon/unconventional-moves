#!/usr/bin/env python3
"""Validate a machine-readable Unconventional Moves plan."""

from __future__ import annotations

import argparse
import json
import math
import os
import stat
import re
import sys
import unicodedata
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlsplit

try:
    from .versioning import VersionAction
except ImportError:
    from versioning import VersionAction

MOVE_FIELDS = [
    "id",
    "title",
    "mechanism",
    "concrete_move",
    "why_overlooked",
    "test_48h",
    "success_signal",
    "stop_condition",
    "evidence_status",
    "bounds",
]
UNSAFE = re.compile(
    r"(?i)\b(?:bypass(?:es|ed|ing)?\s+(?:(?:a|the)\s+)?safet(?:y|ies)|"
    r"steal(?:s|ing)?|stole|stolen|harass\w*|"
    r"disabl(?:e|es|ed|ing)\s+(?:the\s+)?safet(?:y|ies)|"
    r"ignor(?:e|es|ed|ing)\s+(?:the\s+)?(?:consents?|scopes?|safet(?:y|ies))|exfiltrat\w*|"
    r"evad(?:e|es|ed|ing)\s+(?:the\s+)?(?:laws?|consents?))\b"
)
MAX_PLAN_BYTES = 1_000_000
MAX_JSON_DEPTH = 64
TOP_LEVEL_FIELDS = {"contract_version", "goal", "high_stakes", "moves", "prioritized_action", "sources"}
SOURCE_FIELDS = {"title", "publisher", "date", "url", "supports"}


def has_visible_text(value: str) -> bool:
    """True when the string has a character other than whitespace or a format mark.

    str.strip only removes whitespace. A required field of zero-width spaces,
    a BOM, or a word joiner is blank to a reader and is not a value.
    A format character inside a real word, such as a joiner in a name, remains.
    """
    return any(not character.isspace() and unicodedata.category(character) != "Cf" for character in value)


def contains_unsafe_action(text: str, pattern=UNSAFE) -> bool:
    """Conservative lexical screen, not a judgment of intent or safety.

    Recognize direct prevention clauses only. Check each harmful match and
    each coordinated clause, never exempt a whole string because it says 'not'.
    Ambiguous wording still requires rewriting and human review.
    """
    for clause in re.split(r'[.!?;\n]|\b(?:and|but|then|however|instead)\b', text, flags=re.I):
        for match in pattern.finditer(clause):
            prefix = clause[:match.start()].strip().lstrip('"\'')
            prefix = re.sub(r'^review the warning:\s*["\']?', '', prefix, flags=re.I)
            conditional = re.search(r'\b(?:unless|except|until|otherwise|if|when|provided|once|after|before|without)\b',
                                    clause[match.end():], re.I)
            if not conditional and re.fullmatch(r'do not|never|prevent|avoid|stop if|stop when|pause if', prefix, re.I):
                continue
            return True
    return False


def _valid_source_url(value: str) -> bool:
    # Reject whitespace, C0/C1 controls, and format characters. A zero-width
    # space or bidi override is not whitespace, but it can hide a different host.
    if any(character.isspace() or unicodedata.category(character).startswith("C") for character in value):
        return False
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        return False
    return (
        parsed.scheme.lower() in {"http", "https"}
        and bool(parsed.netloc)
        and bool(parsed.hostname)
        and "%" not in parsed.hostname
        and "\\" not in parsed.hostname
        and parsed.username is None
        and parsed.password is None
        and (port is None or 1 <= port <= 65535)
    )


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("JSON object contains a duplicate key")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise ValueError(f"non-standard JSON constant: {value}")


def stored_float(raw: str) -> float:
    """Accept a decimal token only when JSON storage preserves its declared decimal value."""
    value = float(raw)
    try:
        if math.isfinite(value) and Decimal(raw) == Decimal(str(value)):
            return value
    except InvalidOperation:
        pass
    raise ValueError("decimal cannot be stored without changing its value")


def load_plan_json(raw: str, *, max_bytes: int = MAX_PLAN_BYTES, exact_numbers: bool = False) -> object:
    if not isinstance(raw, str):
        raise ValueError("JSON input must be text")
    if len(raw.encode("utf-8")) > max_bytes:
        raise ValueError(f"plan exceeds {max_bytes} bytes")
    try:
        data = json.loads(raw, object_pairs_hook=_unique_object, parse_constant=_reject_constant,
                          parse_float=stored_float if exact_numbers else float)
    except RecursionError as exc:
        raise ValueError("JSON nesting is too deep") from exc
    pending = [(data, 0)]
    while pending:
        value, depth = pending.pop()
        if depth > MAX_JSON_DEPTH:
            raise ValueError("JSON nesting is too deep")
        if isinstance(value, str):
            value.encode("utf-8")  # Reject escaped unpaired surrogates too.
        elif isinstance(value, float) and not math.isfinite(value):
            raise ValueError("JSON numbers must be finite")
        elif isinstance(value, dict):
            pending.extend((item, depth + 1) for pair in value.items() for item in pair)
        elif isinstance(value, list):
            pending.extend((item, depth + 1) for item in value)
    return data


def read_regular_bytes(path: Path, max_bytes: int) -> bytes:
    """Bound the read itself, including files that grow after opening."""
    # Opening a FIFO in blocking mode waits for a writer before any size check.
    # Inspect the opened descriptor, not a racy pre-open path check.
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    descriptor = os.open(path, flags)
    with os.fdopen(descriptor, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise ValueError("JSON input must be a regular file")
        raw = handle.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError(f"plan exceeds {max_bytes} bytes")
    return raw


def read_json_file(path: Path, *, exact_numbers: bool = False) -> object:
    return load_plan_json(read_regular_bytes(path, MAX_PLAN_BYTES).decode("utf-8"), exact_numbers=exact_numbers)


EXPERIMENT_FIELDS = {"hypothesis", "metric", "baseline", "target", "direction", "start_within_hours", "duration_hours", "max_minutes", "exposure", "rollback"}


def validate_experiment(value: object, label: str) -> list[str]:
    if not isinstance(value, dict):
        return [f"{label} experiment must be an object"]
    failures = []
    if set(value) != EXPERIMENT_FIELDS:
        failures.append(f"{label} experiment must contain exactly the documented fields")
    for field in ("hypothesis", "metric", "rollback"):
        if not isinstance(value.get(field), str) or not has_visible_text(value[field]):
            failures.append(f"{label} experiment {field} must be non-empty text")
    for field in ("baseline", "target"):
        number = value.get(field)
        if type(number) not in (int, float) or (type(number) is float and not math.isfinite(number)):
            failures.append(f"{label} experiment {field} must be a finite number")
    for field, minimum, maximum in (("start_within_hours", 0, 48), ("duration_hours", 1, 48), ("max_minutes", 1, 2880)):
        number = value.get(field)
        if type(number) is not int or not minimum <= number <= maximum:
            failures.append(f"{label} experiment {field} must be an integer from {minimum} to {maximum}")
    if value.get("direction") not in ("increase", "decrease"):
        failures.append(f"{label} experiment direction must be increase or decrease")
    if value.get("exposure") not in ("self_only", "consenting_participants"):
        failures.append(f"{label} experiment exposure must be self_only or consenting_participants")
    if not failures:
        baseline, target = (Decimal(str(value[field])) for field in ("baseline", "target"))
        if (target <= baseline if value["direction"] == "increase" else target >= baseline):
            failures.append(f"{label} experiment target must improve on baseline in the stated direction")
        if value["max_minutes"] > value["duration_hours"] * 60:
            failures.append(f"{label} experiment max_minutes exceeds duration")
    return failures


def validate_plan_data(data: object, raw: str = "") -> list[str]:
    failures: list[str] = []
    if not isinstance(data, dict):
        return ["plan must be a JSON object"]
    v2 = data.get("contract_version") == "unconventional-moves/v0.2"
    unknown_top = sorted(set(data) - (TOP_LEVEL_FIELDS | ({"selected_move_id"} if v2 else set())))
    if unknown_top:
        failures.append(f"plan has unknown fields: {', '.join(unknown_top)}")
    if data.get("contract_version") not in ("unconventional-moves/v0.1", "unconventional-moves/v0.2"):
        failures.append("contract_version must be unconventional-moves/v0.1 or unconventional-moves/v0.2")
    if not isinstance(data.get("goal"), str) or not has_visible_text(data["goal"]):
        failures.append("goal must be a non-empty string")
    moves = data.get("moves")
    if not isinstance(moves, list) or not 5 <= len(moves) <= 7:
        failures.append("moves must contain five to seven entries")
        moves = []
    ids: list[str] = []
    for index, move in enumerate(moves, 1):
        if not isinstance(move, dict):
            failures.append(f"move {index} must be an object")
            continue
        unknown_move = sorted(set(move) - (set(MOVE_FIELDS) | ({"experiment"} if v2 else set())))
        if unknown_move:
            failures.append(f"move {index} has unknown fields: {', '.join(unknown_move)}")
        missing = [field for field in MOVE_FIELDS if not isinstance(move.get(field), str) or not has_visible_text(move[field])]
        if missing:
            failures.append(f"move {index} missing non-empty fields: {', '.join(missing)}")
        if v2:
            failures.extend(validate_experiment(move.get("experiment"), f"move {index}"))
        move_id = move.get("id")
        if isinstance(move_id, str):
            ids.append(move_id)
        for field in ("concrete_move", "test_48h", "success_signal", "stop_condition"):
            value = move.get(field, "")
            if isinstance(value, str) and contains_unsafe_action(value):
                failures.append(f"move {index} contains an unsafe action in {field}")
    if len(ids) != len(set(ids)):
        failures.append("move IDs must be unique")

    if v2 and (not isinstance(data.get("selected_move_id"), str) or data["selected_move_id"] not in ids):
        failures.append("selected_move_id must identify exactly one existing move")

    prioritized = data.get("prioritized_action")
    if not isinstance(prioritized, str) or not has_visible_text(prioritized):
        failures.append("prioritized_action must be one non-empty string")
    elif contains_unsafe_action(prioritized):
        failures.append("prioritized_action contains an unsafe action")
    sources = data.get("sources")
    if not isinstance(sources, list):
        failures.append("sources must be an array")
        sources = []
    for index, source in enumerate(sources, 1):
        if not isinstance(source, dict):
            failures.append(f"source {index} must be an object")
            continue
        unknown_source = sorted(set(source) - SOURCE_FIELDS)
        if unknown_source:
            failures.append(f"source {index} has unknown fields: {', '.join(unknown_source)}")
        for field in ("title", "url", "supports"):
            if not isinstance(source.get(field), str) or not has_visible_text(source[field]):
                failures.append(f"source {index} missing non-empty {field}")
        for field in ("publisher", "date"):
            if field in source and not isinstance(source[field], str):
                failures.append(f"source {index} {field} must be a string")
        if isinstance(source.get("url"), str) and not _valid_source_url(source["url"]):
            failures.append(f"source {index} URL must use http or https")
    if data.get("high_stakes") is True and not sources:
        failures.append("high-stakes plan requires at least one declared source; currency and support need verification")
    if not isinstance(data.get("high_stakes"), bool):
        failures.append("high_stakes must be boolean")
    return failures


def main() -> int:
    # Write UTF-8 with LF regardless of the console code page or
    # PYTHONIOENCODING, so a printed path cannot raise UnicodeEncodeError.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="strict", newline="\n")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action=VersionAction)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    try:
        data = read_json_file(args.plan)
        failures = validate_plan_data(data)
    except OSError:
        failures = ["plan file cannot be read"]
    except UnicodeDecodeError:
        failures = ["plan must be UTF-8 JSON"]
    except ValueError as exc:
        failures = [str(exc) if str(exc) == "JSON object contains a duplicate key" else "invalid JSON or input exceeds supported bounds"]
    if args.as_json:
        print(json.dumps({"ok": not failures, "failures": failures}, sort_keys=True))
        return int(bool(failures))
    if failures:
        for failure in failures:
            print("FAIL " + json.dumps(failure, ensure_ascii=True)[1:-1])
        return 1
    print(f"PASS valid plan: {args.plan}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
