<p align="center"><img src=".github/assets/banner.svg" alt="Unconventional Moves, an LLM skill. It turns a constrained goal into five to seven practical approaches that work through different mechanisms, then picks one small experiment that can begin within 48 hours. Shown as several curved paths from a start to a goal beside the ordinary straight one; a probe runs out along one path to a checkpoint and comes back." width="100%"></p>

# Unconventional Moves

[![build](https://img.shields.io/github/actions/workflow/status/EauDoon/unconventional-moves/ci.yml?branch=main)](https://github.com/EauDoon/unconventional-moves/actions)
[![license](https://img.shields.io/github/license/EauDoon/unconventional-moves)](https://github.com/EauDoon/unconventional-moves/blob/main/LICENSE)
[![last commit](https://img.shields.io/github/last-commit/EauDoon/unconventional-moves)](https://github.com/EauDoon/unconventional-moves)

When the usual approach is stuck, compare five to seven genuinely different ways to reach the goal. Pick one reversible experiment you can **start** within 48 hours. That is not a promise of results in two days.

## Quick start

**Copy into the assistant where you want to use the skill:**

```text
Set up https://github.com/EauDoon/unconventional-moves for this project.
Read skill/unconventional-moves/SKILL.md and its bundled schemas. Adapt the
instructions, file location and trigger to the tools my assistant supports
before saving. Use it when I want non-obvious options for a constrained goal
or a stalled approach. Skip routine execution, editing, translation and
factual questions. If automatic selection isn't supported, show me how to
ask for “Unconventional Moves” by name. Recommend a test; don't run it.
```

**Try it:** “We want more repeat orders but can't offer discounts. The reminder emails didn't help. We have one afternoon and $50. Use Unconventional Moves.”

**Manual install:** from a reviewed checkout, use Python 3.11 to 3.14:

```sh
python scripts/install_skill.py --project path/to/project
python scripts/install_skill.py --project path/to/project --check
```

Codex reads `.agents/skills/unconventional-moves`. For another LLM host, use `--dest` and choose the skill directory that host recognizes (for example, `path/to/project/.claude/skills/unconventional-moves` for hosts that read that path). The parent of a `--dest` directory must already exist. The installer refuses an existing destination. The installed skill does not need Python, an account or an API key.

## What to expect

The answer names the conventional option first. Each alternative must change **why** the outcome might improve, not just the wording or channel. Here's the [worked example](examples/example-response.md) and the format the checker expects:

```text
### Idea N: Title (mechanism)

- Concrete move: Who does what with the available resources.
- Why overlooked: The hidden assumption or incentive, why this could work
  here, and the main failure condition.
- 48-hour test: The hypothesis and observation in a reversible test that
  can begin within 48 hours.
- Success signal: Evidence that would change the decision, not just activity.
- Stop condition: The result, risk, or time boundary that ends the test.
- Evidence status: Supplied facts, checked facts, inference, or speculation.
- Bounds: Meaningful time, cost, exposure, commitment limits, and rollback.
```

It ends with one recommendation:

```text
Prioritized action: One idea, its trade-off against the strongest alternative,
and its first concrete step.
```

If too few safe, distinct options exist, the skill should say so rather than pad the list. Evidence labels distinguish a supported claim from a hypothesis. Format checks don't establish truth, safety or effectiveness.

## Optional offline workflow

With a fresh checkout, try the fictional language-practice example:

```sh
python scripts/moves.py init --output draft.json
python scripts/moves.py review draft.json
python scripts/moves.py render draft.json --format html --output review.html
python scripts/moves.py card draft.json --output card.json
python scripts/moves.py outcome draft.json examples/bounded-outcome.json
```

The fixture meets its numeric target but returns `stop_and_review` because it also reaches a limit. Use fresh output filenames. The tools don't run experiments or authorize continuation.

## References

- [Experiment atlas](docs/experiment-atlas.html) and [usage recipes](docs/usage-recipes.md): compare options, log results and review stops.
- [Experiment contract](docs/experiment-contract.md) and [plan schema](schemas/moves.schema.json): inspect the data format. The package validator is `python scripts/validate.py`; run `python scripts/check.py` for the contributor checks.
- [Review a series of experiments](docs/portfolio-study.md) or [restore an exported handoff](docs/resuming-handoffs.md).

[Provenance](PROVENANCE.md) · [MIT License](LICENSE)
