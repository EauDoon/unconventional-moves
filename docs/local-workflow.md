# Local plan workflow

Use Python 3.11 to 3.14. These are the CI matrix versions; newer Python versions are unverified. All commands use the standard library and make no network requests. From the repository or extracted package root:

Successful `moves.py` and `moves_cli.py` output uses UTF-8 with LF newlines,
including redirected stdout, independently of the process locale or
`PYTHONIOENCODING`. Decode captured output as UTF-8. Explicit file exports also
use UTF-8 and preserve Unicode. Rendering, validation, and review without an
output argument do not create report files; use `python -B` to suppress Python's
import caches as well. This encoding guarantee concerns successful
report output; it does not authenticate the input or execute an experiment.
`validate_plan.py`, `validate.py`, and `evals/runner.py` write their PASS and
FAIL lines to standard output with the same UTF-8 and LF encoding, so a path
or file name the console cannot represent is reported instead of raising
`UnicodeEncodeError`.

```sh
python scripts/moves.py init --output draft.json
python scripts/validate_plan.py draft.json --json
```

The initial draft is a complete synthetic language-practice example. `init` copies the version 0.2 bounded example by default; `init --contract v0.1 --output draft.json` copies the free-text version 0.1 example instead. Replace its goal, all five moves, assumptions, and numeric bounds before treating it as your plan. The tool copies an example; it does not generate personalized strategy. Output creation refuses to overwrite an existing file. The same commands work as `python -m scripts.moves` from the repository root.

Version 0.1 remains supported. See the [experiment contract](experiment-contract.md) for the additive version 0.2 fields.

## Import a skill response

The skill answers in prose by default. To track a real answer instead of the synthetic example, save the response as UTF-8 Markdown and transcribe it:

```sh
python scripts/validate_response.py response.md
python scripts/moves.py import-response response.md --goal "Your goal in your words" --output plan.json
```

`import-response` first applies the structural response check and refuses (exit 1, no file) unless the response is a valid completed plan: a refusal, a limitation, Sources after the final action, or a missing field is reported instead of imported. Idea N becomes move ID `move-NN`; the heading text before the parenthesis is the title and the parenthesis is the mechanism; the seven labeled fields map to `concrete_move`, `why_overlooked`, `test_48h`, `success_signal`, `stop_condition`, `evidence_status`, and `bounds`; the final paragraph becomes `prioritized_action`. A field keeps every line Markdown renders inside its bullet: wrapped lines, unindented continuation lines, and indented paragraphs after a blank line. Lines end only at LF, CRLF, or CR, so a character such as U+2028 stays inside its field. Runs of whitespace become single spaces and text is otherwise copied verbatim. Extra labeled bullets are not imported.

The goal comes only from `--goal`, never from the framing. Sources are never parsed from prose: a response with a Sources section (a heading titled Sources, or a line that starts with a Sources label, even one attached to the final paragraph) needs `--sources sources.json`, a JSON array of at least one declared source record with `title`, `url`, and `supports`. `--high-stakes` marks the plan high stakes, which requires text in the response's Sources section and at least one declared record. The result is an ordinary v0.1 plan that must pass the plan validator, and it is written only to a new file. It is a transcription for review: no claim, source, or bound in it is verified. Use `review`, `render`, and `sources` on it, or add measured experiments and promote it to v0.2 once you have real baselines.

## Promote a v0.1 plan to v0.2

Version 0.2 adds a measurable experiment to every move and one declared selection. Move a version 0.1 plan there only once every move has a real baseline:

```sh
python scripts/moves.py experiments-draft plan.json --output experiments.json
python scripts/moves.py promote plan.json --experiments experiments.json --move-id move-01 --reason "Why this move first" --first-step "The first concrete step" --output promoted.json
python scripts/moves.py compare plan.json promoted.json --output promotion-changes.json
```

`experiments-draft` writes an object keyed by every move ID, each with the ten experiment fields: empty text, and `null` for every number, direction, and exposure. Nothing is defaulted, so an unfilled draft fails `promote` with the exact field to complete. `promote` requires a version 0.1 plan and an experiments object with exactly the plan's move IDs; each experiment is checked with the same rules as a version 0.2 plan (a target that improves on its baseline in the stated direction, start within 0 to 48 hours, duration 1 to 48 hours, active minutes within the duration, and a declared exposure). The output is a new version 0.2 revision with each experiment copied exactly, `selected_move_id` set, and `prioritized_action` written as `select` writes it. Every other field is preserved, the input is never modified, and an existing output is never overwritten. Both commands refuse a version 0.2 input. If any baseline is unknown, stay in version 0.1 and record what needs measuring. Run `compare` afterwards: the contract version, selection, and each new experiment are flagged for review. Promotion records no approval and starts nothing.

