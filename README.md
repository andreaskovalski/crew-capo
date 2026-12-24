# crew-capo

An agentic software factory for Claude Code: focused subagents for search, docs, browser checks, tests and review, an independent review pass before work is reported done, approval prompts for risky writes, and per-task token reports. It works with any language and stack. The agents are available to Claude through session instructions; they are not launched automatically.

- **Focused subagents.** Delegate code search, document reading, browser checks, test writing, or diff review when useful. The main session can stay focused on the task.
- **Review workflow.** Session instructions ask Claude to run one independent `code-reviewer` pass before reporting a code change done (skipped for a change of a few lines). This is guidance to the model, not an enforced completion gate.
- **Task usage reports.** Read token counts from local session transcripts by model, including subagent usage and compactions. Dollar estimates are optional and use rates you supply.
- **Optional capo supervisor (experimental, frozen).** A second Claude Code session monitors a worker, relays questions, and surfaces selected external-action attempts. It adds substantial cost and time. One analysis round scored capo above solo, but the small experiments do not establish a repeatable quality benefit ([bench/results_c.md](bench/results_c.md)). Use the crew without the capo by default.
- **Confirmation prompts for selected writes.** The worker hook asks before configured commits, pushes, PR writes, and outside-system writes. This is a workflow safeguard, not a security boundary: see [Stop list](#stop-list) for limitations.
- **Your own agents.** Add an agent with one command; the session-start routing table makes it available.

## Install

```
/plugin marketplace add andreaskovalski/crew-capo
/plugin install crew-capo@crew-capo
```

## Requirements

- Claude Code, and Python 3.9+ (standard library only) for the scripts and the session-start hook. Works on Windows, macOS and Linux; where `python3` is missing the hook tries `python`, then `py -3`, and the skill uses the same fallback.
- A terminal for the worker session. `launch_worker.py --open` opens one for you (Windows console, macOS Terminal, or x-terminal-emulator/gnome-terminal/konsole/xterm on Linux); otherwise you paste two printed lines into any shell.
- `gh` (GitHub CLI), logged in, only for PR watching (`pr_watch.py`).
- Models: no model name is required. Run the capo on the strongest model your plan offers. Workers default to `sonnet`; pass `--model` to `launch_worker.py` for any other alias or model id your plan has. The monitor then warns if the worker answers on a different model than it was launched with.
- **For `crew-capo:browser-verifier` only:** Node.js 18+, the Playwright MCP server registered under the name `playwright` (the agent's tools are named `mcp__playwright__browser_*`), and a Playwright browser.

```
claude mcp add playwright -- npx @playwright/mcp@0.0.88
npx playwright install chromium
```

Restart the session after adding the server. Without Playwright MCP the other four agents and the capo work as usual; `browser-verifier` simply has no tools. It opens its own browser profile and does not touch your tabs or sessions.

## The crew

| Agent | Model | Job |
|---|---|---|
| `crew-capo:code-scout` | Haiku | Read-only code search, git history, "where is X used" |
| `crew-capo:doc-reader` | Haiku | Long documents, logs, web research; returns a digest with sources and dates |
| `crew-capo:browser-verifier` | Sonnet | Reproduces or verifies one behaviour in a real browser (needs the Playwright MCP server) |
| `crew-capo:test-writer` | Haiku | Writes behaviour tests, proves each one fails without the fix, edits test files only |
| `crew-capo:code-reviewer` | Sonnet | Reviews the diff before commit or push: bugs, edge cases, unmet criteria, weak tests. Read-only |

At session start a hook tells the main chat which agent takes which job: by default one line per agent and two rules (do it yourself when the path is known or one search answers it; call a claim verified only when the check proves that exact claim). Set the environment variable `CREW_HOOK` to change this:

- `CREW_HOOK=full` adds a size scale and briefing rules: S (1-3 calls, known target) is done in the main chat, M (unknown location, several sources) goes to an agent, L (design decision, fix that failed twice) gets a plan first.
- `CREW_HOOK=off` prints nothing; the agents stay available.

The text is plain hook output; no model is called to estimate anything. Short is the default because the full text cost more in a local benchmark ([bench/results.md](bench/results.md)): 3 runs, one task, preliminary.

Agents are listed only where they apply. `browser-verifier` appears in the routing text only if the project root has `package.json`, `playwright.config.*` or `*.html`, or a `playwright` MCP server is configured (project `.mcp.json` or `~/.claude.json`). Claude Code still lists every agent; the filter only trims the routing text.

**Adaptive delegation.** An available agent is not an agent that must run. Before a worker starts, capo appends a `## Delegation plan` to the task file: the size (S/M/L), `required` agents with a reason, `optional` agents with a trigger, and `skip`. A size-S task gets `no agents`. The worker follows the plan. If it needs an agent outside the plan, it runs it and reports one `PLAN CHANGE: <agent>, <reason>` line. `task_cost.py` prints one `subagent <type>` line per agent type with its calls and work tokens, so you can see what delegation cost.

## The capo

> **Experimental, frozen.** In the full-cycle bug-fix round, capo cost 2.8x as much and took 1.8x as long as solo, with no measured quality difference. The analysis round scored capo higher than solo, but the experiment is too small to establish whether that is a repeatable gain. The third round did not include capo. See [bench/results_c.md](bench/results_c.md) for the protocol and limits. Use the crew without the capo by default.

Type `capo <task key>` in a new chat on your strongest model. The key is any id: `PROJ-142`, `issue-87`, `fix-login`.

1. `preflight.py` checks the supervisor's model and the plugin scripts.
2. `launch_worker.py` prints a command that starts the worker with a known session id, so its transcript is known up front. By default the capo opens that terminal for you (`--open`); if no terminal program is found it shows two lines to paste.
3. `capo_watch.py` follows the worker's transcript and reports only what needs a decision: the worker went idle, asked you a question, tried to commit or push, called an MCP tool that writes to an outside system, hit an error streak, got near the context limit, silently switched to the expensive model, or said "done" after editing code without running tests since (UNPROVEN DONE; the done-claim match is a keyword heuristic). It also warns when the transcript stops having the fields it reads; after a Claude Code update run `capo_watch.py <transcript> --check-format` on a recent transcript to confirm the watcher still understands it. `--summary` prints done claims, unproven claims, edits and test runs for a finished session.
4. `pr_watch.py` waits for the PR to merge at zero cost in turns.
5. `report.py` validates worker reports: every fact needs an existing evidence file, and the report carries sha256 receipts.
6. `task_cost.py` sums the tokens of the task from transcripts when it is done (`--prices FILE` adds dollars at your own rates).

7. `end_worker.py` ends the worker session once no PR is left to change. It stops the watchdog and ends only the claude process started with the worker's session id, and it refuses while the worker is mid-turn. The transcript stays, so `claude --resume <id>` still works.

**When it may pay off.** The capo carries its own context on every turn: the skill text, tool descriptions and worker events. On a test task with a six-line fix, it used more tokens than the worker it supervised. The available experiments do not show that the extra supervisor reliably improves outcomes, so consider it only when its monitoring and coordination are worth the additional time and cost to you. In Experiment C, crew was judged higher than solo in all three analysis-task pairs; on the bug-fix and breadth tasks, results were broadly similar, with small samples and some quality measures favoring solo. Cost ranged from about 20% higher to 6% lower in those code-task rounds, and crew used a smaller main-session context in the breadth task. These are preliminary results from one codebase, not a general performance guarantee. To measure it on your own project, replay fixed bugs from git history with the fix's tests hidden, run each task with and without the plugin in separate worktrees, and count the runs that pass the hidden tests; meanwhile, check `task_cost.py` on your own tasks.

The capo skill instructs the supervisor to check the worker's claims and issue a verdict (`READY FOR PR`, `READY WITH GAPS`, `NOT READY`). This is model-guided workflow, not an automated verification system. See [skills/capo/SKILL.md](skills/capo/SKILL.md) for the full rules.

## Watchdog

A capo can crash, be closed, or lose its monitor while the worker waits for an answer. `scripts/watchdog.py` is a plain
script (no model, no turns) that runs beside both sessions. The capo starts it detached after the monitor. It keeps
`~/.claude/crew/<KEY>/board.md` up to date (worker state, last writes, context, model, capo's last write) and sends an
OS notification to you, not to the capo:

- WAITING: the worker ended its turn and the capo has written nothing for `--wait-min` minutes (default 10);
- STALLED: a worker turn has not changed for `--stall-min` minutes (default 15), often a permission prompt such as the stop list;
- CONTEXT: the worker context crossed `--ctx-alert` tokens (default 150000).

Each alert fires once and re-arms when its condition clears. Notifications use a Windows balloon, macOS `osascript` or
Linux `notify-send`, and fall back to a terminal bell. It stops on `watchdog.py <KEY> --stop` or after `--exit-hours`
(default 8) without worker activity. Run it by hand with `--once --dry` to print the board and alerts.

## Stop list

Some actions only you approve: `git commit` and `git push`, `gh pr create/edit/comment/merge/review/close/ready`, `gh api` calls that write, and MCP tools whose names look like writes (`create_`, `update_`, `delete_`, `send_`, `post_`, `merge_` and so on).

Two things enforce this:

- The `PreToolUse` hook `scripts/guard.py` asks you before such an action runs, even if the worker's permissions would allow it. The question appears in the worker's own terminal, so a message from the capo can never count as your consent.
- `capo_watch.py` reports the attempt to the capo as `EXTERNAL ACTION`.

By default the guard applies only to worker sessions that `launch_worker.py` started; your other chats are not touched. Tune it in `~/.claude/crew.json` or `<project>/.claude/crew.json`:

```json
{
  "stop_list": {
    "scope": "workers",
    "commands": ["\\bnpm publish\\b", "\\bterraform apply\\b"],
    "write_tools": ["tracker_transition"],
    "read_tools": ["create_draft_preview"]
  }
}
```

- `scope`: `workers` (default), `all` (every session), or `off`. The project file wins over the user file.
- `commands`: extra regular expressions for shell commands. Lists from all files are added up.
- `write_tools` / `read_tools`: MCP tool names to treat as writes, or as reads despite a write-like name.

The guard asks; it does not deny. It has not been tested with `--dangerously-skip-permissions` or auto mode, where a hook's "ask" may not stop the action, so do not run workers in those modes.

## Add your own agent

Ask Claude "add an agent to the crew that reviews migrations", or run it yourself:

```
python3 scripts/add_agent.py migration-reviewer \
  --description "Reviews SQL migrations for locking and data loss. Read-only. Give it the migration path." \
  --use-for "Review a database migration for risk" \
  --model sonnet --tools "Read, Grep, Glob" \
  --brief "migration file path; expects findings as path:line"
```

This creates `.claude/agents/migration-reviewer.md` from [templates/agent-template.md](templates/agent-template.md) and registers it in `.claude/crew.json`. Fill in the rules, restart the session, and the routing table mentions it. Use `--scope user` for every project.

Routing comes from three files, merged in order (later wins by agent name): the plugin's `registry.json`, `~/.claude/crew.json`, `<project>/.claude/crew.json`. Add `"disable": ["crew-capo:test-writer"]` to drop a built-in agent. An entry may carry `"when": {"files": ["*.sql"], "mcp": ["postgres"]}`: it is listed only if a glob matches in the project root or such an MCP server is configured (either one is enough). Re-declare a built-in entry without `when` to always list it. `brief` is optional; leave it out when the agent's description already says what to give. A working example is in [examples/](examples/).

## What the plugin runs and sends

- A `SessionStart` hook runs `scripts/hook.py`, which reads the registry files and prints the routing text (short by default, see `CREW_HOOK`). It makes no network calls.
- A `PreToolUse` hook runs `scripts/guard.py` on shell and MCP tool calls (see [Stop list](#stop-list)). It reads only crew files and makes no network calls.
- The scripts read Claude Code transcripts under `~/.claude/projects/` and write launch commands and reports under `~/.claude/crew/`. Nothing is uploaded.
- `watchdog.py` runs as a detached local process and starts the OS notifier (`powershell`, `osascript` or `notify-send`) with the alert text. No network.
- `end_worker.py` lists processes (`Get-CimInstance` on Windows, `ps` elsewhere) and ends only the claude process whose command line carries the worker's session id.
- `pr_watch.py` and `preflight.py` call the `gh` CLI (read-only: `gh pr view`, `gh api` GET, `gh auth status`).
- The agents use only the tools listed in their files. `browser-verifier` uses Playwright MCP tools; `doc-reader` uses web fetch and search.
- No `npx` packages and no bundled MCP servers.

## Tests

```
python3 -m unittest discover -s tests
```

## License

MIT
