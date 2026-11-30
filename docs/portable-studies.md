# Recover a study and correct reported evidence

Package 2.1.0 opens existing 2.0.0 workspaces directly. A dossier is a
decision report. A portable archive contains the editable state, including
unreviewed trials and any pending decisions.

## Move the study to a new directory

After running the [two-trial walkthrough](portfolio-study.md), export a
snapshot at revision 12. The receipt printed to stdout contains its exact
byte count and SHA-256.

```sh
python scripts/moves_cli.py study practice.sqlite --expected 12 archive --output practice.archive.json
```

Keep the receipt separately. Give the recipient the expected digest through
a trusted channel. On the destination machine, use a fresh filename and
replace DIGEST below with the 64 hex characters from the receipt.

```sh
python scripts/moves_cli.py study resumed.sqlite restore practice.archive.json --sha256 DIGEST
python scripts/moves_cli.py study resumed.sqlite dossier --output resumed-decisions.json
```

The restored database starts at the original revision. Subsequent work on it
is independent of the source. Export and restore only publish complete files
at fresh paths. Restore checks the byte digest, format, plan hashes, round
lineage, bounds, recorded evidence, stop and rollback history, decisions and
amendment chains. Its input is bounded JSON. It does not import executable
SQL or archived filesystem paths. A checksum identifies bytes; the source,
human actions and observations still require ordinary review. The archive
contains the entire plaintext workspace, including attributed notes.

## Correct a reported value after review

Suppose the fictional practice card was counted again and the correct value
was one. The original observation was two. The following command records
both values, who corrected the count, why, and the source. Each command in
this section runs against the restored copy.

```sh
python scripts/moves_cli.py study resumed.sqlite correct week-1 move-01 card-01 --expected-value 2 --value 1 --by learner --reason "One start missed the cue window." --reference "Synthetic recounted card 1"
python scripts/moves_cli.py study resumed.sqlite compare week-2
```

The original checkpoint and original advance decision remain in the dossier.
The comparison uses one and lists a pending adjudication for week-1,
move-01, amendment 1. Pending reviews in a parent block a descendant's new
trial starts, advance decisions, and successor designs. Evidence intake,
stops, rollback and conservative reviews remain available to open trials.

Review the corrected measurement. With a target of two, an advance would
fail. Record the review and its implications for the already designed
second week.

```sh
python scripts/moves_cli.py study resumed.sqlite adjudicate week-1 move-01 iterate --through 1 --by reviewer --reason "The corrected count missed target. Change the second week's sampling." --reference "Synthetic review note 2"
python scripts/moves_cli.py study resumed.sqlite allocate week-2 move-01 10
python scripts/moves_cli.py study resumed.sqlite start week-2 move-01 --owner learner --after-hours 0
python scripts/moves_cli.py study resumed.sqlite dossier --output corrected-decisions.json
```

Use a JSON number or `null` for either value. A matching retry retains its
revision; a conflicting expected value fails. A correction affects only the
observation's measured value. Stop conditions, participant consent, time
spent, and original records remain binding. For another correction that
coincidentally repeats the same change, provide its new source or rationale
so it is distinguishable from a retry. An adjudication records the amendment
count and the descendant rounds considered. `--through N` guards against
another correction arriving while a reviewer is deciding.

The round comparison includes `minutes_used_exact` as a decimal string
alongside `minutes_used` for existing numeric consumers. Budget admission
uses the exact total. Reported uses of 3.2, 4.9 and 4.9 minutes leave exactly
one minute of a 14-minute budget.

For independent reviews of the same archived measurements, follow the
[named-fork reconciliation walkthrough](reconcile-studies.md).
