#!/usr/bin/env python3
"""Worker -> master report: validate and store.

Usage:
  report.py add <KEY> <draft.md> [--root DIR]   validate, add Receipt, save as ~/.claude/crew/<KEY>/reports/NNN.md
  report.py check <draft.md> [--root DIR]       validate only

Draft format (see crew-capo skill):
  Status: DONE | AWAITING_USER_INPUT | BLOCKED
  ## Facts          table | # | Claim | Verified by | Evidence |   (browser | unit test | code only)
  ## Not verified   bullets
  ## Conclusions    bullets, each with options
  ## Diff

Rules (exit 1 on violation): every fact has Evidence; every path-like evidence token exists and is hashed;
'browser' needs an evidence file (png/jpg/har/json/txt/log); Not verified section must exist (may say "none").
Evidence tokens: file paths (hashed), `file:LINE` (file hashed), anything else (e.g. `cmd: ...`) must be followed
by a saved output path in the same cell, otherwise the row is rejected.
"""
import hashlib
import re
import subprocess
import sys
import time
from pathlib import Path

VERIFIED = {"browser", "unit test", "code only"}
STATUSES = {"DONE", "AWAITING_USER_INPUT", "BLOCKED"}
FILE_RE = re.compile(r"([\w./~-]+\.[A-Za-z0-9]{1,5})(?::\d+(?:-\d+)?)?")
BASE = Path.home() / ".claude" / "crew"


def section(text, name):
    m = re.search(rf"^##\s+{re.escape(name)}\b.*?$(.*?)(?=^##\s|\Z)", text, re.S | re.M)
    return m.group(1) if m else None


def validate(text, root):
    errs, receipts = [], []
    m = re.search(r"^Status:\s*(\S+)", text, re.M)
    if not m or m.group(1) not in STATUSES:
        errs.append(f"Status must be one of {sorted(STATUSES)}")
    facts = section(text, "Facts")
    if facts is None:
        errs.append("missing '## Facts'")
        facts = ""
    if section(text, "Not verified") is None:
        errs.append("missing '## Not verified' (write 'none' if truly nothing)")
    counts = {k: 0 for k in VERIFIED}
    rows = [r for r in facts.splitlines() if r.strip().startswith("|")]
    rows = [r for r in rows if not re.match(r"^\|\s*(#|-+|:?-+:?)", r.strip())]
    if not rows:
        errs.append("no fact rows")
    for r in rows:
        cells = [c.strip() for c in r.strip().strip("|").split("|")]
        if len(cells) < 4:
            errs.append(f"row needs 4 cells: {r[:60]}")
            continue
        num, claim, how, ev = cells[0], cells[1], cells[2].lower(), "|".join(cells[3:])
        if how not in VERIFIED:
            errs.append(f"fact {num}: 'Verified by' must be one of {sorted(VERIFIED)}, got '{how}'")
            continue
        counts[how] += 1
        files = []
        for mm in FILE_RE.finditer(ev):
            p = Path(mm.group(1)).expanduser()
            p = p if p.is_absolute() else root / p
            if p.is_file():
                files.append(p)
            elif "/" in mm.group(1) or mm.group(1).split(".")[-1].lower() in {"png", "jpg", "har", "log", "txt", "json"}:
                errs.append(f"fact {num}: evidence file not found: {mm.group(1)}")
        if not ev.strip():
            errs.append(f"fact {num}: empty Evidence")
        elif not files:
            errs.append(f"fact {num}: Evidence has no existing file (a command needs its saved output)")
        if how == "browser" and not any(f.suffix.lower() in {".png", ".jpg", ".jpeg", ".har", ".json", ".txt", ".log", ".webp"} for f in files):
            errs.append(f"fact {num}: 'browser' needs a screenshot/network/console file")
        for f in files:
            receipts.append((str(f), hashlib.sha256(f.read_bytes()).hexdigest()))
    return errs, counts, sorted(set(receipts))


def head(root):
    try:
        return subprocess.run(["git", "-C", str(root), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    except Exception:
        return ""


def main():
    a = sys.argv[1:]
    root = Path.cwd()
    if "--root" in a:
        i = a.index("--root")
        root = Path(a[i + 1])
        del a[i:i + 2]
    if len(a) < 2 or a[0] not in {"add", "check"}:
        sys.exit(__doc__)
    key = None
    if a[0] == "add":
        key, draft = a[1].upper(), Path(a[2])
    else:
        draft = Path(a[1])
    text = draft.read_text(encoding="utf-8")
    errs, counts, receipts = validate(text, root)
    if errs:
        print("REJECTED:\n- " + "\n- ".join(errs))
        sys.exit(1)
    summary = f"browser {counts['browser']} / unit test {counts['unit test']} / code only {counts['code only']}"
    if a[0] == "check":
        print(f"OK ({summary}), {len(receipts)} evidence files")
        return
    d = BASE / key / "reports"
    d.mkdir(parents=True, exist_ok=True)
    n = len(list(d.glob("*.md"))) + 1
    out = d / f"{n:03d}.md"
    body = text.rstrip() + f"\n\n## Receipt\nVerified-by summary: {summary}\n"
    body += f"time: {time.strftime('%Y-%m-%dT%H:%M:%S')}  git HEAD: {head(root)}\n"
    body += "".join(f"{h}  {p}\n" for p, h in receipts)
    out.write_text(body, encoding="utf-8")
    print(f"SAVED {out} ({summary})")


if __name__ == "__main__":
    main()
