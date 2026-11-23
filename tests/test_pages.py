# School pages: one link in, and it finds the classes, what's due, announcements and linked schedule docs by itself.
# The "web" here is a dict of made-up pages (a pretend Canvas and a pretend Google Doc). Nothing real is contacted.

import asyncio
import json
import sqlite3
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_brain import Base  # noqa: E402

import app as pi  # noqa: E402
import brains  # noqa: E402
import hub  # noqa: E402
import pages  # noqa: E402

NOW = 1500000000.0
ISO = lambda days: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW + days * 86400))
CANVAS = "https://school.instructure.com"
DOC = "https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz012345/edit"


def fake_web():
    j = lambda data: {"status": 200, "ctype": "application/json", "body": "while(1);" + json.dumps(data)}
    return {
        CANVAS + "/api/v1/users/self": j({"id": 7, "name": "Student"}),
        CANVAS + "/api/v1/courses?enrollment_state=active&per_page=50&include[]=syllabus_body": j([
            {"id": 11, "name": "Biology", "syllabus_body": f'<p>Welcome.</p><p>See the <a href="{DOC}">weekly schedule</a> and <a href="/courses/11/files/9/download">a zip</a></p>'},
            {"id": 12, "name": "Algebra 2"}, {"id": 13, "access_restricted_by_date": True}]),
        "planner": j([
            {"plannable_type": "assignment", "plannable_id": 501, "context_name": "Biology", "html_url": "/courses/11/assignments/501", "plannable_date": ISO(2),
             "plannable": {"title": "Cell lab report"}, "submissions": {"submitted": False}},
            {"plannable_type": "quiz", "plannable_id": 77, "context_name": "Algebra 2", "html_url": "/courses/12/quizzes/77", "plannable_date": ISO(1),
             "plannable": {"title": "Quadratics quiz"}, "submissions": {"submitted": True}},
            {"plannable_type": "calendar_event", "plannable_id": 3, "context_name": "Biology", "html_url": "/calendar?event_id=3", "plannable_date": ISO(4), "plannable": {"title": "Field trip"}},
            {"plannable_type": "something_new", "plannable_id": 1, "plannable": {"title": "ignored"}}]),
        "announcements": j([{"id": 90, "title": "Bring goggles", "context_code": "course_11", "posted_at": ISO(-1), "html_url": CANVAS + "/courses/11/discussion_topics/90",
                             "message": "<p>Lab on <b>Thursday</b>.</p><script>alert(1)</script>"}]),
        CANVAS + "/api/v1/courses/11/assignments?bucket=upcoming&per_page=50&order_by=due_at&include[]=submission": j([
            {"id": 501, "name": "Cell lab report", "due_at": ISO(2), "points_possible": 20, "html_url": CANVAS + "/courses/11/assignments/501",
             "description": '<p>Use the template on the <a href="/courses/11/pages/lab-template">lab template page</a>.</p>', "submission": {"workflow_state": "unsubmitted"}}]),
        CANVAS + "/api/v1/courses/12/assignments?bucket=upcoming&per_page=50&order_by=due_at&include[]=submission": j([
            {"id": 900, "quiz_id": 77, "name": "Quadratics quiz", "due_at": ISO(1), "html_url": CANVAS + "/courses/12/assignments/900", "submission": {"submitted_at": ISO(-1)}}]),
        CANVAS + "/api/v1/courses/11/front_page": j({"title": "Biology home", "body": "<h2>Unit 3: Cells</h2>", "html_url": CANVAS + "/courses/11"}),
        CANVAS + "/api/v1/courses/11/modules?include[]=items&per_page=40": j([{"name": "Unit 3", "items": [{"title": "Notes: organelles", "type": "Page", "page_url": "organelles"}]}]),
        CANVAS + "/api/v1/courses/11/pages/lab-template": j({"title": "Lab template", "body": "<p>Title, hypothesis, method.</p>"}),
        CANVAS + "/api/v1/courses/11/pages/organelles": j({"title": "Organelles", "body": "<p>Mitochondria make ATP.</p>"}),
        "https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz012345/export?format=txt":
            {"status": 200, "ctype": "text/plain", "name": "attachment; filename=\"Bio weekly schedule.txt\"", "body": "Monday: mitosis notes\nThursday: lab, bring goggles\nFriday: unit test"},
    }


class Web:
    def __init__(self, pages_=None):
        self.pages, self.asked, self.signed_out = pages_ or fake_web(), [], False

    async def read(self, url, tab_mode=False):
        self.asked.append((url, tab_mode))
        if self.signed_out:
            return {"status": 401, "ctype": "application/json", "body": "{}", "signed_out": True}
        key = "planner" if "/planner/items" in url else "announcements" if "/api/v1/announcements" in url else url
        return dict(self.pages.get(key) or {"status": 404, "ctype": "text/html", "body": "not found"}, url=url)


