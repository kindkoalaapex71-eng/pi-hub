# Claude sessions board (hub/ccsessions_pc.py), its optional hook (hub/claude_session_hook.py), and the Pi reading it
# through the hub. Transcripts are small stand-in files in a temp folder shaped like ~/.claude/projects; nothing real
# is read. The privacy test puts secret text in prompts, replies, titles and tool inputs and checks none of it leaves.

import io
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ["HUB_TOKEN"] = "test-token"
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "hub"))
sys.path.insert(0, str(ROOT / "pi"))

from aiohttp import ClientSession  # noqa: E402
from aiohttp.test_utils import TestServer  # noqa: E402

import app as pi  # noqa: E402
import ccsessions_pc as cs  # noqa: E402
import claude_session_hook as hook  # noqa: E402
import hub  # noqa: E402

SECRET = "PURPLE-OTTER-4417"
NOW = time.time()


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + ".000Z"


def user(t, text=f"please fix {SECRET}", **kw):
    return {"type": "user", "timestamp": iso(t), "cwd": "C:\\Users\\hari\\code\\traffic-bot", "gitBranch": "main",
            "isSidechain": False, "message": {"role": "user", "content": text}, **kw}


def result(t, tid="t1"):
    return {"type": "user", "timestamp": iso(t), "isSidechain": False,
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": f"out {SECRET}"}]}}


def said(t, stop="end_turn", text=f"done with {SECRET}"):
    return {"type": "assistant", "timestamp": iso(t), "isSidechain": False,
            "message": {"role": "assistant", "stop_reason": stop, "content": [{"type": "text", "text": text}]}}


def tool(t, name="Bash", tid="t1"):
    return {"type": "assistant", "timestamp": iso(t), "isSidechain": False,
            "message": {"role": "assistant", "stop_reason": "tool_use",
                        "content": [{"type": "tool_use", "id": tid, "name": name, "input": {"command": f"echo {SECRET}"}}]}}


class Board(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.base = Path(self.tmp.name)
        cs.CLAUDE_DIR = self.base; cs._cache.clear()

    def tearDown(self):
        cs.CLAUDE_DIR = None; cs._cache.clear(); self.tmp.cleanup()

    def write(self, folder, sid, lines, age=0):
        cs._cache.clear(); p = self.base / "projects" / folder / f"{sid}.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
        os.utime(p, (NOW - age, NOW - age))
        return p

    def one(self, lines, age=0, now=None, sid="aaaaaaaa-1111"):
        self.write("C--Users-hari-code-traffic-bot", sid, lines, age)
        d = cs.sessions(now or NOW)
        return next(s for s in d["sessions"] if s["id"] == sid)

    def test_finished_turn_is_idle(self):
        s = self.one([user(NOW - 60), said(NOW - 50)])
        self.assertEqual((s["status"], s["sure"], s["why"]), ("idle", True, "done"))
        self.assertEqual(s["project"], "traffic-bot"); self.assertEqual(s["branch"], "main")
        self.assertAlmostEqual(s["last_active"], NOW - 50, delta=1); self.assertTrue(s["live"])

    def test_prompt_or_tool_result_just_in_is_working(self):
        self.assertEqual(self.one([user(NOW - 5)])["status"], "working")
        self.assertEqual(self.one([user(NOW - 30), tool(NOW - 20), result(NOW - 3)])["status"], "working")
        s = self.one([user(NOW - 9), said(NOW - 3, stop=None)])
        self.assertEqual((s["status"], s["why"]), ("working", "thinking"))

    def test_a_question_needs_you_for_sure(self):
        s = self.one([user(NOW - 30), tool(NOW - 2, "AskUserQuestion")])
        self.assertEqual((s["status"], s["sure"], s["why"], s["tool"]), ("needs_you", True, "question", "AskUserQuestion"))
        s = self.one([user(NOW - 30), tool(NOW - 2, "ExitPlanMode")])
        self.assertEqual((s["status"], s["why"]), ("needs_you", "plan"))

    def test_a_tool_left_waiting_is_a_permission_guess(self):
        self.assertEqual(self.one([user(NOW - 30), tool(NOW - 5)])["status"], "working")        # just asked: still running
        s = self.one([user(NOW - 90), tool(NOW - 60)])
        self.assertEqual((s["status"], s["sure"], s["why"], s["tool"]), ("needs_you", False, "permission", "Bash"))
        self.assertEqual(self.one([user(NOW - 900), tool(NOW - 600, "Agent")])["status"], "working")  # subagents run long
        bypass = [{"type": "permission-mode", "permissionMode": "bypassPermissions"}, user(NOW - 90), tool(NOW - 60)]
        self.assertEqual(self.one(bypass)["status"], "working")                                  # nothing ever asks
        self.assertEqual(self.one([user(NOW - 9 * 3600), tool(NOW - 8 * 3600)])["status"], "idle")  # left overnight

    def test_quiet_or_interrupted_turn_is_idle(self):
        s = self.one([user(NOW - 900)])
        self.assertEqual((s["status"], s["why"]), ("idle", "stopped"))
        esc = user(NOW - 3, text=None); esc["message"]["content"] = [{"type": "text", "text": "[Request interrupted by user]"}]
        self.assertEqual(self.one([user(NOW - 10), esc])["status"], "idle")

    def test_side_lines_and_subagents_decide_nothing(self):
        side = said(NOW - 2, stop=None); side["isSidechain"] = True
        meta = user(NOW - 1, text="<command>"); meta["isMeta"] = True
        lines = [user(NOW - 60), said(NOW - 50), side, meta, {"type": "system", "subtype": "stop_hook_summary"},
                 {"type": "ai-title", "aiTitle": SECRET}, "not json"]
        p = self.write("C--x-proj", "bbbbbbbb-2222", [l for l in lines if isinstance(l, dict)])
        with p.open("a") as f:
            f.write("{cut off half a li\n")
        sub = self.base / "projects" / "C--x-proj" / "bbbbbbbb-2222" / "subagents"; sub.mkdir(parents=True)
        (sub / "agent-1.jsonl").write_text(json.dumps(user(NOW)) + "\n")
        d = cs.sessions(NOW)
        self.assertEqual([s["id"] for s in d["sessions"]], ["bbbbbbbb-2222"])
        self.assertEqual(d["sessions"][0]["status"], "idle")

    def test_order_counts_recent_only_and_long_files(self):
        self.write("C--a-one", "s-idle-0001", [user(NOW - 100), said(NOW - 90)], age=90)
        self.write("C--a-two", "s-work-0002", [user(NOW - 4)], age=4)
        self.write("C--a-three", "s-need-0003", [user(NOW - 90), tool(NOW - 80, "AskUserQuestion")], age=80)
        self.write("C--a-old", "s-old-0004", [user(NOW - 3 * 86400), said(NOW - 3 * 86400)], age=3 * 86400)
        d = cs.sessions(NOW)
        self.assertEqual([s["id"] for s in d["sessions"]], ["s-need-0003", "s-work-0002", "s-idle-0001"])
        self.assertEqual(d["counts"], {"needs_you": 1, "working": 1, "idle": 1}); self.assertFalse(d["hooks"])
        self.assertEqual(d["sessions"][0]["project"], "traffic-bot")
        big = [user(NOW - 100)] + [said(NOW - 99, stop="tool_use", text="x" * 4000) for _ in range(300)] + [said(NOW - 2)]
        p = self.write("C--a-big", "s-big-0005", big)
        self.assertGreater(p.stat().st_size, cs.TAIL_BYTES)
        self.assertEqual(next(s for s in cs.sessions(NOW)["sessions"] if s["id"] == "s-big-0005")["status"], "idle")

    def test_nothing_from_the_chat_leaves(self):
        title = {"type": "ai-title", "aiTitle": f"Fix {SECRET}"}
        self.one([title, user(NOW - 90), said(NOW - 80, stop="tool_use"), tool(NOW - 60)])
        self.one([user(NOW - 9), said(NOW - 3)], sid="cccccccc-3333")
        text = json.dumps(cs.sessions(NOW))
        self.assertNotIn(SECRET, text); self.assertNotIn("please fix", text); self.assertNotIn("echo", text)
        self.assertNotIn("Users", text)                                       # no full paths, just the folder's name
        for s in cs.sessions(NOW)["sessions"]:
            self.assertEqual(set(s), {"id", "project", "branch", "started", "last_active", "status", "sure", "why", "tool", "mode", "live", "source"})

    def test_hook_events_are_exact_and_win_when_newer(self):
        self.write("C--a-hooked", "dddddddd-4444", [user(NOW - 300), tool(NOW - 200)])
        hook.write({"session_id": "dddddddd-4444", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                    "tool_input": {"command": SECRET}}, base=self.base, now=NOW - 199)
        s = cs.sessions(NOW)["sessions"][0]
        self.assertEqual((s["status"], s["sure"], s["source"]), ("working", True, "hooks"))   # a long build, not a prompt
        hook.write({"session_id": "dddddddd-4444", "hook_event_name": "Notification", "notification_type": "permission_prompt",
                    "message": f"Claude needs your permission {SECRET}"}, base=self.base, now=NOW - 150)
        s = cs.sessions(NOW)["sessions"][0]
        self.assertEqual((s["status"], s["sure"], s["why"]), ("needs_you", True, "permission"))
        saved = (self.base / "pihub-session-events" / "dddddddd-4444.json").read_text()
        self.assertNotIn(SECRET, saved); self.assertNotIn("permission " , saved)
        self.write("C--a-hooked", "dddddddd-4444", [user(NOW - 300), tool(NOW - 200), result(NOW - 20), said(NOW - 10)])
        s = cs.sessions(NOW)["sessions"][0]
        self.assertEqual((s["status"], s["source"]), ("idle", "log"))                         # the log moved on: old hook ignored

    def test_hook_kinds_and_refusals(self):
        k = lambda **ev: hook.kind_of(ev)  # noqa: E731
        self.assertEqual(k(hook_event_name="PermissionRequest", tool_name="Write"), ("permission", "Write"))
        self.assertEqual(k(hook_event_name="PreToolUse", tool_name="AskUserQuestion"), ("question", "AskUserQuestion"))
        self.assertEqual(k(hook_event_name="Notification", notification_type="elicitation_dialog"), ("question", None))
        self.assertEqual(k(hook_event_name="Notification", notification_type="idle_prompt"), ("idle", None))
        self.assertEqual(k(hook_event_name="Notification", notification_type="auth_success"), (None, None))
        self.assertEqual(k(hook_event_name="Stop"), ("idle", None)); self.assertEqual(k(hook_event_name="SessionEnd"), ("ended", None))
        self.assertIsNone(hook.write({"session_id": "../../etc", "hook_event_name": "Stop"}, base=self.base))
        self.assertIsNone(hook.write({"session_id": "eeeeeeee-5555", "agent_id": "x", "hook_event_name": "Stop"}, base=self.base))
        with mock.patch.object(sys, "stdin", io.StringIO("not json")), mock.patch.object(hook, "write", side_effect=OSError):
            self.assertEqual(hook.main(), 0)                                                   # never in Claude Code's way

    def test_no_projects_folder_is_an_empty_board(self):
        d = cs.sessions(NOW)
        self.assertEqual((d["ok"], d["sessions"], d["counts"]["needs_you"]), (True, [], 0))


class ThroughThePi(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(); t = Path(self.tmp.name)
        cs.CLAUDE_DIR = t / "claude"; cs._cache.clear()
        p = t / "claude" / "projects" / "C--code-tars" / "ffffffff-6666.jsonl"; p.parent.mkdir(parents=True)
        p.write_text("\n".join(json.dumps(x) for x in [user(NOW - 90), tool(NOW - 80, "AskUserQuestion")]) + "\n")
        self.hub_server = TestServer(hub.make_app()); await self.hub_server.start_server()
        pi.DB_FILE, pi.CONFIG_FILE = t / "memory.db", t / "config.json"
        pi.CFG.update(hub_url=str(self.hub_server.make_url("")).rstrip("/"), hub_token="test-token", llm_url="http://127.0.0.1:9",
                      brain_dir=str(t / "brain"), backup_dir=str(t / "backups"), warm_up=False, worker_idle=0.05, connector_tick=3600, pi_token="")
        self.pi_server = TestServer(pi.make_app()); await self.pi_server.start_server()
        self.base = str(self.pi_server.make_url("")).rstrip("/")
        self.http = ClientSession()

    async def asyncTearDown(self):
        cs.CLAUDE_DIR = None; cs._cache.clear()
        await self.http.close(); await self.pi_server.close(); await self.hub_server.close(); self.tmp.cleanup()

    async def test_hub_needs_its_token(self):
        async with self.http.get(str(self.hub_server.make_url("/api/claude-sessions"))) as r:
            self.assertEqual(r.status, 401)

    async def test_board_through_the_pi(self):
        async with self.http.get(self.base + "/api/pc/claude-sessions") as r:
            self.assertEqual(r.status, 200); d = await r.json()
        self.assertTrue(d["ok"]); self.assertEqual(d["counts"]["needs_you"], 1)
        self.assertEqual(d["sessions"][0]["project"], "traffic-bot"); self.assertNotIn(SECRET, json.dumps(d))

    async def test_pc_down_is_a_clear_error(self):
        pi.CFG["hub_url"] = "http://127.0.0.1:9"
        async with self.http.get(self.base + "/api/pc/claude-sessions") as r:
            self.assertEqual(r.status, 502); self.assertIn("Can't reach the hub", (await r.json())["error"])


if __name__ == "__main__":
    unittest.main()
