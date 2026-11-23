# T3 Code link: pair with a one-time link, list threads, read one, send, start and stop.
# T3 Code here is a stand-in that checks the hub sends what the real one expects. Nothing real is contacted.

import sys
import tempfile
import unittest
from pathlib import Path

from aiohttp import web
from aiohttp.test_utils import TestServer

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))
import t3code  # noqa: E402

THREAD = {"id": "th1", "projectId": "p1", "title": "Fix the tests", "runtimeMode": "approval-required", "interactionMode": "default", "branch": "main",
          "modelSelection": {"instanceId": "claude", "model": "opus"}, "latestTurn": {"turnId": "t9", "state": "completed"}, "updatedAt": "2026-11-22T10:00:00.000Z", "archivedAt": None}


class T3Tests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._store, t3code.STORE = t3code.STORE, Path(self.tmp.name) / "t3code.json"
        self.got, self.running = [], False

        async def token(request):
            form = await request.post()
            self.got.append(("token", dict(form)))
            if form.get("subject_token") != "one-time":
                return web.json_response({"_tag": "EnvironmentAuthInvalidError", "reason": "invalid_credential"}, status=401)
            return web.json_response({"access_token": "acc-1", "issued_token_type": form["requested_token_type"], "token_type": "Bearer", "expires_in": 86400 * 30, "scope": form["scope"]})

        def authed(request):
            return request.headers.get("Authorization") == "Bearer acc-1"

        async def shell(request):
            if not authed(request):
                return web.json_response({"reason": "missing_credential"}, status=401)
            th = dict(THREAD, latestTurn={"turnId": "t9", "state": "running" if self.running else "completed"})
            old = dict(THREAD, id="old", title="Archived", archivedAt="2026-11-01T00:00:00.000Z")
            return web.json_response({"snapshotSequence": 1, "projects": [{"id": "p1", "title": "pi-hub", "workspaceRoot": "C:/x", "defaultModelSelection": None}], "threads": [th, old], "updatedAt": "x"})

        async def thread(request):
            self.got.append(("thread", request.match_info["id"], dict(request.query)))
            return web.json_response({"snapshotSequence": 1, "thread": dict(THREAD, messages=[
                {"id": "m1", "role": "user", "text": "run the tests", "streaming": False, "createdAt": "2026-11-22T09:59:00.000Z"},
                {"id": "m2", "role": "reasoning", "text": "thinking", "streaming": False, "createdAt": "2026-11-22T09:59:01.000Z"},
                {"id": "m3", "role": "assistant", "text": "All 150 pass.", "streaming": False, "createdAt": "2026-11-22T10:00:00.000Z"}])})

        async def dispatch(request):
            if not authed(request):
                return web.json_response({"reason": "missing_credential"}, status=401)
            self.got.append(("dispatch", await request.json()))
            return web.json_response({"sequence": 2})

        app = web.Application()
        app.add_routes([web.post("/oauth/token", token), web.get("/api/orchestration/shell", shell), web.get("/api/orchestration/threads/{id}", thread), web.post("/api/orchestration/dispatch", dispatch)])
        self.server = TestServer(app)
        await self.server.start_server()
        self.base = str(self.server.make_url("")).rstrip("/")

    async def asyncTearDown(self):
        await self.server.close()
        t3code.STORE = self._store
        self.tmp.cleanup()

    async def test_pair_list_read_send_start_stop(self):
        self.assertFalse(t3code.status()["paired"])
        with self.assertRaises(t3code.T3Error) as e:
            await t3code.shell()
        self.assertEqual(str(e.exception), "NOT_PAIRED")
        with self.assertRaises(t3code.T3Error):
            await t3code.pair(self.base + "/pair#token=wrong")
        st = await t3code.pair(self.base + "/pair#token=one-time")
        self.assertTrue(st["paired"])
        form = self.got[-1][1]
        self.assertEqual((form["grant_type"], form["subject_token_type"], form["scope"]), ("urn:ietf:params:oauth:grant-type:token-exchange",
                         "urn:t3:params:oauth:token-type:environment-bootstrap", "orchestration:read orchestration:operate"))       # no terminal, no settings
        sh = await t3code.shell()
        self.assertEqual(([p["title"] for p in sh["projects"]], [(t["title"], t["state"], t["project_title"]) for t in sh["threads"]]), (["pi-hub"], [("Fix the tests", "completed", "pi-hub")]))
        th = await t3code.thread("th1")
        self.assertEqual([(m["role"], m["text"]) for m in th["messages"]], [("user", "run the tests"), ("assistant", "All 150 pass.")])
        await t3code.send("th1", "  now commit it  ")
        cmd = self.got[-1][1]
        self.assertEqual((cmd["type"], cmd["threadId"], cmd["message"]["text"], cmd["message"]["role"], cmd["message"]["attachments"], cmd["runtimeMode"], cmd["interactionMode"]),
                         ("thread.turn.start", "th1", "now commit it", "user", [], "approval-required", "default"))
        self.assertTrue(cmd["commandId"] and cmd["message"]["messageId"] and cmd["createdAt"].endswith("Z"))
        self.running = True
        with self.assertRaises(t3code.T3Error) as e:
            await t3code.send("th1", "again")
        self.assertIn("still working", str(e.exception))
        await t3code.stop("th1")
        self.assertEqual((self.got[-1][1]["type"], self.got[-1][1]["threadId"]), ("thread.turn.interrupt", "th1"))
        self.running = False
        out = await t3code.start("p1", "add a dark mode")
        create, turn = self.got[-2][1], self.got[-1][1]
        self.assertEqual((create["type"], create["projectId"], create["modelSelection"], create["runtimeMode"], create["branch"]), ("thread.create", "p1", THREAD["modelSelection"], "approval-required", None))
        self.assertEqual((turn["type"], turn["threadId"]), ("thread.turn.start", out["thread"]))
        with self.assertRaises(t3code.T3Error):
            await t3code.send("th1", "   ")
        self.assertFalse(t3code.unpair()["paired"])

    async def test_a_link_to_another_machine_is_refused(self):
        with self.assertRaises(t3code.T3Error) as e:
            await t3code.pair("https://evil.example/pair#token=one-time")
        self.assertIn("other than this PC", str(e.exception))
        self.assertEqual(self.got, [])


if __name__ == "__main__":
    unittest.main()
