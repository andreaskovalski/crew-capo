# Experiment C: real tasks from a production codebase (solo vs crew vs capo)

Three rounds on tasks taken from the history of a private Angular/NgRx monorepo (several
thousand commits, about 30 libraries). The code is proprietary, so only the protocol and the
numbers are published here, not the code, the tasks or the transcripts.

## Setup

- Every session is an interactive Claude Code session (same pinned CLI version). It starts with an empty
  config dir and no user or project CLAUDE.md, has no network access, and runs on a frozen copy of the repository at the commit before the
  real fix (later history removed).
- All arms on Opus. `solo` = no plugin. `crew` = plugin agents (Haiku/Sonnet subagents) in the
  same session. `capo` = the crew plus a second supervising session (capo on Opus).
- Questions the sessions asked the user were answered by a fixed written policy, and each one was counted.
- Scoring was blind: an Opus judge saw anonymised reports and diffs, with
  words that give away the arm removed. Pairwise rounds ran two passes with the order swapped.

## Round 1: analysis task (no code change)

Root-cause analysis of a performance problem across several services. Judge rubric max 86 (+2 bonus).

| Pair | Scores (pass average) |
|---|---|
| solo vs crew, 3 pairs | 48.5 : 59.5, 47.0 : 54.0, 52.75 : 56.75 |
| crew vs capo | 51.25 : 57.0 |
| solo vs capo | 56.0 : 61.5 |

Cost / wall time: solo $4.4–7.1 / 9–13 min, crew $2.6–5.7 / 10 min, capo about $14 / 33 min.
The same solo report scored up to 3.5 points apart between judge runs. capo reports were about twice
as long, and the judge noted the length.

## Round 2: full-cycle bug fix (fix + tests + report)

A data-mixing bug that originally took several commits and review rounds. Each run got hidden tests, the existing test suites, lint, and a checklist of the
review-round findings from the original PR (R1–R5). 3 runs per arm.

| Arm | Mean cost | Mean time | Quality |
|---|---|---|---|
| solo | $4.43 | 15.6 min | all within noise: hidden tests and suites green in every arm; pairwise judge scores 73.5–80.5, ties or 1–2 point gaps in both directions |
| crew | $5.30 | 19.2 min | same; the one visible edge came from an independent reviewer call |
| capo | $12.30 | 28.4 min | same |

## Round 3: breadth task (pre-registered)

Find and fix every read failure that leaves the user with no feedback, across about ten libraries.
The task text does not list them. The oracle has 12 real items, 2 trap items (actions that are never dispatched)
and 2 quality points (no duplicate toasts). The judge was calibrated first on the reference fix
(12/12). Arms: solo vs crew with a mandatory code review before "done". 3 runs per arm. Decision rule set before
the runs: crew wins only if it covers at least 1 more item on average with no more harm.

| Mean of 3 | solo | crew |
|---|---|---|
| Items covered (of 12) | 11.0 | 10.83 |
| Items with a behaviour test | 11.0 | 10.67 |
| Harm (duplicates + traps touched + regressions) | 1.33 | 0.67–1.33 (judge inconsistency on one item) |
| Duplicate toasts avoided (runs) | 3 of 3 | 1 of 3 |
| Wall time | 30.6 min | 31.7 min |
| Cost | $15.60 | $14.71 |
| Peak context | 350k | 316k |

All 6 runs: suites green, lint clean, every new test shown to fail without the fix. All 6 missed the
same item, and 5 of 6 touched one trap. Verdict by the pre-registered rule: **no difference**.

## Conclusions

- **capo:** about 2–3x the cost and about 2x the wall time of a single session, with no measurable quality
  gain in round 2. In round 1 it scored 5.5–5.75 points above solo and crew. That is more than the judge noise
  (up to 3.5), but it rests on a single capo run, and its reports were twice as long, which may bias the judge. It is marked experimental.
- **crew:** in round 1 (analysis) it scored above solo in all 3 independent pairs (+11, +7, +4 points; judge
  noise up to 3.5). Rounds 2 and 3 (code changes) showed no difference. Cost ranged from about 20% higher (round 2) to lower (rounds 1 and 3), with a
  smaller main-session context. Its one consistent edge is an independent review of the diff, now
  mandatory. That review did not catch every gap: in round 3 it missed duplicate toasts that the solo runs fixed on their own.
- Samples are small (n = 1–3 per arm, one codebase). Treat every number here as preliminary.
