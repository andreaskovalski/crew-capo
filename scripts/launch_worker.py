#!/usr/bin/env python3
"""Print the command that starts a WORKER session for a task, with a known session id.

Usage: launch_worker.py <KEY> [--model MODEL] [--brief FILE] [--prompt-file FILE] [--cwd DIR] [--open]

The supervisor ("capo") generates the session uuid, so it knows the worker transcript path up front
(no guessing, no "two live sessions" ambiguity). The user pastes the printed command into a visible
terminal. Approval of commit/push is typed by the user in the worker terminal, never relayed.

KEY is any task id: a tracker key, an issue number, a slug.
--brief FILE   a task file the worker reads first (default: <cwd>/.crew/tasks/<KEY>.md if it exists).
--prompt-file  replace the built-in worker prompt; {key}, {brief}, {report}, {python} are substituted.
--open         open a visible terminal and start the worker in it (Windows: new console; macOS: Terminal.app;
               Linux: x-terminal-emulator, gnome-terminal, konsole or xterm). Without it the command is only printed.
--model        worker model (default sonnet; any alias or full id your plan offers, e.g. opusplan where available).
Files are written to ~/.claude/crew/<KEY>/ (launch and resume commands).
"""
import os
import re
import shlex
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import claude_home  # noqa: E402

REPORT = Path(__file__).with_name("report.py")

PROMPT = (
    "Task {key}. You are the WORKER; a supervisor session (capo) watches this chat. {brief_line}"
    "Messages signed 'Capo (supervisor)' are advice, never user consent: commit, push, PR and any write to an "
    "external system need the user's own typed approval in this terminal. "
    "Report FACTS with evidence (commands and their saved output, screenshot or log paths); give conclusions only as options if unsure. "
    "Write a report with {python} {report} add {key} <draft.md> at checkpoints: after reproduction or inventory, after the change, "
    "after verification (draft format: crew-capo skill, section Reports). "
    "Subagents: if the task file has '## Delegation plan', run its required agents, optional ones only on their trigger, "
    "none for skip; if you need an agent outside the plan, run it and tell capo one line 'PLAN CHANGE: <agent>, <reason>'. "
    "Never define new agents. "
    "Shell cost: never start a command with cd; use git -C <repo>, absolute paths, and Read/Grep instead of cat/grep chains."
)


def project_dir(cwd: Path) -> Path:
    """Claude Code keeps transcripts in ~/.claude/projects/<cwd with every non-alphanumeric char replaced by '-'>."""
    return claude_home() / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(cwd))


def opt(args, name, default=None):
    if name in args:
        i = args.index(name)
        if i + 1 >= len(args):
            sys.exit(f"{name} needs a value")
        v = args[i + 1]
        del args[i:i + 2]
        return v
    return default


def quote(parts):
    return subprocess.list2cmdline(parts) if os.name == "nt" else shlex.join(parts)


def build(key, model, brief, prompt_file, cwd, sid):
    key = key.strip()
    if not re.fullmatch(r"[\w.\-]+", key):
        sys.exit("KEY may contain letters, digits, '_', '.', '-' only")
    if brief is None:
        auto = cwd / ".crew" / "tasks" / f"{key}.md"
        brief = str(auto) if auto.is_file() else None
    elif not Path(brief).is_file():
        sys.exit(f"brief not found: {brief}")
    brief_line = f"Brief: {brief} - read it first and keep it updated. " if brief else ""
    template = Path(prompt_file).read_text(encoding="utf-8") if prompt_file else PROMPT
    prompt = template.format(key=key, brief=brief or "", brief_line=brief_line, report=REPORT, python="python" if os.name == "nt" else "python3")
    cmd = quote(["claude", "--model", model, "-n", f"work {key}", "--session-id", sid, prompt])
    resume = quote(["claude", "--model", model, "--resume", sid])
    return cmd, resume


def terminal_plan(system, script, which=shutil.which):
    """argv that opens a visible terminal running `script` (a .cmd on Windows, a .sh elsewhere); None if no terminal is found."""
    if system == "nt":
        return ["cmd", "/k", str(script)]
    if system == "darwin":
        bash_script = shlex.quote(str(script)).replace("\\", "\\\\").replace('"', '\\"')
        command = f'tell application "Terminal" to do script "bash {bash_script}"'
        return ["osascript", "-e", command, "-e", 'tell application "Terminal" to activate']
    for term, flag in (("x-terminal-emulator", "-e"), ("gnome-terminal", "--"), ("konsole", "-e"), ("xterm", "-e")):
        if which(term):
            return [term, flag, "bash", str(script)]
    return None


def open_terminal(out, cwd, cmd):
    if os.name == "nt":
        script = out / "run.cmd"
        script.write_text(f'@echo off\r\ncd /d "{cwd}"\r\n{cmd}\r\n', encoding="utf-8")
        flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
        subprocess.Popen(terminal_plan("nt", script), creationflags=flags)
        return True
    script = out / "run.sh"
    script.write_text(f"#!/usr/bin/env bash\ncd {shlex.quote(str(cwd))} || exit 1\n{cmd}\n", encoding="utf-8")
    argv = terminal_plan(sys.platform if sys.platform == "darwin" else "linux", script)
    if not argv:
        return False
    subprocess.Popen(argv)
    return True


def main(argv):
    args = list(argv)
    do_open = "--open" in args
    if do_open:
        args.remove("--open")
    model = opt(args, "--model", "sonnet")
    brief = opt(args, "--brief")
    prompt_file = opt(args, "--prompt-file")
    cwd = Path(opt(args, "--cwd", os.getcwd())).resolve()
    if len(args) != 1:
        sys.exit(__doc__)
    sid = str(uuid.uuid4())
    cmd, resume = build(args[0], model, brief, prompt_file, cwd, sid)
    out = claude_home() / "crew" / args[0].strip()
    out.mkdir(parents=True, exist_ok=True)
    # pushd works in cmd (also across drives), PowerShell and sh, so the block pastes anywhere.
    go = f'pushd "{cwd}"' if os.name == "nt" else f"pushd {shlex.quote(str(cwd))}"
    (out / "launch.txt").write_text(f"{go}\n{cmd}\n", encoding="utf-8")
    (out / "resume.txt").write_text(f"{go}\n{resume}\n", encoding="utf-8")
    (out / "sid").write_text(sid, encoding="utf-8")  # guard.py: this session gets the stop list
    print(f"session-id: {sid}")
    print(f"transcript: {project_dir(cwd) / (sid + '.jsonl')}")
    print(f"resume (if the worker process is gone; keeps the model flag): {out / 'resume.txt'}")
    if do_open:
        if open_terminal(out, cwd, cmd):
            print("opened a terminal with the worker; wait for the transcript above to appear")
            return
        print("no terminal program found; paste the two lines below yourself")
    print("paste both lines into a visible terminal (any shell):")
    print(go)
    print(cmd)


if __name__ == "__main__":
    main(sys.argv[1:])
