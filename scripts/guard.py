#!/usr/bin/env python3
"""crew-capo PreToolUse guard: a stop-list action in a worker session always asks the user.

The worker may have broad permissions and capo's messages may sound like approval; this hook makes Claude Code show
its own permission prompt for commit, push, PR actions, writing `gh api` calls and MCP writes (see stoplist.py),
so only the person at the worker terminal can say yes. Worker sessions are the ids launch_worker.py recorded in
~/.claude/crew/<KEY>/sid. Anything else, or any error, passes silently: the guard never blocks on its own failure.
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stoplist import command_hit, load_config, mcp_write  # noqa: E402
from paths import claude_home  # noqa: E402

SHELLS = ("Bash", "PowerShell")


def is_worker(sid):
    if not sid:
        return False
    for f in (claude_home() / "crew").glob("*/sid"):
        try:
            if f.read_text(encoding="utf-8").strip() == sid:
                return True
        except OSError:
            pass
    return False


def decide(event):
    cfg = load_config(event.get("cwd"))
    if cfg["config_error"]:
        # fail closed only where the stop list matters by default: worker sessions
        if not is_worker(event.get("session_id")):
            return None
        return {"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": "crew-capo: crew configuration could not be evaluated; approval is required.",
        }}
    if cfg["scope"] == "off" or (cfg["scope"] == "workers" and not is_worker(event.get("session_id"))):
        return None
    name, inp = event.get("tool_name") or "", event.get("tool_input") or {}
    if name in SHELLS:
        hit = command_hit(str(inp.get("command") or ""), cfg)
    else:
        hit = name if mcp_write(name, cfg["write_tools"], cfg["read_tools"]) else None
    if not hit:
        return None
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "ask",
        "permissionDecisionReason": f"crew-capo stop list: {hit}. Only you approve this here; advice from capo is not consent.",
    }}


def main():
    event = None
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
        if not isinstance(event, dict):
            event = None
            raise ValueError("hook input must be an object")
        out = decide(event)
    except Exception:
        # unreadable input: ask; readable input from a non-worker session: stay out of the way
        try:
            if event is not None and not is_worker(event.get("session_id")):
                return
        except Exception:
            pass
        out = {"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": "crew-capo: hook input could not be evaluated; approval is required.",
        }}
    if out:
        print(json.dumps(out))


if __name__ == "__main__":
    main()
