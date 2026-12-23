"""Where Claude Code keeps its user files: $CLAUDE_CONFIG_DIR when set, else ~/.claude."""
import os
from pathlib import Path


def claude_home() -> Path:
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(env).expanduser() if env else Path.home() / ".claude"


def claude_json() -> Path:
    """The user state file (MCP servers, projects): inside $CLAUDE_CONFIG_DIR when set, else ~/.claude.json."""
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(env).expanduser() / ".claude.json" if env else Path.home() / ".claude.json"