## Review the portfolio

```sh
python scripts/moves.py review draft.json --output review.json
```

Review reports flag exact repeated mechanisms, actions, and tests after case and whitespace normalization, plus unclear evidence labels. No finding means only that these narrow checks found nothing. The report always leaves human review incomplete and includes concrete review questions. It never ranks by an invented numeric quality score. High-stakes sources require human verification even when structurally valid.

## Read or share a review copy

```sh
python scripts/moves.py render draft.json --output draft.md
```

The renderer includes all moves, bounds, evidence, sources, and exactly one prioritized action at the end. Sources precede that final recommendation. Version 0.2 reports show the declared selected ID alongside the free-text recommendation; reconciling their meaning remains a human check. Existing free-text plans are not invalidated by an unreliable string-matching heuristic. User-supplied Markdown and HTML are escaped and line breaks inside values become spaces. It does not follow source URLs, embed remote content, or publish the report. Keep the JSON as the editable source.

## Prepare the selected experiment

```sh
python scripts/moves.py card draft.json --output card.json
```

Version 0.2 cards copy the single selected move, its metric, time bounds, success signal, stop condition, and rollback. They always start in `human_review_required`. A canonical SHA-256 of the plan binds later observations to that exact revision. This is a consistency check, not proof of authorship or an immutable record. Review consent, authority, sources, and actual baseline before starting any test yourself.

## Review reported observations

```sh
python scripts/moves.py outcome draft.json observation.json --output outcome-review.json
```

Use the [outcome schema](../schemas/outcome.schema.json). Copy `plan_sha256` and `move_id` from the card, report elapsed hours, active minutes, observed metric value (or `null` when unavailable), whether the stop condition triggered, actual consent status, and honest notes. Never invent a measurement to complete a field.

The result separately reports whether the declared numeric target was met. A triggered stop, reached time bound, or missing required consent produces `stop_and_review` even if the target was met. Otherwise the result is `review_observation`, never automatic continuation. Numeric target attainment does not prove causation or satisfy every qualitative success signal. Changed plan revisions and selected moves are rejected. High-stakes source review remains required.

## Offline browser report

Open a portable offline report in a browser:

```sh
python scripts/moves.py render draft.json --format html --output review.html
```

The self-contained report has keyboard-accessible approach links, the selected move label, complete declared experiment bounds, and a print layout. It works at mobile widths and contains no scripts, remote resources, external links, account controls, or execution actions. Authored text is escaped; the browser content policy blocks remote loads and scripts. Sources remain plain declared text for human review. Markdown remains the default format.

## Portable handoff

Create and check a self-contained reviewer handoff:

```sh
python scripts/moves.py handoff draft.json --observation observation.json --output handoff.json
python scripts/moves.py verify-handoff handoff.json
```

Omit `--observation` for a plan-only handoff. The bundle contains the full plan, its digest, review/card, and optional raw observation plus recomputed outcome review. Verification validates the plan and observation and recomputes every derived field. A failure says which part failed: the structure, the plan, a plan or stored digest edited after export (`plan_sha256` does not match), an invalid observation, or a recomputed field, naming up to five differing paths. `verify-handoff --diff` writes every differing path with the stored and recomputed values as JSON and exits 1; for a digest mismatch that is `plan_sha256` plus the card and review paths recomputed from the stored plan, since observations stay bound to their original digest. A consistent bundle's report is unchanged. See [resuming handoffs](resuming-handoffs.md#when-verification-fails). It detects accidental or partial tampering, not authorship or an attacker who rewrites a consistent unsigned bundle. All human checks remain pending. The actual formatted bundle must fit the same 1 MB JSON input bound, allowing a write/read roundtrip. Output files are never overwritten.

An explicitly supplied observation must be a completed outcome object. A file
containing `null` is rejected before creating output; it cannot silently turn a
requested observation handoff into a plan-only handoff. Existing plan-only bundles
retain their `null` observation and remain supported by `verify-handoff`.

