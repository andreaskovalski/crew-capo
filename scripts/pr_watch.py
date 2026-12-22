#!/usr/bin/env python3
"""Poll a GitHub PR and print one line per CHANGE: new review/inline comment (author + first words), check conclusions,
state MERGED/CLOSED (then exit). Usage: pr_watch.py OWNER/REPO PR_NUMBER [interval_s=90] [--final-only]
--final-only: print only PR MERGED/CLOSED (supervisor mode). Default: reviews, inline comments, checks, final."""
import json, subprocess, sys, time

final_only = "--final-only" in sys.argv
args = [a for a in sys.argv[1:] if not a.startswith("--")]
repo, pr = args[0], args[1]
every = int(args[2]) if len(args) > 2 else 90
_print = print
def print(*a, **k):
    if not final_only or str(a[0]).startswith("PR "):
        _print(*a, **k)

def gh(*a):
    r = subprocess.run(["gh", *a], capture_output=True, text=True)
    return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else None

seen_c, seen_r, last_checks = set(), set(), None
while True:
    v = gh("pr", "view", pr, "-R", repo, "--json", "state,reviews,statusCheckRollup")
    if v:
        for r in v["reviews"]:
            k = (r["author"]["login"], r["submittedAt"])
            if k not in seen_r:
                seen_r.add(k); print(f"REVIEW {r['state']} by {r['author']['login']}", flush=True)
        checks = sorted((c["name"], c.get("conclusion") or c.get("status") or "") for c in v["statusCheckRollup"])
        done = [c for c in checks if c[1] not in ("", "IN_PROGRESS", "QUEUED", "PENDING")]
        if checks != last_checks and len(done) == len(checks):
            bad = [f"{n}={s}" for n, s in checks if s not in ("SUCCESS", "SKIPPED", "NEUTRAL")]
            print("CHECKS failed: " + ", ".join(bad) if bad else "CHECKS all green", flush=True)
        last_checks = checks
        if v["state"] != "OPEN":
            print(f"PR {v['state']}", flush=True); break
    cs = gh("api", f"repos/{repo}/pulls/{pr}/comments") or []
    for c in cs:
        if c["id"] not in seen_c:
            seen_c.add(c["id"]); print(f"INLINE COMMENT by {c['user']['login']} {c['path']}:{c.get('line')}: " + " ".join(c["body"].split())[:300], flush=True)
    time.sleep(every)
