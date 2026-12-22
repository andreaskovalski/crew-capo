"""crew-capo stop list: actions only the user may approve. Shared by guard.py (PreToolUse hook) and capo_watch.py.

Built in: git commit / git push, gh pr create|edit|comment|merge|review|close|ready, writing `gh api` calls,
and MCP tools whose name starts with a write verb (create, update, delete, send, post, merge, comment, ...).
Tune it in crew.json, merged in this order (lists are added up, "scope" is taken from the last file that sets it):
  1. <plugin>/registry.json   2. ~/.claude/crew.json   3. <project>/.claude/crew.json
  {"stop_list": {
     "scope": "workers",                 # workers (default): sessions started by launch_worker; all: every session; off
     "commands": ["\\bnpm publish\\b"],   # extra shell command regexes
     "write_tools": ["tracker_transition"],  # extra MCP tool names that write
     "read_tools": ["get_comments"]       # MCP tool names that only look like writes
  }}
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WRITE_VERB = re.compile(r"^(create|update|delete|remove|add|edit|send|post|put|patch|merge|transition|assign|comment|publish|upload|write|set|move|close|reopen|approve|submit)", re.I)
# git options before the verb (-C <dir>, -c k=v, --no-pager ...) must not hide it
EXT = re.compile(r"\b(git(\s+(-[Cc]\s+\S+|--?[\w-]+(=\S+)?))*\s+(commit|push)|gh pr (create|edit|comment|merge|review|close|ready))\b")
GH_API_WRITE = re.compile(r"(-X|--method)\s*['\"]?(POST|PATCH|PUT|DELETE)|\s(-f|-F|--field|--raw-field|--input)[\s=]", re.I)


def gh_api_write(cmd):
    """True if any `gh api` segment of the command writes (explicit method or fields, which make gh POST)."""
    for seg in re.split(r"\|\||&&|[|;\n]", cmd):
        if re.search(r"\bgh api\b", seg) and GH_API_WRITE.search(seg) and not re.search(r"(-X|--method)\s*['\"]?GET", seg, re.I):
            return True
    return False


def mcp_write(name, write=(), read=()):
    """MCP tool names look like mcp__<server>__<tool>; a write if the tool name starts with a write verb."""
    if not name.startswith("mcp__"):
        return False
    tool = name.split("__")[-1]
    if tool in read:
        return False
    return tool in write or bool(WRITE_VERB.match(tool))


def load_config(project_dir=None):
    cfg = {"scope": "workers", "commands": [], "write_tools": set(), "read_tools": set()}
    files = [ROOT / "registry.json", Path.home() / ".claude" / "crew.json"]
    if project_dir:
        files.append(Path(project_dir) / ".claude" / "crew.json")
    for p in files:
        try:
            sl = json.loads(Path(p).read_text(encoding="utf-8")).get("stop_list") or {}
        except Exception:
            continue
        if sl.get("scope") in ("workers", "all", "off"):
            cfg["scope"] = sl["scope"]
        for pat in sl.get("commands") or []:
            try:
                cfg["commands"].append(re.compile(pat))
            except re.error:
                pass
        cfg["write_tools"] |= set(sl.get("write_tools") or [])
        cfg["read_tools"] |= set(sl.get("read_tools") or [])
    return cfg


def command_hit(cmd, cfg):
    """The stop-list reason for a shell command, or None."""
    m = EXT.search(cmd)
    if m:
        return m.group(0)
    if gh_api_write(cmd):
        return "gh api write"
    for rx in cfg["commands"]:
        m = rx.search(cmd)
        if m:
            return m.group(0)
    return None
