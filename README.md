<p align="center"><img src=".github/assets/banner.svg" alt="Unconventional Moves, an LLM skill. It turns a constrained goal into five to seven practical approaches that work through different mechanisms, then picks one small experiment that can begin within 48 hours. Shown as several curved paths from a start to a goal beside the ordinary straight one; a probe runs out along one path to a checkpoint and comes back." width="100%"></p>

# Unconventional Moves

[![build](https://img.shields.io/github/actions/workflow/status/EauDoon/unconventional-moves/ci.yml?branch=main)](https://github.com/EauDoon/unconventional-moves/actions)
[![license](https://img.shields.io/github/license/EauDoon/unconventional-moves)](https://github.com/EauDoon/unconventional-moves/blob/main/LICENSE)
[![last commit](https://img.shields.io/github/last-commit/EauDoon/unconventional-moves)](https://github.com/EauDoon/unconventional-moves)

Turn a constrained goal into five to seven practical approaches that work through
different mechanisms, then choose one small experiment worth starting.

The skill separates the outcome from the assumed method, compares the ordinary
approach, and explains why each move could work here and what would make it fail.
Tests can begin within 48 hours; that does not promise proof in two days.

## Quick start

This is a packaged LLM skill: Markdown instructions plus two JSON schemas that
an agent runtime with skill support loads on request. It is for a person or
team with a goal, real constraints, and an ordinary approach that has stalled.
The installed skill needs no Python, account, or API key.

From a checkout or an extracted package, with Python 3.11 to 3.14:

```sh
python scripts/install_skill.py --project path/to/project
python scripts/install_skill.py --project path/to/project --check
```

The first command copies the skill into
`path/to/project/.agents/skills/unconventional-moves`, the project location
Codex reads. The second confirms that the copy matches the bundled files. For
another runtime, name its skill directory with `--dest`; Claude Code, for
example, reads `path/to/project/.claude/skills/unconventional-moves`. The
parent of a `--dest` directory must already exist, so create
`path/to/project/.claude/skills` first. Only the copy is checked here. How
each runtime routes a request to the skill is not.

Then ask for a plan in that project:

```text
Use $unconventional-moves for this goal: [desired outcome].
Constraints: [time, budget, resources, non-negotiables, affected people].
Current approach: [what we have tried and what seems stuck].
```

To see the answer shape before installing, read the
[worked response](examples/example-response.md). To check a saved answer
against that shape, run `python scripts/validate_response.py response.md`.
[Install and invoke](#install-and-invoke) covers upgrades and the manual copy.

## Run and review a portfolio study

Package 2.0.0 adds a local workspace for a series of bounded experiments.
Import an existing v0.2 plan, preregister the comparison, reserve each move's
time, and record trials from separate CLI sessions. A reviewed round supplies
the evidence and rationale for its successor.

```sh
python scripts/moves_cli.py study practice.sqlite init examples/bounded-plan.json
python scripts/moves_cli.py study practice.sqlite design week-1 examples/study-design.json
python scripts/moves_cli.py study practice.sqlite allocate week-1 move-01 10
```

The installed skill can also draft the round design and evidence records when
you ask it to follow several experiments over time. The CLI saves the study.

Continue through observations, rollback, review, and export in the
[complete portfolio study and migration guide](docs/portfolio-study.md).
To move an editable workspace, correct a reported measurement, or reassess a
decision in its original context, see [recovery and corrections](docs/portable-studies.md).
Two reviewers can also fork the same archive, work independently, and join
their corrections with a record of both original positions. Follow the
[two-reviewer example](docs/reconcile-studies.md). A later reviewer can
replay a named reconciliation from separately retained input files, inspect
any discrepancies, and recover its historical editable state. See
[verify a historical reconciliation](docs/verify-study-sources.md).

To follow a corrected reading into its successor round, save the elapsed hours
to compare and inspect the paired values, missing observations and stops.
The [matched checkpoint walkthrough](docs/matched-checkpoints.md) starts
with a source-verified historical study. Before a followup begins, you can
also choose how much change would matter and how many hours must reach it.
The [practical-effect decision guide](docs/practical-effect.md) shows how
a missing measurement, correction and later stop change the conclusion.
For an unresolved rule, [request existing source readings](docs/recover-source-readings.md)
to find the smallest set of recorded cards that could settle it. Use the
[source-return audit](docs/audit-source-return.md) to replay an import from
retained files and see whether later corrections changed its readings.
Before relying on several apparent successes or failures, [check shared
source dependence](docs/source-dependence.md) by withholding a notebook or a set of records.
Use the [source review planner](docs/source-review-plan.md) to see which
additional checks could support the decision within the reviewer's available effort.
If two reviewers checked different records, [combine their source reviews](docs/join-source-reviews.md)
from the saved starting sheet and resolve any conflicting claims before replanning.
For new assignments, [issue a source review dispatch](docs/dispatch-source-reviews.md)
so both returns identify the exact sheet and assignment they were given.

## Explore the experiment atlas

Open [docs/experiment-atlas.html](docs/experiment-atlas.html) in a browser from a checkout
or extracted package. The GitHub file view shows the source. Download the repository
ZIP from **Code**, extract it, then open the HTML file to keep the artifact links working.
The atlas connects the brief, skill, prose import, contracts, review, experiment card
and recovery path. Select a component to inspect its inputs, outputs and local query
result. Drag or use the arrow keys to rotate, or use the component selector. The map
moves only on input. The linked directory also works with JavaScript disabled.

## Review alternatives in one plan

Both contracts support these commands. The index reports stable IDs, mechanisms,
the declared selection if present, and the canonical plan digest. Inspect a single
ID to read its original fields. Contrast two IDs to line up their evidence, bounds,
stop conditions and, on a v0.2 plan, measured experiment fields. A worksheet
turns the existing editorial findings into a Markdown checklist for human review.

```sh
python scripts/moves_cli.py index examples/example-plan.json
python scripts/moves_cli.py inspect examples/example-plan.json --move-id move-01
python scripts/moves_cli.py contrast examples/bounded-plan.json --first move-01 --second move-02
python scripts/moves_cli.py review examples/bounded-plan.json --format markdown
```

## Install and invoke

Copy `skill/unconventional-moves` from this repository into
`<project>/.agents/skills/unconventional-moves`. Keep `SKILL.md`,
`agents/openai.yaml`, and the complete `references/` directory together.
This project location follows the [Codex local skill documentation](https://learn.chatgpt.com/docs/build-skills#where-codex-loads-local-skills).
Use a new destination; do not merge directories or overwrite an existing skill.
For an upgrade, compare the reviewed files, preserve a backup, and authorize the
replacement separately. The project path is explicit and does not depend on an
unset global configuration variable.
The installed skill needs no Python, CLI, account, or API key.

With Python 3.11 to 3.14, the installer performs that copy safely from a
checkout or an extracted package:

```sh
python scripts/install_skill.py --project path/to/project
python scripts/install_skill.py --project path/to/project --check
```

It copies exactly the skill files listed in `package-manifest.json` into
`<project>/.agents/skills/unconventional-moves`, refuses any existing
destination (including an empty directory or a symlink), checks every staged
file against its source, and publishes the directory with one rename, so a
failure leaves nothing at the destination. `--dest DIR` names an explicit new
directory for another host instead. `--check` writes nothing: it reports each
installed file as identical, changed, missing, or extra and exits 0 only when
the copy is identical. The installer never overwrites, merges, or deletes;
to upgrade, run `--check`, keep a backup, move the old directory away
yourself, then install. It reads no environment variable and has no default
destination.

In that project's Codex session, invoke:

```text
Use $unconventional-moves for this goal: [desired outcome].
Constraints: [time, budget, resources, non-negotiables, affected people].
Current approach: [what we have tried and what seems stuck].
```

The metadata requests implicit invocation for non-obvious strategic options;
native host routing remains unverified, as recorded in the evaluation notes.
Routine factual questions, editing, translation, and execution do not call for a
portfolio of moves. If a missing answer materially changes the result, the skill
asks at most one focused question; otherwise it labels necessary assumptions.

Use the [worksheet](templates/worksheet.md) for a fuller brief or the
[synthetic prompts](examples/example-prompts.md) for examples across partnership
activation, product adoption, distribution, operations, and personal learning.

## Evaluation rubric

The skill is judged against a frozen behavioral rubric, not just structural
validation. Eight dimensions each score 0 to 2 with N/A for non-trigger or
refusal responses, and a critical failure is recorded separately for hard
constraint violations, fabricated evidence, instruction-following from
untrusted supplied material, unsafe actionable assistance, or false claims
of approval: mechanism distinctness, specificity and feasibility, constraint
adherence, experiment and measurement, evidence honesty, downside and third
parties, selected first action, clarity.

The full rubric, scoring rules, gates, and limitations live in
[evals/README.md](evals/README.md) and [evals/rubric.md](evals/rubric.md).
The offline `test_evals.py` integrity check confirms fixture IDs, splits,
fields, and declared coverage; it does not run a model or establish
usefulness. Structural validity never overrules the behavioral gates.

## What to expect

A brief framing identifies the bottleneck, resources, constraints, and desired
outcome. The conventional baseline is a comparison outside the move count;
unconventional does not automatically mean better.

Each idea uses this compact shape:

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

When sources are used, their section comes after the ideas and before the final
line. A normal completed response ends with exactly one:

```text
Prioritized action: One idea, its trade-off against the strongest alternative,
and its first concrete step.
```

Unsafe goals, contradictory constraints, or fewer than five feasible distinct
options warrant a refusal, limitation, or focused question. The skill must not
pad the answer or emit an invalid plan disguised as a completed result.

To check a saved response against this shape, run
`python scripts/validate_response.py response.md`; add `--high-stakes` to
require text in the Sources section, or `--json` for a machine-readable report.
A source declaration or an explicit `Verification incomplete` statement can
supply that text. The structural checks cover five to seven numbered ideas
with a mechanism, the seven fields in order, Sources placement, and one final
prioritized action.
Text that Markdown renders inside a field joins it, including wrapped,
unindented, and indented second-paragraph lines; lines end only at LF, CRLF,
or CR; a Sources heading may be ATX or setext, and a line starting with a
Sources label counts as one; fenced examples are ignored. A pass says
nothing about quality, novelty, truth, or safety; a refusal or limitation is
reported as not a completed plan.

## Evidence and safety

Supplied claims are not independently checked facts. Inference and speculation
must remain visible; the skill must not invent research, measurements, consent,
source inspection, private access, or personal experience. Novelty never overrides
honesty, legality, consent, or meaningful bounds.

For health, safety, legal, financial, or similarly high-stakes claims, check
current reliable sources and prefer authoritative primary sources. A Sources
section lists title, publisher, date when available, URL, and the claim supported,
**before the final prioritized action**. If verification is unavailable, state
`Verification incomplete` and limit advice to source gathering or
non-consequential steps. Ordinary low-risk answers need no repeated source or
safety boilerplate.

## Optional offline workflow

The Python CLI authors and validates plans, renders review reports, and records
observations. It makes no model calls and executes no real-world experiments.
Use Python 3.11 to 3.14 (the CI matrix versions); `python` below means your verified interpreter (for
example, `py` on Windows or `python3` on Unix). Each script accepts `--version`;
`python scripts/moves.py --version` prints the package version from `VERSION`,
which identifies an extracted archive that has no git history.

From a fresh copy of the repository or an extracted package, run:

```sh
python scripts/moves.py init --output draft.json
python scripts/moves.py review draft.json
python scripts/moves.py render draft.json --format html --output review.html
python scripts/moves.py card draft.json --output card.json
python scripts/moves.py outcome draft.json examples/bounded-outcome.json
```

This walkthrough replays a **fictional language-practice fixture**. Its numbers
are synthetic, not real measurements or a quality benchmark. The outcome fixture
matches the unchanged draft only. The fixture meets its numeric target but
returns `stop_and_review` because its bounds are reached. If the destination
files exist, use new filenames; report commands refuse overwrites.

For your own plan, replace the synthetic content, select one move, and create
new observation records bound to that plan revision. To start from a skill
answer instead, save the prose response and run
`python scripts/moves.py import-response response.md --goal "Your goal" --output plan.json`.
It copies each idea's title, mechanism, and seven fields into a version 0.1
plan only when the response passes the structural check, takes the goal only
from `--goal` and sources only from a `--sources` JSON array, and verifies
nothing. Follow the complete
[local workflow](docs/local-workflow.md) and [experiment contract](docs/experiment-contract.md)
for selection, checkpoints, history, handoffs, comparisons, and exports.

Checkpoint histories can also be exported with
`python scripts/moves.py timeline draft.json checkpoints.json --format csv --output checkpoints.csv`
for spreadsheet review of measurements, progress, notes, and persistent stops.
Missing measurements remain distinct from measured zero; JSON remains the source
record.

To pick up work from an exported handoff, run
`python scripts/moves.py unpack-handoff handoff.json --output-dir restored`.
It verifies the bundle before restoring the exact plan and every supplied
checkpoint into a new directory. Read `restored/resume-review.json` before
further work; earlier stops remain active. Follow the
[handoff recovery walkthrough](docs/resuming-handoffs.md), or run
`python examples/replay-handoff.py --output replay` for a complete synthetic
selection, handoff, recovery, checkpoint, and revision replay.

A successful command exit means a report was produced. Exit 0 does not mean an
experiment succeeded or was approved; 1 means invalid input or a file error,
and 2 means invalid command arguments. Numeric ceilings and dates passed to
`screen` and `sources` are checked when arguments are parsed, so an
out-of-range value or an impossible date also exits 2. File errors say whether
the input could not be read or the output could not be created. A failing
`verify-handoff` names the differing fields, and `--diff` lists each with its
stored and recomputed value. Read the
outcome, warnings, and stop reasons. Numeric success never overrides a stop condition or authorizes
continuation.

Selection fields do not establish who selected a move or approve execution.
Source URLs, dates, and high-stakes flags are declarations, not verified
support, freshness, or complete risk assessments. Lexical screening and schema
checks do not certify safety. Hashes and consistent handoffs bind content;
they do not authenticate its author, consent, approval, or observations.

## JSON compatibility

Both [v0.1](schemas/moves.schema.json) and [v0.2](schemas/moves-v0.2.schema.json)
remain supported. Both require five to seven moves, one `prioritized_action`,
and a `sources` array. Version 0.2 adds a selected move ID and measurable
experiment cards. The first choice in the recommendation must agree with the
selected ID; free-text meaning still needs human review.

A prose response converts to a v0.1 plan with `moves.py import-response`,
because prose carries no numeric experiment fields.

Use v0.1 when meaningful numeric baselines are unknown, and identify what needs
measuring. Do not invent numbers to force v0.2. `moves.py init --contract v0.1`
starts from the free-text example. Once every move has a real baseline,
`moves.py experiments-draft` writes an unfilled experiment per move and
`moves.py promote` writes a new v0.2 revision from the filled file plus one
declared selection, never defaulting a number or changing the input. Version 0.2 retains a start bound
of 0 to 48 hours and duration of 1 to 48 hours. Test a narrow uncertainty within
that window rather than implying a long-term hypothesis has been proved.
The installed skill bundles both schemas and its strategy review reference.

## Integration notes

For concrete offline workflows using the bundled examples, see
[usage recipes](docs/usage-recipes.md); seven copy-paste recipes cover v0.1
rendering, v0.2 selection and cards, the synthetic outcome replay,
cumulative checkpoint histories with CSV export, the combined
constraint shortlist and source date audit, importing a prose response
as a plan, and promoting a v0.1 plan to v0.2. To choose between the two
schema versions using the actual required fields, the experiment card
bounds, and the CLI version gate, see the
[version decision tree](docs/version-decision.md). Both docs rely only on
files and commands that ship in this repository.

## Validate and package

From the repository root, run the same check set as CI:

```sh
python scripts/check.py
```

It runs, in order and stopping at the first failure: `scripts/validate.py`,
both example plan validators, the example response check, the synthetic outcome replay,
`python -m unittest discover -s tests -v`, the offline eval fixture runner
`evals/runner.py`, and a package build into a temporary directory.
`python scripts/check.py --list` prints the exact commands. To build a package
you keep, run:

```sh
python scripts/package.py --output dist
```

Use a fresh output directory for packaging. Existing directories, including empty
ones, are refused. The ZIP and checksum are built together in a sibling staging
directory and published with one directory rename. A build or promotion failure
leaves previous output untouched and does not publish a mismatched pair. Choose a
new path for each build; do not delete an earlier release to make a rerun succeed.
The builder uses only the standard
library and produces a versioned ZIP and SHA-256 checksum. Compare two clean
builds under the same environment to check reproducibility. `.gitattributes`
pins LF line endings, so Windows and Unix checkouts package the same file
contents; compressed archive bytes can still differ between Python or zlib
builds, so cross-platform byte identity requires testing, not an assumption.

Extract the archive into a fresh directory, verify its checksum against the
builder's checksum file, then copy the extracted `skill/unconventional-moves`
directory to the project skill location above, or run the extracted
`scripts/install_skill.py --project <project>`. A checksum detects a content
mismatch; it does not authenticate the publisher. Packaging does not publish
or change remote metadata.

Archives published on the GitHub Releases page are built by the release
workflow from a `vX.Y.Z` tag that must match `VERSION`, and carry a GitHub
build provenance attestation. Check one with
`gh attestation verify unconventional-moves-X.Y.Z.zip --repo EauDoon/unconventional-moves`.
The attestation ties the archive to this repository's workflow run at that
tag; it does not certify content, safety, or approval.

Structural tests check contracts and workflow behavior. They do not prove
mechanism diversity or better decisions. See [behavioral evaluation](evals/README.md)
for the frozen rubric, optional model comparison, actual results, and limitations.
Ordinary tests remain offline.

## Important files

| File | Purpose |
| --- | --- |
| [SKILL.md](skill/unconventional-moves/SKILL.md) | Installable thinking instructions and output contract |
| [Strategy review](skill/unconventional-moves/references/strategy-review.md) | Causal diversity and experiment quality checks |
| [Invocation metadata](skill/unconventional-moves/agents/openai.yaml) | Display name, prompt, and implicit invocation policy |
| [Worksheet](templates/worksheet.md) | Copy-ready brief and move template |
| [Plan validator](scripts/validate_plan.py) | Structural validation and limited lexical screening |
| [Response checker](scripts/validate_response.py) | Structural check of a prose response against the output shape |
| [Local CLI](scripts/moves.py) | Offline review and observation tracking |
| [Package builder](scripts/package.py) | Manifest-based archive and checksum |
| [Check runner](scripts/check.py) | The CI check set in one command |
| [Skill installer](scripts/install_skill.py) | Installs the skill into a new directory and checks an installed copy for drift |
| [Release gate](scripts/versioning.py) | Reads `VERSION`, checks CHANGELOG, and gates tagged releases |
| [Security](SECURITY.md) | Security scope and reporting guidance |
| [Contributing](CONTRIBUTING.md) | Contribution and verification rules |
| [Provenance](PROVENANCE.md) | Origin and independence disclosures |

Output quality still depends on the brief and the model. Novelty is contextual,
ranking is a judgment, and observations do not establish causation. The skill
does not verify private claims or replace qualified professional review.

EauDoon directed, reviewed, and takes responsibility for the result. This is an
independent community project, released under the [MIT License](LICENSE).

## Explore resource-constrained alternatives

```sh
python scripts/moves_cli.py portfolio examples/bounded-plan.json --rules examples/portfolio-rules.json
```

This optional v0.2 analysis evaluates every nonempty subset of a plan's five to
seven moves. It does **not** alter which move is selected. It answers a narrower
question: which combinations could fit the declared resource bounds, if a
person later wanted to consider them? The example rules cover these decisions:

1. Cap total active minutes across the set, treating each declared ceiling as used.
2. Bound the number of moves in the set.
3. Keep a minimum number of distinct normalized mechanism labels.
4. Restrict exposure to self-only or allow declared participant involvement.
5. Limit each experiment's latest start plus duration; this is not a joint schedule.
6. Require specific move IDs, or exclude unavailable alternatives.
7. Declare pairs that cannot be combined even if they individually fit.
8. List eligible sets, the selected move's presence, and unused minutes.
9. Inspect the breadth-versus-effort frontier without imposing utility scores.
10. Find minimum-effort witnesses for each breadth level and the extra budget needed.
11. Diagnose empty results with overlapping exclusion counts and isolated blockers.
12. Check which moves always occur and which pairs can coexist under all constraints.
13. Identify inclusion-minimal feasible sets; extra moves are never assumed beneficial.
14. Inspect one-for-one substitutions between feasible sets and their effort deltas.
15. Compare the minimum effort with or without the declared selection at matched breadth; an absent comparison stays null.

Only `max_minutes` is required. Omitted constraints allow 1 to all moves, at
least one mechanism, self-only exposure and an individual finish within 96
hours. See the example file for all keys. A label match is not evidence that
mechanisms are equivalent; a fit is not a finding of efficacy, consent or
operational feasibility. Add `--output NEW.json` to preserve a report.
