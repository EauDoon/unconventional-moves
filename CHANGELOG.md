# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
The root `VERSION` file is the single source of the package version, and
`scripts/validate.py` checks that the newest dated release below matches it.

## [Unreleased]

### Added

- Reserve elapsed time between serial trials and specify which move must precede another on shared equipment.
- Plan extra citation reviews on specific dates and see which missed deadlines need more slots or an earlier open day.
- `AGENTS.md` tells a coding agent that changes this repository how much to test: the tests for its change while it works, then the full set once.

### Changed

- Let portfolio planners review surviving sets and their frontier before choosing a draft.
- Show how much extra effort would preserve mechanism breadth after each possible single loss.

- Make the skill answer in about 10% less time with fewer tokens, at level quality in a blind comparison. The recommended idea keeps its detail, the others are shorter, and a plan is about 1,000 words. The [record](evals/skill-efficiency-2026-12-24.md) covers all 15 rounds, including the drafts that lost.
- Move the JSON instructions from `SKILL.md` to `references/machine-readable.md`, which the skill reads only when the user asks for JSON or experiment cards.
- Tell the skill not to state details of the user's setup that they did not give, to say what to do for each result of a repeated test, and to put things right first when a test left someone out or upset them.

### Fixed

- Move Desk reads a field, heading or final action that contains a Unicode line or paragraph separator (U+2028, U+2029), as the Python checker does. It used to report a valid answer as missing that field.
- The `$id` of the v0.1 plan schema names this repository instead of an old host, in the same form as the v0.2 schema.

## [2.10.0] - 2026-12-23

### Added

