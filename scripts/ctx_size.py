#!/usr/bin/env python3
"""Usage: ctx_size.py <transcript.jsonl>
Prints the context size of the last main-thread call (input + cache_read + cache_write tokens)
and the number of compactions so far. Used by the capo to time the task-file checkpoint before auto-compact."""
import json
import sys
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # transcripts are UTF-8; never die on the console code page
except AttributeError:
    pass

last, compacts = None, 0
for line in open(sys.argv[1], encoding="utf-8", errors="replace"):
    try:
        d = json.loads(line)
    except Exception:
        continue
    if d.get("type") == "system" and d.get("subtype") == "compact_boundary":
        compacts += 1
        last = None
    if d.get("type") != "assistant" or d.get("isSidechain"):
        continue
    u = (d.get("message") or {}).get("usage")
    if u:
        last = u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0) + u.get("cache_creation_input_tokens", 0)

print(f"context={last if last is not None else 'unknown (no call since last compact)'} compactions={compacts}")
