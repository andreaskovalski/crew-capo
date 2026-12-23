#!/usr/bin/env python3
"""Token usage of one task from transcripts.
Usage: task_cost.py TASK-1 [--sessions path1,path2] [--since ISO] [--prices FILE]
Sums main-thread and subagent usage per model for the given transcripts (default: all that mention the key, via find_session).
Prints exact tokens per model (input, cache read, cache write, output), the subagent share, compactions and the heaviest calls.
Prices are optional: --prices FILE is JSON {"<substring of model name>": [input, cache_read, cache_write, output]} in $ per million
tokens (e.g. your API rates); without it only tokens are shown. No prices are built in.
"work tokens" = input + cache write + output (what the model actually had to process or write); cache reads are listed apart.
NOT included: classifier calls (separate gateway requests)."""
import collections, glob, json, os, subprocess, sys
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # transcripts are UTF-8; never die on the console code page
except AttributeError:
    pass

key = sys.argv[1]
args = sys.argv[2:]
def opt(name):
    return args[args.index(name) + 1] if name in args else ""
since = opt("--since")

PRICE = {}
if opt("--prices"):
    with open(opt("--prices"), encoding="utf-8") as f:
        PRICE = {k.lower(): v for k, v in json.load(f).items()}

if "--sessions" in args:
    paths = opt("--sessions").split(",")
else:
    here = os.path.dirname(os.path.abspath(__file__))
    r = subprocess.run([sys.executable, os.path.join(here, "find_session.py"), key, "720"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    paths = [l.split("\t")[0] for l in r.stdout.splitlines() if l]

def price_of(model):
    return next((v for k, v in PRICE.items() if k in (model or "").lower()), None)

def dollars(model, row):
    p = price_of(model)
    return None if p is None else sum(a * b for a, b in zip(row, p)) / 1e6

tot = collections.defaultdict(lambda: [0, 0, 0, 0, 0])  # in, cache_read, cache_write, out, calls
compacts = 0
big = []
by_agent = collections.defaultdict(lambda: [0, 0])  # subagent type -> work tokens, calls

def scan(p, is_sub, agent=None):
    global compacts
    seen = {}  # a streamed reply is logged in several rows with the same message id: count once, keep the last (final usage)
    for line in open(p, encoding="utf-8", errors="replace"):
        try:
            d = json.loads(line)
        except Exception:
            continue
        if since and (d.get("timestamp") or "") < since:
            continue
        if d.get("type") == "system" and d.get("subtype") == "compact_boundary":
            compacts += 1
        m = d.get("message") or {}
        if d.get("type") != "assistant" or not m.get("usage"):
            continue
        seen[m.get("id") or d.get("uuid")] = d
    for d in seen.values():
        m = d["message"]; u = m["usage"]
        model = m.get("model") or "unknown"
        row = (u.get("input_tokens", 0), u.get("cache_read_input_tokens", 0), u.get("cache_creation_input_tokens", 0), u.get("output_tokens", 0))
        t = tot[(model, "sub" if is_sub else "main")]
        for i in range(4):
            t[i] += row[i]
        t[4] += 1
        if agent:
            by_agent[agent][0] += row[0] + row[2] + row[3]
            by_agent[agent][1] += 1
        if not is_sub:
            big.append((row[0] + row[1] + row[2], model, p[-14:], (d.get("timestamp") or "")[11:19]))

def agent_type(sp):
    """Claude Code writes <agent>.meta.json beside a subagent transcript, with agentType; older versions do not."""
    try:
        with open(sp[:-6] + ".meta.json", encoding="utf-8") as f:
            return json.load(f).get("agentType") or "unknown"
    except Exception:
        return "unknown"

for p in paths:
    scan(p, False)
    for sp in glob.glob(p[:-6] + "/subagents/*.jsonl"):
        scan(sp, True, agent_type(sp))

work = lambda t: t[0] + t[2] + t[3]
print(f"task {key}: {len(paths)} transcript(s)")
for pth in paths: print("  ", pth)
money = 0.0
unpriced = set()
for (model, where), t in sorted(tot.items()):
    line = f"{model[:28]:28} {where:4} calls={t[4]:4} in={t[0]:>9} cache_read={t[1]:>11} cache_write={t[2]:>9} out={t[3]:>8}"
    if PRICE:
        c = dollars(model, t[:4])
        if c is None:
            unpriced.add(model)
        else:
            money += c
            line += f" ${c:.2f}"
    print(line)
main_w = sum(work(t) for (m, w), t in tot.items() if w == "main")
sub_w = sum(work(t) for (m, w), t in tot.items() if w == "sub")
all_w = main_w + sub_w
print(f"TOTAL work tokens={all_w} (main {main_w}, subagents {sub_w} = {100 * sub_w / all_w if all_w else 0:.0f}%), "
      f"cache_read={sum(t[1] for t in tot.values())}, compactions={compacts}")
for a, (w, c) in sorted(by_agent.items(), key=lambda x: -x[1][0]):
    print(f"   subagent {a[:24]:24} calls={c:4} work tokens={w}")
if PRICE:
    print(f"priced with --prices: ${money:.2f}" + (f"; no price for: {sorted(unpriced)} (not in the total)" if unpriced else ""))
print("heaviest main-thread calls (context tokens):")
for ctx, model, pp, ts in sorted(big, reverse=True)[:3]:
    print(f"   ctx={ctx} {model[:24]} {pp} {ts}")
