import json
import re
import subprocess
import sys
import os
import tempfile
import time
import unittest
import unittest.mock
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
import hook  # noqa: E402
import launch_worker  # noqa: E402
import report  # noqa: E402
import end_worker  # noqa: E402


def run(script, *args, cwd=None, stdin=None, home=None, extra=None):
    env = {k: v for k, v in os.environ.items() if k not in ("CREW_HOOK", "CLAUDE_CONFIG_DIR")}
    if home:
        env.update(HOME=str(home), USERPROFILE=str(home))
    env.update(extra or {})
    return subprocess.run([sys.executable, "-I", str(SCRIPTS / script), *args], capture_output=True, text=True, cwd=cwd, input=stdin, env=env)


def front(path):
    return path.read_text(encoding="utf-8").split("---")[1]


class RegistryTest(unittest.TestCase):
    def test_every_builtin_agent_file_is_in_registry(self):
        reg = {e["agent"] for e in json.loads((ROOT / "registry.json").read_text())["agents"]}
        for f in (ROOT / "agents").glob("*.md"):
            self.assertIn(f"crew-capo:{f.stem}", reg, f"{f.stem} missing from registry.json")

    def test_agent_frontmatter_complete_and_no_write_tools_for_readers(self):
        for f in (ROOT / "agents").glob("*.md"):
            fm = front(f)
            for key in ("name", "description", "model", "tools"):
                self.assertRegex(fm, rf"(?m)^{key}: \S", f"{f.name} lacks {key}")
            self.assertRegex(fm, rf"(?m)^name: {f.stem}$")
        for reader in ("code-scout", "doc-reader"):
            tools = re.search(r"(?m)^tools: (.*)$", front(ROOT / "agents" / f"{reader}.md")).group(1)
            self.assertNotRegex(tools, r"Edit|Write")

    def test_merge_override_and_disable(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".claude").mkdir()
            (Path(d) / ".claude" / "crew.json").write_text(json.dumps({
                "agents": [{"agent": "mine", "use_for": "Do my thing", "model": "haiku"},
                           {"agent": "crew-capo:code-scout", "use_for": "OVERRIDDEN"}],
                "disable": ["crew-capo:test-writer"]}))
            text = hook.render(hook.merged(d))
            self.assertIn("mine", text)
            self.assertIn("OVERRIDDEN", text)
            self.assertNotIn("crew-capo:test-writer", text)
            self.assertIn("crew-capo:doc-reader", text)

    def test_broken_user_registry_is_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".claude").mkdir()
            (Path(d) / ".claude" / "crew.json").write_text("{not json")
            self.assertIn("crew-capo:code-scout", hook.render(hook.merged(d)))

    def test_when_gates_browser_verifier_by_files_and_mcp(self):
        bv = "crew-capo:browser-verifier"
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, HOME=home, USERPROFILE=home)
            with unittest.mock.patch.dict(os.environ, env):
                self.assertNotIn(bv, hook.render(hook.merged(d)), "no web files, no playwright MCP")
                self.assertIn("crew-capo:code-scout", hook.render(hook.merged(d)), "entries without when stay")
                (Path(d) / "index.html").write_text("<html>")
                self.assertIn(bv, hook.render(hook.merged(d)), "a file glob matches")
                (Path(d) / "index.html").unlink()
                (Path(d) / ".mcp.json").write_text(json.dumps({"mcpServers": {"playwright": {}}}))
                self.assertIn(bv, hook.render(hook.merged(d)), "project MCP server")
                (Path(d) / ".mcp.json").unlink()
                (Path(home) / ".claude.json").write_text(json.dumps({"projects": {d: {"mcpServers": {"playwright": {}}}}}))
                self.assertIn(bv, hook.render(hook.merged(d)), "per-project MCP server in ~/.claude.json")
                (Path(home) / ".claude.json").write_text(json.dumps({"projects": {home: {"mcpServers": {"playwright": {}}}}}))
                self.assertNotIn(bv, hook.render(hook.merged(d)), "another project's MCP server does not count")

    def test_when_override_without_condition_shows_agent(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".claude").mkdir()
            (Path(d) / ".claude" / "crew.json").write_text(json.dumps({"agents": [
                {"agent": "crew-capo:browser-verifier", "use_for": "Always here"},
                {"agent": "odd", "use_for": "Bad patterns", "when": {"files": ["", "/abs/*"]}}]}))
            entries = hook.merged(d)
            text = hook.render(entries)
            self.assertIn("Always here", text)
            self.assertNotIn("Bad patterns", text)

    def test_builtin_lines_are_short_and_scale_is_present(self):
        text = hook.render(hook.merged(ROOT))
        self.assertNotIn("Brief:", text, "built-in descriptions already say what to give")
        for size in ("S:", "M:", "L:"):
            self.assertIn(size, text)
        user = hook.render([{"agent": "x", "use_for": "y", "brief": "give z"}])
        self.assertIn("Brief: give z", user)

    def test_hook_prints_valid_session_start_json(self):
        r = run("hook.py", stdin=json.dumps({"cwd": str(ROOT)}))
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "SessionStart")
        self.assertIn("crew-capo:code-scout", out["additionalContext"])

    def test_hook_mode_short_by_default_full_and_off_on_request(self):
        stdin = json.dumps({"cwd": str(ROOT)})
        short = json.loads(run("hook.py", stdin=stdin).stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("crew-capo:code-scout", short)
        self.assertIn("one search", short)
        self.assertIn("inferred", short, "the evidence rule is in the short text too")
        self.assertIn("Not optional: before you report a code change as done, run crew-capo:code-reviewer", short)
        self.assertNotIn("M:", short, "the size scale is only in full mode")
        full = run("hook.py", stdin=stdin, extra={"CREW_HOOK": "full"}).stdout
        self.assertIn("M:", json.loads(full)["hookSpecificOutput"]["additionalContext"])
        off = run("hook.py", stdin=stdin, extra={"CREW_HOOK": "off"})
        self.assertEqual((off.returncode, off.stdout.strip()), (0, ""))


class ConfigDirTest(unittest.TestCase):
    def test_find_session_reads_claude_config_dir(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = Path(d) / "cfg"
            proj = cfg / "projects" / "-tmp-x"
            proj.mkdir(parents=True)
            line = {"type": "user", "message": {"role": "user", "content": "Work on TASK-7 now"}}
            (proj / "abc.jsonl").write_text(json.dumps(line) + "\n", encoding="utf-8")
            r = run("find_session.py", "TASK-7", "1", home=Path(d) / "home", extra={"CLAUDE_CONFIG_DIR": str(cfg)})
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("abc.jsonl", r.stdout)
            r2 = run("find_session.py", "TASK-7", "1", home=Path(d) / "home")
            self.assertEqual(r2.returncode, 1, "without CLAUDE_CONFIG_DIR it looks in ~/.claude only")


class AddAgentTest(unittest.TestCase):
    def test_scaffold_registers_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            r = run("add_agent.py", "log-digger", "--description", "Digs logs. Give it a path.", "--use-for", "Read big logs",
                    "--model", "sonnet", "--tools", "Read, Grep", "--dir", d)
            self.assertEqual(r.returncode, 0, r.stderr)
            f = Path(d) / ".claude" / "agents" / "log-digger.md"
            fm = front(f)
            self.assertIn("name: log-digger", fm)
            self.assertIn("model: sonnet", fm)
            self.assertIn("tools: Read, Grep", fm)
            self.assertIn("description: Digs logs. Give it a path.", fm)
            reg = json.loads((Path(d) / ".claude" / "crew.json").read_text())
            self.assertEqual(reg["agents"][0]["agent"], "log-digger")
            self.assertIn("log-digger", hook.render(hook.merged(d)))
            again = run("add_agent.py", "log-digger", "--description", "x", "--use-for", "y", "--dir", d)
            self.assertNotEqual(again.returncode, 0)

    def test_bad_name_and_model_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertNotEqual(run("add_agent.py", "Bad Name", "--description", "x", "--use-for", "y", "--dir", d).returncode, 0)
            self.assertNotEqual(run("add_agent.py", "ok-name", "--description", "x", "--use-for", "y", "--model", "a b", "--dir", d).returncode, 0)
            self.assertEqual(run("add_agent.py", "ok-name", "--description", "x", "--use-for", "y", "--model", "fable", "--dir", d).returncode, 0)


def tool(name, **inp):
    return {"type": "assistant", "timestamp": "2026-01-01T10:00:00Z",
            "message": {"content": [{"type": "tool_use", "name": name, "input": inp}], "usage": {}}}


def idle(text="done", model="claude-sonnet-5-5", ctx=0):
    return {"type": "assistant", "timestamp": "2026-01-01T10:00:01Z",
            "message": {"id": text + model + str(ctx), "model": model, "stop_reason": "end_turn", "content": [{"type": "text", "text": text}],
                        "usage": {"cache_read_input_tokens": ctx}}}


class WatchTest(unittest.TestCase):
    def events(self, rows, *flags):
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8") as f:
            f.write("\n".join(json.dumps(r) for r in rows) + "\n")
        r = run("capo_watch.py", f.name, "--replay", *flags)
        Path(f.name).unlink()
        return r.stdout.splitlines()

    def test_since_skips_older_rows(self):
        old, new = idle("old"), idle("new")
        old["timestamp"], new["timestamp"] = "2026-01-01T10:00:00Z", "2026-01-01T11:00:00Z"
        ev = self.events([old, new], "--since", "2026-01-01T10:30:00Z")
        self.assertEqual(len(ev), 1)
        self.assertIn("new", ev[0])

    def test_non_ascii_transcript_read_as_utf8(self):
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8") as f:
            f.write(json.dumps(idle("\u0433\u043e\u0442\u043e\u0432\u043e \u2713"), ensure_ascii=False) + "\n")
        r = run("capo_watch.py", f.name, "--replay")
        Path(f.name).unlink()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("IDLE", r.stdout)

    def test_done_after_code_edit_without_test_flagged_once(self):
        ev = self.events([tool("Edit", file_path="app.py"), idle("All done."), idle("Fixed, ready.")])
        unproven = [e for e in ev if "UNPROVEN DONE" in e]
        self.assertEqual(len(unproven), 1, ev)
        self.assertIn("1 edit(s)", unproven[0])

    def test_done_after_test_run_or_doc_edit_not_flagged(self):
        after_test = [tool("Edit", file_path="app.py"), tool("Bash", command="python -m pytest -q"), idle("All done.")]
        doc_only = [tool("Write", file_path="README.md"), idle("All done.")]
        not_a_claim = [tool("Edit", file_path="app.py"), idle("Which option do you prefer?")]
        for rows in (after_test, doc_only, not_a_claim):
            self.assertFalse([e for e in self.events(rows) if "UNPROVEN" in e], rows)

    def test_new_edit_after_flag_rearms(self):
        ev = self.events([tool("Edit", file_path="a.py"), idle("done 1"), tool("Edit", file_path="b.py"), idle("done 2")])
        self.assertEqual(len([e for e in ev if "UNPROVEN DONE" in e]), 2, ev)

    def test_summary_counts(self):
        rows = [tool("Edit", file_path="a.py"), idle("done 1"), tool("Bash", command="npm test"), idle("done 2")]
        ev = self.events(rows, "--summary")
        self.assertIn("SUMMARY: done claims 2, unproven 1, edits 1, test runs 1", ev[-1])

    def fmt(self, rows):
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8") as f:
            f.write("\n".join(json.dumps(r) for r in rows) + "\n")
        r = run("capo_watch.py", f.name, "--check-format")
        Path(f.name).unlink()
        return r

    def test_check_format_ok_and_drift(self):
        good = [idle(f"step {i}") for i in range(25)]
        r = self.fmt(good)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("format OK", r.stdout)
        bad = [{"type": "assistant", "message": "flat string"} for _ in range(25)]
        r = self.fmt(bad)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("FORMAT DRIFT", r.stdout)
        self.assertEqual(self.fmt([]).returncode, 1)

    def test_format_event_during_watch(self):
        rows = [{"type": "user", "timestamp": "2026-01-01T10:00:00Z", "message": "flat"} for _ in range(25)]
        ev = self.events(rows)
        self.assertEqual(len([e for e in ev if "FORMAT" in e]), 1, ev)

    def test_commit_push_and_gh_write_reported_reads_not(self):
        ev = self.events([tool("Bash", command="git commit -m x"), tool("Bash", command="gh api repos/o/r/pulls -X POST"),
                          tool("Bash", command="gh api repos/o/r/pulls/1/comments"), tool("Bash", command="git status")])
        self.assertEqual(sum("EXTERNAL ACTION" in e for e in ev), 2)

    def test_mcp_write_verbs_flagged_reads_not(self):
        ev = self.events([tool("mcp__tracker__create_issue"), tool("mcp__tracker__get_issue"), tool("mcp__tracker__search_issues")])
        self.assertEqual(len(ev), 1)
        self.assertIn("create_issue", ev[0])

    def test_extra_write_and_read_lists(self):
        ev = self.events([tool("mcp__x__deploy"), tool("mcp__x__update_cache")], "--write-tools", "deploy", "--read-tools", "update_cache")
        self.assertEqual(len(ev), 1)
        self.assertIn("deploy", ev[0])

    def test_model_slip_once_against_launch_model_and_off_by_default(self):
        rows = [idle("a", "claude-opus-5-5"), idle("b", "claude-opus-5-5")]
        self.assertEqual(sum("MODEL SLIP" in e for e in self.events(rows, "--expect-model", "sonnet")), 1)
        self.assertEqual(sum("MODEL SLIP" in e for e in self.events(rows, "--expect-model", "opus")), 0)
        self.assertEqual(sum("MODEL SLIP" in e for e in self.events(rows)), 0)

    def test_opusplan_expects_sonnet_outside_plan_mode(self):
        rows = [idle("a", "claude-sonnet-5-5"), idle("b", "claude-opus-5-5")]
        self.assertEqual(sum("MODEL SLIP" in e for e in self.events(rows, "--expect-model", "opusplan")), 1)

    def test_context_alert_threshold_is_configurable(self):
        self.assertEqual(sum("CONTEXT" in e for e in self.events([idle("a", ctx=120000)])), 0)
        self.assertEqual(sum("CONTEXT" in e for e in self.events([idle("a", ctx=120000)], "--ctx-alert", "100000")), 1)

    def test_context_alert_never_routes_compact_through_user(self):
        ev = [e for e in self.events([idle("a", ctx=120000)], "--ctx-alert", "100000") if "CONTEXT" in e]
        self.assertTrue(ev and "ask the user" not in ev[0] and "checkpoint" in ev[0])
        skill = (ROOT / "skills" / "capo" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("Never ask the user to run `/compact`", skill)
        self.assertNotIn("type `/compact`", skill)

    def test_capo_skill_bounds_review_loop_and_keeps_worker_busy(self):
        skill = (ROOT / "skills" / "capo" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("Two reviewer runs per task at most", skill)
        self.assertIn("never re-run the reviewer on the whole change", skill)
        self.assertIn("the worker never waits on you", skill)

    def test_idle_reports_last_words(self):
        self.assertTrue(any("IDLE" in e and "all green" in e for e in self.events([idle("all green")])))


class LaunchTest(unittest.TestCase):
    def test_command_pins_model_session_and_has_no_hardcoded_paths(self):
        with tempfile.TemporaryDirectory() as d:
            cmd, resume = launch_worker.build("PROJ-1", "sonnet", None, None, Path(d), "sid-123")
            self.assertIn("--session-id sid-123", cmd)
            self.assertIn("--model sonnet", cmd)
            self.assertIn("--model sonnet", resume)
            self.assertIn("--resume sid-123", resume)
            self.assertIn("Task PROJ-1", cmd)
            self.assertNotIn("Documents", cmd)

    def test_brief_picked_up_when_present(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".crew" / "tasks").mkdir(parents=True)
            (Path(d) / ".crew" / "tasks" / "T1.md").write_text("brief")
            cmd, _ = launch_worker.build("T1", "sonnet", None, None, Path(d), "s")
            self.assertIn("T1.md", cmd)

    def test_bad_key_rejected(self):
        with self.assertRaises(SystemExit):
            launch_worker.build("a b;c", "m", None, None, Path("."), "s")

    def test_project_dir_name_matches_claude_code_scheme(self):
        self.assertEqual(launch_worker.project_dir(Path("e:/proj")).name, "e--proj")
        self.assertEqual(launch_worker.project_dir(Path("/home/a/my.proj")).name, "-home-a-my-proj")


class ReportTest(unittest.TestCase):
    def draft(self, d, row):
        return f"Status: DONE\n## Facts\n| # | Claim | Verified by | Evidence |\n|---|---|---|---|\n{row}\n## Not verified\n- none\n"

    def test_fact_without_existing_evidence_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            errs, _, _ = report.validate(self.draft(d, "| 1 | works | browser | shot.png |"), Path(d))
            self.assertTrue(errs)

    def test_fact_with_evidence_file_accepted_and_hashed(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "shot.png").write_bytes(b"x")
            errs, counts, receipts = report.validate(self.draft(d, "| 1 | works | browser | shot.png |"), Path(d))
            self.assertEqual(errs, [])
            self.assertEqual(counts["browser"], 1)
            self.assertEqual(len(receipts[0][1]), 64)

    def test_browser_fact_needs_image_or_log_not_source_file(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "a.py").write_text("x")
            errs, _, _ = report.validate(self.draft(d, "| 1 | works | browser | a.py |"), Path(d))
            self.assertTrue(errs)

    def test_windows_absolute_and_unc_paths_are_recognized(self):
        for evidence in (r"C:\repo\shot.png", r"\\server\share\shot.log"):
            errs, _, _ = report.validate(self.draft(".", f"| 1 | works | browser | {evidence} |"), Path("."))
            self.assertTrue(any("Evidence" in e or "evidence" in e for e in errs))
        errs, _, _ = report.validate(self.draft(".", r"| 1 | works | code only | C:\repo\a.py:12 |"), Path("."))
        self.assertTrue(any("C:\\repo\\a.py" in e for e in errs))

    def test_windows_path_trailing_punctuation_is_stripped(self):
        errs, _, _ = report.validate(self.draft(".", r"| 1 | works | browser | see C:\repo\shot.png, then |"), Path("."))
        self.assertTrue(any("C:\\repo\\shot.png" in e and "png," not in e for e in errs), errs)

    def test_report_number_uses_maximum_and_preserves_gaps(self):
        with tempfile.TemporaryDirectory() as d:
            directory = Path(d)
            (directory / "001.md").write_text("x")
            (directory / "003.md").write_text("x")
            self.assertEqual(report.next_report_path(directory).name, "004.md")


class TerminalPlanTest(unittest.TestCase):
    def test_terminal_plan_per_os(self):
        sys.path.insert(0, str(SCRIPTS))
        import importlib
        lw = importlib.import_module("launch_worker")
        self.assertEqual(lw.terminal_plan("nt", "run.cmd")[:2], ["cmd", "/k"])
        self.assertEqual(lw.terminal_plan("darwin", "run.sh")[0], "osascript")
        quoted = lw.terminal_plan("darwin", "/tmp/John Doe/run.sh")[2]
        self.assertIn("John Doe", quoted)
        self.assertIn("'", quoted)
        self.assertEqual(lw.terminal_plan("linux", "run.sh", which=lambda n: n if n == "konsole" else None)[0], "konsole")
        self.assertIsNone(lw.terminal_plan("linux", "run.sh", which=lambda n: None))


class HookTest(unittest.TestCase):
    def test_session_id_is_handed_to_the_agent(self):
        r = run("hook.py", stdin=json.dumps({"session_id": "abc-123", "transcript_path": "/x/abc-123.jsonl", "cwd": tempfile.gettempdir()}))
        ctx = json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("this session id = abc-123", ctx)
        self.assertIn("/x/abc-123.jsonl", ctx)


class UsageTest(unittest.TestCase):
    def run_cost(self, *extra):
        rows = [{"type": "assistant", "timestamp": "2026-01-01T10:00:00Z",
                 "message": {"id": "m1", "model": "vendor-x-9", "usage": {"input_tokens": 10, "cache_read_input_tokens": 1000,
                                                                          "cache_creation_input_tokens": 90, "output_tokens": 100}}}]
        d = tempfile.mkdtemp()
        tr = Path(d) / "s.jsonl"
        tr.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        return run("task_cost.py", "K-1", "--sessions", str(tr), *extra)

    def test_tokens_only_by_default_any_model(self):
        r = self.run_cost()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("vendor-x-9", r.stdout)
        self.assertIn("work tokens=200", r.stdout)
        self.assertNotIn("$", r.stdout)

    def test_prices_come_only_from_the_file(self):
        d = tempfile.mkdtemp()
        pf = Path(d) / "prices.json"
        pf.write_text(json.dumps({"vendor-x": [1000000, 0, 0, 0]}), encoding="utf-8")
        r = self.run_cost("--prices", str(pf))
        self.assertIn("$10.00", r.stdout)  # 10 input tokens at $1M/M

    def test_subagent_cost_is_split_by_agent_type(self):
        d = Path(tempfile.mkdtemp())
        tr = d / "s.jsonl"
        tr.write_text("{}\n", encoding="utf-8")
        sub = d / "s" / "subagents"
        sub.mkdir(parents=True)
        def row(i, out):
            return json.dumps({"type": "assistant", "message": {"id": f"m{i}", "model": "m", "usage": {"input_tokens": 0, "output_tokens": out}}})
        (sub / "agent-a.jsonl").write_text(row(1, 7) + "\n", encoding="utf-8")
        (sub / "agent-a.meta.json").write_text(json.dumps({"agentType": "test-writer"}), encoding="utf-8")
        (sub / "agent-b.jsonl").write_text(row(2, 5) + "\n", encoding="utf-8")  # no meta: older Claude Code
        r = run("task_cost.py", "K-1", "--sessions", str(tr))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stdout, r"subagent test-writer +calls= +1 work tokens=7")
        self.assertRegex(r.stdout, r"subagent unknown +calls= +1 work tokens=5")


class HygieneTest(unittest.TestCase):
    """The published plugin must carry no employer, client or tracker traces."""
    BAD = re.compile(r"roche|\bbmo\b|\bnch\b|nch-|atlassian|jira|confluence|kovalca2|opusplan-only", re.I)

    def test_no_private_traces_in_any_text_file(self):
        for p in ROOT.rglob("*"):
            if not p.is_file() or p.suffix in {".pyc"} or ".git" in p.parts or p.name == "test_crew.py":
                continue
            text = p.read_text(encoding="utf-8", errors="ignore")
            m = self.BAD.search(text)
            self.assertIsNone(m, f"{p.relative_to(ROOT)}: {m.group(0) if m else ''}")

    def test_english_only(self):
        for p in ROOT.rglob("*"):
            if not p.is_file() or p.suffix in {".pyc"} or ".git" in p.parts:
                continue
            m = re.search(r"[\u0400-\u04FF]+", p.read_text(encoding="utf-8", errors="ignore"))
            self.assertIsNone(m, f"{p.relative_to(ROOT)}: {m.group(0) if m else ''}")

    def test_manifests_valid_json(self):
        for n in ("plugin.json", "marketplace.json"):
            json.loads((ROOT / ".claude-plugin" / n).read_text())
        json.loads((ROOT / "hooks" / "hooks.json").read_text())


class GuardTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        (self.home / ".claude" / "crew" / "DEMO-1").mkdir(parents=True)
        (self.home / ".claude" / "crew" / "DEMO-1" / "sid").write_text("w-1", encoding="utf-8")
        self.proj = Path(tempfile.mkdtemp())

    def decide(self, tool, sid="w-1", **inp):
        ev = {"session_id": sid, "cwd": str(self.proj), "tool_name": tool, "tool_input": inp}
        out = run("guard.py", stdin=json.dumps(ev), home=self.home).stdout.strip()
        return json.loads(out)["hookSpecificOutput"]["permissionDecision"] if out else None

    def test_worker_stop_list_asks(self):
        self.assertEqual(self.decide("Bash", command="git -C x commit -m y"), "ask")
        self.assertEqual(self.decide("Bash", command="git --git-dir /tmp/repo commit -m y"), "ask")
        self.assertEqual(self.decide("Bash", command="git --work-tree /tmp push origin main"), "ask")
        self.assertEqual(self.decide("PowerShell", command="git.exe -C x push origin main"), "ask")
        self.assertEqual(self.decide("PowerShell", command="gh.exe api repos/o/r/issues --method POST"), "ask")
        self.assertEqual(self.decide("PowerShell", command="git push origin main"), "ask")
        self.assertEqual(self.decide("Bash", command="gh pr create --fill"), "ask")
        self.assertEqual(self.decide("Bash", command="gh api repos/o/r/issues -f title=x"), "ask")
        self.assertEqual(self.decide("Bash", command="gh api repos/o/r/issues --method=POST"), "ask")
        self.assertEqual(self.decide("Bash", command="gh api graphql -f query='mutation { addPullRequestReview { clientMutationId } }'"), "ask")
        self.assertIsNone(self.decide("Bash", command="gh api repos/o/r/issues --method GET"))
        self.assertEqual(self.decide("mcp__tracker__create_issue"), "ask")

    def test_reads_and_other_sessions_pass(self):
        self.assertIsNone(self.decide("Bash", command="git -C x log --oneline && gh api repos/o/r/pulls"))
        self.assertIsNone(self.decide("mcp__tracker__get_issue"))
        self.assertIsNone(self.decide("Bash", sid="capo-or-other", command="git push"))

    def test_project_config_extends_and_scopes(self):
        cfg = self.proj / ".claude" / "crew.json"
        cfg.parent.mkdir()
        cfg.write_text(json.dumps({"stop_list": {"commands": ["\\bnpm publish\\b"], "read_tools": ["add_comment_draft"]}}), encoding="utf-8")
        self.assertEqual(self.decide("Bash", command="npm publish"), "ask")
        self.assertIsNone(self.decide("mcp__x__add_comment_draft"))
        cfg.write_text(json.dumps({"stop_list": {"scope": "all"}}), encoding="utf-8")
        self.assertEqual(self.decide("Bash", sid="any", command="git push"), "ask")
        cfg.write_text(json.dumps({"stop_list": {"scope": "off"}}), encoding="utf-8")
        self.assertEqual(self.decide("Bash", command="git push"), "ask")

    def test_non_mutating_lookalikes_pass(self):
        self.assertIsNone(self.decide("Bash", command="git stash push -m wip"))
        self.assertIsNone(self.decide("Bash", command="git log --grep push"))
        self.assertIsNone(self.decide("Bash", command="git -c core.pager=cat show commit"))
        self.assertIsNone(self.decide("Bash", command="gh api -X GET repos/o/r/issues -f state=open"))
        self.assertEqual(self.decide("Bash", command="git -c user.name=x commit -m y"), "ask")
        self.assertEqual(self.decide("Bash", command="gh api -X GET graphql -f query='mutation { x }'"), "ask")

    def test_broken_config_asks_only_workers(self):
        cfg = self.proj / ".claude" / "crew.json"
        cfg.parent.mkdir()
        cfg.write_text("{broken", encoding="utf-8")
        self.assertEqual(self.decide("Bash", command="ls"), "ask")
        self.assertIsNone(self.decide("Bash", sid="other", command="git push"))

    def test_bad_input_fails_closed(self):
        r = run("guard.py", stdin="not json", home=self.home)
        self.assertEqual(r.returncode, 0)
        out = json.loads(r.stdout)["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "ask")

    def test_launch_records_sid(self):
        d = Path(tempfile.mkdtemp())
        r = run("launch_worker.py", "SID-1", "--cwd", str(d), home=self.home)
        sid = r.stdout.split("session-id: ")[1].split()[0]
        self.assertEqual((self.home / ".claude" / "crew" / "SID-1" / "sid").read_text(encoding="utf-8"), sid)

    def test_worker_prompt_carries_delegation_plan_rule(self):
        r = run("launch_worker.py", "DP-1", "--cwd", str(tempfile.mkdtemp()), home=self.home)
        self.assertIn("Delegation plan", r.stdout)
        self.assertIn("PLAN CHANGE:", r.stdout)
        skill = (ROOT / "skills" / "capo" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("## Delegation plan", skill)
        self.assertIn("a running worker does not re-read the task file", skill)
        self.assertIn("make `code-scout` required for those traces", skill)

    def test_design_review_covers_shared_state_and_clean_start(self):
        skill = (ROOT / "skills" / "capo" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("shared by two runs that can overlap", skill)
        self.assertIn("each new run start on clean state", skill)
        self.assertIn("A refused tool call refuses that call only", skill)
        self.assertIn("late event for a context that is no longer current", skill)
        self.assertIn("A -> B -> A", skill)
        self.assertIn("look for the answer in the task's ticket", skill)


class WatchdogTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.d = Path(tempfile.mkdtemp())
        self.worker = self.d / "w.jsonl"
        self.capo = self.d / "c.jsonl"
        self.capo.write_text("{}\n", encoding="utf-8")

    def write(self, rows, age_min):
        self.worker.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        t = time.time() - age_min * 60
        os.utime(self.worker, (t, t))

    def turn(self, age_min, stop="end_turn", ctx=1000):
        stamp = datetime.fromtimestamp(time.time() - age_min * 60, timezone.utc).isoformat()
        return {"type": "assistant", "timestamp": stamp, "message": {"model": "m", "stop_reason": stop,
                "usage": {"input_tokens": ctx, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0, "output_tokens": 7}}}

    def dog(self, *extra):
        return run("watchdog.py", "WD-1", str(self.worker), "--once", "--dry", *extra, home=self.home)

    def age_capo(self, minutes):
        t = time.time() - minutes * 60
        os.utime(self.capo, (t, t))

    def test_waiting_worker_and_silent_capo_alerts(self):
        self.write([self.turn(20)], 20)
        self.age_capo(30)
        r = self.dog("--capo", str(self.capo))
        self.assertIn("ALERT: WD-1: the worker has waited", r.stdout)
        board = (self.home / ".claude" / "crew" / "WD-1" / "board.md").read_text(encoding="utf-8")
        self.assertIn("waiting since", board)
        self.assertIn("WAITING", board)

    def test_capo_that_answered_is_quiet(self):
        self.write([self.turn(20)], 20)
        self.age_capo(5)
        self.assertNotIn("ALERT", self.dog("--capo", str(self.capo)).stdout)

    def test_capo_txt_is_used(self):
        self.write([self.turn(20)], 20)
        self.age_capo(5)
        crew = self.home / ".claude" / "crew" / "WD-1"
        crew.mkdir(parents=True)
        (crew / "capo.txt").write_text(str(self.capo), encoding="utf-8")
        self.assertNotIn("ALERT", self.dog().stdout)

    def test_stalled_turn_and_context(self):
        self.write([self.turn(30, stop="tool_use", ctx=200000)], 30)
        out = self.dog("--capo", str(self.capo), "--ctx-alert", "150000").stdout
        self.assertIn("mid-turn and silent", out)
        self.assertIn("context is 200000 tokens", out)

    def test_fresh_work_is_quiet_and_stop_writes_file(self):
        self.write([self.turn(1, stop="tool_use")], 1)
        self.assertNotIn("ALERT", self.dog("--capo", str(self.capo)).stdout)
        run("watchdog.py", "WD-1", "--stop", home=self.home)
        self.assertTrue((self.home / ".claude" / "crew" / "WD-1" / "watchdog.stop").exists())


class EndWorkerTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.sid = "00000000-1111-2222-3333-444444444444"
        crew = self.home / ".claude" / "crew" / "EW-1"
        crew.mkdir(parents=True)
        (crew / "sid").write_text(self.sid, encoding="utf-8")
        proj = self.home / ".claude" / "projects" / "p"
        proj.mkdir(parents=True)
        self.t = proj / f"{self.sid}.jsonl"
        self.crew = crew

    def rows(self, stop):
        r = {"type": "assistant", "timestamp": "2026-01-01T00:00:00+00:00",
             "message": {"stop_reason": stop, "usage": {}}}
        self.t.write_text(json.dumps(r) + "\n", encoding="utf-8")

    def test_refuses_mid_turn(self):
        self.rows("tool_use")
        r = run("end_worker.py", "EW-1", home=self.home)
        self.assertEqual(r.returncode, 1)
        self.assertIn("mid-turn", r.stdout)
        self.assertTrue((self.crew / "sid").exists())

    def test_idle_worker_is_ended(self):
        self.rows("end_turn")
        r = run("end_worker.py", "EW-1", home=self.home)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("claude --resume " + self.sid, r.stdout)
        self.assertFalse((self.crew / "sid").exists())
        self.assertTrue((self.crew / "watchdog.stop").exists())

    def test_process_match_supports_session_id_and_resume(self):
        self.assertTrue(end_worker.process_line_matches(f"claude --session-id {self.sid}", self.sid))
        self.assertTrue(end_worker.process_line_matches(f"node claude --resume {self.sid}", self.sid))
        self.assertFalse(end_worker.process_line_matches(f"claude --resume another-session", self.sid))


if __name__ == "__main__":
    unittest.main()
