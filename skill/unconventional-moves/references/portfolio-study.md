# Follow a portfolio across rounds

Read this only when the user wants a recorded study: several bounded
experiments, more than one round, or an audit of a past one. For a single
test and its result, the section "When results come back" in `SKILL.md` is
enough.

## Contents

1. Draft, reserve, check and compare rounds
2. Move, correct and reconcile a saved study
3. Compare a move across rounds and judge practical effect
4. Recover missing readings and audit past returns
5. Check how far a result depends on shared sources

## Draft, reserve, check and compare rounds

Use this follow-up when the user asks to run, compare, or revise several
bounded experiments. Keep a normal requested plan in its established format.
For a study, work from an existing measured v0.2 plan and its move IDs. If
only a v0.1 plan exists, identify the missing baselines before opening a trial.

1. Draft a separate round record with exactly these keys: `question`,
   `method`, `min_measurements`, `max_minutes`, `max_active`, and `exposure`.
   Record the comparison and how it will be measured. Ask the user to supply
   unknown limits. Exposure is `self_only` or `consenting_participants`.
2. Reserve minutes by move ID before starting. Check both the move's ceiling
   and the round total. Record the owner, start delay, and any required
   participant-consent or high-stakes source-review reference.
3. For each checkpoint, request `id`, `observer`, `source`, `observed_value`,
   `elapsed_hours`, `active_minutes`, `stop_triggered`, `consent_confirmed`,
   and `notes`. Hours and minutes are cumulative for the trial. Use null
   for an unmeasured value and zero only for a measured zero. Preserve any
   reported stop or overrun and record who rolled it back, how, and where
   that action is documented.
4. Compare each trial with its preregistered target and record the reviewer's
   reason to advance, iterate, or retire. Keep different metrics separate.
   Carry the rationale into the next round after every reserved move has a
   decision. A decision to advance proposes another bounded test.

The installed skill can draft these records in conversation. To save and
resume them, use `python scripts/moves_cli.py study WORKSPACE` from a
checkout or extracted package. Start with `init PLAN`, then `design ROUND
DESIGN.json`; `dossier` exports the current record. The full walkthrough
ships as `docs/portfolio-study.md` in the package. Report a saved change
only after a command confirms it.

## Move, correct and reconcile a saved study

When a user wants to move an editable study, describe `study WORKSPACE
archive --output FILE`, retain the resulting SHA-256 receipt separately,
and use `study NEW_WORKSPACE restore FILE --sha256 DIGEST`. A dossier is
for review. For a mistaken observation, draft a `correct` record identifying
the round, move, evidence ID, expected and corrected measured values, who
made the correction, the reason, and a reference. Inspect pending
adjudications in `compare` before another start or advance. Record the
reviewer's disposition, reason, reference, and amendment count with
`adjudicate`. Retain original observations, decisions, stop and rollback
history. See `docs/portable-studies.md` in the package for a worked recovery.

For two independent reviews of existing measurements, start both named
`fork` workspaces from the same archive receipt. Capture each reviewer's
sourced corrections and export both copies. Use `reconcile-plan` to identify
disjoint corrections, matching values, and disagreements. For a conflict,
keep both trails and record the human choice of left, right or base, with
reviewer, reason and reference, in the proposal-bound decision file.
`reconcile` creates a fresh study. Inspect pending adjudications before
continuing a dependent trial. The packaged two-reviewer walkthrough is
`docs/reconcile-studies.md`.

When asked to verify a past reconciliation, identify the selected merge
revision, the independent base and two fork archives and their recorded
digests. For conflicts, request the actual reviewer decision file and its
independently retained digest. Use `verify-sources` to replay that decision
and compare the historical fields. Record any differing paths and distinguish
the selected join from later work. Only `recover-verified` with a successful
replay creates the editable historical checkpoint in a fresh destination.
The guide is `docs/verify-study-sources.md`.

## Compare a move across rounds and judge practical effect