Use `handoff draft.json --timeline checkpoints.json --output history-handoff.json` to include the entire supplied cumulative history in a version 0.2 handoff. `--timeline` and `--observation` are mutually exclusive. `verify-handoff` accepts both versions and recomputes the timeline review plus an observation digest that covers notes as well as numbers. Earlier stops cannot be hidden by only exporting the latest derived review. The tool cannot detect omitted historical records or a fully rewritten consistent unsigned bundle, so reviewers must still establish completeness themselves.

Recover the editable source records with
`python scripts/moves.py unpack-handoff history-handoff.json --output-dir restored`.
The new directory contains the verified source handoff, unchanged parsed plan,
all supplied checkpoints, a recomputed `resume-review.json`, and a README.
The directory must not already exist, and its parent must exist. Invalid inputs
produce no directory. Existing files, directories, and destination symlinks are
refused. Recovering records never clears a stop or approves a test. See
[resuming handoffs](resuming-handoffs.md) for both handoff versions, empty
histories, cumulative record commands, revision separation, and a runnable
synthetic walkthrough.

## Printable card

Export a focused printable card with all declared experiment bounds, rollback, stop condition, digest, and unchecked human review checklist:

```sh
python scripts/moves.py card draft.json --format markdown --output experiment-card.md
```

JSON remains the default for existing callers. Markdown escapes authored content and includes the recorded reason/first step. Checkboxes are prompts for a human, not stored approvals or a start control.

## Revision review triggers

Revision comparisons now include `review_triggers` for changed scope, selected action, evidence, measurements, stop/success conditions, and added or removed moves. Expanded declared time bounds are called out separately. `observation_binding_changed` identifies when old observations no longer match the revision, including reorder-only changes. An empty trigger list does not certify that the change is safe; every changed plan still needs review.

Changes to a mechanism, its causal explanation, or the 48-hour test also trigger
review in both plan versions. Field comparisons use the same canonical parsed
JSON representation as the plan digest: changing `0` to `0.0` or `0.0` to `-0.0`
is visible because it changes the observation binding, even when the numeric
meaning is equivalent. JSON whitespace and object key order do not count as
revisions. Original numeric spelling beyond what JSON parsing preserves is not
compared.

## Constraint shortlist

Find moves whose declared active-time budget and participant exposure fit your available scope:

```sh
python scripts/moves.py screen draft.json --max-minutes 20 --exposure self_only
```

The report preserves original order, explains every exclusion, and flags an out-of-scope selected move without replacing it. The `consenting_participants` ceiling includes self-only moves too; it does not establish that anyone consented. Use `select` to record a choice after review; the command cannot authenticate who supplied it.

Add `--max-start-hours 12 --max-duration-hours 24` to exclude declared start windows or experiment durations beyond your available window. A start ceiling of zero accepts only immediate-start declarations. These optional filters leave older command behavior intact and do not reschedule a move or prove that its latest start is feasible.

Ceilings are checked when arguments are parsed: `--max-minutes` accepts 1 to 2880, `--max-start-hours` 0 to 48, and `--max-duration-hours` 1 to 48, written with ASCII digits. Any other value exits with code 2 before a file is read.

Use `--max-finish-hours 48` when the experiment must finish within 48 hours of planning. The screen adds the latest declared start to the duration. A 24-hour start window and a 25-hour experiment miss that deadline by one hour. An exact fit passes. The finish window report shows hours to spare for each move; a negative number is the overrun. The option accepts 1 to 96 hours and can be combined with the other ceilings.

For each move, `latest_start_to_fit_hours` gives the last start inside its declared window that would meet the finish deadline. At a 24-hour deadline, a 14-hour experiment with a 12-hour start window needs to start by hour 10 (`earlier_start_needed`). A 26-hour experiment has no possible start inside the deadline (`duration_exceeds_deadline`, with a null start). Both miss the conservative screen. A move whose full window fits reports `fits`. These calculations apply to the finish deadline alone. Other filters still apply, and the screen leaves the plan and selection intact.

If you are busy for the first two hours, add `--available-after-hours 2` (0 to 48). A window closing at hour 1 is excluded as `start_window_closed`. A window closing exactly at hour 2 still works. All hours count from the same planning time.

When both availability and a finish deadline are supplied, check
`available_start_range` for the inclusive hours when you can actually start.
A 48-hour test due in 60 hours can start at hour 12 but no later. Availability
at hour 13 returns a null range and `hours_too_late` of 1. If even an immediate
start misses the deadline, both fields are null. A possible earlier start
does not change the conservative shortlist or relax any other filter.

