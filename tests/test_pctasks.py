# PC tasks: only listed tasks run, inputs are checked and never reach a shell,
# confirm-only tasks need a tap, and the Pi / Organizer path works end to end.

import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ["HUB_TOKEN"] = "test-token"
os.environ["HUB_WATCH_INTERVAL"] = "0.05"
os.environ["HUB_WATCH_TIMEOUT"] = "3"
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "hub"))
sys.path.insert(0, str(ROOT / "pi"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from aiohttp import ClientSession  # noqa: E402
from aiohttp.test_utils import TestServer  # noqa: E402

import app as pi  # noqa: E402
import hub  # noqa: E402
import pctasks  # noqa: E402
from test_local import Fakes, call  # noqa: E402

PY = sys.executable
import app as pi  # noqa: E402,F811
TASKS = [
    {"id": "status", "name": "PC status", "type": "builtin", "action": "status"},
    {"id": "echo", "name": "Echo", "type": "command", "command": [PY, "-c", "import sys; print('got:', sys.argv[1])", "{word}"],
     "inputs": [{"name": "word", "label": "Word", "pattern": r"[\w ;&|$`'\"()-]+"}]},
    {"id": "slow", "name": "Slow", "type": "command", "command": [PY, "-c", "import time; time.sleep(5)"], "timeout": 0.5},
    {"id": "boom", "name": "Boom", "type": "command", "command": [PY, "-c", "raise SystemExit(3)"]},
    {"id": "danger", "name": "Danger", "type": "command", "command": [PY, "-c", "print('ran danger')"], "confirm": True},
    {"id": "off", "name": "Off", "type": "command", "command": [PY, "-c", "print(1)"], "enabled": False},
]


class Base(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        pctasks.TASKS_FILE, pctasks.RUN_LOG, pctasks.SHOTS = t / "tasks.json", t / "runs.jsonl", t / "screens"
        pctasks.TASKS_FILE.write_text(json.dumps(TASKS))
        pctasks.runs.clear()
        hub.LOG_FILE = t / "relays.jsonl"
        hub.profiles.clear(); hub.pending.clear(); hub.watches.clear(); hub.waiting.clear()
        self.hub_server = TestServer(hub.make_app()); await self.hub_server.start_server()
        self.hub_base = str(self.hub_server.make_url("")).rstrip("/")
        self.http = ClientSession()

    async def asyncTearDown(self):
        await self.http.close()
        await self.hub_server.close()
        self.tmp.cleanup()

    async def h(self, method, path, body=None, auth=True):
        headers = {"Authorization": "Bearer test-token"} if auth else {}
        async with self.http.request(method, self.hub_base + path, json=body, headers=headers) as r:
            return r.status, await r.json(content_type=None)

    async def finished(self, rid):
        for _ in range(100):
            _, runs = await self.h("GET", "/api/task-runs")
            r = next(x for x in runs["runs"] if x["id"] == rid)
            if r["status"] != "running":
                return r
            await asyncio.sleep(0.05)
        self.fail("task never finished")


class HubTaskTests(Base):
    async def test_needs_the_token(self):
        st, _ = await self.h("GET", "/api/tasks", auth=False)
        self.assertEqual(st, 401)

    async def test_lists_only_enabled_tasks(self):
        _, out = await self.h("GET", "/api/tasks")
        self.assertEqual([t["id"] for t in out["tasks"]], ["status", "echo", "slow", "boom", "danger"])

    async def test_unknown_and_switched_off_tasks_refused(self):
        st, out = await self.h("POST", "/api/tasks/rm_rf/run", {})
        self.assertEqual(st, 400); self.assertIn("No task", out["error"])
        st, out = await self.h("POST", "/api/tasks/off/run", {})
        self.assertEqual(st, 400); self.assertIn("switched off", out["error"])

    async def test_input_goes_in_as_one_argument_not_a_shell_command(self):
        sneaky = "hi; del x & echo pwned | $(whoami) `id`"
        st, run = await self.h("POST", "/api/tasks/echo/run", {"inputs": {"word": sneaky}})
        self.assertEqual(st, 200, run)
        r = await self.finished(run["id"])
        self.assertEqual(r["status"], "done")
        self.assertEqual(r["output"].strip(), "got: " + sneaky)  # printed as plain text; nothing extra ran

    async def test_inputs_are_checked(self):
        st, out = await self.h("POST", "/api/tasks/echo/run", {"inputs": {}})
        self.assertIn("Fill in", out["error"])
        st, out = await self.h("POST", "/api/tasks/echo/run", {"inputs": {"word": "a\nb"}})
        self.assertEqual(st, 400)
        st, out = await self.h("POST", "/api/tasks/echo/run", {"inputs": {"word": "x", "extra": "y"}})
        self.assertIn("doesn't take", out["error"])

    async def test_timeout_and_failure_reported(self):
        _, run = await self.h("POST", "/api/tasks/slow/run", {})
        r = await self.finished(run["id"])
        self.assertEqual(r["status"], "failed"); self.assertIn("took too long", r["output"])
        _, run = await self.h("POST", "/api/tasks/boom/run", {})
        r = await self.finished(run["id"])
        self.assertEqual((r["status"], r["exit_code"]), ("failed", 3))

    async def test_confirm_tasks_need_the_tap(self):
        st, out = await self.h("POST", "/api/tasks/danger/run", {})
        self.assertEqual(st, 400); self.assertIn("tap Run", out["error"])
        st, run = await self.h("POST", "/api/tasks/danger/run", {"confirmed": True})
        self.assertEqual((await self.finished(run["id"]))["output"].strip(), "ran danger")

    async def test_builtin_status_and_log(self):
        _, run = await self.h("POST", "/api/tasks/status/run", {})
        r = await self.finished(run["id"])
        self.assertIn("Disk:", r["output"])
        self.assertTrue(pctasks.RUN_LOG.read_text().strip())

    def test_broken_tasks_file_explained(self):
        pctasks.TASKS_FILE.write_text("[{oops")
        with self.assertRaises(pctasks.TaskError) as e:
            pctasks.load_tasks()
        self.assertIn("typo", str(e.exception))

    def test_default_list_is_created(self):
        pctasks.TASKS_FILE.unlink()
        ids = [t["id"] for t in pctasks.load_tasks()]
        self.assertEqual(ids[:3], ["status", "open_url", "screenshot"])
        sleep = next(t for t in pctasks.load_tasks() if t["id"] == "sleep")
        self.assertTrue(sleep["confirm"])


class PiTaskTests(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        t = Path(self.tmp.name)
        self.fakes = Fakes()
        self.fake_server = TestServer(self.fakes.app()); await self.fake_server.start_server()
        pi.DB_FILE, pi.CONFIG_FILE = t / "memory.db", t / "config.json"
        pi.CFG.update(hub_url=self.hub_base, hub_token="test-token", llm_url=str(self.fake_server.make_url("")).rstrip("/"),
                      brain_dir=str(t / "brain"), backup_dir=str(t / "backups"), warm_up=False, worker_idle=30,
                      connector_tick=3600, pi_token="", pc_mac="")
        self.pi_server = TestServer(pi.make_app()); await self.pi_server.start_server()
        self.base = str(self.pi_server.make_url("")).rstrip("/")

    async def asyncTearDown(self):
        await self.pi_server.close(); await self.fake_server.close()
        await super().asyncTearDown()

    async def p(self, method, path, body=None):
        async with self.http.request(method, self.base + path, json=body) as r:
            return r.status, await r.json(content_type=None)

    async def test_tapped_on_screen_can_run_confirm_tasks(self):
        _, run = await self.p("POST", "/api/pc/tasks/danger/run", {})
        self.assertEqual((await self.finished(run["id"]))["output"].strip(), "ran danger")

    async def test_output_can_go_to_the_inbox(self):
        _, run = await self.p("POST", "/api/pc/tasks/status/run", {})
        await self.finished(run["id"])
        st, out = await self.p("POST", f"/api/pc/runs/{run['id']}/inbox", {})
        self.assertEqual(st, 200)
        _, inbox = await self.p("GET", "/api/inbox")
        self.assertIn("Disk:", inbox["items"][0]["text"])

    async def test_organizer_runs_safe_tasks_and_reports(self):
        self.fakes.replies += [call("run_pc_task", {"task": "echo", "inputs": {"word": "hello"}}),
                               {"role": "assistant", "content": "done"}]
        _, out = await self.p("POST", "/api/agent", {"text": "echo hello on my pc"})
        self.assertIn("got: hello", out["reply"])

    async def test_organizer_cannot_run_confirm_tasks_alone(self):
        self.fakes.replies += [call("run_pc_task", {"task": "Danger"}), {"role": "assistant", "content": "ok"}]
        _, out = await self.p("POST", "/api/agent", {"text": "do the dangerous thing"})
        self.assertIn("waiting for you to tap Run", out["reply"])
        _, runs = await self.h("GET", "/api/task-runs")
        self.assertEqual(runs["runs"], [])  # nothing ran
        _, state = await self.p("GET", "/api/hub/state")
        pid = state["pc_pending"][0]["id"]
        _, run = await self.p("POST", f"/api/pc/pending/{pid}/run", {})
        self.assertEqual((await self.finished(run["id"]))["output"].strip(), "ran danger")

    async def test_wake_needs_the_address_and_builds_a_magic_packet(self):
        st, out = await self.p("POST", "/api/pc/wake", {})
        self.assertIn("network card address", out["error"])
        pkt = pi.magic_packet("3C:52:82:AB:CD:EF")
        self.assertEqual((len(pkt), pkt[:6], pkt[6:12]), (102, b"\xff" * 6, bytes.fromhex("3C5282ABCDEF")))


if __name__ == "__main__":
    unittest.main()


class PcQuickRuleTests(unittest.TestCase):
    def test_common_pc_questions(self):
        self.assertEqual(pi.pc_quick_task("how much disk space is free on my PC?"), "status")
        self.assertEqual(pi.pc_quick_task("whats my laptop battery at"), "status")
        self.assertEqual(pi.pc_quick_task("take a screenshot of my computer"), "screenshot")
        self.assertIsNone(pi.pc_quick_task("put my pc to sleep"))          # never by rule
        self.assertIsNone(pi.pc_quick_task("how much disk space do papers need"))  # not about the PC


class ConnectTabsTests(Base):
    """Connect page: see open tabs in a Chrome profile and connect one with a tap (no extension popup)."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        t = Path(self.tmp.name)
        pi.DB_FILE, pi.CONFIG_FILE = t / "memory.db", t / "config.json"
        pi.CFG.update(hub_url=self.hub_base, hub_token="test-token", llm_url="http://127.0.0.1:9", brain_dir=str(t / "brain"),
                      backup_dir=str(t / "backups"), warm_up=False, worker_idle=30, connector_tick=3600, pi_token="")
        self.pi_server = TestServer(pi.make_app()); await self.pi_server.start_server()
        self.base = str(self.pi_server.make_url("")).rstrip("/")
        self.regs = [{"name": "gemini", "host": "gemini.google.com", "open": True}]
        self.open = [{"id": 7, "title": "Claude", "host": "claude.ai"}, {"id": 8, "title": "Inbox", "host": "mail.google.com"},
                     {"id": 9, "title": "Gemini 2", "host": "gemini.google.com"}]
        self.ws = await self.http.ws_connect(f"{self.hub_base}/ws?profile=main&token=test-token")
        await self.push()
        self.task = asyncio.create_task(self.extension())
        while not hub.profiles.get("main", {}).get("tabs"):
            await asyncio.sleep(0.02)

    async def push(self):
        await self.ws.send_json({"type": "tabs", "tabs": self.regs, "open": self.open, "version": "0.2.0"})

    async def extension(self):
        async for msg in self.ws:
            cmd = msg.json(); out = {"ok": True}
            if cmd["action"] == "register":
                tab = next((t for t in self.open if t["id"] == cmd["tabId"]), None)
                if not tab: out = {"ok": False, "error": "That tab isn't open any more"}
                else: self.open.remove(tab); self.regs.append({"name": cmd["name"], "host": tab["host"], "open": True})
            elif cmd["action"] == "unregister":
                self.regs[:] = [r for r in self.regs if r["name"] != cmd["tab"]]
            elif cmd["action"] == "grab":
                out = {"ok": True, "text": "Hello from the chat", "busy": False}
            await self.push()
            await self.ws.send_json({"type": "result", "id": cmd["id"], **out})

    async def asyncTearDown(self):
        await self.ws.close(); await self.pi_server.close()
        await super().asyncTearDown()

    async def p(self, method, path, body=None):
        async with self.http.request(method, self.base + path, json=body) as r:
            return r.status, await r.json(content_type=None)

    async def test_open_tabs_are_listed_with_ai_chats_first_and_names_suggested(self):
        _, out = await self.p("GET", "/api/chats")
        prof = out["profiles"][0]
        self.assertEqual([c["name"] for c in prof["connected"]], ["gemini"])
        self.assertEqual([(c["suggest"], c["chat"]) for c in prof["open"]], [("claude", True), ("gemini2", True), ("mail", False)])
        self.assertFalse(prof["old_extension"])

    async def test_connect_test_and_disconnect(self):
        st, out = await self.p("POST", "/api/chats/connect", {"profile": "main", "tab_id": 7, "name": "claude"})
        self.assertEqual((st, out["connected"]), (200, "main/claude"))
        _, state = await self.p("GET", "/api/hub/state")
        self.assertIn("claude", [t["name"] for t in state["profiles"]["main"]])
        _, t = await self.p("POST", "/api/chats/test", {"target": "main/claude"})
        self.assertIn("Hello from the chat", t["message"])
        await self.p("POST", "/api/chats/disconnect", {"target": "main/claude"})
        _, state = await self.p("GET", "/api/hub/state")
        self.assertEqual([t["name"] for t in state["profiles"]["main"]], ["gemini"])

    async def test_name_clash_and_gone_tab_are_explained(self):
        st, out = await self.p("POST", "/api/chats/connect", {"profile": "main", "tab_id": 7, "name": "Gemini"})
        self.assertNotEqual(st, 200); self.assertIn("already used", out["error"])
        st, out = await self.p("POST", "/api/chats/connect", {"profile": "main", "tab_id": 99, "name": "x"})
        self.assertNotEqual(st, 200); self.assertIn("isn't open", out["error"])
