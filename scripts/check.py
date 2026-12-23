#!/usr/bin/env python3
"""Run the repository check set that CI runs, in order, with one command.

Each check runs under the current interpreter from the repository root. The
script stops at the first failing check and exits with its code. The unit tests
run one process per test file, several at a time; use --jobs 1 to run them in
one process. The package is built into a fresh temporary directory, so nothing
is left in the checkout.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from tempfile import TemporaryDirectory

try:
    from .versioning import VersionAction
except ImportError:
    from versioning import VersionAction

ROOT = Path(__file__).resolve().parents[1]
DIST = "<temporary directory>/dist"

UNIT_TESTS = ("-m", "unittest", "discover", "-s", "tests", "-v")

# .github/workflows/ci.yml runs this script, so this list is the CI check set.
CHECKS: tuple[tuple[str, ...], ...] = (
    ("scripts/validate.py",),
    ("scripts/validate_plan.py", "examples/example-plan.json"),
    ("scripts/validate_plan.py", "examples/bounded-plan.json", "--json"),
    ("scripts/validate_response.py", "examples/example-response.md"),
    ("scripts/moves.py", "outcome", "examples/bounded-plan.json", "examples/bounded-outcome.json"),
    UNIT_TESTS,
    ("evals/runner.py",),
    ("scripts/package.py", "--output", DIST),
)


def describe(check: tuple[str, ...]) -> str:
    return " ".join(("python", *check))


def run_unit_tests(interpreter: list[str], jobs: int) -> int:
    """Run every test file in its own process and print each log once it ends.

    A file that reports no tests is a failure: Python 3.11 exits 0 for an empty
    discovery, which would hide a file that stopped being collected.
    """
    files = sorted((ROOT / "tests").glob("test*.py"))
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}

    def run(path: Path) -> tuple[Path, int, int, str]:
        command = [*interpreter, "-m", "unittest", "discover", "-s", "tests", "-p", path.name, "-v"]
        result = subprocess.run(command, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        log = result.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n")
        ran = re.search(r"^Ran (\d+) tests? in ", log, re.MULTILINE)
        return path, result.returncode, int(ran.group(1)) if ran else 0, log

    total, failed = 0, []
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for future in as_completed([pool.submit(run, path) for path in files]):
            path, code, ran, log = future.result()
            total += ran
            print(log, end="", flush=True)
            if code or not ran:
                failed.append(path.name)
    print(f"Ran {total} tests from {len(files)} files, {jobs} at a time", flush=True)
    if failed or not files:
        print("Failing test files: " + (", ".join(sorted(failed)) or "none were found"), flush=True)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action=VersionAction)
    parser.add_argument("--list", action="store_true", help="print the commands without running them")
    parser.add_argument("--jobs", type=int, default=min(os.cpu_count() or 1, 8), metavar="N",
                        help="test files to run at a time (default: the processor count, at most 8)")
    args = parser.parse_args(argv)
    if args.jobs < 1:
        parser.error("--jobs must be at least 1")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="strict", newline="\n")
    if args.list:
        for check in CHECKS:
            print(describe(check))
        return 0
    in_actions = os.environ.get("GITHUB_ACTIONS") == "true"
    # Pass -B through so `python -B scripts/check.py` writes no bytecode caches.
    interpreter = [sys.executable, *(["-B"] if sys.flags.dont_write_bytecode else [])]
    with TemporaryDirectory(prefix="unconventional-moves-check-") as temporary:
        dist = str(Path(temporary) / "dist")
        for check in CHECKS:
            heading = "== " + describe(check)
            print(("::group::" + heading) if in_actions else heading, flush=True)
            if check == UNIT_TESTS and args.jobs > 1:
                code = run_unit_tests(interpreter, args.jobs)
            else:
                command = [*interpreter, *(dist if part == DIST else part for part in check)]
                code = subprocess.run(command, cwd=ROOT).returncode
            if in_actions:
                print("::endgroup::", flush=True)
            if code != 0:
                print(f"FAIL {describe(check)} exited with code {code}", flush=True)
                return code
    print(f"PASS all {len(CHECKS)} checks", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
