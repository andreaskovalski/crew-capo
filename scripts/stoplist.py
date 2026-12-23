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
import os
import re
import shlex
import sys
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import claude_home  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
WRITE_VERB = re.compile(r"^(create|update|delete|remove|add|edit|send|post|put|patch|merge|transition|assign|comment|publish|upload|write|set|move|close|reopen|approve|submit)", re.I)
# git options before the verb (-C <dir>, -c k=v, --no-pager ...) must not hide it
EXT = re.compile(r"\b((?:git|git\.exe|git\.cmd|git\.bat)(\s+(-[Cc]\s+\S+|--?[\w-]+(=\S+)?))*\s+(commit|push)|(?:gh|gh\.exe|gh\.cmd|gh\.bat) pr (create|edit|comment|merge|review|close|ready))\b", re.I)
GH_API_WRITE = re.compile(r"(?:^|\s)-X\s*['\"]?(POST|PATCH|PUT|DELETE)\b|(?:^|\s)--method(?:=|\s+)['\"]?(POST|PATCH|PUT|DELETE)\b", re.I)
GH_API_GET = re.compile(r"(?:^|\s)(?:-X\s*|--method(?:=|\s+))['\"]?GET\b", re.I)
# fields make gh send POST unless the method is set to GET explicitly
GH_API_FIELDS = re.compile(r"(?:^|\s)(?:-f|-F|--field|--raw-field|--input)(?:=|\s)")
GIT_MUTATION = {"commit", "push"}
# git global options that take their value as the next token
GIT_OPT_ARG = {"-c", "--git-dir", "--work-tree", "--namespace", "--super-prefix", "--config-env", "--exec-path"}


def gh_api_write(cmd):
    """True if any `gh api` segment of the command writes."""
    for seg in re.split(r"\|\||&&|[|;\n]", cmd):
        if not re.search(r"\bgh(?:\.exe|\.cmd|\.bat)?\s+api\b", seg, re.I):
            continue
        compact = re.sub(r"\s+", " ", seg)
        if GH_API_WRITE.search(compact):
            return True
        if GH_API_FIELDS.search(compact) and not GH_API_GET.search(compact):
            return True
        try:
            tokens = shlex.split(compact)
        except ValueError:
            tokens = compact.split()
        if "graphql" in tokens:
            for token in tokens:
                if re.search(r"\b(?:mutation|insert|update|delete|create|add|remove)\b", token, re.I):
                    return True
    return False


def git_mutation(cmd):
    """Recognize git mutations even when global options precede the subcommand."""
    for seg in re.split(r"\|\||&&|[|;\n]", cmd):
        compact = re.sub(r"\s+", " ", seg).strip()
        try:
            tokens = shlex.split(compact)
        except ValueError:
            tokens = compact.split()
        for i, token in enumerate(tokens):
            executable = Path(token).name.lower()
            if executable in {"git", "git.exe", "git.cmd", "git.bat"}:
                rest = tokens[i + 1:]
                j = 0
                while j < len(rest) and rest[j].startswith("-"):
                    j += 2 if rest[j] in GIT_OPT_ARG or rest[j] == "-C" else 1
                if j < len(rest) and rest[j].lower() in GIT_MUTATION:
                    return True
                break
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
    cfg = {"scope": "workers", "commands": [], "write_tools": set(), "read_tools": set(), "config_error": False}
    files = [ROOT / "registry.json", claude_home() / "crew.json"]
    if project_dir:
        files.append(Path(project_dir) / ".claude" / "crew.json")
    project_file = Path(project_dir) / ".claude" / "crew.json" if project_dir else None
    for p in files:
        try:
            data = json.loads(Path(p).read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("crew config must be an object")
            sl = data.get("stop_list") or {}
        except Exception:
            if p.exists():
                cfg["config_error"] = True
            continue
        project_scope = sl.get("scope")
        if p != project_file and project_scope in ("workers", "all", "off"):
            cfg["scope"] = project_scope
        elif p == project_file and project_scope in ("workers", "all"):
            cfg["scope"] = project_scope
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
    if git_mutation(cmd):
        return "git commit/push"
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