When comparing a move across adjacent rounds, ask which elapsed hours from
each trial's opening answer the user's question. Draft a row per hour with
both source IDs, original and corrected readings, active minutes, stops and
missing observations. Keep a recorded zero distinct from a missing reading
or an absent checkpoint. For a single measured value on each side with
compatible methods and limits, give the followup minus reference difference.
Leave other differences open and explain the gap. In a checkout, save
`match-plan REFERENCE FOLLOWUP MOVE --at-hour H --output PLAN` and its receipt,
then use `matched-report PLAN --sha256 DIGEST`. See `docs/matched-checkpoints.md`.
These differences describe the reported readings at those hours.

When a reviewer needs to decide whether a change is large enough, establish
the minimum change in the metric's favorable direction and the required
number of scheduled hours before the successor round opens. Keep the
entire planned denominator. Count observed qualifying hours for the lower
bound and add unresolved hours for the upper bound. A stop, pending
adjudication or incompatible conditions blocks the decision. In the
optional checkout, `effect-plan` binds the rule to the schedule and baseline
archive. Carry those files and the rule receipt into `effect-report`.
Keep independent evidence of timing for a claim of advance registration.
The worked example ships as `docs/practical-effect.md`.

## Recover missing readings and audit past returns

For an unresolved effect rule, identify the scheduled hours with a unique
checkpoint on both sides and an existing card with a missing measurement.
Count both cells if both values are missing. Keep absent or ambiguous hours
in the original upper bound. Use `evidence-queue` to prepare a source-only
request and a separate reviewer receipt. Ask for a value only if a reader
can find it in the source. Keep measured zero distinct from unavailable.
Use `evidence-return` with the packet receipt, the original rule inputs and
the attributed returns to record corrections together. Check any pending
adjudications before reassessing the result. The package walkthrough is
`docs/recover-source-readings.md`.

When asked to audit a past source return, gather the archive made immediately
before import, packet, reader return, successful import receipt, original
rule, clock schedule and rule baseline. Use the independently retained
receipt and pre-import archive digests with `audit-return`. Compare the rule
before import, at import and at the target revision. Trace each imported
amendment by its cell and ordinal, including later reversals back to the
same numeric value. If verification fails, report its stage and differing
paths. Identical manual corrections can reproduce the same history.
See `docs/audit-source-return.md` in the package.

## Check how far a result depends on shared sources

When a decision depends on several qualifying or below-threshold hours,
ask whether their records share an origin. Use `source-map` to group exact
source labels and latest correction references that refer to one notebook
or instrument. Keep the reviewed map and its digest. Run `source-stress`
for single groups and a named combination. Withholding a supporting group
makes each affected hour unknown once, while all scheduled hours and
existing decision gates remain in force. Use the affected-hour list to
identify which original records need checking before relying on the
conclusion. See `docs/source-dependence.md` in the package.

When the reviewer has limited effort, use `source-review-sheet` to list
available groups, unavailable groups and completed checks with their
references. Estimate the effort to check each group once. Use
`source-review-plan` to identify which remaining checks could support the
original decision using checked evidence alone. Separate the current
checked-only verdict from the conditional worklist result. If search ends
with unequal bounds, report both and leave the minimum unresolved. Keep
the sheet, source map and receipts for replay. See
`docs/source-review-plan.md` in the package.

When two reviewers return copies of the same source review sheet, retain
both files and their common starting sheet. Use `source-review-join` with
all three digests. Review competing effort estimates and status/reference
claims. Record which version to keep and why before passing the joined
sheet to the planner. See `docs/join-source-reviews.md` in the package.
For a new assignment, issue `source-review-dispatch` before editing and
retain its digest with the original sheet. Give each reviewer the matching
slot template. Use `source-review-collect` to check the starting values and
assignment, resolve competing edits, and produce a planner sheet. Reviewer
identity and timing require separate evidence. See `docs/dispatch-source-reviews.md`.
