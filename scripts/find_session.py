#!/usr/bin/env python3
"""Find work-session transcripts for a task. Usage: find_session.py TASK-1 [max_age_hours=48] [--all]
A WORK session = the task key is in its first user message (the worker launch prompt) and it is not a capo chat
("capo ...") nor a read-only side question. --all also lists sessions that merely mention the key.
--self ID (or env CAPO_SELF) = session id of the caller, excluded. Output (newest first): path<TAB>age<TAB>hits<TAB>kind<TAB>first prompt."""
import glob, json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import claude_home  # noqa: E402
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # transcripts are UTF-8; never die on the console code page
except AttributeError:
    pass

argv = sys.argv[1:]
self_id = os.environ.get("CAPO_SELF", "")
if "--self" in argv:
    i = argv.index("--self")
    self_id = argv[i + 1] if i + 1 < len(argv) else ""
    del argv[i:i + 2]
args = [a for a in argv if not a.startswith("--")]
key = args[0]
max_age = float(args[1]) * 3600 if len(args) > 1 else 48 * 3600
show_all = "--all" in argv
now = time.time()
rows = []
for p in glob.glob(str(claude_home() / "projects" / "*" / "*.jsonl")):
    st = os.stat(p)
    if now - st.st_mtime > max_age or (self_id and self_id in p):
        continue
    hits, first = 0, ""
    for line in open(p, encoding="utf-8", errors="replace"):
        if key in line:
            hits += 1
        if not first and '"type":"user"' in line.replace(" ", ""):
            try:
                d = json.loads(line)
                c = d.get("message", {}).get("content")
                t = c if isinstance(c, str) else " ".join(b.get("text", "") for b in c or [] if b.get("type") == "text")
                if t and not d.get("isMeta") and not t.startswith("<local-command"):
                    first = " ".join(t.split())[:300]
            except Exception:
                pass
    if not hits:
        continue
    low = first.lower()
    if low.startswith("capo"):
        kind = "CAPO"
    elif low.startswith("read-only"):
        kind = "SIDE"
    elif key in first:
        kind = "WORK"
    else:
        kind = "MENTION"
    if kind == "WORK" or show_all:
        rows.append((st.st_mtime, hits, p, kind, first[:100]))
for m, h, p, k, first in sorted(rows, reverse=True):
    print(f"{p}\tage={int((now - m) / 60)}min\thits={h}\t{k}\t{first}")
if not rows:
    print("NO MATCH", file=sys.stderr)
    sys.exit(1)
