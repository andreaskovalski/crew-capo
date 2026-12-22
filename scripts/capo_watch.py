#!/usr/bin/env python3
"""Cheap monitor for a worker session. Emits ONLY events that need the supervisor: the session stopped and waits
(end of turn + its last words), AskUserQuestion, commit/push/PR attempts, writes to external systems through MCP tools,
tool-error streaks, context size, model slips. One event = one paid supervisor turn, so noise is cut:
read-only `gh api` calls are not external actions; a short IDLE after a turn that the worker's own background task
started is dropped; compactions are not reported.
CONTEXT event: once when the worker's main-thread context first crosses --ctx-alert (default 150000), re-armed after a compaction.
MODEL SLIP event: once when a main-thread answer outside plan mode comes from a model that does not contain --expect-model
(the model the worker was launched with; "opusplan" expects "sonnet"), e.g. a worker reopened without its --model flag;
re-armed when it is back on the expected model. Off when --expect-model is not given or is "none".
MCP WRITE event: a call to an MCP tool whose name starts with a write verb (create, update, delete, add, edit, send, post,
merge, transition, assign, comment, ...). Extra names: --write-tools a,b ; names to ignore: --read-tools c,d.
--since ISO: read from the start of the file but report only rows stamped at or after ISO, then keep following. Use it to re-arm a
monitor that died, with the time of the last event you handled, so nothing is lost and old events are not repeated.
Usage: capo_watch.py TRANSCRIPT.jsonl [--replay] [--since ISO] [--ctx-alert N] [--expect-model MODEL|none] [--write-tools a,b] [--read-tools c,d]"""
import json, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stoplist import command_hit, load_config, mcp_write as _mcp_write  # noqa: E402
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # transcripts are UTF-8; never die on the console code page
except AttributeError:
    pass

def flag(name, default):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv and sys.argv.index(name) + 1 < len(sys.argv) else default

path = sys.argv[1]
replay = "--replay" in sys.argv
SINCE = flag("--since", "")
EXPECT = flag("--expect-model", "none").lower()
EXPECT = "sonnet" if EXPECT == "opusplan" else EXPECT
CFG = load_config(os.getcwd())  # stop_list from crew.json, see stoplist.py
EXTRA_WRITE = {x for x in flag("--write-tools", "").split(",") if x} | CFG["write_tools"]
EXTRA_READ = {x for x in flag("--read-tools", "").split(",") if x} | CFG["read_tools"]
CTX_ALERT = int(flag("--ctx-alert", 150000))  # leave room for a task-file checkpoint before auto-compact
SHORT_IDLE = 300  # chars; a self-triggered turn shorter than this is a status echo

def is_notification(m):
    c = m.get("content")
    if isinstance(c, list):
        c = " ".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
    return isinstance(c, str) and c.lstrip().startswith("<task-notification>")
def mcp_write(name):
    return _mcp_write(name, EXTRA_WRITE, EXTRA_READ)

def short(s, n=500):
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[:n] + "…"

f = open(path, encoding="utf-8", errors="replace")
if not replay and not SINCE:
    f.seek(0, 2)
buf, err_streak, self_trig, ctx_alerted = "", 0, False, False
slip_alerted, perm_mode = False, ""
while True:
    line = f.readline()
    if not line:
        if replay:
            break
        time.sleep(2)
        continue
    buf += line
    if not buf.endswith("\n"):
        continue
    raw, buf = buf, ""
    try:
        d = json.loads(raw)
    except Exception:
        continue
    if SINCE and (d.get("timestamp") or "") < SINCE:
        continue
    ts = (d.get("timestamp") or "")[11:19]
    t, m = d.get("type"), d.get("message") or {}
    out = []
    if t == "system" and d.get("subtype") == "compact_boundary":
        ctx_alerted = False
    if d.get("permissionMode"):
        perm_mode = d["permissionMode"]
    if t == "mode" and d.get("mode"):  # plan mode may be recorded as {"type":"mode","mode":"plan"}
        perm_mode = "plan" if d["mode"] == "plan" else (perm_mode if perm_mode != "plan" else "")
    u = m.get("usage") or {}
    if t == "assistant" and u and not d.get("isSidechain"):
        model = (m.get("model") or "").lower()
        if EXPECT != "none" and model and model != "<synthetic>" and EXPECT not in model:
            if not slip_alerted and perm_mode != "plan":
                slip_alerted = True
                out.append(f"MODEL SLIP: worker main thread answers on {m.get('model')} (expected: '{EXPECT}'). "
                           "Tell the user now: restart the worker with its model flag (resume command is in ~/.claude/crew/<KEY>/resume.txt)")
        else:
            slip_alerted = False
    if t == "assistant" and u and not d.get("isSidechain") and not ctx_alerted:
        ctx = u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0) + u.get("cache_creation_input_tokens", 0)
        if ctx >= CTX_ALERT:
            ctx_alerted = True
            out.append(f"CONTEXT ~{ctx // 1000}k (auto-compact is near): checkpoint the task file, then ask the user for /compact")
    if t == "user":
        has_result = any(isinstance(b, dict) and b.get("type") == "tool_result" for b in (m.get("content") if isinstance(m.get("content"), list) else []))
        if not has_result and not d.get("isMeta"):
            self_trig = is_notification(m)
        for b in (m.get("content") if isinstance(m.get("content"), list) else []):
            if b.get("type") == "tool_result":
                err_streak = err_streak + 1 if b.get("is_error") else 0
                if err_streak == 4:
                    out.append("ERRORS: 4 tool errors in a row")
    if t == "assistant":
        blocks = m.get("content") or []
        for b in blocks:
            if b.get("type") != "tool_use":
                continue
            n, inp = b["name"], b.get("input") or {}
            if n == "AskUserQuestion":
                out.append("ASKS USER (AskUserQuestion): " + short(json.dumps(inp, ensure_ascii=False)))
            elif n in ("Bash", "PowerShell") and command_hit(str(inp.get("command", "")), CFG):
                out.append("EXTERNAL ACTION attempt: " + short(inp["command"], 200))
            elif mcp_write(n):
                out.append(f"MCP WRITE attempt: {n}")
        if m.get("stop_reason") == "end_turn":
            txt = " ".join(b.get("text", "") for b in blocks if b.get("type") == "text")
            if txt.strip() and not (self_trig and len(txt.strip()) < SHORT_IDLE):
                out.append("IDLE, waiting. Last words: " + short(txt[-600:]))
    for o in out:
        print(f"[{ts}Z] {o}", flush=True)
