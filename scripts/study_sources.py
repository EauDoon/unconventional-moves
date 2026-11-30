"""Verify one historical reconciliation with separately retained source evidence."""
from __future__ import annotations

import hashlib
import hmac
import re
from pathlib import Path

try:
    from . import study, study_anchors, study_archive, study_exchange
    from .validate_plan import read_regular_bytes
except ImportError:
    import study
    import study_anchors
    import study_archive
    import study_exchange
    from validate_plan import read_regular_bytes


COMMANDS = ("verify-sources", "recover-verified")
FORMAT = "unconventional-moves/reconciliation-verification-v1"
SCOPE = ("One selected join is replayed from the supplied source archives and reviewer decisions. "
         "For a later target, the comparison covers retained historical fields. "
         "It does not independently verify later actions, earlier joins within the base, or source identities.")


def decision_records(args, binding, conflicts):
    if args.decisions is None and args.decisions_sha256 is None:
        study.require(not conflicts, "conflicts require the independently retained decisions and their SHA-256")
        return [], None
    study.require(args.decisions is not None and args.decisions_sha256 is not None,
                  "supply --decisions together with --decisions-sha256")
    expected = args.decisions_sha256
    study.require(re.fullmatch("[a-fA-F0-9]{64}", expected), "invalid decision file SHA-256")
    raw = read_regular_bytes(args.decisions, study.MAX_STATE)
    actual = hashlib.sha256(raw).hexdigest()
    study.require(hmac.compare_digest(actual, expected.lower()), "decision file differs from the supplied SHA-256")
    return study_exchange.read_decisions(raw, binding), actual


def audit(state, revision, args):
    requested = study.integer(args.merge_revision, "selected merge revision", 1, study.MAX_REVISION)
    report = {"format": FORMAT, "verified": False, "target_revision": revision, "merge_revision": requested,
              "differences": [], "truncated": False, "scope": SCOPE}
    # A verification failure is a usable report. A failed output write remains a file error.
    stage = "target_invalid"
    try:
        study_archive.validate_state(state, revision)
        record = next((r for r in state.get("reconciliations", []) if r["revision"] == requested), None)
        if record is None:
            return {**report, "status": "merge_not_found", "message": "no reconciliation at the selected revision"}
        stage = "source_input_rejected"
        base, inputs, proposal = study_exchange.load_proposal(args)
        binding = study_exchange.proposal_digest(inputs, proposal)
        report.update(inputs=inputs, proposal_sha256=binding,
                      inherited_reconciliations=len(base["state"].get("reconciliations", [])))
        stage = "decision_input_rejected"
        resolutions, decision_sha = decision_records(args, binding, proposal["conflicts"])
        report["decision_sha256"] = decision_sha
        stage = "source_replay_rejected"
        joined, historical_revision, accepted = study_exchange.rebuild_join(base, inputs, proposal, resolutions)
    except (OSError, UnicodeError, ValueError, TypeError, KeyError, RecursionError, OverflowError) as exc:
        return {**report, "status": stage, "message": str(exc)}
    report.update(replayed_revision=historical_revision, accepted_amendments=accepted,
                  replayed_state_sha256=study_exchange.digest(joined))
    if requested != historical_revision:
        return {**report, "status": "different_merge_revision", "differences": [{"path": "/revision", "kind": "changed"}]}
    compared = study_anchors.compare_target(joined, historical_revision, state, revision)
    report.update(verified=compared["matches"], mode=compared["mode"], differences=compared["differences"],
                  truncated=compared["truncated"], status="verified" if compared["matches"] else "history_mismatch")
    if report["verified"] and args.operation == "recover-verified":
        # The recovered state comes exclusively from replay, before later target edits.
        receipt = study.publish_workspace(args.destination, joined, historical_revision)
        report["recovered_revision"] = receipt["revision"]
    return report


def register(subs):
    for name, help_text in (("verify-sources", "replay a historical join from independent archive and decision receipts"),
                            ("recover-verified", "recover the verified historical join into a fresh editable workspace")):
        parser = subs.add_parser(name, help=help_text)
        study_exchange.add_source_archives(parser)
        parser.add_argument("--merge-revision", required=True, type=int, help="reconciliation revision in the target dossier")
        parser.add_argument("--decisions", type=Path, help="separately retained reviewer decision document")
        parser.add_argument("--decisions-sha256", help="expected digest of the decision file")
        if name == "verify-sources":
            parser.add_argument("--output", type=Path, help="optional fresh verification report path")
        else:
            parser.add_argument("--destination", type=Path, required=True, help="fresh SQLite file for the historical state")