When one workstation must serve two experiments, add `--serial-pairs`. The report lists both orders when both work. Each experiment must pass the individual screen, including the full-window deadline if supplied. The first starts when you are free (hour 0 by default), and the second starts immediately after its full duration. Their combined active minutes must fit `--max-minutes`. For example, starting a four-hour experiment at hour 2 leaves room for one whose start window closes at hour 6. Check setup time, compatibility and consent separately before acting.

## Declared source dates

Audit declared source dates against a reference date and age threshold you choose:

```sh
python scripts/moves.py sources draft.json --as-of 2026-09-10 --max-age-days 30
```

Missing, invalid, future, and older dates are distinguished. A date within the threshold is not a verified current source. No network request occurs; publisher identity, content, relevance, and high-stakes suitability still need human verification. The explicit reference date makes the report reproducible. `--as-of` must be a real `YYYY-MM-DD` date written with ASCII digits and `--max-age-days` an integer from 0 to 36500; other values exit with code 2 before a file is read.

The source audit also groups repeated URLs (ignoring fragments, host case, and default or empty ports, and treating an empty http or https path as `/`) and equal declared publisher names (ignoring case, repeated whitespace, and format characters such as zero-width spaces). Groups use the original one-based source positions and preserve every citation. Different URL paths, queries, and non-default ports remain distinct. These prompts identify possible repeated support; neither an empty group list nor different publisher names establish independent evidence.

### Schedule the next source review

Before handing off a plan for a future review, project the age of the citations available today.

```sh
python scripts/moves_cli.py sources draft.json --as-of 2026-12-08 --max-age-days 10 \
    --review-through 2026-12-16 --output source-calendar.json
```

For each exact `supports` statement, `review_window.claims` lists all citation positions and the positions within the age limit at the start and end. `first_uncovered` is the first date in the inclusive window with no qualifying citation for that statement. A null date means at least one citation stays within the limit through the requested end. A claim with no qualifying citations starts uncovered on the reference date.

For instance, a December 4 citation under a ten-day limit still qualifies on December 14. If it is the last qualifying citation for a statement, schedule its review by December 15. Sources dated after December 8, or with missing or invalid dates, cannot extend this projection. Differently worded statements stay separate. Grouping by declared wording and publication dates does not establish that a citation supports a claim or comes from an independent publisher. A review end before the reference date is refused.

### Check how many publishers remain

Add `--min-publishers 2` to the calendar command above to see the first
day when fewer than two distinct declared publishers remain for each
claim. Without `--review-through`, this checks only the reference day.
Use any positive whole number for the minimum.

For example, if one publisher has current citations dated December 2 and
8 and a second has one dated December 4, a ten-day limit leaves both
publishers through December 14. On December 15 the second drops out even
though the claim still has a current citation.

`publisher_coverage` shows the counts at both ends of the window, the
one-based source positions grouped by publisher at the start and
`first_below_minimum`. A null date means the minimum holds throughout.
Blank names do not count. The existing publisher grouping rules apply.
These are declared labels only. Different labels can refer to the same
organization or URL. Check the sources before relying on them.

### Plan for unavailable documents and limited review time

Add `--without-document 3` to the calendar to model a missing document.
The separate `document_loss` window excludes citation 3 and all positions
sharing its URL under the grouping rules above. Repeat the flag for joint
loss. The baseline stays intact. A claim that loses all support stays in
the report with its original positions and a review due today.

Add `--reviews-per-day 2` to allocate two claim reviews per calendar day.
Each schedule starts on the reference day. It includes one review per
claim by its first uncovered day, or by the first publisher shortfall
when a minimum is set. Ties follow claim order. A null `review_on` marks
a missed deadline and leaves later slots available. Check
`minimum_daily_capacity` for the smallest constant daily limit that fits
every deadline. Without an end date, only today's needs count.
A slot does not establish fresh evidence or confirm a reviewer.

Add `--unavailable-on 2026-12-24` with a daily limit to skip that date in
both schedules. Repeat for other dates in the review window. Duplicate
dates count once. If no open date exists by a deadline, no constant daily
limit can cover every review and `minimum_daily_capacity` is null. Later
reviews can still use the remaining open dates.

### Staff a missed review

If two claims need review today and your normal limit is one, an extra
slot tomorrow cannot cover today's shortfall. For a window starting on
10 December, try `--reviews-per-day 1 --extra-reviews 2026-12-10 1`.
Repeat the option for other open dates. Give each date once and use a
positive whole number. Both the baseline and any loss projection include
the dated slots. The minimum daily limit counts only the regular slots
still needed and can reach zero when extras cover every claim.

