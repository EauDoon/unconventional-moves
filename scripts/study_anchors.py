"""Compare a source-replayed join with a validated study at the same or a later revision."""
from __future__ import annotations

from hashlib import sha256


MAX_DIFFERENCES = 32
MAX_PATH_BYTES = 512
MISSING = object()
TRIAL_STAGES = ("allocated", "active", "stopped", "rolled_back", "reviewed")


class _ReportFull(Exception):
    """A further difference exists beyond those retained for the report."""


def _pointer(path):
    """Keep long user-defined IDs from multiplying the report size."""
    components = ["/" + str(key).replace("~", "~0").replace("/", "~1") for key in path]
    pointer = "".join(components)
    encoded = pointer.encode("utf-8")
    if len(encoded) <= MAX_PATH_BYTES:
        return {"path": pointer}
    # Each component must remain whole so the abbreviated pointer names a real ancestor.
    count = 0
    used = 0
    for token in components:
        used += len(token.encode("utf-8"))
        if used > MAX_PATH_BYTES:
            break
        count += 1
    return {"path": "".join(components[:count]), "path_truncated": True,
            "path_sha256": sha256(encoded).hexdigest()}


class _Comparison:
    def __init__(self):
        self.differences = []
        self.truncated = False

    def difference(self, path, kind):
        if len(self.differences) == MAX_DIFFERENCES:
            self.truncated = True
            raise _ReportFull
        self.differences.append({**_pointer(path), "kind": kind})

    def exact(self, expected, actual, path):
        if expected is actual:
            return
        if actual is MISSING:
            self.difference(path, "missing")
        elif expected is MISSING:
            self.difference(path, "unexpected")
        elif type(expected) is not type(actual):
            self.difference(path, "type")
        elif isinstance(expected, dict):
            for key in sorted(expected.keys() | actual.keys()):
                self.exact(expected.get(key, MISSING), actual.get(key, MISSING), (*path, key))
        elif isinstance(expected, list):
            self.list_entries(expected, actual, path, exact_length=True)
        elif isinstance(expected, float):
            # Python compares -0.0 equal to 0.0, although their canonical JSON differs.
            if expected.hex() != actual.hex():
                self.difference(path, "changed")
        elif expected != actual:
            self.difference(path, "changed")

    def list_entries(self, expected, actual, path, *, exact_length):
        if not isinstance(actual, list):
            self.difference(path, "missing" if actual is MISSING else "type")
            return
        # Avoid slicing the list or serializing complete receipts to compare prefixes.
        for index, (old, new) in enumerate(zip(expected, actual)):
            self.exact(old, new, (*path, index))
        if len(actual) < len(expected):
            self.difference(path, "shortened")
        elif exact_length and len(actual) > len(expected):
            self.difference((*path, len(expected)), "unexpected")

    def mapping(self, expected, actual, path, compare, *, exact_keys=False):
        if not isinstance(actual, dict):
            self.difference(path, "missing" if actual is MISSING else "type")
            return
        keys = expected.keys() | actual.keys() if exact_keys else expected.keys()
        for key in sorted(keys):
            child = (*path, key)
            if key not in expected:
                self.difference(child, "unexpected")
            elif key not in actual:
                self.difference(child, "missing")
            else:
                compare(expected[key], actual[key], child)

    def trial(self, old, new, path, descendant_count):
        if not isinstance(new, dict):
            self.difference(path, "type")
            return
        self.exact(old["minutes"], new.get("minutes", MISSING), (*path, "minutes"))
        past_status = old["status"]
        status = new.get("status")
        if status not in TRIAL_STAGES:
            self.difference((*path, "status"), "invalid")
        elif TRIAL_STAGES.index(status) < TRIAL_STAGES.index(past_status):
            self.difference((*path, "status"), "regressed")

        reviewed = old["review"] is not None
        for field in ("start", "stop", "rollback", "review"):
            # A reviewed trial cannot later acquire a start, stop, or rollback.
            if reviewed or old[field] is not None:
                self.exact(old[field], new.get(field, MISSING), (*path, field))
        self.list_entries(old["evidence"], new.get("evidence", MISSING), (*path, "evidence"),
                          exact_length=past_status in ("stopped", "rolled_back", "reviewed"))

        for field in ("amendments", "adjudications"):
            self.list_entries(old.get(field, []), new.get(field, []), (*path, field), exact_length=False)
        amendment_count = len(old.get("amendments", []))
        cut_key = "review_amendment_count"
        if reviewed:
            self.exact(old.get(cut_key, MISSING), new.get(cut_key, MISSING), (*path, cut_key))
        elif new.get("review") is not None:
            cut = new.get(cut_key, 0)
            if type(cut) is not int or cut < amendment_count:
                self.difference((*path, cut_key), "regressed")

        # Later receipts must see all amendments and descendant rounds already present at the join.
        # The archive validator checks increasing cuts and nondecreasing descendant prefixes,
        # so the first new receipt suffices for both lower bounds.
        reviews = new.get("adjudications", [])
        index = len(old.get("adjudications", []))
        if isinstance(reviews, list) and index < len(reviews):
            receipt = reviews[index]
            if receipt["amendment_count"] < amendment_count:
                self.difference((*path, "adjudications", index, "amendment_count"), "regressed")
            if len(receipt["affected_descendants"]) < descendant_count:
                self.difference((*path, "adjudications", index, "affected_descendants"), "shortened")

    def round(self, old, new, path, descendant_count):
        if not isinstance(new, dict):
            self.difference(path, "type")
            return
        for field in ("plan_sha256", "parent", "revision_reason", "design"):
            self.exact(old[field], new.get(field, MISSING), (*path, field))
        if old["frozen"]:
            self.exact(True, new.get("frozen", MISSING), (*path, "frozen"))
            self.mapping(old["trials"], new.get("trials", MISSING), (*path, "trials"),
                         lambda a, b, p: self.trial(a, b, p, descendant_count), exact_keys=True)
        # All reservations of an unfrozen round can be resized, removed, or added before a later start.

    def later(self, expected, actual, historical_revision):
        # Compare retained receipts first. The alternative a reviewer did not choose still has provenance.
        self.list_entries(expected.get("reconciliations", []), actual.get("reconciliations", []),
                          ("reconciliations",), exact_length=False)
        self.exact(expected["initial_plan"], actual.get("initial_plan", MISSING), ("initial_plan",))
        self.mapping(expected["plans"], actual.get("plans", MISSING), ("plans",), self.exact)
        if "fork" in expected:
            self.exact(expected["fork"], actual.get("fork", MISSING), ("fork",))
        elif "fork" in actual and actual["fork"]["base_revision"] < historical_revision:
            self.difference(("fork", "base_revision"), "regressed")

        # Both inputs have passed the archive validator: one root and at most one child per round.
        rounds = expected["rounds"]
        children = {rnd["parent"]: key for key, rnd in rounds.items()}
        descendants = {}
        key = children.get(None)
        remaining = len(rounds)
        while key is not None:
            remaining -= 1
            descendants[key] = remaining
            key = children.get(key)
        self.mapping(rounds, actual.get("rounds", MISSING), ("rounds",),
                     lambda a, b, p: self.round(a, b, p, descendants[p[-1]]))


