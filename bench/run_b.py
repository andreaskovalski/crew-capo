"""Experiment B: one session, five stages (fixture.B_STAGES), --resume between them.

A stage that fails its check gets one correction prompt (an intervention). A stage
is accepted if it passes, on the first try or after the correction. Cost is the sum
of total_cost_usd over all calls of the session, subagents included.
Variants: solo, crew-short, crew-off, crew-roles (crew-short plus fixture.HINT on
the first prompt). Order of variants rotates with each rep.

Usage: python run_b.py --config-dir DIR --work-dir DIR [--variants ...] [--reps 3]
       [--start-rep 1]
"""
import argparse
import json
import shutil
import subprocess
import time
from collections import Counter
from pathlib import Path

import fixture
from run_bench import HERE, PLUGIN, clean_env, subagents

FIX = ("The automatic check of this step failed: {note}. Fix it, doing only what the "
       "step asks.")


def call(a, work, env, variant, prompt, session):
    cmd = ["claude", "-p", "--model", a.model, "--output-format", "json",
           "--max-budget-usd", str(a.budget), "--permission-mode", "bypassPermissions"]
    if variant != "solo":
        cmd += ["--plugin-dir", str(PLUGIN)]
    if session:
        cmd += ["--resume", session]
    r = subprocess.run(cmd, input=prompt, cwd=work, env=env, capture_output=True,
                       text=True, encoding="utf-8", timeout=1800)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"is_error": True, "result": (r.stdout + r.stderr)[-500:]}


def run_session(a, variant, rep):
    work = Path(a.work_dir, f"B-{variant}-{rep}")
    if work.exists():
        shutil.rmtree(work)
    fixture.make(work, "X")
    env = clean_env(a.config_dir)
    if variant != "solo":
        env["CREW_HOOK"] = "off" if variant == "crew-off" else "short"
    session, usd, stages, sessions = None, 0.0, [], set()
    t = time.time()
    for i, text in enumerate(fixture.B_STAGES, 1):
        prompt = text
        if i == 1:
            prompt = fixture.B_INTRO + text
            if variant == "crew-roles":
                prompt += fixture.HINT
        out = call(a, work, env, variant, prompt, session)
        usd += out.get("total_cost_usd") or 0
        session = out.get("session_id") or session
        sessions.add(session)
        passed, note = fixture.check_b(work, i)
        fixes = 0
        if not passed:
            fixes = 1
            out = call(a, work, env, variant, FIX.format(note=note), session)
            usd += out.get("total_cost_usd") or 0
            session = out.get("session_id") or session
            sessions.add(session)
            passed, note = fixture.check_b(work, i)
        stages.append({"stage": i, "passed": passed, "fixes": fixes, "check": note})
        if usd > a.session_cap:
            break
    subs = Counter()
    for s in sessions:
        subs.update(subagents(a.config_dir, s or "-"))
    return {"variant": variant, "rep": rep, "usd": round(usd, 4),
            "accepted": sum(s["passed"] for s in stages),
            "first_try": sum(s["passed"] and not s["fixes"] for s in stages),
            "interventions": sum(s["fixes"] for s in stages),
            "seconds": round(time.time() - t), "subagents": dict(subs),
            "stages": stages}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--config-dir", required=True)
    p.add_argument("--work-dir", required=True)
    p.add_argument("--variants", default="solo,crew-short,crew-off")
    p.add_argument("--reps", type=int, default=3)
    p.add_argument("--start-rep", type=int, default=1)
    p.add_argument("--model", default="sonnet")
    p.add_argument("--budget", type=float, default=1.0)
    p.add_argument("--session-cap", type=float, default=2.0)
    a = p.parse_args()
    log = HERE / "results_b.jsonl"
    vs = a.variants.split(",")
    for rep in range(a.start_rep, a.start_rep + a.reps):
        k = (rep - 1) % len(vs)
        for variant in vs[k:] + vs[:k]:
            row = run_session(a, variant, rep)
            with log.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
            print(f"{variant} #{rep}: ${row['usd']} accepted={row['accepted']}/5 "
                  f"interventions={row['interventions']} {row['seconds']}s "
                  f"subagents={row['subagents']}", flush=True)


if __name__ == "__main__":
    main()
