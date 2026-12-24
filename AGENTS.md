# Instructions for coding agents

For an agent that changes this repository. The skill does not use this file.

Read [CONTRIBUTING.md](CONTRIBUTING.md) first. Its workflow still applies, including the two package builds.

## How much to test

1. While you work, run only the tests for what you changed:

   ```sh
   python -m unittest discover -s tests -p test_portfolio.py   # one test file
   ```

2. When the change is finished, run the full set once. CI runs it again on the pull request.

   ```sh
   python scripts/check.py
   ```

3. If a check fails, fix the cause and run only the failed check again.

Do not run a passing check again when no file has changed since. Do not benchmark, or compare the old and new versions, unless the task asks for it.

Check as much as you need to when a bug is hard to reproduce or a change is risky. Here that means schemas, handoff bundles that users already exported, and packaging.

Never skip, weaken or delete a test to get a pass. Report the commands you ran and their results.
