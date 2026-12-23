#!/usr/bin/env python3
"""Watchdog beside the capo/worker pair: a plain script, no model, no turns. It reads the worker transcript and the capo
transcript's modification time, keeps ~/.claude/crew/<KEY>/board.md up to date with facts, and sends an OS notification
straight to the user when the pair needs a human:
  WAITING  the worker ended its turn and waits, and the capo has not written anything since, for --wait-min minutes
           (the capo crashed, was closed, or its monitor died);
  STALLED  the worker is mid-turn and its transcript has not changed for --stall-min minutes (a permission prompt such as
           the stop-list guard, a hung command, or a very long one);
  CONTEXT  the worker's main-thread context crossed --ctx-alert tokens.
Each alert fires once and re-arms when its condition clears. Notifications: Windows balloon, macOS osascript,
Linux notify-send, else a terminal bell on stderr. Nothing is sent over the network.
The capo transcript comes from --capo, else from ~/.claude/crew/<KEY>/capo.txt.
--detach starts it in the background (once: a fresh board.md heartbeat means one is already running). --stop ends it.
It also exits when the worker transcript has not changed for --exit-hours.
Usage: watchdog.py KEY [WORKER.jsonl] [--capo CAPO.jsonl] [--wait-min 10] [--stall-min 15] [--ctx-alert 150000]
                   [--interval 30] [--exit-hours 8] [--detach | --stop | --once] [--dry]"""
import json, os, shutil, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import claude_home  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except AttributeError:
    pass

VALUE_FLAGS = ("--capo", "--wait-min", "--stall-min", "--ctx-alert", "--interval", "--exit-hours")


def flag(argv, name, default):
    return argv[argv.index(name) + 1] if name in argv and argv.index(name) + 1 < len(argv) else default


def positional(argv):
    out, skip = [], False
    for a in argv:
        if skip:
            skip = False
        elif a in VALUE_FLAGS:
            skip = True
        elif not a.startswith("--"):
            out.append(a)
    return out


def ts(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def mtime(p):
    try:
        return os.path.getmtime(p)
    except OSError:
        return None


def ago(t, now):
    if t is None:
        return "never"
    m = int((now - t) // 60)
    return f"{m} min ago" if m < 120 else f"{m // 60} h ago"


class Worker:
    """Incremental reader of the worker transcript: only the facts the board and the alerts need."""

    def __init__(self, path):
        self.path, self.pos, self.buf = path, 0, b""
        self.waiting_since = None  # end of the worker's last turn, while no new input has come
        self.ctx = self.out_tokens = 0
        self.model = ""

    def read(self):
        try:
            with open(self.path, "rb") as f:
                f.seek(self.pos)
                data = f.read()
        except OSError:
            return
        self.pos += len(data)
        lines = (self.buf + data).split(b"\n")
        self.buf = lines.pop()
        for raw in lines:
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            if d.get("isSidechain"):
                continue
            m = d.get("message") or {}
            if d.get("type") == "user":
                self.waiting_since = None
            elif d.get("type") == "assistant":
                u = m.get("usage") or {}
                if u:
                    self.ctx = u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0) + u.get("cache_creation_input_tokens", 0)
                    self.out_tokens += u.get("output_tokens", 0)
                self.model = m.get("model") or self.model
                self.waiting_since = ts(d.get("timestamp")) if m.get("stop_reason") == "end_turn" else None


def notify(msg, dry):
    if dry:
        print("ALERT: " + msg, flush=True)
        return
    env = dict(os.environ, CREW_MSG=msg)
    try:
        if sys.platform == "win32":
            ps = ("Add-Type -AssemblyName System.Windows.Forms; $n=New-Object System.Windows.Forms.NotifyIcon; "
                  "$n.Icon=[System.Drawing.SystemIcons]::Warning; $n.Visible=$true; "
                  "$n.ShowBalloonTip(15000,'crew-capo',$env:CREW_MSG,'Warning'); Start-Sleep 15; $n.Dispose()")
            subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps], env=env,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return
        if sys.platform == "darwin":
            subprocess.Popen(["osascript", "-e", 'display notification (system attribute "CREW_MSG") with title "crew-capo" sound name "Ping"'], env=env)
            return
        if shutil.which("notify-send"):
            subprocess.Popen(["notify-send", "crew-capo", msg], env=env)
            return
    except OSError:
        pass
    sys.stderr.write("\a" + msg + "\n")


