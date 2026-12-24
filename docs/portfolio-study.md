# Run a portfolio study

Use this workflow when the question concerns several moves under one time
budget. The existing `portfolio` command finds combinations whose declared
bounds fit. A study records which moves a person chose, what was reported
during each trial, and why the next round differs. Nothing here starts an
external activity.

## Check availability before drafting

Run `python scripts/moves_cli.py portfolio examples/bounded-plan.json --rules examples/portfolio-rules.json --unavailable move-04`.
The original three feasible sets stay in the report. The new
`availability_review` contains the surviving sets and recalculates their
frontier. Here the only choice left is move-01 with move-05 at 25 minutes.
Repeat the flag to model simultaneous losses. A required move that is
unavailable leaves zero feasible sets. Duplicate or unknown IDs fail.

Use `loss_impact` to plan ahead even before you know which move will drop
out. Each row considers one loss from the original plan, independently
of any flags. It keeps the best feasible mechanism count and every rule
except the total minute budget. At 22 minutes, losing move-04 costs three
extra minutes to keep two mechanisms. All cheapest sets appear as
`witnesses`. A null cost means that extra time alone cannot recover that
breadth. If no set was feasible to start with, this list is empty.

## Prepare for unavailable moves

With a two-move minimum and maximum, a 30-minute budget and no other
restrictions, draft move-01 and move-04. Add `--unavailable move-01`.
In `draft_recovery`, either move-03 or move-05 can replace move-01.
Repeat the option for move-04 as well and only move-03 plus move-05
remains. Losing both costs four edits. A null minimum and no alternatives
mean no recovery fits. Name any unavailable plan move, even a potential
substitute. The original draft review and feasible sets stay unchanged.

If no replacement fits, compare two independent options in `draft_recovery`.
For example, at 26 minutes with 01 and 04 unavailable, `time_tradeoffs`
shows four more minutes would allow 03 plus 05 while keeping both losses.
The same plan needs twelve more hours if its finish limit is 60 hours.
All rules except these two time bounds remain in force.

At the original bounds, `restorations` instead shows which unavailable
options would need to return. Restoring 01 alone allows 01 plus 05, or
04 alone allows 04 plus 05. Each entry includes every qualifying set for
that restoration. No entry contains a smaller sufficient restoration.
Both lists are empty when a replacement already fits. Otherwise an empty
list means that approach alone cannot restore feasibility. The original
rules, availability and draft stay unchanged.

When both availability and time need to change, check `combined_tradeoffs`.
For example, require move-01, mark it unavailable, ask for exactly two moves
and allow 22 minutes with a 60-hour finish limit. Restoring move-01 alone
cannot work. Extending the deadline alone cannot work either. Restore 01
and add 12 hours to the deadline and 01 plus 04 fits the original minutes.
Each row names the moves to restore, both time increases and all tied sets.
A row is omitted if a subset of its restorations suffices with equal or
smaller increases to both limits. The report never changes a rule.

For planning before any losses, read `disjoint_backup`. It shows the least
budget that allows two alternatives with no common move and all tied pairs.
Here 01 plus 05 costs 25 minutes, and 03 plus 04 costs 27. Budget for the
larger option because only one would run. With a 26-minute limit, one
extra minute would be necessary. A null minimum means no increase in the
overall budget suffices. All other rules stay fixed. Disjoint IDs do not
establish independent sources, risks or mechanisms.

For a fallback within the current budget, read `backup_pairs`. Each plan
must have a move the other lacks. Pairs share the fewest possible moves,
then need the least time for the more expensive plan. All ties appear.
With the example rules, 01 plus 04 and 01 plus 05 both fit. Losing 01
would break both plans. An empty list means there is no qualifying pair.
These checks use the original plan before any draft losses.

After declaring losses, read `draft_recovery.backup_pairs` and
`draft_recovery.disjoint_backup` instead. Both exclude unavailable moves,
including possible substitutes. The first works within the current budget.
The second shows the least budget that could fund either of two disjoint
alternatives while keeping every other rule. Under the example rules,
losing 04 leaves just 01 plus 05. There is a recovery but no second plan.

## Give teams separate coverage

