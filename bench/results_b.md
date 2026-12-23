# Experiment B: multi-stage session (protocol fixed before the runs)

Task: the X fixture (120 jobs, pool leak in one job, large logs), worked in one
session over 5 steps sent with `--resume`: root cause, fix, regression test,
log report (report.json), pool context manager plus refactor. Each step has an
automatic check (`fixture.check_b`). If a check fails, one fix-up prompt is
sent; that counts as one intervention.

Variants: `solo` (no plugin), `crew-short` (plugin, default hook),
`crew-off` (plugin, hook silent). If agents never launch in crew-short,
`crew-roles` (short hook plus an explicit request to use the agents) is added.
3 sessions per variant, order rotated per rep. Model sonnet.

Metrics per session: cost including subagents (`total_cost_usd`), steps
accepted (after at most one fix-up), steps accepted on the first try,
interventions, subagents launched.

Decision rule: a crew variant earns its place over solo only if it accepts
more steps, or needs fewer interventions, at a mean cost no more than 25%
above solo. Otherwise solo is the recommendation for this kind of task.
3 sessions and one task: any result is preliminary.

## Results

Run 2026-12-23, model sonnet. Total spend about $9.05.

| variant | sessions | mean cost | accepted | first try | interventions | mean time | subagents |
|---|---|---|---|---|---|---|---|
| solo | 3 | $1.052 (1.008–1.093) | 15/15 | 15/15 | 0 | 56 s | none |
| crew-roles | 3 | $1.293 (0.993–1.682) | 15/15 | 15/15 | 0 | 116 s | 8 calls (doc-reader 5, test-writer 2, code-scout 1) |
| crew-short | 1 | $1.080 | 5/5 | 5/5 | 0 | 52 s | none |
| crew-off | 1 | $0.936 | 5/5 | 5/5 | 0 | 55 s | none |

Deviation from the plan: crew-short launched no agents in its first session,
so by the rule above crew-roles was added. crew-short and crew-off were not
repeated, because without delegation they only measure the hook text, which
experiment A already covered.

Verdict by the rule: every variant accepted every step with no
interventions, so crew-roles shows no gain in quality. Its cost is 23% above
solo (inside the 25% margin) and it takes about twice as long. Solo stays the
recommendation for this kind of task. Limits: one task, 3 sessions, and the
steps proved easy enough that the checks could not tell the variants apart.
A harder task, where solo fails some steps, is still untested.
