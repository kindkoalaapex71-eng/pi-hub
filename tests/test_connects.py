# Coco's bubble: pages connected from Chrome, the Pi filing them, and saved sign-ins.
# Run from pi-hub/:  hub\.venv\Scripts\python -m unittest tests.test_connects -v

import os
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "hub"))
sys.path.insert(0, str(ROOT / "pi"))

from aiohttp import ClientSession  # noqa: E402
from aiohttp.test_utils import TestServer  # noqa: E402

import connects_pc  # noqa: E402
import signins  # noqa: E402
import connects  # noqa: E402
import pages  # noqa: E402


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.f = Path(self.dir.name) / "connects.json"

    def tearDown(self):
        self.dir.cleanup()

    def test_a_page_waits_until_the_pi_files_it(self):
        item = connects_pc.add({"url": "https://example.com/a#top", "title": "A", "place": "Biology", "kind": "school"}, self.f)
        self.assertEqual(item["url"], "https://example.com/a")
        got = connects_pc.sync([{"name": "Biology", "kind": "school"}], self.f)
        self.assertEqual([g["id"] for g in got], [item["id"]])
        self.assertTrue(connects_pc.state(self.f)["pi_recent"])
        connects_pc.done({item["id"]: "saved in Biology"}, self.f)
        self.assertEqual(connects_pc.sync([], self.f), [])
        self.assertEqual(connects_pc.state(self.f)["done"][-1]["result"], "saved in Biology")

    def test_it_needs_a_place_and_a_web_address(self):
        with self.assertRaises(ValueError):
            connects_pc.add({"url": "https://example.com", "place": ""}, self.f)
        with self.assertRaises(ValueError):
            connects_pc.add({"url": "file:///c:/x", "place": "Bio"}, self.f)
        connects_pc.add({"url": "https://x.instructure.com/", "all_classes": True, "kind": "school"}, self.f)

    def test_connecting_the_same_page_again_replaces_it(self):
        connects_pc.add({"url": "https://example.com/a", "place": "Bio"}, self.f)
        connects_pc.add({"url": "https://example.com/a", "place": "Chem"}, self.f)
        waiting = connects_pc.sync([], self.f)
        self.assertEqual([w["place"] for w in waiting], ["Chem"])


@unittest.skipUnless(sys.platform == "win32", "Windows lock")
class SigninTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.f = Path(self.dir.name) / "signins.json"

    def tearDown(self):
        self.dir.cleanup()

    def test_saved_sign_ins_are_locked_on_disk(self):
        signins.save("wakeid.wcpss.net", "student1", "hunter2-secret", self.f)
        raw = self.f.read_text()
        self.assertNotIn("hunter2-secret", raw)
        self.assertNotIn("student1", raw)
        self.assertEqual(signins.get("WakeID.wcpss.net", self.f), ("student1", "hunter2-secret"))
        self.assertIsNone(signins.get("other.example.com", self.f))
        self.assertEqual(signins.forget("wakeid.wcpss.net", self.f), [])

    def test_bad_site_names_are_refused(self):
        for bad in ("", "https://x.com", "x.com/path", "nodot"):
            with self.assertRaises(signins.SigninError):
                signins.save(bad, "u", "p", self.f)


class RouteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.dir = tempfile.TemporaryDirectory()
        signins.FILE = Path(self.dir.name) / "signins.json"
        connects_pc.FILE = Path(self.dir.name) / "connects.json"
        self.server = TestServer(connects_pc.signin_app("tok"), host="127.0.0.1")
        await self.server.start_server()
        self.http = ClientSession()
        self.base = f"http://127.0.0.1:{self.server.port}"

    async def asyncTearDown(self):
        await self.http.close()
        await self.server.close()
        self.dir.cleanup()

    async def post(self, path, body, headers):
        async with self.http.post(self.base + path, json=body, headers=headers) as r:
            return r.status, await r.json()

    async def test_sign_ins_need_the_token_and_the_extension(self):
        ext = {"Authorization": "Bearer tok", "Origin": "chrome-extension://abc"}
        status, _ = await self.post("/signins/list", {}, {"Authorization": "Bearer tok"})            # a web page or a script: no
        self.assertEqual(status, 403)
        status, _ = await self.post("/signins/list", {}, {"Authorization": "Bearer nope", "Origin": "chrome-extension://abc"})
        self.assertEqual(status, 403)
        status, _ = await self.post("/signins/list", {}, {**ext, "Tailscale-User-Login": "x"})     # came in through Tailscale: no
        self.assertEqual(status, 403)
        if sys.platform == "win32":
            status, got = await self.post("/signins", {"host": "canvas.example.com", "user": "u", "pass": "p"}, ext)
            self.assertEqual((status, got["hosts"]), (200, ["canvas.example.com"]))
            status, got = await self.post("/signins/get", {"host": "canvas.example.com"}, ext)
            self.assertEqual(got, {"user": "u", "pass": "p"})


class PiFilingTests(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(":memory:")
        self.c.row_factory = sqlite3.Row
        self.c.execute("CREATE TABLE projects (name TEXT PRIMARY KEY, kind TEXT DEFAULT 'general')")
        pages.init(self.c)
        self.c.execute("INSERT INTO projects VALUES ('Biology', 'school'), ('General', 'general'), ('Robot', 'general')")
        self.notes = []

    def add_note(self, c, project, text):
        self.notes.append((project, text))

    def test_the_bubble_offers_classes_and_projects_but_not_general(self):
        self.assertEqual(connects.places(self.c), [{"name": "Biology", "kind": "school"}, {"name": "Robot", "kind": "general"}])

    def test_all_my_classes_on_canvas_becomes_a_school_page(self):
        what, sid = connects.file_one(self.c, {"url": "https://wcpss.instructure.com/courses", "all_classes": True, "kind": "school"}, self.add_note)
        self.assertEqual(what, "added to School pages")
        self.assertEqual(self.c.execute("SELECT url, kind FROM school_sources WHERE id = ?", (sid,)).fetchone()[:], ("https://wcpss.instructure.com", "canvas"))
        what, sid = connects.file_one(self.c, {"url": "https://wcpss.instructure.com/", "all_classes": True}, self.add_note)
        self.assertEqual((what, sid), ("already on School pages", None))

    def test_a_page_goes_in_the_class_or_a_new_project(self):
        what, _ = connects.file_one(self.c, {"url": "https://docs.google.com/document/d/1", "title": "Lab report", "place": "Biology", "kind": "school"}, self.add_note)
        self.assertEqual(what, "saved in Biology")
        what, _ = connects.file_one(self.c, {"url": "https://arxiv.org/abs/1", "title": "Paper", "place": "Sleep study", "kind": "research"}, self.add_note)
        self.assertEqual(what, "made Sleep study")
        self.assertEqual(self.c.execute("SELECT kind FROM projects WHERE name = 'Sleep study'").fetchone()[0], "research")
        self.assertIn("https://arxiv.org/abs/1", self.notes[-1][1])


if __name__ == "__main__":
    unittest.main()
