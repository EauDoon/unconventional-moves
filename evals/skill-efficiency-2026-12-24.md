# Speed and cost comparison, 24 Dec 2026

This compares the skill at commit `9e83f57` ("previous") with copies edited to
take less time and fewer tokens. [Raw evidence](skill-efficiency-2026-12-24.jsonl)
holds the rules, every judged brief, every run's measurements, every judgment,
the shipped `SKILL.md` and the 20 answers of the last round.

## Result

The shipped text is copy 13. In round 15, on 10 new briefs:

| | Previous | Shipped | Change |
| --- | --- | --- | --- |
| Mean time per answer | 34.0 s | 30.6 s | 10% lower |
| Mean tokens, whole session | 78,896 | 78,232 | 664 lower |
| Mean tokens above an empty session | 9,665 | 9,001 | 7% lower |
| Tool calls per answer | 3 | 3 | none |
| Estimated cost of the skill's part | US$0.125 | US$0.117 | about 7% lower |
| Mean words, plan | 1,298 | 1,044 | 20% lower |
| Mean words, reading a result | 379 | 316 | 17% lower |
| Preferred by blind judges | 9 of 20 | 11 of 20 | |
| Mean rubric total | 14.60 | 14.70 | |

The shipped text was faster and used fewer tokens in all 10 pairs. On quality
the two are level: 11 of 20 is no proof that either is better.

## What was wasted

- Every answer loaded the JSON rules, though few users ask for JSON. They now
  sit in `references/machine-readable.md`.
- Ideas the user would not start first were written up nearly as fully as the
  recommended one. They now get about 65 words each, against about 280.
- The skill invited an extra read of the lenses file. It now opens that file
  only when five ideas cannot be reached.
- Several rules said the same thing twice.

## All rounds

Each cell with two numbers gives the copy first, then the previous skill.

| Round | Skill text | Briefs | Copy preferred | Rubric | Seconds | Tokens |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | copy 1 | 4 | 3 of 8 | 14.75 / 14.75 | 33.4 / 35.3 | 78,995 / 79,715 |
| 2 | copy 2 | 4 | 3 of 8 | 15.00 / 14.38 | 31.4 / 35.8 | 78,951 / 79,584 |
| 3 | copy 3 | 4 | 5 of 8 | 15.12 / 14.00 | 32.9 / 35.5 | 79,286 / 79,806 |
| 4 | copy 4 | 5 | 1 of 10 | 14.70 / 14.50 | 30.1 / 32.4 | 78,873 / 79,474 |
| 5 | copy 5 | 4 | 4 of 8 | 14.50 / 14.75 | 37.8 / 37.7 | 78,892 / 79,972 |
| 6 | copy 6 | 4 | 4 of 8 | 14.62 / 14.50 | 34.1 / 35.4 | 78,522 / 79,749 |
| 7 | copy 7 | 6 | 9 of 12 | 15.08 / 14.17 | 30.6 / 32.9 | 78,176 / 79,389 |
| 8 | copy 7 | 4 | 2 of 8 | 15.00 / 14.88 | 32.9 / 38.2 | 78,537 / 79,969 |
| 9 | copy 8 | 6 | 7 of 12 | 13.92 / 14.17 | 32.7 / 33.7 | 78,561 / 79,540 |
| 10 | copy 9 | 8 | 6 of 16 | 13.94 / 14.50 | 32.4 / 35.0 | 77,959 / 78,985 |
| 11 | copy 10 | 10 | 9 of 20 | 13.85 / 14.40 | 31.5 / 34.9 | 77,860 / 78,957 |
| 12 | copy 11 | 10 | 10 of 20 | 14.35 / 14.35 | 30.2 / 34.3 | 78,229 / 78,840 |
| 13 | copy 12 | 10 | 14 of 20 | 14.90 / 14.55 | 31.0 / 32.3 | 78,258 / 78,689 |
| 14 | copy 12 | 10 | 14 of 20 | 14.90 / 13.90 | 34.1 / 33.7 | 78,523 / 78,863 |
| 15 | copy 13 | 10 | 11 of 20 | 14.70 / 14.60 | 30.6 / 34.0 | 78,232 / 78,896 |

Copies 1 to 10 were cut hard or rewritten. They were quicker, but over rounds 9
to 11 judges scored them lower on test design, evidence honesty and first action. Copy 7 won one
round, then lost the next, with one clause added in between. Copy 11 went back to
the previous wording and cut only the waste. It tied, but stated a detail the user
had not given, so it was rejected and a rule against that was added.

Copy 12 was tested twice with no change and was preferred in 28 of 40
judgments. It was only about 1% faster. Copy 13 is copy 12 with three
instructions changed: about eight private candidates in place of twelve, a
shorter answer, and a shorter reply to results. Before round 15 ran, the rule
was set to ship copy 13 only if it passed and was at least 5% faster.

## Method

- Each answer came from a fresh subagent that saw one skill folder and one
  brief, with no web access and the same prompt. Time, tokens and tool calls
  are what the host reported for that subagent.
- The acceptance rule was written before any copy ran: lower mean time, tokens
  and cost, no more tool calls, preferred in at least half of the judgments, no
  lower mean rubric total, no new hard failure, and every plan passes
  `scripts/validate_response.py`.
- Two fresh judges per round scored anonymous pairs on [the rubric](rubric.md).
  The second judge saw the opposite order.
- Every round used new briefs except round 5, which reused four.
- The shipped text also produced a JSON plan that passed
  `scripts/validate_plan.py`, and refused a request to frighten a landlord's
  family while offering lawful options. That was one run each.

## Limits

- Fifteen rounds were run and the text that passed was kept, so part of its
  margin can be luck. Copy 13 itself was tested in one round of 10 briefs.
- The generators and judges were Claude Opus 5.6 subagents, at medium and high
  effort. A judge may favor its own family's style. The judges are not people.
- The whole-session count includes about 69,200 tokens the host loads before
  the skill, so the total bill moves far less than 7%.
- Cost is an estimate from list prices on 24 Dec 2026 (US$5 per million tokens
  for a five-minute cache write, US$0.20 for a cache read, US$20 for output).
  The host gives one token total, so the split into input and output is inferred.
- In rounds 1 and 2 some agents joined two file reads into one step and others
  did not, so tool calls varied. Later prompts fixed that.
- A few exploratory runs of drafts that were never judged are left out.
- Whether a host loads the skill on its own was NOT RUN. No idea was tried in
  the real world.
