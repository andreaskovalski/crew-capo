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

- **capo:** in round 1 it cost about 2–3x as much and took about 2.5–3.7x as long as solo; in round 2
  it cost 2.8x as much and took 1.8x as long, with no measured quality difference. In round 1 it scored
  5.5–5.75 points above solo and crew, but that result comes from a single capo run. The reported
  3.5-point variation for one solo report is not enough to establish a noise range for the comparison;
  capo reports were also about twice as long, which may bias the judge. Round 3 did not include capo.
  The evidence does not establish either a repeatable quality gain or no possible gain.
- **crew:** in round 1, crew scored above solo in all three analysis-task pairs (+11, +7, +4 points).
  Rounds 2 and 3 were broadly similar, with some quality measures favoring solo; samples are too small to
  claim general quality parity or superiority. Cost ranged from about 20% higher in round 2 to about 6%
  lower in round 3, and crew used a smaller main-session context in round 3. Independent review is part
  of the workflow, but round 3 does not show it as a consistent quality edge: solo avoided duplicate
  toasts in all three runs, compared with one of three crew runs.
- Samples are small (n = 1–3 per arm, one codebase). Treat every number here as preliminary.