def check(key, w, capo, now, cfg, fired):
    """Returns (board text, new alerts). `fired` keeps alerts that are on, so each fires once until its condition clears."""
    w.read()
    w_mt, c_mt = mtime(w.path), (mtime(capo) if capo else None)
    cond = {}
    if w.waiting_since is not None:
        capo_reacted = c_mt is not None and c_mt > w.waiting_since + 5
        if not capo_reacted and now - w.waiting_since >= cfg["wait"]:
            who = "the capo has not written since" if capo else "no capo transcript is known"
            cond["WAITING"] = f"{key}: the worker has waited {int((now - w.waiting_since) // 60)} min and {who}. Check the capo terminal."
    elif w_mt is not None and now - w_mt >= cfg["stall"]:
        cond["STALLED"] = (f"{key}: the worker is mid-turn and silent for {int((now - w_mt) // 60)} min. "
                           "It may wait for your approval in its terminal, or a command hangs.")
    if w.ctx >= cfg["ctx"]:
        cond["CONTEXT"] = f"{key}: worker context is {w.ctx} tokens (alert at {cfg['ctx']})."
    new = [cond[k] for k in cond if k not in fired]
    for k in list(fired):
        if k not in cond:
            del fired[k]
    for k in cond:
        fired.setdefault(k, now)
    state = (f"waiting since {ago(w.waiting_since, now)}" if w.waiting_since is not None
             else "no transcript yet" if w_mt is None else "working")
    stamp = datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")
    rows = [
        f"# crew-capo board: {key}",
        "",
        f"Updated: {stamp} (watchdog pid {os.getpid()})",
        "",
        "| | |",
        "|---|---|",
        f"| Worker state | {state} |",
        f"| Worker last write | {ago(w_mt, now)} |",
        f"| Worker context | {w.ctx} tokens |",
        f"| Worker output so far | {w.out_tokens} tokens |",
        f"| Worker model | {w.model or 'unknown'} |",
        f"| Capo last write | {ago(c_mt, now) if capo else 'unknown (no --capo, no capo.txt)'} |",
        f"| Alerts on | {', '.join(sorted(fired)) or 'none'} |",
        "",
        f"Worker transcript: `{w.path}`",
        f"Capo transcript: `{capo or '-'}`",
        "",
    ]
    return "\n".join(rows), new


def main(argv):
    args = positional(argv)
    if not args:
        sys.exit(__doc__)
    key = args[0]
    crew = claude_home() / "crew" / key
    crew.mkdir(parents=True, exist_ok=True)
    board, stop = crew / "board.md", crew / "watchdog.stop"
    interval = float(flag(argv, "--interval", "30"))
    if "--stop" in argv:
        stop.write_text("stop", encoding="utf-8")
        print(f"asked the watchdog for {key} to stop")
        return
    if len(args) < 2:
        sys.exit("worker transcript is required")
    if "--detach" in argv:
        b = mtime(board)
        if b is not None and time.time() - b < 3 * interval and not stop.exists():
            print(f"a watchdog for {key} is already running; board: {board}")
            return
        stop.unlink(missing_ok=True)
        child = [sys.executable, os.path.abspath(__file__)] + [a for a in argv if a != "--detach"]
        kw = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        if sys.platform == "win32":
            kw["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED_PROCESS | NEW_PROCESS_GROUP | NO_WINDOW
        else:
            kw["start_new_session"] = True
        subprocess.Popen(child, **kw)
        print(f"watchdog started for {key}; board: {board}")
        return
    capo = flag(argv, "--capo", "")
    cfg = {"wait": float(flag(argv, "--wait-min", "10")) * 60, "stall": float(flag(argv, "--stall-min", "15")) * 60,
           "ctx": int(flag(argv, "--ctx-alert", "150000"))}
    exit_after = float(flag(argv, "--exit-hours", "8")) * 3600
    dry, once = "--dry" in argv, "--once" in argv
    w, fired = Worker(args[1]), {}
    started = time.time()
    while True:
        if not capo and (crew / "capo.txt").exists():
            capo = (crew / "capo.txt").read_text(encoding="utf-8").strip()
        now = time.time()
        text, new = check(key, w, capo, now, cfg, fired)
        board.write_text(text, encoding="utf-8")
        for msg in new:
            notify(msg, dry)
        if once:
            return
        last = mtime(w.path) or started
        if stop.exists() or now - last > exit_after:
            stop.unlink(missing_ok=True)
            return
        time.sleep(interval)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except KeyboardInterrupt:
        pass