Add `"group_limits": [{"ids": ["move-01", "move-02", "move-03"], "min_moves": 2}]`
for a team needing two trials from three choices. Add a `max_moves` ceiling
when resources limit the number it can support. Use either or both bounds
within the group size. Shared moves count toward each applicable limit.

When each responsibility needs a different experiment, add
`"distinct_representatives": [["move-01", "move-04"], ["move-03", "move-04"]]`.
04 alone cannot represent both groups. Each feasible row lists one assignment
in `representatives`, in group order. A failed draft lists its available
IDs per group. A group may have options and still lack a separate assignment.
Use distinct nonempty groups of known IDs and at most one responsibility
per move in the plan. Assignment conveys no authorization to run any trial.

## Count partial assignments and shared setup

For a team with five minutes to spare, use
`"team_workloads": [{"minutes": {"move-01": 3, "move-04": 1}, "max_minutes": 5}]`.
The pair needs four minutes from the team. Each charge is a positive whole
number up to that move's effort ceiling. Omit moves that need no team time.
Each distinct assignment map gets one cap. Teams are independent views of
the trial effort. Read `team_minutes` in input order and draft overruns
by team number starting at one. The full effort still counts overall.

If no set fits, `team_relief` shows which team caps alone could change
to make a set possible. Read `additional_minutes` in team order. For
example, [1, 4] and [3, 0] offer two choices. [3, 4] would ask for
unnecessary time and is omitted. Each choice includes its qualifying
sets. The overall budget, finish limit and other rules still apply.
An empty list means a set already fits or team time alone cannot help.

For a kit that needs five minutes of preparation, use
`"shared_setup": [{"ids": ["move-04", "move-05"], "minutes": 5}]`.
Either trial activates the setup. Together they cost 2 + 5 + 5 = 12 minutes.
Each distinct group adds its own 1 to 2,880 minutes once to the overall
effort budget. The budget ceiling rises by the declared setup allowances.
Setup is separate from team charges, minute pools and trial finish bounds.
Read `setup_minutes` in each feasible result.

## Share a round across teams

Use `minute_pools` to budget a subset separately. For example, add
`"minute_pools": [{"ids": ["move-01", "move-03"], "max_minutes": 20}]`
to the rules. A move counts in full toward every pool containing it,
but only once toward the total. Give each group of IDs one limit.
The draft report shows the charged minutes and limit of each overrun.

When `exposure` permits participants, add `"max_participant_moves": 1`
to allow at most one participant-facing experiment in a set. This counts
experiments, not people. It cannot override the self-only policy or give
consent. Both rules stay fixed when exploring changes to the overall
budget and finish deadline, so conflicts outside those two limits can
include these fields.

## Require alternatives or supporting moves

In a copy of the rules file, add `"at_least_one_of": [["move-01", "move-03"], ["move-04", "move-05"]]`
to require coverage from both groups. Remove any fixed `required` IDs you
intend to leave open. Each group needs at least two distinct IDs. More than
one member may be present, and a shared ID can cover multiple groups.

Add `"requires": [["move-04", "move-05"]]` when choosing 04 also needs
05. You can still include 05 alone. Each ordered pair applies independently.
A chain requires every linked move once the first is present. This controls
membership only and imposes no execution order.

Both rules apply to all witnesses and repairs. A draft lists each missed
group and each violated pair in `draft_review.violations`. Omit either rule
to keep the previous behavior.

## Revise a draft under the current rules

Repeat `--draft` once for each proposed move. Use different IDs from the plan.

```sh
python scripts/moves.py portfolio examples/bounded-plan.json --rules examples/portfolio-rules.json --draft move-01 --draft move-02
```

The draft uses 60 minutes against a 30-minute ceiling. In `draft_review`,
both nearest alternatives keep move-01 and remove move-02. Adding move-04
leaves eight minutes and adding move-05 leaves five. Each addition and
removal costs one edit, so both alternatives take two edits. All rules
still apply. The command leaves the selection and the plan unchanged.

Read `draft_review.violations` to see why the draft missed. For this example,
`max_minutes` reports an actual ceiling of 60 and a limit of 30. Each failed
numeric rule shows both numbers. The other entries list missing required IDs,
excluded IDs present, incompatible pairs present, or moves requiring participant
exposure under a self-only rule. These details remain available even when no
replacement fits.