class ReaderTests(unittest.IsolatedAsyncioTestCase):
    async def test_one_canvas_link_finds_classes_work_announcements_and_the_linked_schedule_doc(self):
        web = Web()
        check = pages.Check(web.read, NOW)
        kind, title = await check.run(CANVAS + "/courses/11")
        self.assertEqual((kind, title), ("canvas", "Canvas · 2 classes"))
        by = {i["key"]: i for i in check.items.values()}
        lab = by["assignment:501"]
        self.assertEqual((lab["course"], lab["done"], lab["url"]), ("Biology", False, CANVAS + "/courses/11/assignments/501"))
        self.assertIn("20 points", lab["text"])
        self.assertAlmostEqual(lab["due"], NOW + 2 * 86400, delta=2)
        self.assertTrue(by["quiz:77"]["done"])                                    # the planner and the class list agree: one item, handed in
        self.assertEqual(len([i for i in check.items.values() if i["title"] == "Quadratics quiz"]), 1)
        self.assertEqual(by["calendar_event:3"]["kind"], "event")
        self.assertEqual(by["announcement:90"]["text"], "Lab on Thursday.")       # no script text, no tags
        self.assertIn("Notes: organelles", by["modules:11"]["text"])
        doc = [i for i in check.items.values() if i["kind"] == "doc"]
        self.assertEqual([(d["title"], d["course"]) for d in doc], [("Bio weekly schedule", "Biology")])
        self.assertIn("Friday: unit test", doc[0]["text"])
        self.assertEqual({i["title"] for i in check.items.values() if i["key"].startswith("doc:school")}, {"Lab template", "Organelles"})
        self.assertFalse(any("/files/" in u for u, _ in web.asked))               # it never downloads files
        self.assertLessEqual(check.reads, pages.MAX_READS)

    async def test_signed_out_says_so_and_nothing_else_is_read(self):
        web = Web()
        web.signed_out = True
        with self.assertRaises(pages.SignedOut) as e:
            await pages.Check(web.read, NOW).run(CANVAS)
        self.assertIn("sign in", str(e.exception))
        self.assertEqual(len(web.asked), 1)

    async def test_a_plain_class_page_follows_its_schedule_links(self):
        site = "https://teacher.example.org"
        html = "<html><head><title>Mr K's class</title><style>p{}</style></head><body>" + "<p>Welcome to chemistry. Read the syllabus first.</p>" * 12 + \
               f'<a href="/schedule">Weekly schedule</a> <a href="/about-me">About me</a> <a href="{DOC}">Pacing doc</a></body></html>'
        web = Web({site + "/": {"status": 200, "ctype": "text/html", "body": html},
                   site + "/schedule": {"status": 200, "ctype": "text/html", "body": "<title>Schedule</title><p>" + "Week 1: atoms. " * 40 + "</p>"},
                   **{k: v for k, v in fake_web().items() if "docs.google" in k}})
        check = pages.Check(web.read, NOW)
        kind, title = await check.run(site + "/")
        self.assertEqual((kind, title), ("page", "Mr K's class"))
        self.assertEqual(sorted(i["title"] for i in check.items.values()), ["Bio weekly schedule", "Mr K's class", "Weekly schedule"])
        self.assertNotIn(site + "/about-me", [u for u, _ in web.asked])

    async def test_a_doc_nobody_is_signed_in_for_is_reported(self):
        web = Web({"https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz012345/export?format=txt": {"status": 200, "ctype": "text/html", "body": "<html>Sign in</html>", "signed_out": True}})
        with self.assertRaises(pages.PageError) as e:
            await pages.Check(web.read, NOW).run(DOC)
        self.assertIn("isn't signed in", str(e.exception))

    def test_addresses(self):
        self.assertEqual(pages.clean_url("school.instructure.com/courses/1#x"), "https://school.instructure.com/courses/1")
        self.assertEqual(pages.clean_url("http://school.instructure.com"), "https://school.instructure.com")
        with self.assertRaises(pages.PageError):
            pages.clean_url("not a link")
        self.assertEqual(pages.google_export("https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz012345/edit#gid=42"),
                         "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz012345/export?format=csv&gid=42")
        self.assertEqual(pages.google_export("https://docs.google.com/presentation/d/1AbCdEfGhIjKlMnOpQrStUvWxYz012345/edit"),
                         "https://docs.google.com/presentation/d/1AbCdEfGhIjKlMnOpQrStUvWxYz012345/export/txt")
        self.assertIsNone(pages.google_export("https://docs.google.com/forms/d/e/abc/viewform"))
        self.assertEqual(pages.file_name("attachment; filename*=UTF-8''Unit%203%20plan.txt"), "Unit 3 plan")