Each schedule includes a `recovery` plan. Its `extra_reviews` lists the
fewest additional slots needed on open days, placed on the last open
day by each missed deadline. To try the plan, add each count to any
extras already supplied for that date and run the command again. Claims
in `blocked_claims` have no open day by their deadline. Review those
dates separately. Recovery suggestions do not change the bookings.

Use `--without-publisher "Example Press"` to replan without all citations
from a declared publisher. Labels use the publisher grouping rules.
The separate `document_loss` also excludes matching URLs under other
labels. Combine publisher and document flags for joint loss. An unknown
publisher is an error. The original plan and baseline stay intact.

### Find claims that depend on one publisher

With `--min-publishers`, read `review_window.single_publisher_losses`
before contacting a reviewer. Each entry removes one named publisher
from all claims for the calculation. Only earlier shortfalls within the
window appear. Each impact gives the one-based claim number, the
publisher's current source positions for that claim, the baseline date
(null if the minimum holds throughout), and the date without that publisher.

For example, with a two-publisher minimum and a ten-day age limit,
citations dated December 2, 7 and 8 from three different publishers keep
a claim covered through December 17. Losing the December 8 publisher
moves the first shortfall to December 13. If another claim has only that
publisher and one other, the same loss matters today. Equivalent label
spellings count together under the first current spelling in the plan. A tie that leaves the date unchanged is omitted.
This comparison leaves the plan and its original calendar unchanged.

## Cumulative checkpoints

Review several checkpoints from one revision and selected move:

```sh
python scripts/moves.py timeline draft.json checkpoints.json --output timeline-review.json
```

`checkpoints.json` is an array of 1 to 100 completed outcome records in increasing elapsed-hour order. Active minutes are cumulative and cannot decrease. Each record must match the current digest and move. Any earlier stop reason remains in the final decision, even if a later record clears its flag. Entries recorded after the first stop are identified for human review. The report does not schedule, combine independent trials, or authorize continued activity.

Checkpoint interval checks use decimal arithmetic so a six-minute activity increase from 0.2 to 0.3 elapsed hours is accepted exactly. Intervals keep the 28 significant digits of earlier releases unless that would round them; precision then widens to at least the combined magnitude range of the checkpoint values, so even a declared overrun far smaller than the interval is rejected rather than rounded away.

The shared outcome validator also compares cumulative elapsed time in decimal, accepting exactly 1.8 active minutes at 0.03 elapsed hours across outcome, record, timeline, and handoff commands. It rejects actual excess instead of adding a tolerance that could hide it.

Each timeline row includes decimal-string interval hours, active minutes, and activity fraction. The first interval begins at zero; a zero-length initial interval has a `null` fraction. Later idle intervals report zero activity. These describe reported effort, not productivity or an instruction to use the remaining time.

Timeline `measurement_summary` identifies missing checkpoints, the first reported numeric target attainment, and every later measured checkpoint below that target. Missing data is never treated as attainment or regression. Attainment after an earlier stop is flagged and cannot clear the stop. These are descriptive checkpoints, not independent samples or proof of durable improvement.

### Export checkpoint history to a spreadsheet

```sh
python scripts/moves.py timeline draft.json checkpoints.json --format csv --output checkpoints.csv
```

The CSV contains one row per checkpoint in chronological order, including the
plan digest, selected move, cumulative and interval effort, metric, baseline,
target, observed value, progress, consent/stop declarations, and original notes.
Each row's decision and stop reasons retain every stop reached at or before that
checkpoint. Later target attainment cannot clear an earlier stop; later stops
are not applied retroactively to earlier rows.

Missing measurements and unavailable fractions are empty cells. Use
`measurement_available` to distinguish an unmeasured checkpoint from a measured
zero; `target_met` is empty when unmeasured. Exact decimal strings and all other
text cells have an apostrophe prefix to prevent spreadsheet formulas and preserve
their representation. Numeric observation fields remain numeric, so spreadsheet
software may round large values; keep the JSON history as the source record.
Every row retains `human_review_required`. The entire history is validated before
output is created, and existing files are never overwritten. JSON remains the
default format and existing handoffs are unchanged.

## Compare two copies of a checkpoint history

When a restored copy and a working copy both have records for the same selected move, compare them before recording the next observation.

```sh
python scripts/moves.py reconcile-history draft.json restored/checkpoints.json working/checkpoints.json
python scripts/moves.py reconcile-history draft.json restored/checkpoints.json working/checkpoints.json --save-history continued.json
```

