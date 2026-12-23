# Skill comparison, 23 Dec 2026

This compares the skill at commit `07777b4` ("previous") with the revision that
moved the study commands into a reference file and rewrote the method
("revised"). [Raw evidence](skill-comparison-2026-12-23.jsonl) holds every
brief, all 22 answers, the preferences and the text of the round 3 skill.

## Result

| Round | Skill compared with the previous one | Judgments that preferred the revision |
| --- | --- | --- |
| 1, briefs 1 to 4 | First draft | 3 of 8 |
| 2, briefs 5 to 8 | Second draft | 4 of 8 |
| 3, briefs 9 to 11 | Final text, less two sentences | 4 of 6 |

The first draft lost. Its ideas were more distinct, but the answers were longer
and its first step studied old records when it could have reached the people
being lost that week. Later drafts put the recommendation first, asked for a
threshold with no gap between success and stop, and preferred a first move that
acts on what is live now.

In round 3 both judges scored test design 9 against 7 on both planning briefs.
Judges called nearly every margin narrow in all three rounds. No judge
recorded a hard constraint broken or a reached stop condition ignored. One
judge noted a minor invented fact in one answer from the previous skill.

| | Previous | Revised |
| --- | --- | --- |
| Words in `SKILL.md` | 2,114 | 1,733 |
| Mean words per planning answer, round 3 | 1,385 | 1,302 |
| Planning answers that passed the shape check, all rounds | 6 of 8 | 7 of 8 |

The revised failure was in round 2: four ideas left out Evidence status. The
text now says every idea carries all seven fields, and both round 3 planning
answers passed.

## Method

- Each answer came from a fresh subagent that saw one skill folder and one
  brief, with no web access. The arms had neutral names.
- The dimensions were written before any answer existed. Two fresh judges per
  round saw anonymous pairs with the order varied by brief.
- Briefs 4, 8 and 11 bring back a test result. The others ask for a plan.
- Each round used new briefs, because the earlier ones had shaped the edits.

## Limits

- The generators and judges were Claude subagents of one session model. The
  serving configuration was not recorded. A judge may favor its own family's style.
- Eleven briefs is a small sample, with one answer per brief and skill.
- This follows written instructions. Whether a host loads the skill on its own
  was NOT RUN, and the skill description changed in this revision.
- After round 3 two sentences were added to the results section: restate the bar
  when the normal rate turns out to be different, and do not treat the planned
  end of a test as a stop condition. They were not tested.
- The round 1 and 2 drafts were not kept. No idea was tried in the real world.