class SchoolPagesTests(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.web, self._read = Web(), pi.page_read

        async def fake_read(app, url, tab_mode=False):
            return await self.web.read(url, tab_mode)
        pi.page_read = fake_read
        self.asked = []

        async def fake_cli(key, prompt, timeout=420):          # the subscription brain on the PC
            self.asked.append(prompt)
            return "The unit test is on Friday."
        self._ask, brains.ask = brains.ask, fake_cli

    async def asyncTearDown(self):
        pi.page_read = self._read
        brains.ask = self._ask
        await super().asyncTearDown()

    async def wait(self):
        for _ in range(200):
            st, out = await self.call("GET", "/api/school/pages")
            if all(s["status"] != "checking" for s in out["sources"]):
                return out
            await asyncio.sleep(0.02)
        self.fail("the check never finished")

    async def test_add_check_list_search_ask_and_remove(self):
        st, out = await self.call("POST", "/api/school/pages", {"url": "school.instructure.com"})
        self.assertEqual(st, 200, out)
        view = await self.wait()
        src = view["sources"][0]
        self.assertEqual((src["status"], src["kind"], src["title"]), ("ok", "canvas", "Canvas · 2 classes"))
        self.assertEqual(src["counts"]["assignment"], 2)
        # the pretend due dates are years away from the real clock, so move them to this week to see them listed
        c = sqlite3.connect(pi.DB_FILE)
        c.execute("UPDATE school_items SET due = ? WHERE key = 'assignment:501'", (time.time() + 86400,))
        c.execute("UPDATE school_items SET due = ? WHERE key = 'quiz:77'", (time.time() + 3600,))
        c.commit(); c.close()
        st, view = await self.call("GET", "/api/school/pages")
        self.assertEqual([d["title"] for d in view["coming_up"]], ["Cell lab report"])            # the quiz is handed in
        st, now = await self.call("GET", "/api/now")
        self.assertEqual(now["school_due"], {"count": 1, "next": "Cell lab report"})
        st, docs = await self.call("GET", "/api/school/items?kind=doc")
        self.assertEqual(docs["items"][0]["title"], "Bio weekly schedule")
        self.assertNotIn("text", docs["items"][0])
        st, full = await self.call("GET", f"/api/school/items/{docs['items'][0]['id']}")
        self.assertIn("Friday: unit test", full["text"])
        st, found = await self.call("GET", "/api/search?q=goggles")
        self.assertIn("Bring goggles", [r["title"] for r in found["results"]])
        st, ans = await self.call("POST", "/api/school/ask", {"text": "When is the unit test?"})
        self.assertEqual(st, 200, ans)
        self.assertGreaterEqual(ans["used"], 1)
        self.assertEqual(ans["answer"], "The unit test is on Friday.")
        self.assertIn("Friday: unit test", self.asked[-1])
        self.assertIn("Cell lab report (Biology), due", self.asked[-1])
        st, dup = await self.call("POST", "/api/school/pages", {"url": "https://school.instructure.com"})
        self.assertEqual((st, dup["error"]), (502, "That page is already on your list"))
        st, _ = await self.call("POST", f"/api/school/pages/{src['id']}/delete")
        st, view = await self.call("GET", "/api/school/pages")
        self.assertEqual((view["sources"], view["coming_up"]), ([], []))

    async def test_a_failed_check_keeps_what_was_found_before(self):
        await self.call("POST", "/api/school/pages", {"url": CANVAS})
        src = (await self.wait())["sources"][0]
        self.web.signed_out = True
        st, out = await self.call("POST", f"/api/school/pages/{src['id']}/check")
        self.assertEqual(out["started"], [src["id"]])
        src = (await self.wait())["sources"][0]
        self.assertEqual(src["status"], "error")
        self.assertIn("isn't signed in to Canvas", src["error"])
        self.assertEqual(src["counts"]["assignment"], 2)
        st, out = await self.call("POST", "/api/school/pages/all/check?stale=1")          # just checked: nothing to do
        self.assertEqual(out["started"], [])

    async def test_an_old_extension_is_told_to_reload(self):
        async with self.http.post(str(self.hub_server.make_url("/api/read")), json={"url": CANVAS}, headers={"Authorization": "Bearer test-token"}) as r:
            self.assertEqual(r.status, 502)
            self.assertIn("Reload the Research Hub Relay extension", (await r.json())["error"])


if __name__ == "__main__":
    unittest.main()