The JSON report gives each side’s count, observation digest, cumulative decision, stop reasons, first stop and whether observations followed it. Two histories can stop at the same checkpoint and still have different reasons. An empty history requires human review and has no recorded stop. It counts the shared leading records in order. All fields participate, including notes, missing measurements, stop declarations and numeric representations used by handoff digests. An empty restored array is a zero-record prefix with no observation of its own to bind to a plan.

Use `elapsed_differences` to look past a skipped checkpoint. The report pairs readings by elapsed hour and lists only differences, in time order. For example, if the left history has hours 1, 2 and 3 and the right has 1 and 3, hour 2 has a null `right_checkpoint` and empty `fields`. A changed stop at hour 3 appears separately with left position 3, right position 2 and field `stop_triggered`. Positions start at 1. The report omits the contents of notes. Equal hours do not prove that two readings came from the same observation. This view never merges histories or relaxes the ordered prefix check.

Equal histories and exact extensions exit 0. An optional save copies the exact bytes of the longer file (the left file for equal histories) to a fresh path, ready for `timeline` or `record --history`. Existing paths are refused. If the records diverge, exit 1 accompanies a report naming the first differing checkpoint and fields. Keep both originals and review that checkpoint before choosing a history. A malformed history or an observation belonging to another plan revision or move fails before a report or file is written. If a history cannot be read, the error names the affected side. For invalid JSON it also gives the line and column. Restore the file from a complete copy before comparing again. For an invalid checkpoint the error identifies the left or right history and the checkpoint number, starting at 1. For an interval error, inspect that checkpoint and the preceding record. A match compares the two supplied histories only. It cannot establish completeness or authorize continuing after a stop.

Read `review_differences` to compare each shared hour's target result,
stop reasons and whether it fell after a stop. A matching later reading
can have different context if one copy includes an earlier stop. Check
`elapsed_differences` as well for missing rows or changes to the original
observations. Neither comparison reproduces notes or chooses a winner.

Before writing a file, check `recovery_preview.operation`. Exact copies
and extensions use `--save-history`. For gaps and overlaps, the comparison
replays the combined sequence and reports its measurement summary,
decision and first stop if the normal recovery checks pass. A null
operation explains why recovery is blocked. A preview cannot establish
a shared run or verify a destination. Confirm the originals before
using a recovery option with a new path. Divergent copies still exit 1.

### Check a combined timeline or join overlapping exports

Read `combined_timing` in the comparison before writing anything.
A seven-minute increase between hours 1 and 1.1 exceeds the available
six minutes by one. The report identifies both original positions for
each end of a bad interval, including any decrease in cumulative minutes.
Conflicting readings at the same hour need reconciliation first.
Consistent timing alone cannot establish a common run or authorize a save.

If you have independently confirmed that two exports cover the **same
run**, you can join rows 1, 2, 3 with rows 2, 3, 4 in either order.

```sh
python scripts/moves.py reconcile-history draft.json left.json right.json --join-overlap recovered.json
python scripts/moves.py timeline draft.json recovered.json
```

The tail of one export must match the head of the other in every field
for at least two consecutive checkpoints. Each side must also contribute
new readings. Keep the originals. The command replays the combined history,
preserves stops and missing measurements, records both source positions,
and writes only to a new file within the normal history limits.
For matching endpoints with interior gaps, use the separate option below.

### Recover missing interior readings from the same run

First compare both copies and confirm from the original records that they
describe **the same run**. Matching hours, notes or plan revisions alone
cannot establish that. Keep the originals.

```sh
python scripts/moves.py reconcile-history draft.json left.json right.json --recover-gaps recovered.json
python scripts/moves.py timeline draft.json recovered.json
```

For copies with hours 1, 2, 4 and 1, 3, 4 this writes one history with hours
1, 2, 3, 4. Both copies must share identical first and last readings at
distinct hours. Every shared hour must agree in every field, including notes
and the distinction between 1 and 1.0. Missing measurements stay missing.
The combined sequence must pass all timing checks and fit within 100
checkpoints and 1 MB. A conflict, invalid interval or existing output
leaves the files alone.

The original comparison may still say `diverged`. Exit 0 with `recovery`
means the new file was written. Read its decision and stop reasons before
using it. Each entry in `recovery.sources` gives the original one-based
left and right positions for that recovered row, with null for an omission.
A stop in either copy still applies. The command cannot find readings
missing from both copies or authorize another trial. Use `--save-history`
separately for an exact prefix or identical copies.

