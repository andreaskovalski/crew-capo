"""Solo agent vs crew plugin on the same tasks.

Each run: fresh copy of the fixture, `claude -p` in an isolated config dir
(no user CLAUDE.md, agents or settings), same model and prompt. The crew
variant adds `--plugin-dir <plugin root>`. Results go to results.jsonl and
results.md next to this file.

Usage: python run_bench.py --config-dir DIR --work-dir DIR [--tasks S,M,L]
       [--variants solo,crew] [--reps 1] [--model sonnet] [--budget 1.0]
DIR for --config-dir must already hold .credentials.json.
"""
import argparse
import json
import os
import shutil
import subprocess
import time
from collections import Counter
from pathlib import Path

import fixture

HERE = Path(__file__).resolve().parent
PLUGIN = HERE.parent


def clean_env(config_dir):
    env = {k: v for k, v in os.environ.items()
           if not (k.startswith("CLAUDE") or k.startswith("ANTHROPIC"))}
    env["CLAUDE_CONFIG_DIR"] = str(config_dir)
    env["CLAUDE_CODE_DISABLE_CLAUDE_MDS"] = "1"
    return env


def subagents(config_dir, session_id):
    types = Counter()
    for d in Path(config_dir, "projects").glob(f"*/{session_id}/subagents"):
        for f in d.glob("agent-*.jsonl"):
            meta = f.with_suffix(".meta.json")
            t = "unknown"
            if meta.exists():
                t = json.loads(meta.read_text(encoding="utf-8")).get("agentType", "unknown")
            types[t] += 1
    return dict(types)


def run_one(a, task, variant, rep):
    work = Path(a.work_dir, f"{task}-{variant}-{rep}")
    if work.exists():
        shutil.rmtree(work)
    fixture.make(work, task)
    cmd = ["claude", "-p", "--model", a.model, "--output-format", "json",
           "--max-budget-usd", str(a.budget), "--permission-mode", "bypassPermissions"]
    prompt = fixture.TASKS[task]
    env = clean_env(a.config_dir)
    if variant.startswith("crew"):
        cmd += ["--plugin-dir", str(PLUGIN)]
    if variant == "crew-hint":
        prompt += fixture.HINT
    if variant in ("crew-short", "crew-off"):  # hook text: one rule, or none (plugin agents still installed)
        env["CREW_HOOK"] = variant.split("-")[1]
    t = time.time()
    r = subprocess.run(cmd, input=prompt, cwd=work, env=env,
                       capture_output=True, text=True, encoding="utf-8", timeout=1800)
    wall = round(time.time() - t)
    try:
        out = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        out = {"is_error": True, "result": (r.stdout + r.stderr)[-500:]}
    passed, note = fixture.check(work, task)
    models = {m: {"in": u.get("inputTokens", 0), "out": u.get("outputTokens", 0),
                  "cache_read": u.get("cacheReadInputTokens", 0),
                  "cache_write": u.get("cacheCreationInputTokens", 0),
                  "usd": round(u.get("costUSD", 0), 4)}
              for m, u in (out.get("modelUsage") or {}).items()}
    return {"task": task, "variant": variant, "rep": rep, "passed": passed, "check": note,
            "usd": round(out.get("total_cost_usd") or 0, 4), "turns": out.get("num_turns"),
            "seconds": wall, "is_error": out.get("is_error"), "subtype": out.get("subtype"),
            "models": models, "subagents": subagents(a.config_dir, out.get("session_id", "-")),
            "session_id": out.get("session_id")}


def table(rows):
    head = ("| task | variant | pass | $ (API eq.) | turns | sec | subagents | models |\n"
            "|---|---|---|---|---|---|---|---|\n")
    body = ""
    for r in rows:
        subs = ", ".join(f"{k}×{v}" for k, v in r["subagents"].items()) or "-"
        mods = ", ".join(f"{m.split('-')[1] if '-' in m else m} ${u['usd']}"
                         for m, u in r["models"].items())
        body += (f"| {r['task']} | {r['variant']} | {'yes' if r['passed'] else 'NO'} | "
                 f"{r['usd']} | {r['turns']} | {r['seconds']} | {subs} | {mods} |\n")
    return head + body


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--config-dir", required=True)
    p.add_argument("--work-dir", required=True)
    p.add_argument("--tasks", default="S,M,L")
    p.add_argument("--variants", default="solo,crew")
    p.add_argument("--reps", type=int, default=1)
    p.add_argument("--model", default="sonnet")
    p.add_argument("--budget", type=float, default=1.0)
    a = p.parse_args()
    log = HERE / "results.jsonl"
    for rep in range(1, a.reps + 1):
        for task in a.tasks.split(","):
            for variant in a.variants.split(","):
                row = run_one(a, task, variant, rep)
                with log.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(row) + "\n")
                print(f"{task} {variant} #{rep}: pass={row['passed']} ${row['usd']} "
                      f"turns={row['turns']} {row['seconds']}s subagents={row['subagents']}",
                      flush=True)
    rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line]
    (HERE / "results.md").write_text("# Solo vs crew\n\n" + table(rows), encoding="utf-8")


if __name__ == "__main__":
    main()
