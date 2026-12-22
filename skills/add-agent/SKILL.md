---
name: add-agent
description: Add your own subagent to the crew, or extend one. Use when the user asks to "add an agent to the crew", "make a crew agent for X", or wants a new cheap worker for a recurring job (log analysis, migration checks, security review, release notes). Scaffolds the agent file from a template and registers it so the SessionStart routing mentions it.
argument-hint: "<agent-name> <what it should do>"
---

# Add an agent to the crew

An agent is one markdown file with a small header (name, description, model, tools) and rules. The crew routes work to it through `crew.json`.

1. Decide four things with the user, in one short message, and propose defaults instead of asking open questions:
   - the job in one sentence and when to delegate it (this becomes `description` and `use_for`);
   - the cheapest model that can do it: `haiku` for search and reading, `sonnet` for editing, browsers, tests, `opus` only for hard judgment;
   - the minimum tools: readers get `Read, Grep, Glob`; add `Bash` only for read-only commands; add `Edit, Write` only if it must change files; MCP tools are `mcp__<server>__<tool>`;
   - what the caller must put in the brief, and the shape of the final answer.
2. Scaffold (use `python` if `python3` is missing):
   `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/add_agent.py <name> --description "<...>" --use-for "<...>" --model <m> --tools "<...>" --brief "<...>"`
   Default scope is this project (`.claude/agents/` and `.claude/crew.json`); add `--scope user` for every project.
3. Open the created file and replace the template's placeholders: scope rules, cost rules, the final-message shape. A finished agent is short, names what it must never do, and ends with an exact answer format.
4. Tell the user to restart the session (agents and the routing table load at start), then try it once with a real question and read what it returns.

Examples to copy from: `${CLAUDE_PLUGIN_ROOT}/examples/` (a read-only security reviewer). The built-in agents in `${CLAUDE_PLUGIN_ROOT}/agents/` show the style.

To replace a built-in agent, create one with the same name in `.claude/agents/` and add `"disable": ["crew-capo:<name>"]` to `.claude/crew.json`.
To tune routing text only, edit `.claude/crew.json` by hand: an entry with the same `agent` name overrides the built-in one.