A feasible draft has empty violations and returns itself with zero edits. If no combination fits,
`minimum_edits` is null and `alternatives` is empty.

## When no combination fits

Run `python scripts/moves.py portfolio examples/bounded-plan.json --rules examples/portfolio-rules.json`.
To try a tighter deadline, copy the rules to a new file, set
`max_finish_hours` to 60 and pass that file to `--rules`. The example
moves can finish as late as hour 72. Adding active minutes alone cannot
make any pair fit by hour 60.

When `feasible_count` is zero, `time_tradeoffs` shows the smallest changes
to the two limits that would let at least one combination fit. In this
example, 12 more hours until the deadline and zero extra active minutes
would suffice. Each row lists the extra hours, extra minutes and all
matching combinations in `witnesses`. A row disappears if another option
needs less of one increase and no more of the other. The original
`budget_breakpoints` still holds the deadline fixed.

An empty list means either something already fits or changing time limits
alone cannot help. All other rules stay in force, including exposure,
required moves and incompatibilities. The command never edits the limits or
selects a move. Each finish bound covers one experiment's latest declared
start plus duration. It does not account for shared calendars or scheduling
conflicts.

If no amount of time would help, read `non_time_conflicts`. Each group of
rule names rules out every nonempty combination even on its own. No smaller
part of that group does. For example, requiring moves 01, 02 and 03 while
allowing at most two moves gives `["max_moves", "required"]`. If 01 and 02
are also incompatible, the report separately lists `["incompatible", "required"]`.
Increasing the maximum alone would leave that second conflict in place.

Groups refer to whole fields in `rules`, including the default self-only
exposure limit. They describe contradictions, not permission to relax any
rule. An empty list means some combination meets the non-time constraints.
Check `feasible_count` to see whether it meets both time limits too.

## Which losses would leave no fallback?

With the original example rules, three combinations fit. All require move 01.
They also need at least one of moves 04 and 05. Losing either alone still
leaves an alternative, but losing both leaves none.

Read `minimal_blocking_losses` for all such groups, including single moves.
Each group touches every feasible combination. Removing any one ID from
the group leaves a combination that avoids the remaining losses. An empty
list means there were no feasible combinations to begin with. The rules
and selection stay unchanged. These are planning scenarios only.

## Which review can I record now?

Run `study DATABASE compare ROUND` and look up the move in `review_options`.
`decisions` lists the choices available for a new review at this revision.
A single hit can still leave `needed_measurements` above zero. That number
counts missing measurements only. Read `advance_blockers` for any other
conditions, including an unmeasured latest reading or a pending correction
in the round or its ancestry. An unstarted reservation can only be retired
in review. A stopped trial needs rollback first. An existing review cannot
be repeated here.

Each `capacity_after` shows the round if you took only that move's
`next_action` toward closing it. Every available review decision releases
the same reservation. Reviewing a trial with six of ten minutes used
releases four minutes and its active slot. Retiring an unstarted 20-minute
reservation releases 20 minutes and no slot. Rolling back an overrun frees
the slot and retains the full recorded cost. Closed trials have no preview.
Read these projections separately. Comparing never records a decision,
performs a rollback or authorizes a start.

## Why a second trial may be blocked

Read `capacity` in `study DATABASE compare ROUND` or the dossier comparison.
`occupied_by` includes stopped trials until their rollback is recorded.
`pending_rollback` lists those trials. `free_slots` counts unused active
slots, independently of the time budget.

For example, reserve 10 and 20 minutes in a 30-minute round with one slot.
If the first trial reports 12.25 minutes, it stops. `committed_minutes` is
32.25 because the other trial still holds its 20 minutes. Both
`active_limit` and `round_budget` appear in `blockers`. Rollback frees the
slot but leaves `remaining_minutes` at -2.25. A trial that has rolled back
or been reviewed only counts its recorded time. For allocated, active and
stopped trials the larger of reserved and recorded minutes counts.

Minute balances are exact decimal strings. Zero remaining can still
accommodate an already reserved trial. These checks cover capacity only.
Pending corrections, start windows, consent and other requirements still
apply. Reading the report never changes an allocation.

### Which unstarted trials could still fit?

If the round is over budget, look at `budget_recovery.options` in the
comparison before retiring any trial. Each option lists reservations to
`retire`, unstarted reservations to `keep`, the minutes released and the
balance that would remain. Every listed retirement is necessary within
that option. Other options may involve fewer trials.