- [Move Desk](https://eaudoon.github.io/unconventional-moves/) (`docs/index.html`): one
  page, usable offline, to paste an answer, compare two ideas, log a test and copy
  the result back to an assistant.
- The skill reads a returned result against the plan as written, with one next step.
- `references/lenses.md`: sixteen questions for finding a different cause.
- Install as a Claude Code plugin from this repository.
- A worked answer to a fictional cafe brief, and a blind comparison of this
  skill revision with the previous one, including the draft that lost.
- Skip unavailable review days and replan claims after a named publisher withdrawal.
- Check portfolios against first availability and find a serial order within the start windows.
- Intersect the first available start with the finish deadline and recalculate fallback pairs after declared losses.
- Choose the most complete hours to support when the full source review cannot fit.
- Preview checkpoint recovery and replay its measurement and stop history before saving.
- Show where conflicting copies change target results or later stop context.
- Compare selected experiment commitments when a revision switches moves.
- Trace added and removed supporting documents by claim across revisions.
- Project joint document losses across all claims sharing those URLs.
- Allocate daily review slots and calculate the capacity each deadline requires.
- Screen out experiments whose start windows close before you are free.
- Check which pairs can run back to back on a shared active-time budget.
- Compare fallback plans that share the fewest moves within budget.
- Find the extra time each team would need to restore a feasible portfolio.
- Find draft repairs that need both a restored move and more time.
- Preview sets of reviews, rollbacks and retirements that free time and
  a slot while retaining an unstarted trial.
- See available trial decisions and preview the capacity each review or
  rollback would release in a study round.
- Locate cross-copy timing conflicts and join overlapping checkpoint exports
  from the same run.
- Account for effort after a stop and separate the measurements available
  at that checkpoint from later evidence.
- Show time tradeoffs and minimal restoration sets after losing draft options.
- Plan partial team workloads and charge shared setup once per used group.
- Portfolio rules support group count ranges and distinct move assignments.
- Portfolio reports size disjoint alternatives and find replacement sets
  for a draft when named moves become unavailable.
- Portfolio rules can limit effort by team and count participant-facing trials.
- Portfolio rules support coverage groups and directed move dependencies.
  Draft reviews identify missed groups and unsatisfied pairs.
- Recover interior omissions from two copies of one run with
  `reconcile-history --recover-gaps`. The report traces recovered readings
  to both originals and keeps earlier stops in effect.
- Study comparisons and dossiers show which unstarted trials could still
  fit after an overrun and the minutes each retirement option would free.
- The Markdown debrief shows whether each checkpoint met, missed or lacked a
  target reading. It separates newly triggered stops from all stops in effect
  so a later success cannot obscure why the experiment stopped.
- Source calendars group earlier review deadlines by the single publisher whose loss would cause them.
- Portfolio drafts report each failed limit, missing or excluded move, incompatible pair and exposure conflict even when no alternative fits.
- Source calendars show when a claim first falls below a chosen number of current named publishers.
- Compare a draft portfolio with every closest feasible alternative, including the moves to add or remove and minutes left.
- Compare checkpoint histories by elapsed hour to find later changes after a skipped reading. The original save rules still apply.
- Limits and debriefs distinguish unused active minutes that fit before the deadline from those that cannot.
- Portfolio reports identify joint losses of moves that would eliminate all feasible alternatives.
- Study comparisons and dossiers show occupied slots, pending rollbacks
  and exact time commitments, including multiple simultaneous capacity blocks.
- Portfolio reports identify each minimal group of conflicting rules when
  increasing the time budget and deadline cannot produce a feasible set.
- When no combination fits, `portfolio` shows the smallest increases in
  deadline hours and active minutes that would let a set fit, with all
  matching move IDs. Every other rule stays fixed.
- Source review joins and collections can preview partially completed choices and resume them after restore. A joined sheet still requires every conflict to be resolved.
- `source-review-templates` recovers blank return templates from a retained study dispatch, so coordinators can keep completed reviews.
- Matched and practical-effect reports now show the first timing conflict in each trial, including observations outside the comparison schedule.
- Study comparisons and dossiers identify the first checkpoint pair that prevents advancement on timing grounds. A refused advance reports the same pair and both minute counts.
- Screen candidate experiments against a finish deadline, with the latest finish and hours of slack for each move. The report identifies the latest start that could fit and flags experiments whose duration alone exceeds the deadline.
- Repository checks verify which canonical document the link checker consults and confirm unsupported versions leave valid package inputs unchanged.
- Study checks compare independently recorded source notes and observers across restored workspaces and verify that an unsuccessful comparison prevents recovery.
- [Schedule source reviews by claim](docs/local-workflow.md#schedule-the-next-source-review) with an optional end date. The source audit lists the first day each declared statement loses all citations within the chosen age limit.
- [Compare personal checkpoint histories](docs/local-workflow.md#compare-two-copies-of-a-checkpoint-history) and save a compatible continuation to a new file. Divergent histories report the first differing checkpoint and fields.
- [Issue a review dispatch](docs/dispatch-source-reviews.md) before independent checks begin. The collector verifies the original starting sheet, assignment and both return slots before combining the edits.
- [Combine two reviewers’ source checks](docs/join-source-reviews.md) from a shared starting sheet. Preserve completed check references, review competing claims or prices, and pass the resulting v1 sheet to the existing planner.

### Changed

- The skill leads with its recommendation, defaults to five ideas, and asks for
  thresholds with no gap between success and stop.
- The portfolio study instructions moved from `SKILL.md` to
  `references/portfolio-study.md`, so an ordinary request no longer loads them.
- The release workflow adds its files to a release created on the GitHub releases page.
- `scripts/check.py` runs the test files in parallel. A test file that collects
  no tests now fails the run. Use `--jobs 1` for one process.

### Fixed

- `validate_response.py` and `import-response` keep an indented code block with
  its field. Before, the exact words of a message in a code block were dropped
  without a warning.
- Source review collection reports both edit numbers and the repeated
  field for duplicates. It distinguishes an unknown group from an invalid field.
- Source review collection identifies the left or right return when JSON
  parsing fails and retains the parser's line and column.
- Source review collection now distinguishes a changed reviewer label from
  a return for the other slot and a format mismatch from a different dispatch.
- Source review joins identify which input sheet failed and give the original entry number for a malformed row.
- When pending choices prevent a joined sheet from being written, both review commands report the count and first pending template position on standard error.
- Review joins and collections now locate omitted choices in the original template and identify extra duplicate rows in the saved draft.
- Source review joins and collections identify an invalid choice by its position in the saved file. Duplicate choices also identify the first occurrence.
- Source review collection identifies the return and edit number to correct when an edit is invalid.
- New review dispatches treat canonically equivalent Unicode spellings as the same reviewer label.
- Reviewers combining source sheets or collecting dispatched returns can see trial timing conflicts before and after resolving claims.
- Source stress and review plans show each trial's first timing conflict even when checked sources already support the result.
- Source request receipts and return audits show the first conflicting time interval in each trial, including when a recovered measurement meets the threshold.
- New advance decisions check the entire trial for impossible time intervals, including after a restore or a measurement correction. Existing reviews remain readable.
- Study observations reject increases in active minutes that exceed the interval since the last reading. Existing archives still restore and identical retries leave the study unchanged.
- History reconciliation shows cumulative decisions and stop reasons on both sides, including stops recorded after the first.
- History reconciliation now names the unreadable or incomplete input and locates JSON syntax errors by line and column.
- Timeline validation errors identify the failing checkpoint. History comparisons also identify which input to inspect.
- Reviewing a timeline computes the plan digest once per history. Restoring a long handoff still checks each checkpoint against its recorded plan and move.
- Source audits group canonically equivalent Unicode spellings of the same declared publisher, including accented names copied from different systems.

## [2.9.0] - 2026-12-01

### Added

- Prepare a review sheet for the source groups behind an effect decision. Record availability, completed checks with references and estimated additional effort.
- The [source review planner](docs/source-review-plan.md) proposes sufficient checks, charges shared groups once and tests the effort budget. Reports distinguish checked evidence from prospective work, and a proven optimum from a bounded feasible proposal.

## [2.8.0] - 2026-12-01

### Added

- Group original evidence sources and latest amendment references by their shared origin. The [source-dependence review](docs/source-dependence.md) reassesses the same effect rule with each group withheld alone and with reviewer-selected groups withheld together.
- The report identifies the affected hours, retains blocking conditions and explains which source checks matter to a conclusion. The reviewer can replay the same map against a clean restore of the same study state.

## [2.7.0] - 2026-12-01

### Added

- Replay a source return from its pre-import archive, original packet and return bytes, saved CLI receipt and rule inputs. The [historical audit](docs/audit-source-return.md) traces retained, superseded and numerically restored readings and compares the rule before import, at import and now.
- Archive and workspace formats stay compatible. Existing version 2.6.0 return receipts work directly. A mismatch exits nonzero with a reviewable discrepancy report.

## [2.6.0] - 2026-12-01

### Added

- For an unresolved practical-effect rule, find existing source cells that could settle it and the minimum number needed for either conclusion. The reader's packet omits decision thresholds and observed values. Unrecoverable hours stay in the original sensitivity bound.
- Import a nonempty subset of sourced readings as one transaction with original values, references and adjudication history retained. The [source-return walkthrough](docs/recover-source-readings.md) uses the archive from the practical-effect example. Existing workspaces and portable archives keep their formats.

## [2.5.0] - 2026-12-01

### Added

- Save the minimum worthwhile change and required number of matched hours against an unopened followup baseline. The practical-effect report bounds the qualifying count across every scheduled hour, preserves correction evidence and blocks conclusions after stops, incompatible conditions or pending adjudication. A [synthetic worked example](docs/practical-effect.md) moves from an unresolved result through a corrected measurement to a stop.
- Existing 2.4.0 comparison plans and study archives can be reused without migration. The new report checks the retained baseline, schedule and rule receipts.

## [2.4.0] - 2026-11-30

### Added

- Save a schedule for one move in adjacent rounds and compare corrected readings at exact elapsed hours. Reports retain the raw evidence, gaps, ties, stops, incompatible declarations and observations outside the schedule. The [worked comparison](docs/matched-checkpoints.md) starts from an independently checked historical reconciliation.

### Fixed

- Study observation intake and portable imports now reject decimal literals that would silently change when stored. This prevents two distinct reported times from becoming a false checkpoint match. Corrections and study plan intake apply the same numerical contract. Existing canonical archives remain readable.

## [2.3.0] - 2026-11-30

### Added

- Verify a historical reconciliation against three independently retained archives, their byte digests, and the original reviewer decision for conflicts. A mismatch emits a bounded report identifying the differing fields. Successful verification can reconstruct a fresh editable database at the historical revision while retaining later work in the original study.
- The reconciliation receipt now prints input receipts and the independent decision file's SHA-256. The installed skill and [source verification guide](docs/verify-study-sources.md) cover source collection, replay, discrepancies and recovery. Existing database and archive formats are supported.

## [2.2.0] - 2026-11-30

### Added

- Fork a common archive into two named review copies, preview independent measurement corrections, and reconcile them into a fresh workspace. Decisions bind the exact proposal. The result keeps both review histories, original evidence and the rationale for disputed values.
- Version 2 lineage archives and databases preserve fork origins and reconciliation receipts. Ordinary workspaces retain their original format. The installed skill and [two-reviewer walkthrough](docs/reconcile-studies.md) explain how to collect evidence, resolve a conflict and continue after restoration.

### Fixed

- A restored study could reach SQLite's final valid integer revision and then fail to export. The final revision now remains readable and portable. A subsequent write fails atomically.

## [2.1.0] - 2026-11-30

### Added

- Export a consistent editable study snapshot and its SHA-256 receipt. Restore checks the digest, validates plan and trial history, and atomically publishes a new SQLite workspace at the original revision.
- Append sourced corrections to checkpoint values, retain the original decisions, and adjudicate affected reviews before starting or advancing dependent trials. The installed skill includes both recovery and correction guidance. See [portable studies](docs/portable-studies.md).

### Fixed

- Sum decimal active minutes exactly when admitting a trial. The comparison includes the exact decimal total alongside its existing numeric value.

## [2.0.0] - 2026-11-30

### Added

- `moves_cli.py study` manages multi-move portfolio studies. A workspace preserves plan snapshots, preregistered round designs, capacity reservations, controlled trial starts, sourced checkpoints, stop and rollback records, and human decisions. Reviewed rounds can seed successor designs with a new plan revision. Export a dossier to review constraints, evidence, decisions and lineage together.
- The installed skill can draft preregistration and evidence records for a multi-round follow-up. It identifies the optional CLI for durable storage. Native host routing and behavioral evaluation of the added instructions have not been run.
- The [portfolio study guide](docs/portfolio-study.md) includes a reproducible two-trial example and migration from older plan contracts. The plan and handoff formats keep their existing versions.

- List move IDs and mechanisms with `index`, read a single declared move with `inspect`, and compare two moves in the same plan with `contrast`. Both plan versions are supported. Version 0.2 comparisons include declared experiment fields.
- Use `review --format markdown` to export the editorial findings and human review prompts as a worksheet.
- Explore the offline experiment atlas in the checkout or extracted package. Its 3D map and linked directory trace artifacts from the brief to a verified handoff.

### Changed

- The README opens with a quick start: who the skill is for, the two installer commands, the invocation prompt, and the worked response. It states that the parent of a `--dest` directory must already exist.
- The experiment atlas shows the component picker above the map, direction markers on connections, and the selected component’s incoming and outgoing links separately.

### Fixed

- The version-aware CLI now shows command help even if the supplied plan uses a different contract.
- `validate_response.py` and `moves.py import-response` reject a named pipe or other non-regular response file with `FAIL response must be a regular file` instead of waiting for a writer. JSON inputs already behaved this way. A response piped into `/dev/stdin` is refused in the same way; save it to a file first.

- Next installer patch: `--check` identifies extra and wrong-size files without reading their contents, streams matching-size comparisons, and refuses to certify a tree it cannot enumerate. Release gate: check a modified installation with missing, extra, truncated and same-length edited files on both supported operating systems. The report format and installed skill stay unchanged.

- Reject an empty Sources section in high-stakes prose validation and import. A source declaration or an explicit verification limitation supplies the required text.
- Keep complete-plan SHA-256 digests in revision comparisons after experiment or review-field changes; local changed values no longer replace the plan inputs while classifying review triggers.
- Reject non-regular JSON input files without waiting for a named-pipe writer. Keep byte limits and descriptor-based checks on ordinary files.

## [0.4.0] - 2026-10-30

### Added

- Add `scripts/validate_response.py`, a structural checker for the skill's prose output. It checks five to seven `### Idea N: Title (mechanism)` blocks numbered from 1, the seven labeled fields in order with visible text, a Sources section after the ideas and before the end, and exactly one closing prioritized action paragraph with nothing after it. A Sources section is an ATX or setext heading of any level titled Sources, or a line that starts with a bold or plain Sources label, so a `**Sources:** ...` line attached to the final paragraph is reported as Sources after it instead of being read as part of the action. Every line Markdown renders inside a bullet joins its field, including unindented continuation lines and indented paragraphs after a blank line, and wrapped priority lines join that paragraph. Lines end only at LF, CRLF, or CR, so U+2028 and similar characters cannot split text out of a field. Fenced code is ignored, and a fence closes only on a run of its own character at least as long as the opening one. Matching takes time linear in the line length, so a long run of spaces cannot stall the check within the 1 MB bound, and the same lexical screen as the plan validator covers the action, test, signal, stop, and priority text. `--high-stakes` also requires Sources, `--json` prints a machine report, and a refusal or limitation is reported as not a completed plan. Exit 0 means a valid shape, 1 an invalid or unreadable file, 2 bad arguments. Until now only JSON output had a deterministic check, so a prose answer with Sources after the final action, the defect class fixed in 0.3.0, went unnoticed. All 12 revised completed responses in the recorded probe pass, and the two baseline responses with that defect fail on it. `examples/example-response.md` is the prose form of `examples/example-plan.json`, and `scripts/check.py` now runs eight checks, including this one on that example.
- Add `moves.py import-response RESPONSE.md --goal TEXT --output PLAN.json [--high-stakes] [--sources SOURCES.json]`, which transcribes a structurally valid prose response into a new version 0.1 plan: Idea N becomes `move-NN`, the heading gives the title and mechanism, the seven labeled fields map to the plan fields, and the final paragraph becomes `prioritized_action`. The skill answers in prose, but every offline command needs JSON and `init` only copies a synthetic example, so tracking a real answer meant hand-copying 35 to 63 values. The command refuses (exit 1, no file) a response that fails the structural check, takes the goal only from `--goal`, never parses prose citations (a response with a Sources section needs at least one declared record in `--sources`, so an empty array is refused), validates the result as an ordinary plan, and never overwrites. The help text says the plan is a transcription and nothing in it is verified. Importing `examples/example-response.md` reproduces `examples/example-plan.json` byte for byte, all 12 revised completed recorded responses import into valid plans, and a sixth usage recipe chains the checker, the import, `review`, and `render`.
- Add `moves.py init --contract {v0.1,v0.2}`, `experiments-draft`, and `promote`, so the CLI covers both ends of the documented path from v0.1 (unknown baselines) to v0.2 (measured experiments). `init --contract v0.1` copies `examples/example-plan.json`; without the flag `init` writes exactly what it wrote before. `experiments-draft PLAN --output FILE` writes an unfilled experiment for every move with no number defaulted, so an unfilled draft fails. `promote PLAN --experiments FILE --move-id ID --reason TEXT --first-step TEXT --output OUT` requires a v0.1 plan and exactly one experiment per move ID, checks each with the v0.2 experiment rules, and writes a new v0.2 revision with the experiments copied exactly, the selected move set, and the prioritized action written as `select` writes it. The input is never modified and an existing output is never overwritten. Both commands refuse a v0.2 input, and `moves_cli.py` refuses it earlier through a new `V01_REQUIRED_COMMANDS` gate. Until now users hand-edited ten experiment fields into every move. `examples/promote-experiments.json` reuses the fictional experiments of `examples/bounded-plan.json`, and a seventh usage recipe promotes the plan imported in the sixth.
- Add `verify-handoff --diff`. On a mismatch it writes `consistent: false`, every differing path (such as `outcome_review.measurement.progress_fraction` or `timeline_review.checkpoints[0].review.reasons[0]`) with its change (`changed`, `missing`, or `unexpected`), the stored and recomputed values, and the advice to rebuild with `handoff` rather than edit records, then exits 1. When the plan digest does not match, the paths are `plan_sha256` and every card and review path recomputed from the stored plan; observations are not recomputed against an edited plan, because each record is bound to the digest it was written against. A consistent bundle prints the same report as before. Values are compared with the same JSON serialization as the whole-bundle check, so `1` and `1.0` differ and the list is never empty for a failing bundle.
- Add a corpus of handoffs written by the 0.3.0 release code in `tests/fixtures/v0.3.0/`: a plan-only and an observation `handoff-v0.1` (with a 34-digit progress string), the replay `handoff-v0.2`, a `handoff-v0.2` covering 0.3.0's widened precision (a baseline of 1e30 with an observed 2e-5, elapsed hours 0.2 then 0.3, unconfirmed consent), and a `record`-built history with its plan. Each was generated from an export of tag `v0.3.0` and checked with its own `verify-handoff`; the README records the commands and `SHA256SUMS` the digests. `tests/test_compat.py` verifies and restores every handoff, extends the history with `record`, and checks the digests, so a later change to a derived string can no longer silently reject bundles users exported with 0.3.0, as a decimal precision change once did. CONTRIBUTING's release steps say to add a new corpus when a release changes a derived string and never to edit an older one.
- Add `scripts/install_skill.py (--project DIR | --dest DIR) [--check] [--json]`. Installing the skill was a manual copy with safety rules (a new destination, no merge or overwrite, `SKILL.md`, `agents/openai.yaml`, and all of `references/` together) that nothing performed or checked. The installer copies exactly the skill files listed in `package-manifest.json` into `DIR/.agents/skills/unconventional-moves` or an explicit `--dest`, refuses any existing destination including an empty directory or a symlink (and names a file standing where `.agents` or `.agents/skills` should be), checks every staged file against its source, re-checks the destination, and publishes with one directory rename, so a failure leaves nothing behind. `--check` writes nothing and reports each installed file as identical, changed, missing, or extra, exiting 0 only for an identical copy. It has no default destination, reads no environment variable, never overwrites, merges, or deletes, and works from a checkout or an extracted package. README documents the upgrade path (check, back up, move the old copy yourself, install) and SECURITY.md what it writes, including the hidden staging directory a hard crash can leave.

### Changed

- Name what failed when a handoff does not verify. `verify-handoff` and `unpack-handoff` used to give one generic message for any recomputed difference, and a bundle whose plan was edited after export got an observation message pointing to `observation-draft`. They now report, in order, the unchanged structure and plan messages, `handoff plan_sha256 does not match the plan; the plan or its stored digest was changed after the bundle was written` followed by `plan_sha256` and each card and review path that differs when recomputed from the stored plan (the message does not claim which of the two was edited), `handoff observation is invalid: ...` (or `observations are invalid` for a timeline), and for a derived difference the existing message followed by up to five differing paths and `and N more`. Exit codes, the success report, and both handoff formats are unchanged, and `unpack-handoff` still creates no directory on failure.

### Fixed

- Report a checked file that is not UTF-8 as a failure instead of raising `UnicodeDecodeError`. `scripts/validate.py` decoded `SKILL.md`, `README.md`, `agents/openai.yaml`, `schemas/moves.schema.json`, and `examples/adversarial-fixtures.json` without an encoding guard, so a single non-UTF-8 byte ended the repository gate with a Python traceback instead of a diagnostic. The Markdown link check already reported this condition; the remaining read paths report it the same way and the run continues, so every other check still runs and reports.
- Report repository JSON of an unexpected shape as a failure instead of raising. `scripts/validate.py` assumed the shapes of `schemas/moves.schema.json` and `examples/adversarial-fixtures.json`, so valid JSON such as an array-form `items` or a non-array `required` in the schema, a fixture case that is not an object, or a fixture ID that is not a string ended the repository gate with an `AttributeError` or `TypeError` traceback. These now fail the existing schema checks or a new `adversarial fixtures are objects with string IDs` check, and the run continues.
- Report an eval fixture tag that is a list or an object as a case failure. `evals/runner.py` checked tag uniqueness with `set()` before checking tag types, so such a tag raised `TypeError` and stopped the runner with a traceback instead of printing `FAIL` for that case.
- Point the release links at the end of this changelog at commits that exist. The `v0.1.0` and `v0.2.0` tags were never created, so the 0.1.0, 0.2.0, and 0.3.0 links returned 404. They now name the 0.1.0 release commit and the merge that first set `VERSION` to 0.2.0.

## [0.3.0] - 2026-10-09

This is the first release since 0.2.0. Archives built from `main` between 2026-09-09 and this release were named 0.2.0 but contained later changes. A `0.3.0` heading added to this file earlier was never released; its entries are part of this release.

### Added

- Add a tag-triggered release workflow. For a `vX.Y.Z` tag it checks that the tag matches `VERSION` and a dated CHANGELOG section (`scripts/versioning.py --check-tag`), reruns the check set, builds the archive and checksum, records a GitHub build provenance attestation for the archive, and publishes a GitHub Release whose notes are that CHANGELOG section (`--notes`). CONTRIBUTING documents the release steps, and tests keep workflow expressions out of run scripts.
- Add `--version` to `moves.py`, `moves_cli.py`, `validate_plan.py`, `validate.py`, `package.py`, and `check.py`. It prints `unconventional-moves X.Y.Z` from the root `VERSION` file, including from an extracted archive, and exits 1 with a clear message when `VERSION` is invalid.
- Add `scripts/check.py`, which runs the CI check set in order (repository validation, both example plan validators, the outcome replay, the unit tests, the eval fixture runner, and a package build into a temporary directory) and stops at the first failure. CI now runs this one script, and README, CONTRIBUTING, and the eval README point to it; `--list` prints the commands.
- Check in `scripts/validate.py` that this changelog keeps `[Unreleased]` first, lists dated releases from newest to oldest, and names `VERSION` as the newest release.
- Add `unpack-handoff` to verify a handoff before restoring its exact plan and complete supplied checkpoint history into a new directory, with persistent stop decisions and pending human review.
- Include a runnable synthetic recovery and revision walkthrough, clean extracted-package coverage, and the documented version-aware CLI shim in the package.
- Export checkpoint histories as spreadsheet-safe CSV with measurements, exact progress strings, original notes, and persistent stop decisions.
- Add a frozen behavioral rubric and 20 synthetic cases, separating offline fixture checks from optional model review.
- Record validated cumulative histories without replacing earlier files.
- Review exact checkpoint intervals, effort, missing measurements, target regressions, and remaining bounds.
- Filter declared start and duration windows and identify repeated source support.
- Export spreadsheet-safe portfolio tables, whole-history handoffs, and inert Markdown debriefs.

### Changed

- Align the pull request template with CONTRIBUTING: drop the issue-form front matter that appeared as literal text in new pull requests, and replace a checklist that forbade CHANGELOG and CI edits with the actual contribution checks. Bug reports now ask for `--version` output, Python version, the exact command, and its exit code, and a security contact link points to the security policy.
- Run CI on Python 3.11, 3.12, 3.13, and 3.14 on Ubuntu and Windows with Node 24 releases of `actions/checkout` and `actions/setup-python` pinned to full commit SHAs, checkout credentials not persisted, `fail-fast` off, a 20 minute timeout, and superseded pull request runs cancelled. Pushes run CI only on `main`, so a pull request branch is no longer checked twice. Dependabot proposes weekly grouped action updates, and a test requires every workflow action to be pinned to a full commit SHA with a version comment.
- Check `screen` ceilings, `sources --max-age-days`, and `sources --as-of` when arguments are parsed, so an out-of-range number, a non-ASCII digit, or an impossible date exits 2 as the documented exit-code contract says, instead of 1 after reading the plan. File errors now say whether the input could not be read or the output could not be created.
- Pin LF line endings in `.gitattributes`, so a Windows checkout with Git's default `autocrlf` packages the same file contents as a Unix checkout, and test that every packaged file is LF and every tracked file is either packaged or deliberately repository-only.
- Ship the eval runner and its per-case fixtures in the package so the documented fixture check can run from an extracted archive.
- Align revision diffs with digest representations and flag changed mechanisms, causal explanations, and tests for review.
- Strengthen causal diversity, contextual framing, experiment measurement, and one defensible first action without expanding the plan contracts.
- Resolve Sources ordering and distinguish declared selection from human approval.
- Configure CI for Python 3.11 and 3.12 on Windows and Ubuntu.
- Preserve pending human authority, persistent stop reasons, and unsigned evidence limits.

### Fixed

- Correct the documentation: the version decision tree no longer credits the JSON Schemas with rules only `scripts/validate_plan.py` enforces (an existing selected move, unique IDs, a source for high-stakes plans, case-insensitive URL schemes); the usage recipes say they call `moves.py` directly; Recipe 4 now shows the synthetic observation values and creates its second observation, so it runs; and two misfiled local workflow sections are moved under the right headings. `tests/test_docs.py` executes every usage recipe and the README offline workflow.
- Limit the repository check's dash, safety, and link scans to project files, skipping version control, build output, tool caches, and any directory holding a `pyvenv.cfg`, so an in-repo virtual environment no longer fails the check; a Markdown file that is not UTF-8 is now reported as a failure instead of raising `UnicodeDecodeError`.
- Report `move_order_changed` in `compare` only when moves kept in both revisions change their relative order, instead of whenever a move is added or removed.
- Group a bare-host source URL such as `https://example.test` with the same URL ending in `/` in the source audit.
- Keep progress, checkpoint interval, and remaining bound arithmetic exact across operand magnitudes. Each calculation keeps the precision 0.2.0 used unless that precision rounds a difference, so derived strings stay identical to earlier output for ordinary inputs, and `verify-handoff` and `unpack-handoff` still accept bundles written by 0.2.0. Where 0.2.0 rounded a difference, or displayed a progress fraction of 1 for a value that is not the target, precision widens to the combined magnitude range of the operands: a baseline of 1e30 with an observed 2e-5 no longer displays 1 for a missed target, and an interval overrun of 6e-299 minutes is rejected instead of rounded away. A bundle that carries one of those rounded strings now fails `verify-handoff`; regenerate it with `handoff` from its source plan and observations instead of editing any record.
- Write UTF-8 standard output from `validate_plan.py`, `validate.py`, and the eval runner, so a valid plan under a path the console encoding cannot represent passes instead of exiting 1 with `UnicodeEncodeError`.
- Reject control and format characters in repository link paths before resolving them, so the link check fails closed on every Python version instead of relying on `Path.resolve()` raising for NUL, which Python 3.13 and 3.14 on Windows no longer do.
- Return exit code 2 when the eval rubric file is missing, instead of raising FileNotFoundError.
- Reject NaN, Infinity, and non-finite numbers in eval fixtures instead of accepting Python's non-JSON constants.
- Report a non-object eval fixture as a case failure instead of crashing while formatting the error.
- Reject duplicate keys in repository JSON checked by the validator, instead of keeping the last value.
- Group declared publisher names that differ only by format characters such as a zero-width space, so repeated support is not hidden.
- Flag an added or removed experiment object in revision review triggers, matching the other measurement changes.
- Compute progress and change from baseline with enough decimal precision to represent the parsed numbers, so a huge gap cannot round to a fraction of 1.
- Reject plural forms of the screened actions, including laws, consents, scopes, and safeties, without flagging consenting participants or stealth.
- Reject required plan, outcome, and selection text that contains only whitespace or invisible format characters.
- Reject source URLs that contain control or format characters, including C1 controls, zero-width spaces, and bidi overrides.
- Check `file://` links that include a host against the repository boundary. A host no longer makes that URL look external.
- Reject duplicate keys in eval case files and the declared suite instead of silently keeping the last value.
- Remove a partially written report when output creation fails, so a retry is not blocked by the incomplete file.
- Group repeated source citations that differ only by a default port, an empty port, or IPv6 host case.
- Recognize the plural evidence labels `facts` and `sources` in review, matching the worksheet vocabulary and the other label stems.
- Return exit code 2 from the eval runner when the suite shape is wrong and no individual case failed, matching the runner contract.
- Fail the repository link check when a destination contains an encoded null, instead of crashing with ValueError.
- Apply the version gate to the first positional plan path, so flags placed before the plan still refuse a v0.1 plan on v0.2-only commands.
- Parse plan files at the version gate with the same bounded reader as the CLI, so deep nesting and non-finite numbers fail cleanly instead of raising RecursionError.
- Refuse a version 0.1 plan at the version gate for every command that reads the selected move, instead of failing later with a generic workflow message.
- Reject explicitly supplied null observations instead of silently exporting plan-only handoffs.
- Recognize narrow prevention language without globally exempting negated text; reject malformed Unicode, nesting, and numeric overflow.
- Align decimal target validation and outcome comparison; avoid empty reports on encoding failure.
- Reject ambiguous package paths and symlink ancestors; include rerunnable tests and verify deterministic same-environment builds.

## [0.2.0] - 2026-09-09

### Added

- Add compatible bounded experiment plans with an explicit selected move.
- Add local authoring, review, Markdown rendering, experiment cards, outcome review, and revision comparison.
- Keep stop conditions and human source, consent, and authority review explicit.
- Bundle schemas inside the installable skill and verify extracted-package workflows.
- Bound JSON reads and support machine-readable validation diagnostics.

## [0.1.0] - 2026-08-03

### Added

- Added deterministic five to seven move contract validation.
- Added required success signals, stop conditions, and exactly one prioritized action.
- Added a human non-obviousness rubric and adversarial behavioral fixtures.
- Added high-stakes Sources guidance, JSON schema mode, and a copy-ready worksheet.
- Added deterministic packaging, checksums, CI, and installation guidance.

[Unreleased]: https://github.com/EauDoon/unconventional-moves/compare/v2.10.0...main
[2.10.0]: https://github.com/EauDoon/unconventional-moves/compare/v0.4.0...v2.10.0
[0.4.0]: https://github.com/EauDoon/unconventional-moves/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/EauDoon/unconventional-moves/compare/338c0105f77f7f07cd253c207156f8cce938695d...v0.3.0
[0.2.0]: https://github.com/EauDoon/unconventional-moves/compare/9af00c18fb6dd4cf30f06dd80f8725d10518c87b...338c0105f77f7f07cd253c207156f8cce938695d
[0.1.0]: https://github.com/EauDoon/unconventional-moves/tree/9af00c18fb6dd4cf30f06dd80f8725d10518c87b
