<p align="center"><img src=".github/assets/banner.svg" alt="Unconventional Moves, an LLM skill. It turns a constrained goal into five to seven practical approaches that work through different mechanisms, then picks one small experiment that can begin within 48 hours. Shown as several curved paths from a start to a goal beside the ordinary straight one; a probe runs out along one path to a checkpoint and comes back." width="100%"></p>

# Unconventional Moves

[![build](https://img.shields.io/github/actions/workflow/status/EauDoon/unconventional-moves/ci.yml?branch=main)](https://github.com/EauDoon/unconventional-moves/actions)
[![license](https://img.shields.io/github/license/EauDoon/unconventional-moves)](https://github.com/EauDoon/unconventional-moves/blob/main/LICENSE)
[![last commit](https://img.shields.io/github/last-commit/EauDoon/unconventional-moves)](https://github.com/EauDoon/unconventional-moves)

You tried the obvious thing and it didn't work. This LLM skill finds five to seven approaches that each work for a **different reason**, then picks one small, reversible experiment you can start within 48 hours. When the result comes in, it reads it against the plan you wrote, including the point where you said you would stop.

## Quick start

**Claude Code**, one line:

```text
/plugin install unconventional-moves --marketplace EauDoon/unconventional-moves
```

That needs Claude Code 2.1.275 or later. On an older version, run `/plugin marketplace add EauDoon/unconventional-moves` first, then `/plugin install unconventional-moves@unconventional-moves`.

**Any other assistant.** Paste this where you want to use the skill:

```text
Set up https://github.com/EauDoon/unconventional-moves for this project.
Read skill/unconventional-moves/SKILL.md and its references folder. Adapt
the instructions, file location and trigger to the tools my assistant
supports before saving. Use it when I want non-obvious options for a
constrained goal or a stalled approach. Skip routine execution, editing,
translation and factual questions. If automatic selection isn't supported,
show me how to ask for "Unconventional Moves" by name. Recommend a test;
don't run it.
```

**From a checkout**, with Python 3.11 to 3.14:

```sh
python scripts/install_skill.py --project path/to/project
python scripts/install_skill.py --project path/to/project --check
```

This writes `.agents/skills/unconventional-moves`, which Codex reads. For another host, pass `--dest` with the folder that host reads, such as `path/to/project/.claude/skills/unconventional-moves`. The parent of a `--dest` folder must already exist, and the installer refuses to overwrite anything. The installed skill needs no Python, account or API key.

## Try it

> My small museum café loses money on weekdays. Visitors come in, look at the counter and leave; about 90 visitors a weekday, 11 of them buy anything. We changed the menu twice and cut prices on coffee, no real change. One member of staff on weekdays, the kitchen can't be altered, and the museum won't let us put signs in the galleries. We're open again tomorrow. I have about $80. Use Unconventional Moves.

The skill's five ideas for that fictional brief, from the [full, unedited answer](examples/cafe-answer.md) given by version 2.10.0:

| Idea | What it changes | You'd know by |
| --- | --- | --- |
| **Sit first, order second** (recommended) | The decision at the counter | Buyers per 100 visitors over two weekdays, against 12 today |
| Two minutes or it's free | The risk of a long wait | The same count |
| Order now, collect after the galleries | When the purchase happens | How many of 20 people come back and pay |
| End a tour at your tables | Who makes the decision | How many of one tour group buy |
| Stop serving in the emptiest hours | The loss, instead of the sales | Wages saved against profit on lost sales |

The most useful line in your own brief is what you already tried and what happened. A failed attempt rules out a cause.

## Compare, test, report back

<p align="center"><img src=".github/assets/move-desk.jpg" alt="The Move Desk page. A map shows five numbered routes from now to the goal around a dotted line marked the usual approach. The chosen idea, Sit first, order second, is open beside it." width="100%"></p>

**[Open Move Desk](https://eaudoon.github.io/unconventional-moves/)**. It is one HTML file, [docs/index.html](docs/index.html), so you can also download it and use it offline. It sends nothing.

1. Paste an answer. It also reads text copied from a chat window, and plan files in JSON.
2. Compare any two ideas field by field.
3. Start a test. Log what you see. A stop condition outranks a success signal.
4. Copy the result message back to your assistant and ask what to do next.

## What an answer contains

The conventional option comes first, with the belief it relies on. Each idea must change **why** the outcome might improve; a new channel or new wording for the same idea doesn't count. Every idea uses this shape, which the checker also expects:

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

If there aren't five safe, distinct options, the skill says so. It labels what you told it, what it checked, what it inferred and what is a guess. It doesn't run the experiment, and a format check doesn't show that an idea is true, safe or effective.

## Does it help?

The current text was tested for speed, cost and quality against version 2.10.0. On [10 new fictional briefs](evals/skill-efficiency-2026-12-24.md) it answered in 30.6 seconds on average against 34.0, about 10% faster, with fewer tokens every time. Two blind judges per brief preferred it in 11 of 20 judgments, so call the quality level, not better. It took 13 drafts to get there, and the record shows the ones that lost.

A [comparison from the day before](evals/skill-comparison-2026-12-23.md) tested version 2.10.0 against 2.9: the first draft lost and the final one was preferred in 4 of 6 judgments. Both are small samples, judged by a model, with no real-world outcomes. An [earlier comparison](evals/README.md) covers the version before those.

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

- [Usage recipes](docs/usage-recipes.md): compare plans, log results and review stops from the command line.
- [Experiment atlas](docs/experiment-atlas.html): a map of how the files fit together.
- [Experiment contract](docs/experiment-contract.md) and [plan schema](schemas/moves.schema.json): the data format. The package validator is `python scripts/validate.py`; run `python scripts/check.py` for the contributor checks.
- [Review a series of experiments](docs/portfolio-study.md) or [restore an exported handoff](docs/resuming-handoffs.md).

[Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Provenance](PROVENANCE.md) · [MIT License](LICENSE)