For a 30-minute round, suppose a trial reserved for 10 minutes used 14.25.
The other four reservations are 13, 3, 2 and 2 minutes. You need to release
4.25 minutes. Retiring just the 13-minute reservation leaves 8.75 minutes.
Retiring the 3-minute reservation and either 2-minute reservation leaves
0.75 minutes. Retiring both 2-minute reservations falls short.

An empty options list means no unstarted reservation could be kept by
retiring others alone. `shortfall_after_all_retired` shows the remaining
deficit if every unstarted reservation were retired. The entire
`budget_recovery` field is null when the budget already fits. These
calculations leave active and stopped trials in place and change no records.
Check occupied slots and pending rollbacks separately. An actual retirement
requires a review and a reason.

### How can I free both time and a slot?

Read `capacity_recovery` in `study DATABASE compare ROUND`. In a 30-minute
round with three slots, reserve 10, 10, 8 and 2 minutes. Start the first
three and record 14.25, 7 and 6 minutes used. The first trial stops.
Reviewing either active trial alone leaves a deficit. Reviewing both
frees 5 minutes, leaving 0.75 minutes and two slots while keeping the
fourth trial reserved. The first trial still needs rollback.

Each option lists the active trials to review, stopped trials to roll
back and unstarted trials to retire. Removing any action from that option
would leave too little time or no slot. Check `keep` and `capacity_after`
before deciding. An empty list means either capacity already fits or no
such option retains an unstarted trial. These previews do not write a
decision, clear other requirements or authorize starting a trial.

## A complete synthetic round

Run from a checkout or extracted package with Python 3.11 through 3.14. Use
a fresh local workspace and a fresh output filename. Every line opens a new
process and reopens the same database.

```sh
python scripts/moves_cli.py study practice.sqlite init examples/bounded-plan.json
python scripts/moves_cli.py study practice.sqlite design week-1 examples/study-design.json
python scripts/moves_cli.py study practice.sqlite allocate week-1 move-01 10
python scripts/moves_cli.py study practice.sqlite allocate week-1 move-02 20
python scripts/moves_cli.py study practice.sqlite start week-1 move-01 --owner learner --after-hours 0
python scripts/moves_cli.py study practice.sqlite observe week-1 move-01 examples/study-evidence.json
python scripts/moves_cli.py study practice.sqlite review week-1 move-01 advance --by reviewer --reason "Synthetic target reached. Test again in another week."
python scripts/moves_cli.py study practice.sqlite start week-1 move-02 --owner learner --after-hours 2
python scripts/moves_cli.py study practice.sqlite stop week-1 move-02 --reason "The prepared card displaced an existing commitment."
python scripts/moves_cli.py study practice.sqlite rollback week-1 move-02 --by learner --action "Removed the prepared card." --reference "Synthetic notebook 2"
python scripts/moves_cli.py study practice.sqlite review week-1 move-02 retire --by reviewer --reason "The stop outweighed the possible benefit."
python scripts/moves_cli.py study practice.sqlite compare week-1
python scripts/moves_cli.py study practice.sqlite revise week-1 week-2 examples/study-design.json --reason "Repeat the cue trial on a different fictional week."
python scripts/moves_cli.py study practice.sqlite dossier --output practice-decisions.json
```

The first round uses five reported minutes of thirty reserved. The cue trial
has one measurement and a recorded decision to test again. The prepared-card
trial has zero measurements, a stop, and a recorded rollback. Its latest
value is null. The second round begins with a reference to the first and an
empty trial list. Open the JSON dossier to inspect both rounds, the original
plan, and every checkpoint. The evidence fixture is synthetic.

## Portfolio operations and acceptance

The following behaviors are covered by the real-process
[acceptance suite](../tests/test_study.py).

