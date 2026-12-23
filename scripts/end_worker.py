#!/usr/bin/env python3
"""End a worker session once its task is over (PR merged or closed, or a task without a PR is booked).
It finds the worker's session id in ~/.claude/crew/<KEY>/sid, refuses while the worker is mid-turn (unless --force),
stops the watchdog, ends the worker's claude process (found by its --session-id on the command line; nothing else is
touched) and removes the sid file, so the stop list no longer applies to that id. The transcript stays, so the session
can still be reopened with `claude --resume <sid>`.
Usage: end_worker.py KEY [--force] [--dry]"""
import os, signal, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from watchdog import Worker  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import claude_home  # noqa: E402

NAMES = ("claude", "node")  # the CLI runs as a native binary or under node


def find_transcript(sid):
    root = claude_home() / "projects"
    return next(root.glob(f"*/{sid}.jsonl"), None) if root.exists() else None


def process_line_matches(line, sid):
    return sid in line and ("--session-id" in line or "--resume" in line)


def processes(sid):
    """(pid, name) of claude processes whose command line names this session id."""
    if os.name == "nt":
        ps = ("Get-CimInstance Win32_Process | Where-Object { ($_.CommandLine -like '*--session-id*" + sid +
              "*') -or ($_.CommandLine -like '*--resume*" + sid + "*') } | "
              "ForEach-Object { \"$($_.ProcessId) $($_.Name)\" }")
        try:
            out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                                 timeout=60).stdout
        except (OSError, subprocess.SubprocessError):
            return []
    else:
        try:
            out = subprocess.run(["ps", "-eo", "pid=,comm=,args="], capture_output=True, text=True, timeout=30).stdout
        except (OSError, subprocess.SubprocessError):
            return []
        out = "\n".join(" ".join(l.split()[:2]) for l in out.splitlines()
                        if process_line_matches(l, sid))
    found = []
    for line in out.splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2 and parts[0].isdigit() and parts[1].lower().startswith(NAMES):
            if int(parts[0]) != os.getpid():
                found.append((int(parts[0]), parts[1]))
    return found


def kill(pid):
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    else:
        os.kill(pid, signal.SIGTERM)


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    if not args:
        print(__doc__)
        return 2
    key, force, dry = args[0], "--force" in argv, "--dry" in argv
    crew = claude_home() / "crew" / key
    sid_file = crew / "sid"
    if not sid_file.exists():
        print(f"no worker recorded for {key} (no {sid_file})")
        return 1
    sid = sid_file.read_text(encoding="utf-8").strip()
    transcript = find_transcript(sid)
    if transcript and not force:
        w = Worker(transcript)
        w.read()
        if w.waiting_since is None:
            print(f"worker {sid} is mid-turn or has unanswered input; not ending it (use --force after checking)")
            return 1
    procs = processes(sid)
    if dry:
        print(f"would stop the watchdog, end {procs or 'no running process'} and remove {sid_file}")
        return 0
    (crew / "watchdog.stop").write_text("stop", encoding="utf-8")
    for pid, _ in procs:
        kill(pid)
    sid_file.unlink(missing_ok=True)
    print(f"ended worker {sid}: {len(procs)} process(es); resume later with: claude --resume {sid}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
