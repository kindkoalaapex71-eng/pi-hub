# Turn it in: a Canvas assignment goes only when you press Submit twice or at the time you set.
# The PC hub and Canvas here are stand-ins. Nothing real is contacted.

import json
import sqlite3
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_brain import Base  # noqa: E402

import app as pi  # noqa: E402
import submits  # noqa: E402

CANVAS = "https://school.instructure.com"


class SubmitTests(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.calls, self.answer, self.pc_on = [], {"status": 201, "body": json.dumps({"workflow_state": "submitted", "submitted_at": "2026-11-24T01:00:00Z", "attempt": 1})}, True
        self.assignment = {"name": "Cell lab report", "submission_types": ["online_text_entry", "online_url", "online_upload"], "submission": {}}

        async def fake_hub(app, method, path, body=None, timeout=45):
            if not self.pc_on:
                raise pi.AppError("Can't reach the hub on your PC (ClientConnectorError). Is the PC on and is this Pi on Tailscale?")
            self.calls.append((path, body))                                              # only what actually reached the PC
            if path == "/api/read":
                return {"status": 200, "ctype": "application/json", "body": "while(1);" + json.dumps(self.assignment), "signed_out": False}
            return dict(self.answer)
        self.real_hub, pi.hub = pi.hub, fake_hub
        c = sqlite3.connect(pi.DB_FILE)
        c.execute("INSERT INTO school_sources (id, url, title, kind, status, added) VALUES (1, ?, 'Canvas', 'canvas', 'ok', ?)", (CANVAS, time.time()))
        self.due = time.time() + 2 * 86400
        c.executemany("INSERT INTO school_items (id, source_id, kind, course, title, url, due, done, text, key) VALUES (?,?,?,?,?,?,?,?,?,?)", [
            (1, 1, "assignment", "Biology", "Cell lab report", CANVAS + "/courses/11/assignments/501", self.due, 0, "", "assignment:501"),
            (2, 1, "assignment", "Algebra 2", "Quadratics quiz", CANVAS + "/courses/12/assignments/900", self.due, 0, "", "quiz:77"),
            (3, 1, "announcement", "Biology", "Bring goggles", CANVAS + "/courses/11/discussion_topics/90", None, 0, "", "announcement:90")])
        c.commit(); c.close()

    async def asyncTearDown(self):
        pi.hub = self.real_hub
        await super().asyncTearDown()

    def sent(self):
        return [b for p, b in self.calls if p == "/api/canvas-submit"]

    async def test_it_asks_canvas_what_the_assignment_takes(self):
        st, out = await self.call("GET", "/api/school/submit/1")
        self.assertEqual((st, out["can"], out["why"], out["already"]), (200, ["text", "url"], "", False))
        self.assertEqual(self.calls[-1], ("/api/read", {"url": CANVAS + "/api/v1/courses/11/assignments/501?include[]=submission", "tab_mode": False}))
        st, out = await self.call("GET", "/api/school/submit/2")
        self.assertEqual(out["can"], []); self.assertIn("quiz or a discussion", out["why"])
        self.assignment = {"name": "Poster", "submission_types": ["online_upload"]}
        st, out = await self.call("GET", "/api/school/submit/1")
        self.assertEqual(out["can"], []); self.assertIn("wants upload", out["why"])
        self.assignment = {"name": "Old", "submission_types": ["online_text_entry"], "locked_for_user": True, "lock_explanation": "Closed Nov 1."}
        st, out = await self.call("GET", "/api/school/submit/1")
        self.assertEqual(out["can"], []); self.assertIn("Closed Nov 1.", out["why"])
        self.assertEqual(self.sent(), [])                                                # looking never submits

    async def test_nothing_goes_without_the_second_press(self):
        for body in ({"item": 1, "kind": "text", "body": "My answer"}, {"item": 1, "kind": "text", "body": "My answer", "sure": "yes"}, {"item": 1, "kind": "text", "body": "My answer", "sure": 1}):
            st, out = await self.call("POST", "/api/school/submit", body)
            self.assertEqual(st, 502); self.assertIn("Nothing was sent", out["error"])
        for body, why in (({"item": 1, "kind": "text", "body": "  "}, "nothing to turn in"), ({"item": 1, "kind": "file", "body": "x"}, "typed text or a link"),
                          ({"item": 1, "kind": "url", "body": "my doc"}, "https://"), ({"item": 2, "kind": "text", "body": "x"}, "quiz or a discussion"), ({"item": 3, "kind": "text", "body": "x"}, "isn't an assignment")):
            st, out = await self.call("POST", "/api/school/submit", {**body, "sure": True})
            self.assertEqual(st, 502, body); self.assertIn(why, out["error"])
        self.assertEqual(self.sent(), [])

    async def test_submit_now_sends_exactly_what_you_typed_and_marks_it_done(self):
        st, out = await self.call("POST", "/api/school/submit", {"item": 1, "kind": "text", "body": "Cells <divide>.\nSee fig 2.\n\nSecond paragraph & more", "sure": True})
        self.assertEqual((st, out["sent"], out["said"]), (200, True, "Canvas has it (attempt 1)"))
        self.assertEqual(self.sent(), [{"url": CANVAS + "/api/v1/courses/11/assignments/501/submissions", "kind": "online_text_entry",
                                        "body": "<p>Cells &lt;divide&gt;.<br>See fig 2.</p><p>Second paragraph &amp; more</p>"}])
        st, item = await self.call("GET", "/api/school/items/1")
        self.assertTrue(item["done"])
        self.assertEqual([(r["status"], r["title"]) for r in out["list"]], [("sent", "Cell lab report")])
        st, out = await self.call("POST", "/api/school/submit", {"item": 1, "kind": "url", "body": "https://docs.google.com/document/d/abc/edit", "sure": True})
        self.assertEqual(self.sent()[-1]["kind"], "online_url"); self.assertEqual(self.sent()[-1]["body"], "https://docs.google.com/document/d/abc/edit")

    async def test_canvas_saying_no_is_reported_and_not_marked_done(self):
        self.answer = {"status": 400, "body": json.dumps({"errors": [{"message": "Invalid submission type"}]})}
        st, out = await self.call("POST", "/api/school/submit", {"item": 1, "kind": "text", "body": "x", "sure": True})
        self.assertEqual((out["sent"], out["said"]), (False, "Canvas didn't take it (400: Invalid submission type)"))
        self.answer = {"status": 401, "body": "{}", "signed_out": True}
        st, out = await self.call("POST", "/api/school/submit", {"item": 1, "kind": "text", "body": "x", "sure": True})
        self.assertIn("isn't signed in to Canvas", out["said"])
        st, item = await self.call("GET", "/api/school/items/1")
        self.assertFalse(item["done"])
        self.assertEqual([r["status"] for r in out["list"]], ["failed", "failed"])

    async def test_a_scheduled_one_waits_goes_at_its_time_and_can_be_cancelled(self):
        now = time.time()
        for when, why in ((now + 5, "at least a minute"), (self.due + 60, "after it's due"), (now + 40 * 86400, "within the next 30 days")):
            st, out = await self.call("POST", "/api/school/submit", {"item": 1, "kind": "text", "body": "x", "when": when, "sure": True})
            self.assertEqual(st, 502, why); self.assertIn(why, out["error"])
        st, out = await self.call("POST", "/api/school/submit", {"item": 1, "kind": "text", "body": "My report", "when": now + 3600, "sure": True})
        self.assertEqual((st, out["scheduled"], out["list"][0]["status"]), (200, True, "scheduled"))
        st, dup = await self.call("POST", "/api/school/submit", {"item": 1, "kind": "text", "body": "again", "when": now + 7200, "sure": True})
        self.assertEqual(st, 502); self.assertIn("already has one scheduled", dup["error"])
        with pi.db() as c:
            self.assertEqual(submits.due(c, now + 600), [])                              # not its time yet
            waiting = submits.due(c, now + 3700)
        self.assertEqual(len(waiting), 1); self.assertEqual(self.sent(), [])
        sid = waiting[0]["id"]
        self.pc_on = False                                                               # its time comes but the PC is off: it keeps waiting
        ok, words = await pi.submit_send(self.app(), sid)
        with pi.db() as c:
            r = c.execute("SELECT status, result FROM submits WHERE id = ?", (sid,)).fetchone()
        self.assertEqual((ok, r["status"]), (False, "scheduled")); self.assertIn("Waiting for your PC", r["result"])
        self.pc_on = True
        ok, words = await pi.submit_send(self.app(), sid)
        self.assertTrue(ok); self.assertEqual(len(self.sent()), 1)
        ok, words = await pi.submit_send(self.app(), sid)                                # never twice
        self.assertFalse(ok); self.assertEqual(len(self.sent()), 1)
        with pi.db() as c:
            c.execute("UPDATE school_items SET done = 0 WHERE id = 1")
        st, out = await self.call("POST", "/api/school/submit", {"item": 1, "kind": "text", "body": "v2", "when": now + 3600, "sure": True})
        sid2 = out["list"][0]["id"]
        st, out = await self.call("POST", f"/api/school/submits/{sid2}/cancel", {})
        self.assertEqual(out["list"][0]["status"], "cancelled")
        with pi.db() as c:
            self.assertEqual(submits.due(c, now + 99999), [])
        st, out = await self.call("POST", f"/api/school/submits/{sid2}/cancel", {})
        self.assertEqual(st, 502)
        self.assertEqual(len(self.sent()), 1)

    def app(self):
        return self.pi_server.app


class RuleTests(unittest.TestCase):
    def test_only_a_real_canvas_assignment_address_is_ever_built(self):
        ok = {"id": 1, "kind": "assignment", "key": "assignment:501", "url": CANVAS + "/courses/11/assignments/501?module_item_id=9"}
        self.assertEqual(submits.target(ok), (CANVAS, CANVAS + "/api/v1/courses/11/assignments/501"))
        for bad in ({**ok, "url": CANVAS + "/courses/11/quizzes/5"}, {**ok, "url": ""}, {**ok, "kind": "page"}, {**ok, "key": "discussion_topic:4"}, None):
            with self.assertRaises(submits.SubmitError):
                submits.target(bad)
        self.assertEqual(submits.judge({"status": 200, "body": "<html>login</html>"})[0], False)      # a page instead of Canvas's answer is not a success


if __name__ == "__main__":
    unittest.main()
