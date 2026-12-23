#!/usr/bin/env python3
"""Scaffold a new crew agent and register it so the SessionStart routing mentions it.

Usage: add_agent.py NAME --description "..." --use-for "..." [--model ALIAS-OR-ID] [--tools "Read,Grep,Glob"]
                    [--brief "what the caller must give"] [--scope project|user] [--dir DIR]

Creates <scope>/agents/NAME.md from templates/agent-template.md and adds an entry to <scope>/crew.json,
where <scope> is <project>/.claude (default) or ~/.claude. Refuses to overwrite an existing agent.
"""
import json
import re
import sys
from pathlib import Path
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import claude_home  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent



def opt(args, name, default=None):
    if name in args:
        i = args.index(name)
        if i + 1 >= len(args):
            sys.exit(f"{name} needs a value")
        v = args[i + 1]
        del args[i:i + 2]
        return v
    return default


def main(argv):
    args = list(argv)
    desc = opt(args, "--description")
    use_for = opt(args, "--use-for")
    model = opt(args, "--model", "haiku")
    tools = opt(args, "--tools", "Read, Grep, Glob")
    brief = opt(args, "--brief", "")
    scope = opt(args, "--scope", "project")
    base = Path(opt(args, "--dir", Path.cwd()))
    if len(args) != 1 or not desc or not use_for:
        sys.exit(__doc__)
    name = args[0]
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,40}", name):
        sys.exit("NAME: lowercase letters, digits and '-', starting with a letter")
    if not re.fullmatch(r"[A-Za-z0-9._:\[\]-]+", model):
        sys.exit("--model: one alias or model id (haiku, sonnet, opus, inherit, a full id...)")
    if scope not in {"project", "user"}:
        sys.exit("--scope must be project or user")
    home = base / ".claude" if scope == "project" else claude_home()
    target = home / "agents" / f"{name}.md"
    if target.exists():
        sys.exit(f"{target} already exists; edit it by hand")
    text = (ROOT / "templates" / "agent-template.md").read_text(encoding="utf-8")
    text = text.replace("name: my-agent", f"name: {name}", 1).replace("model: haiku", f"model: {model}", 1)
    text = re.sub(r"(?m)^tools: .*$", lambda m: f"tools: {tools}", text, count=1)
    text = re.sub(r"(?m)^description: .*$", lambda m: f"description: {desc}", text, count=1)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    reg = home / "crew.json"
    data = json.loads(reg.read_text(encoding="utf-8")) if reg.exists() else {}
    agents = [e for e in data.get("agents", []) if e.get("agent") != name]
    entry = {"agent": name, "model": model, "use_for": use_for}
    if brief:
        entry["brief"] = brief
    agents.append(entry)
    data["agents"] = agents
    reg.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"created {target}\nregistered in {reg}\nNext: fill in the rules and the final-message shape in the agent file, then restart the session.")


if __name__ == "__main__":
    main(sys.argv[1:])