## Record cumulative checkpoints

Use `python scripts/moves.py record draft.json observation.json --output checkpoints.json` to begin a checkpoint history. Add `--history checkpoints.json --output next-checkpoints.json` for the next observation. The complete history is validated before a new file is created. Existing history is never rewritten. Reports may retain honest after-stop observations; recording one does not authorize activity after a stop.

An explicitly supplied history must be a JSON array, including `[]` for an intentionally empty history. `null` is rejected instead of silently starting over.

## Measurement interpretation

When reading a plan or observation, the CLI rejects a JSON decimal if storing it would change the declared value. For example, a reading of `1.9999999999999999` cannot be stored faithfully as a Python float. The CLI reports the input error before comparing it to a target of `2`.

Outcome reviews include the declared metric, baseline, target, direction, and observed value. `change_from_baseline` and `progress_fraction` are decimal strings (or `null` without a measurement). Precision is the one earlier releases used (at least 28 significant digits, and at least each operand's digit count plus the size of its exponent), so `verify-handoff` still accepts their bundles. Where that precision would round a difference, or display a fraction of 1 for a value that is not the target, it widens to at least the combined magnitude range of the baseline, target, and observed value (from the largest leading digit to the smallest trailing digit). Differences therefore stay exact, extreme finite inputs stay finite, and a displayed fraction of 1 means the observed value is the numeric target. Remaining and overrun bounds are always computed exactly. A negative fraction moves away, and values above 1 exceed it. This is descriptive progress, not evidence of causation or permission to continue.

## Observation drafts

To avoid copying the wrong digest or move ID, prepare a revision-bound observation draft:

```sh
python scripts/moves.py observation-draft draft.json --output observation.json
```

The draft starts with an unavailable measurement, zero elapsed/active time, false consent/stop flags, and empty notes. Replace these fields with actual observations. Empty notes deliberately fail outcome validation; the draft is not recorded evidence or consent confirmation.

## Remaining bounds

Use `python scripts/moves.py limits draft.json checkpoints.json` to review the latest cumulative elapsed hours and active minutes against both declared limits. Remaining amounts and overruns are separate decimal strings, clamped at zero. The complete history is validated and earlier stop reasons persist even when a numeric budget remains. This report provides no continuation allowance.

Read `time_overlap` to see how much of that unused active time could fit
before the window closes. At 47.9 of 48 hours, only six minutes of clock
time remain. If 8 of 20 active minutes have been used, `within_both_minutes`
is six and `outside_window_minutes` is six. The debrief shows the same
split. This arithmetic assumes uninterrupted time. A prior stop still
applies even when the overlap is positive.

## Explicit selection

Record your choice in a separate validated revision instead of manually synchronizing the selected ID and action:

```sh
python scripts/moves.py select draft.json --move-id move-02 --reason "Fits available practice time" --first-step "Review the private practice setup" --output revised.json
```

Selection never ranks or starts a move. It requires a supplied reason and first step, preserves the input, and changes the plan digest. These declarations do not authenticate a human chooser or approval. Create a fresh card and observations for that revision.

## Portfolio table

Use `python scripts/moves.py table draft.json --format csv --output portfolio.csv` to compare declared metrics, baselines, targets, start windows, durations, active-time budgets, exposure, and rollback in a spreadsheet. JSON is the default and preserves exact authored strings. CSV uses standard quoting and prefixes all text cells with an apostrophe to prevent spreadsheet formulas; numeric cells remain numeric. Each row retains its plan digest, declared-selection flag, and pending human-review state. Original move order is preserved; different metrics cannot be ranked as if their numbers were comparable.

### Work and evidence after a stop

The `limits` report includes `stop_accounting` for the first checkpoint
where a stop was recorded. It captures the counters at that checkpoint,
the first checkpoint for each reason, and the extra time and effort
reported strictly after it. No recorded stop gives null. A final stop
has zero subsequent time. The exact instant of a stop between observations
is unknown.

The debrief separates target hits, misses and missing values before and
after the stop. The observation at the stop is separate. A later success
does not change an earlier decision. These counts describe checkpoints,
not independent trials.

## Experiment debrief

Use `python scripts/moves.py debrief draft.json checkpoints.json --output debrief.md` for a review copy with the selected hypothesis, each reported observation and note, missing measurements, target regressions, earlier stops, remaining bounds, rollback, and declared sources. Each checkpoint separates new stop reasons from all stops still in effect. A missing reading is unmeasured. A later target hit leaves earlier stops in effect. Authored Markdown and HTML are escaped. The complete history is validated before rendering. Learning questions remain human judgments; the report neither invents conclusions nor records approval, completed rollback, consent verification, or a decision to run another trial.

## Compare revisions before a new trial

```sh
python scripts/moves.py compare draft.json revised.json --output changes.json
```

The report matches moves by ID and distinguishes reordering from content changes. `move_order_changed` means that moves kept in both revisions changed their relative order; an added or removed move appears in `added_move_ids` or `removed_move_ids` and is not reported as a reorder. The report shows before/after values for changed experiment bounds, sources, selected action, and goal. Keep IDs stable when revising a move. Replacing a mechanism entirely can justify a new ID. Review any changed limits or exposure before another trial. A diff reports change, not improvement.

When a v0.2 selection switches to another move, read `selection_switch`
even if the moves themselves did not change. It compares the two chosen
experiments and their stop conditions. Each time delta is the new bound
minus the old one. Compare the metrics and rollback instructions before
revising the test. The report does not transfer observations. An unchanged
selection or a revision without a declared selection gives null.

For a citation review, use `support_changes`. Each row groups documents
by exact claim text using the same URL rules as `sources`. Removed groups
list one-based positions in the old revision, added groups in the new one.
If a claim lost documents with none retained, check whether it was dropped,
reworded or given entirely new support. Reordering, duplicate citations
and title or date edits alone do not change the set of documents. Check
`metadata_changes` for those edits. No links are opened or verified.

## Replay a complete synthetic history

From a fresh extracted package root, run these commands with unused output names:

```sh
python scripts/moves.py init --output draft.json
python scripts/moves.py review draft.json
python scripts/moves.py select draft.json --move-id move-01 --reason "Synthetic replay: test cue timing first" --first-step "Privately review the next existing cue" --output selected.json
python scripts/moves.py card selected.json --output card.json
python scripts/moves.py observation-draft selected.json --output observation.json
```

For this fictional replay only, edit `observation.json`: set `elapsed_hours` to
`24`, `active_minutes` to `10`, `observed_value` to `1`, and `notes` to
`Synthetic replay only, no experiment occurred.` Keep the generated revision
hash, move ID, and other fields unchanged. For real work, enter actual observations
and actual consent/stop declarations instead; leave an unavailable value `null`.

```sh
python scripts/moves.py outcome selected.json observation.json
python scripts/moves.py record selected.json observation.json --output checkpoints.json
python scripts/moves.py timeline selected.json checkpoints.json
python scripts/moves.py debrief selected.json checkpoints.json --output debrief.md
python scripts/moves.py handoff selected.json --timeline checkpoints.json --output handoff.json
python scripts/moves.py verify-handoff handoff.json
```

The synthetic target is not met, and the result requires review. A zero exit
status means report creation succeeded, never experiment success or approval.
To add another observation, create a new draft, enter cumulative times and honest
notes, then use `record` with `--history checkpoints.json` and a fresh output
name. A revision mismatch requires a new card/draft for the current plan;
retain earlier observations with their original plan rather than rebinding them.

### Check availability and sequencing across a portfolio

Add `"available_after_hours": 24` to the portfolio rules if the first
available start is 24 hours from now. A start at the exact cutoff fits.
The bundled example keeps three portfolios at hour 24 and none at 25.
The cutoff also applies to draft repairs, fallback pairs and budget options.

Add `"serial": true` for one uninterrupted time slot shared by the moves.
The example then has no valid pair. Each move lasts 48 hours and the next
must start by hour 24. For a feasible set, read `serial_schedule` for one
order that fits, starting at the first available hour. The default has
no gaps between moves. Setup minutes still count toward effort.
The existing individual finish bound stays in force. The default permits
overlap. Neither option selects or executes a move.

When serial trials share equipment, add `"serial_gap_hours": 1` to leave
one hour between successive trials for a reset. Use 0 to 48 whole hours.
There is no gap before the first trial or after the last one. The gap
uses elapsed time and leaves the active minutes budget unchanged.

Add `"serial_before": [["move-03", "move-01"]]` to require 03 to finish
before 01 starts whenever both appear in a set. Either move can still
appear alone. Use `requires` separately for membership. A cycle rules
out only the sets containing that cycle. Both options require
`"serial": true`. The planner builds the order backwards by placing
the move with the latest finish deadline among those with no remaining
successors, then checks the start times forwards including the gaps.
