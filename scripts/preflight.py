#!/usr/bin/env python3
"""Usage: preflight.py [--self <supervisor session id>] [--worker <worker transcript.jsonl>]
                      [--capo-model SUBSTR] [--expect-model MODEL]
Supervisor cold-start diagnostics. Prints OK/WARN/FAIL lines, exit 1 on any FAIL.
Checks the slips that waste the most: a supervisor on an unintended model, a worker that silently runs on another
model than it was launched with, missing plugin scripts, gh not logged in. No model name is built in.
--capo-model   substring you want in the supervisor's model; without it the model is only shown
--expect-model the worker's launch model (alias or id; "opusplan" expects "sonnet"); without it the worker is only shown"""
import glob
import json
import os
import subprocess
import sys
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # transcripts are UTF-8; never die on the console code page
except AttributeError:
    pass
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import claude_home  # noqa: E402

HOME = Path.home()
HERE = Path(__file__).resolve().parent
fails = 0


def say(level, msg):
    global fails
    if level == "FAIL":
        fails += 1
    print(f"{level:4} {msg}")


def arg(name, default=None):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv and sys.argv.index(name) + 1 < len(sys.argv) else default


def models_in(path):
    """Counts of models over main-thread assistant calls (streamed rows counted once per message id)."""
    seen = {}
    for line in open(path, encoding="utf-8", errors="replace"):
        try:
            d = json.loads(line)
        except Exception:
            continue
        if d.get("type") != "assistant" or d.get("isSidechain"):
            continue
        m = d.get("message") or {}
        if m.get("model"):
            seen[m.get("id") or d.get("uuid")] = m["model"]
    out = {}
    for v in seen.values():
        out[v] = out.get(v, 0) + 1
    return out


CAPO = (arg("--capo-model", "") or "").lower()
EXPECT = (arg("--expect-model", "") or "").lower()
EXPECT = "sonnet" if EXPECT == "opusplan" else EXPECT

# 1. settings: default model (information only; it decides what new sessions start on)
try:
    s = json.loads((claude_home() / "settings.json").read_text(encoding="utf-8"))
    say("OK", f"default model in settings = {s.get('model')!r} (new chats start on it; workers are pinned by launch_worker.py)")
    if "model" in (s.get("permissions") or {}):
        say("WARN", "a 'model' key sits inside 'permissions' -> ignored by Claude Code, remove it")
except FileNotFoundError:
    say("OK", "no ~/.claude/settings.json (defaults in use)")
except Exception as e:
    say("WARN", f"cannot read ~/.claude/settings.json: {e}")

# 2. plugin scripts present, worker launch pins its model
need = ["capo_watch.py", "pr_watch.py", "launch_worker.py", "report.py", "task_cost.py", "ctx_size.py", "find_session.py"]
missing = [n for n in need if not (HERE / n).exists()]
say("FAIL" if missing else "OK", f"plugin scripts in {HERE}: " + (f"missing {missing}" if missing else "all present"))
lw = HERE / "launch_worker.py"
if lw.exists():
    say("OK" if '"--model"' in lw.read_text(encoding="utf-8") else "FAIL", "launch_worker.py pins the worker model (--model)")
env_root = os.environ.get("CLAUDE_PLUGIN_ROOT")
if env_root and Path(env_root).resolve() != HERE.parent:
    say("WARN", f"CLAUDE_PLUGIN_ROOT={env_root} differs from this script's root {HERE.parent}: use one root for all calls")

# 3. gh auth (pr_watch, PR reads)
try:
    r = subprocess.run(["gh", "auth", "status"], capture_output=True, text=True, timeout=20)
    say("OK" if r.returncode == 0 else "WARN", "gh auth status" + ("" if r.returncode == 0 else ": not logged in (pr_watch will not work)"))
except Exception as e:
    say("WARN", f"gh not runnable: {e} (only needed for pr_watch)")

# 4. supervisor's own model (from its transcript)
sid = arg("--self") or os.environ.get("CAPO_SELF")
if sid:
    hits = glob.glob(str(claude_home() / "projects" / "*" / f"{sid}*.jsonl"))
    if hits:
        mc = models_in(hits[0])
        ok = not CAPO or (bool(mc) and all(CAPO in m.lower() for m in mc))
        say("OK" if ok else "WARN", f"supervisor models so far: {mc or 'no calls yet'}" + (f" (wanted: '{CAPO}')" if CAPO else ""))
    else:
        say("WARN", f"supervisor transcript for {sid} not found yet")
else:
    say("WARN", "supervisor model not checked (pass --self <session id>)")

# 5. worker models (after its first calls)
wt = arg("--worker")
if wt:
    if os.path.exists(wt):
        mc = models_in(wt)
        total = sum(mc.values())
        bad = sum(v for k, v in mc.items() if EXPECT and EXPECT not in k.lower())
        if not total:
            say("WARN", "worker: no calls yet, re-run after its first answer")
        else:
            say("FAIL" if bad == total and total >= 3 else "OK", f"worker models: {mc} (expected: '{EXPECT or 'not given'}'; none matching = reopened without its model flag)")
    else:
        say("WARN", f"worker transcript {wt} not found yet")

print("PREFLIGHT " + ("FAILED" if fails else "PASSED"))
sys.exit(1 if fails else 0)
