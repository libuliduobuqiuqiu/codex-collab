"""Local regression tests. No Codex account or external services required."""

import asyncio
from contextlib import nullcontext
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from server.codex_bridge import CodexJobManager
from server.config_store import ConfigStore


class StoreTests(unittest.TestCase):
    def setUp(self):
        Path(".collab").mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=Path.cwd() / ".collab")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = ConfigStore(self.root)

    def test_defaults_and_legacy(self):
        cfg = self.store.load_config()["codex"]
        self.assertEqual((cfg["idle_timeout_sec"], cfg["timeout_sec"], cfg["on_timeout"]), (600, 1800, "warn"))
        self.store.config_path.write_text('{"codex":{"timeout_sec":600}}')
        cfg = self.store.load_config()["codex"]
        self.assertEqual((cfg["idle_timeout_sec"], cfg["timeout_sec"], cfg["on_timeout"]), (600, 600, "warn"))

    def test_bounds_and_workspace(self):
        for raw, idle, total in [(0, 0, 0), (-5, 60, 120), ("1", 60, 120),
                                 (90000, 7200, 14400), ("bad", 600, 1800)]:
            cfg = self.store.save_config({"codex": {"timeout_sec": raw, "idle_timeout_sec": raw,
                                                    "on_timeout": "invalid"}})["codex"]
            self.assertEqual((cfg["idle_timeout_sec"], cfg["timeout_sec"], cfg["on_timeout"]), (idle, total, "warn"))
        (self.root / ".agents").mkdir()
        (self.root / ".agents/codex-collab.json").write_text('{"codex":{"on_timeout":"terminate"}}')
        self.assertEqual(self.store.load_config(str(self.root))["codex"]["on_timeout"], "terminate")
        self.assertEqual(self.store.load_config()["codex"]["on_timeout"], "warn")

    def test_boards_and_registry(self):
        for i in range(52):
            self.store.register_session(str(i), str(self.root))
        registry = self.store.load_sessions()
        self.assertEqual(len(registry["sessions"]), 50)
        self.assertNotIn("1", registry["sessions"])
        self.assertEqual(registry["last_active_conversation_id"], "51")
        self.store.reset_board("legacy")
        self.store.update_stage("plan", "running", task_title="alpha", conversation_id="A")
        self.store.reset_board("beta", conversation_id="B")
        self.store.update_stage("plan", "failed", conversation_id="../A")
        self.assertEqual(self.store.load_board(conversation_id="A")["active_stage"], "plan")
        self.assertIsNone(self.store.load_board(conversation_id="B")["active_stage"])
        self.assertEqual(self.store.load_board()["task_title"], "legacy")
        self.assertEqual(self.store.load_sessions()["sessions"]["A"]["task_title"], "alpha")
        self.assertTrue((self.root / "boards/A.json").exists())
        self.assertFalse((self.root / "A.json").exists())

    def test_runs_filter_before_limit(self):
        self.store.runs_path.write_text('[{"cwd":"/p"}]')
        self.store.append_run({"conversation_id": "A", "cwd": "/p/."})
        self.store.append_run({"conversation_id": "B", "cwd": "/q"})
        runs = self.store.load_runs
        self.assertEqual(len(runs(scope="all")), 3)
        self.assertEqual(len(runs(scope="project", cwd="/p")), 2)
        self.assertEqual(runs(1, scope="session", conversation_id="A")[0]["cwd"], "/p/.")
        self.assertFalse(runs(scope="session", conversation_id="new"))
        self.assertFalse(runs(scope="project", cwd=""))
        self.assertFalse(runs(scope="typo"))

    def test_hook_workspace_fallback(self):
        def invoke(n):
            result = subprocess.check_output([sys.executable, "hooks/pre_invocation.py"],
                input=json.dumps(dict(invocationNum=n, conversationId="turn", workspacePaths=[str(self.root)])),
                env={**os.environ, "PLUGIN_DATA": str(self.root)}, text=True)
            return json.loads(result)
        self.assertEqual(invoke(1), {})
        policy = invoke(0)["injectSteps"][0]["systemMessage"]["systemMessage"]
        for part in ("conversation_id=turn", f"cwd={self.root}", "idle_timeout_sec=600", "timeout_sec=1800", "on_timeout=warn"):
            self.assertIn(part, policy)
        self.assertTrue((self.root / "boards/turn.json").is_file())


    def test_session_start_registers_without_banner(self):
        hooks = json.loads(Path("hooks.json").read_text())["codex-collab-routing"]
        command = hooks["SessionStart"][0]["command"]
        self.assertEqual(command, "python3 ./hooks/pre_invocation.py")
        self.store.register_session("previous", "/old")
        payload = dict(hookEventName="SessionStart", conversationId="fresh", cwd=str(self.root))
        output = subprocess.check_output(command.split(), input=json.dumps(payload), text=True,
                                         env={**os.environ, "PLUGIN_DATA": str(self.root)})
        self.assertEqual(json.loads(output), {})
        registry = self.store.load_sessions()
        self.assertEqual(registry["last_active_conversation_id"], "fresh")
        self.assertEqual(registry["sessions"]["fresh"]["cwd"], str(self.root))
        self.assertIsNone(self.store.load_board(conversation_id="fresh")["active_stage"])


class JobTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        Path(".collab").mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=Path.cwd() / ".collab")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        # Keep repository discovery independent of the checkout and its Git index.
        git = patch("server.codex_bridge.asyncio.to_thread", return_value={"is_git": False})
        git.start()
        self.addCleanup(git.stop)
        self.manager = CodexJobManager(self.root)
        self.binary = self.root / "fake-codex"
        self.binary.write_text(f"#!{sys.executable}\nimport time, sys\nexec(sys.stdin.read())\n")
        self.binary.chmod(0o700)

    async def start(self, script="time.sleep(15)", conversation_id="A", **kwargs):
        with patch.object(tempfile, "tempdir", str(self.root)):
            job = await self.manager.start_job(
                prompt=script, cwd=str(self.root) + "/.", stage="implement", conversation_id=conversation_id,
                codex_cfg={"codex_bin": str(self.binary)}, **kwargs)
        self.addAsyncCleanup(self.finish, job)
        return job

    async def finish(self, job):
        if not job.task.done():
            await self.manager.cancel_job(job.job_id)
        await asyncio.wait_for(job.task, 6)

    async def test_archive_scope_order_and_retention(self):
        store = ConfigStore(self.root)
        for i in range(35):
            store.append_run(dict(job_id=f"old{i}", timestamp=i, conversation_id="A",
                                  cwd=str(self.root), ok=True, duration_sec=7))
        first = await self.start()
        second = await self.start(conversation_id="B")
        store.append_run(dict(job_id=first.job_id, timestamp=1, conversation_id="A", ok=True))
        other = self.root / "jobs/other"
        other.mkdir()
        (other / "meta.json").write_text(json.dumps(dict(status="running", conversation_id="C",
            cwd="/elsewhere", started_at=second.started_at + 1)))
        for manager in (self.manager, CodexJobManager(self.root)):
            archive = manager.list_scope_jobs("A")
            self.assertEqual(len(archive), 30)
            self.assertEqual([j["job_id"] for j in archive], [first.job_id] + [f"old{i}" for i in range(34, 5, -1)])
            self.assertEqual(archive[0]["status"], "running")
            self.assertEqual(archive[1]["status"], "completed")
            self.assertFalse(manager.list_scope_jobs("A", limit=0))
            project = manager.list_scope_jobs(cwd=str(self.root) + "/.", scope="project", limit=2)
            self.assertEqual([r["job_id"] for r in project], [second.job_id, first.job_id])
            for conv, cwd, scope, expected in [
                ("A", "", "session", first.job_id), ("unknown", "", "session", ""),
                ("A", str(self.root), "project", second.job_id), ("A", "", "project", ""),
                ("A", "", "all", "other"), ("A", "", "invalid", ""),
            ]:
                self.assertEqual(manager.get_latest_running_job_id(conv, cwd, scope), expected)
                if not expected:
                    self.assertEqual(manager.list_scope_jobs(conv, cwd, scope), [])
        await self.finish(first)
        self.assertEqual(self.manager.get_latest_running_job_id("A"), "")

    async def test_archive_state_and_feed(self):
        # Run with the actual SDK when available. Only stub registration and result
        # containers on machines where the plugin SDK isn't installed.
        modules = {}
        try:
            from mcp.server.mcpserver.tools.base import Tool
        except ModuleNotFoundError:
            Tool = None
            def decorator(*args, **kwargs):
                return lambda fn: fn
            sdk = SimpleNamespace(tool=decorator, resource=decorator)
            modules = {
                "mcp": SimpleNamespace(types=SimpleNamespace(CallToolResult=SimpleNamespace, TextContent=SimpleNamespace)),
                "mcp.server.mcpserver": SimpleNamespace(MCPServer=lambda **kwargs: sdk, Context=object),
            }
        spec = importlib.util.spec_from_file_location("test_backend", "server/server.py")
        backend = importlib.util.module_from_spec(spec)
        sdk_modules = patch.dict(sys.modules, modules) if modules else nullcontext()
        with patch.dict(os.environ, CODEX_COLLAB_DATA_DIR=str(self.root)), sdk_modules:
            spec.loader.exec_module(backend)
        if Tool:
            tool = Tool.from_function(backend.open_console)
            self.assertEqual(tool.context_kwarg, "ctx")
            self.assertEqual(set(tool.parameters["properties"]), {"refresh_quota", "workspace_cwd", "conversation_id", "scope"})
        backend.jobs = self.manager
        old = await self.start("print('{}')")
        await old.task
        live = await self.start()
        await self.start(conversation_id="B")
        feed = (await backend.app_get_job_feed(job_id=old.job_id, conversation_id="A")).structured_content
        self.assertEqual(feed["progress"]["job_id"], old.job_id)
        with patch.object(backend, "_get_quota_smart", return_value={}), \
             patch.object(backend, "read_codex_models", return_value={}), patch.object(backend, "find_codex_bin", return_value=""):
            ctx = SimpleNamespace(request_context=SimpleNamespace(meta={"conversationId": "A"}))
            state = (await backend.open_console(ctx=ctx)).structured_content
            self.assertEqual(state["active_job"]["meta"]["job_id"], live.job_id)
            empty = (await backend.open_console(ctx=ctx, conversation_id="empty")).structured_content
            self.assertEqual((empty["archive_jobs"], empty["latest_running_job_id"]), ([], ""))
        for result in (state, feed):
            self.assertEqual(result["latest_running_job_id"], live.job_id)
            self.assertEqual([r["job_id"] for r in result["archive_jobs"]], [live.job_id, old.job_id])
            self.assertTrue({"job_id", "stage", "status", "ok", "model", "duration_sec", "timestamp",
                             "summary", "conversation_id", "cwd"} <= result["archive_jobs"][0].keys())

        backend.store.runs_path.write_text(json.dumps([
            dict(job_id=f"pruned{i}", conversation_id="A", timestamp=i, ok=True, summary="retained")
            for i in range(32)
        ]))
        pruned = (await backend.app_get_job_feed(job_id="pruned31", conversation_id="A")).structured_content
        self.assertEqual((len(pruned["archive_jobs"]), pruned["archive_total"]), (30, 34))
        self.assertTrue(pruned["progress"]["meta"]["summary_only"])
        self.assertEqual(pruned["progress"]["meta"]["summary"], "retained")

    async def test_scoped_resolution_and_cancel(self):
        job = await self.start()
        self.assertEqual(job.cwd, str(self.root))
        self.assertFalse((await self.manager.cancel_job(conversation_id="B"))["ok"])
        self.assertFalse((await self.manager.wait_for_progress(conversation_id="B"))["found"])
        self.assertEqual(job.status, "running")
        for manager in (self.manager, CodexJobManager(self.root)):
            self.assertIsNone(manager.resolve_job_id(conversation_id="B"))
            self.assertIsNone(manager.get_latest_summary(conversation_id="B"))
            self.assertIsNone(manager.resolve_job_id(scope="project", cwd="/elsewhere"))
            self.assertIsNone(manager.resolve_job_id("missing", scope="all"))
            self.assertEqual(manager.resolve_job_id(job.job_id, conversation_id="B"), job.job_id)
            self.assertEqual(manager.resolve_job_id(scope="project", cwd=str(self.root / "x/..")), job.job_id)
            self.assertEqual(manager.get_latest_summary(conversation_id="A")["meta"]["conversation_id"], "A")
        second = await self.start(conversation_id="C")
        self.assertEqual(self.manager.resolve_job_id(scope="all"), second.job_id)
        await self.manager.cancel_job(conversation_id="C")
        await second.task
        self.assertEqual(second.status, "cancelled")
        self.assertEqual(self.manager.resolve_job_id(scope="all"), job.job_id)
        self.assertIsNone(self.manager.get_latest_summary(conversation_id="B"))

    async def test_cursor_resets_and_disk_history(self):
        job = await self.start("print('{}')")
        await job.task
        for manager in (self.manager, CodexJobManager(self.root)):
            feed = await manager.wait_for_progress(conversation_id="A", cursor_job_id="other", since_seq=999)
            self.assertTrue(feed["events"])
            self.assertEqual(feed["meta"]["status"], "completed")
            self.assertIsNone(manager.get_latest_summary(conversation_id="B"))
            self.assertFalse((await manager.wait_for_progress(
                conversation_id="A", cursor_job_id=job.job_id, since_seq=feed["next_cursor"]))["events"])
        legacy = self.root / "jobs/legacy"
        legacy.mkdir()
        (legacy / "meta.json").write_text(json.dumps({"cwd": str(self.root), "status": "completed",
                                                      "job_id": "legacy", "started_at": job.started_at + 1}))
        self.assertEqual(self.manager.resolve_job_id(scope="project", cwd=str(self.root)), "legacy")
        self.assertEqual(self.manager.resolve_job_id(conversation_id="A"), job.job_id)

    async def test_forced_termination_after_grace_period(self):
        job = await self.start("import signal; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(15)",
                               timeout_sec=1, idle_timeout_sec=0, on_timeout="terminate")
        await asyncio.wait_for(job.task, 8)
        self.assertEqual(job.proc.returncode, -9)
        self.assertGreaterEqual(job.result["duration_sec"], 4)
        self.assertEqual(job.status, "timed_out")

    async def test_stdout_stderr_and_unlimited(self):
        jobs = [await self.start("for i in range(9): print('{}', file=sys." + stream +
                                 ", flush=True); time.sleep(.3)", idle_timeout_sec=1, timeout_sec=0,
                                 on_timeout="terminate") for stream in ("stdout", "stderr")]
        jobs.append(await self.start("time.sleep(2)", timeout_sec=0, idle_timeout_sec=0, on_timeout="terminate"))
        await asyncio.wait_for(asyncio.gather(*(j.task for j in jobs)), 6)
        for job in jobs:
            self.assertEqual(job.status, "completed")
            self.assertGreater(job.result["duration_sec"], 1.5)
            self.assertFalse(job.snapshot_meta()["proc_alive"])

    async def test_warning_wakes_waiter_snooze_and_repeat(self):
        job = await self.start(idle_timeout_sec=1, timeout_sec=0)
        async def warning():
            return await asyncio.wait_for(self.manager.wait_for_progress(
                job.job_id, wait_sec=10, wait_for_finish_only=True), 4)
        meta = (await warning())["meta"]
        self.assertTrue(meta["proc_alive"])
        self.assertEqual(meta["timeout_warning"]["reason"], "idle")
        self.assertTrue(job.events[-1]["extra"]["timeout_warning"])
        self.assertEqual(json.loads(job.meta_path.read_text())["timeout_warning"], meta["timeout_warning"])
        await asyncio.sleep(1.1)
        self.assertEqual(job.last_seq, 1)
        self.assertFalse((await self.manager.snooze_job(conversation_id="B"))["ok"])
        await self.manager.snooze_job(job.job_id, 2)
        self.assertLess(job.snapshot_meta()["idle_sec"], 1)
        await asyncio.sleep(1.2)
        self.assertIsNone(job.timeout_warning)
        self.assertTrue((await warning())["meta"]["proc_alive"])
        self.assertEqual(job.last_seq, 2)

    async def test_terminate_idle_and_total(self):
        idle = await self.start(idle_timeout_sec=1, timeout_sec=5, on_timeout="terminate")
        total = await self.start("while True: print('{}', flush=True); time.sleep(.2)",
                                 idle_timeout_sec=1, timeout_sec=2, on_timeout="terminate")
        await asyncio.wait_for(asyncio.gather(idle.task, total.task), 7)
        for job, reason in ((idle, "idle"), (total, "total")):
            self.assertEqual(job.status, "timed_out")
            self.assertTrue(job.result["timed_out"])
            self.assertEqual(job.result["timed_out_reason"], reason)
            self.assertIsNotNone(job.proc.returncode)
            self.assertIsNone(job.timeout_warning)

    async def test_total_warn_allows_natural_completion(self):
        job = await self.start("time.sleep(2.2)", timeout_sec=1, idle_timeout_sec=0)
        progress = await self.manager.wait_for_progress(job.job_id, wait_sec=4)
        self.assertEqual(progress["meta"]["timeout_warning"]["reason"], "total")
        await job.task
        self.assertEqual(job.status, "completed")
        self.assertIsNone(job.timeout_warning)