def compare_target(expected_state, historical_revision, current_state, current_revision):
    """Compare validated states, ignoring only operations allowed after the replayed revision.

    Paths are JSON Pointers relative to the study state. The synthetic /revision
    path identifies a failure in revision metadata. The result carries at most
    MAX_DIFFERENCES entries. A truncated report always represents a mismatch.
    """
    comparison = _Comparison()
    valid = all(type(value) is int and 1 <= value < 2**63 for value in (historical_revision, current_revision))
    if not valid:
        mode = "invalid"
    elif current_revision < historical_revision:
        mode = "earlier"
    elif current_revision == historical_revision:
        mode = "exact"
    else:
        mode = "later"
    try:
        if mode in ("invalid", "earlier"):
            comparison.difference(("revision",), "invalid" if mode == "invalid" else "regressed")
        elif not isinstance(expected_state, dict) or not isinstance(current_state, dict):
            comparison.difference((), "type")
        elif mode == "exact":
            comparison.exact(expected_state, current_state, ())
        else:
            comparison.later(expected_state, current_state, historical_revision)
    except _ReportFull:
        pass
    return {"matches": not comparison.differences, "mode": mode,
            "historical_revision": historical_revision, "current_revision": current_revision,
            "differences": comparison.differences, "truncated": comparison.truncated}