| User operation | Observable result |
| --- | --- |
| Import a measured plan | The workspace retains the full validated plan under its digest even if the source file changes. |
| Preregister a comparison | The question, measurement method, minimum number of measurements, capacity, and exposure ceiling are fixed for the round. |
| Reserve a rollout budget | Allocate known moves, resize reservations, or use `unallocate ROUND MOVE` before the first start or review. Collective and card-specific caps apply. |
| Open a trial | A named owner reports elapsed start delay. The active-trial ceiling, participant consent reference where needed, and current source review for a high-stakes plan gate admission. |
| Capture evidence | Each attributed observation has a unique per-trial ID and a source reference. A successful retry of the identical record leaves the revision unchanged. |
| Stop and unwind | Explicit stops, time ceilings, consent withdrawal, and declared stop conditions retain their cause. A stopped trial occupies capacity until someone records the actual rollback and its reference. |
| Review a trial | Record the reviewer, disposition, and rationale. Advancing requires sufficient measured checkpoints, a latest value meeting the directional target, and a trial free of stops. |
| Compare trials | Inspect every baseline, target, measured count, effort, stop, and decision. Raw values are paired only when both trials have measurements and matching declared metrics and directions. |
| Design the next round | After every reservation has a decision, create one successor with its own design and rationale. Use `revise ... --plan revised-plan.json` for a new snapshot. |
| Export a decision dossier | A new JSON file contains full plan revisions, design lineage, arm-level evidence and decisions, and side-by-side comparisons. An existing output is protected. |

## Enter observations and decisions

Copy [the evidence example](../examples/study-evidence.json) for each checkpoint.
Use cumulative active minutes and elapsed hours since that trial opened.
Active minutes can only increase by the time since the last checkpoint.
For example, from 0.2 to 0.3 hours you can add up to six active minutes.
Readings at the same elapsed time must have the same active minutes. Older
study histories remain readable. New observations use the last recorded
checkpoint as their starting point. A new `advance` decision, including one after
a correction, checks every interval in the trial. If a historical interval
contains more active time than elapsed time, use `iterate` or `retire`.
Existing decisions and the original evidence remain readable.

A trial can meet its target and still have a timing conflict. In `compare`
and the dossier, `first_interval_conflict` names the first pair of checkpoints
(`from_id` and `to_id`) where the additional active minutes exceed the time
between them. Both `active_minutes` and `elapsed_minutes` are exact decimal
strings for that interval. A null value means no such conflict was found.

An `observed_value` of zero is measured. Use null for a missing measurement.
The latest checkpoint governs the decision, including when it reports a
missing value. A repeated observation ID with changed content fails. Each
ID should describe one actual checkpoint. Counts do not establish independence.

Source references are inert text. Use an opaque notebook or record identifier
when personal details are unnecessary. For a participant trial, supply
`start ... --consent REFERENCE` and record `consent_confirmed` at each
checkpoint. For a high-stakes plan, supply `--verification REFERENCE` for
the human review. The CLI never opens a source, verifies a person, obtains
consent, or schedules an activity. Delay and observation timing are reported
by the operator.

An overrun is evidence. Record actual usage even if it exceeds the reservation.
The trial stops, and the consumed time must fit alongside outstanding
reservations before another trial opens. An unstarted reservation can be
retired if its time is no longer available. Decisions are `advance` (consider
another bounded test), `iterate` (redesign), and `retire` (end this trial).
A stopped trial needs a recorded rollback before review and cannot advance.
Raw metrics and matching labels alone cannot establish efficacy.

## Migration and recovery

Package 2.0.0 adds the optional study workflow. Existing v0.1 and v0.2 plan
JSON, prior handoffs, and the separately installed Markdown skill keep their
own format versions. To bring an older v0.1 plan into a study, fill its
missing measurements and use the existing `experiments-draft` and `promote`
commands. See the [local workflow](local-workflow.md). Previously exported
handoffs can still be reopened through `unpack-handoff`. Their observation
records lack the study's per-trial source and observer fields. Keep the
original history and identify any observations you explicitly transcribe.

Resume with `study WORKSPACE dossier`. SQLite commits each command atomically.
Add `--expected N` between the workspace name and the command when a write
depends on a particular revision. A conflict leaves the workspace intact.
The dossier is a review artifact. Use the [portable archive and correction
workflow](portable-studies.md) to restore an editable snapshot into a fresh
workspace and preserve its revision. Use a
trusted local filesystem that supports SQLite locks and hard links. The data
is stored in plaintext. A workspace can contain up to 16 MiB of canonical
JSON state. Start enough below that limit to retain space for closing reviews,
and keep input files and the database backed up.