class MonitorTests(unittest.TestCase):
    def test_bundle_with_simulated_host(self):
        subprocess.run(["node", "-"], check=True, text=True, input=r"""
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const html = fs.readFileSync('ui/dist/app.html', 'utf8');
const script = html.match(/<script>([\s\S]*)<\/script>/)[1];
new vm.Script(script);
// Substitute only the MCP client constructor, leaving the built pane and callbacks intact.
const source = script.replace(/new [\w$]+\(\{name:"codex-collab",version:"[\d.]+"\},\{\}\)/, 'host');
assert.notEqual(source, script);
const main = {}, handlers = {}, requests = [];
let poll, running = 'live';
const document = {
  getElementById(id) {
    if (id === 'main-layer') return main;
    if (['job-archive-picker', 'btn-follow-latest'].includes(id))
      return {addEventListener(type, fn) { handlers[id] = fn; }};
  },
  querySelectorAll(selector) {
    if (selector === '[data-filter]')
      return [{dataset:{filter:'file'}, addEventListener(type, fn) { handlers.filter = fn; }}];
    if (selector === '[data-scope]') {
      const button = {dataset:{scope:'project'}};
      handlers.project = () => button.onclick();
      return [button];
    }
    return [];
  },
};
const window = {
  addEventListener() {}, clearTimeout() {},
  setTimeout(fn, ms) { if (ms >= 2000) poll = fn; return 1; },
};
const job = id => ({job_id:id, stage:'implement', model:'model-'+id, last_seq:9,
  status:id === running ? 'running' : 'completed', duration_sec:42, elapsed_sec:42});
const snapshot = id => ({
  config:{mode:'standard'}, presets:[], sessions:{}, runs:[], board:{stages:{}},
  stages_meta:[{id:'implement', label:'编码实现'}], conversation_id:id, workspace_cwd:'/'+id,
  scope:'session', latest_running_job_id:running, archive_jobs:[job(running), job('old')],
  active_job:{meta:job(running), events:[]},
});
const host = {
  connect:async()=>{}, getHostContext:()=>({}), getHostCapabilities:()=>({message:true}),
  async callServerTool({name, arguments:args}) {
    requests.push(args);
    if (name === 'app_get_state')
      return {structuredContent:{...snapshot(args.conversation_id), scope:args.scope}};
    return {structuredContent:{...snapshot('B'), progress:{found:true, meta:job(args.job_id || running), events:[]}}};
  },
};
vm.runInNewContext(source, {host, document, window, console, URL, TextEncoder, TextDecoder, AbortController});
const result = id => host.ontoolresult({structuredContent:snapshot(id)});
const tick = () => new Promise(resolve => setImmediate(resolve));
const pick = async value => { handlers['job-archive-picker']({target:{value}}); await tick(); };
(async () => {
  await tick();
  result('A');
  assert.match(main.innerHTML, /title="\/A"/);
  await pick('old');
  handlers.filter();
  poll(); // The pending A response must be discarded after the explicit rebind.
  host.ontoolinput({arguments:{conversation_id:'B'}});
  result('B');
  await tick();
  result('A');
  assert.match(main.innerHTML, /cat-tab active" data-filter="all"/);
  assert.match(main.innerHTML, /title="\/B"/);
  assert.match(main.innerHTML, /本会话执行 · 共 2 次/);
  assert.match(main.innerHTML, /#2 · 编码实现 · 运行中/);
  assert.match(main.innerHTML, /#1 · 编码实现 · 42s · 成功/);
  poll(); await tick();
  assert.equal(requests.at(-1).conversation_id, 'B');
  assert.equal(requests.at(-1).workspace_cwd, '/B');
  assert.equal(requests.at(-1).job_id, '');
  await pick('old');
  poll(); await tick();
  assert.equal(requests.at(-1).job_id, 'old');
  assert.match(main.innerHTML, /model-old/);
  assert.match(main.innerHTML, /● 切回运行中/);
  await pick('live');
  assert.equal(requests.at(-1).job_id, '');
  await pick('old');
  handlers.filter();
  running = 'new';
  poll(); await tick();
  assert.equal(requests.at(-1).job_id, 'new');
  assert.equal(requests.at(-1).since_seq, 0);
  assert.match(main.innerHTML, /model-new/);
  assert.match(main.innerHTML, /cat-tab active" data-filter="all"/);
  assert.doesNotMatch(main.innerHTML, /btn-follow-latest/);
  poll(); await tick();
  assert.equal(requests.at(-1).job_id, '');
  await pick('old');
  handlers['btn-follow-latest'](); await tick();
  assert.equal(requests.at(-1).job_id, '');
  handlers.project(); await tick();
  host.ontoolinput({arguments:{}});
  result('A');
  assert.match(main.innerHTML, /本项目执行 · 共 2 次/);
})().catch(err => {console.error(err); process.exitCode = 1;});
""")


if __name__ == "__main__":
    unittest.main()
