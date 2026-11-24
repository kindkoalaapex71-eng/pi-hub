# The other school sites: Infinite Campus grades, Blackboard courses, and sites read as words on the page.
# The "web" here is made-up answers in the sites' published form. Nothing real is contacted.

import json
import sqlite3
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_brain import Base  # noqa: E402

import app as pi  # noqa: E402
import pages  # noqa: E402
import sites  # noqa: E402

NOW = 1795300000.0
IC = "https://920.ncsis.gov/campus/nav-wrapper/student/portal/student/home"
BB = "https://school.blackboard.com/ultra/stream"
j = lambda data: {"status": 200, "ctype": "application/json", "body": json.dumps(data)}


def campus_feed(chem=91.2):
    return [{"enrollmentID": 5, "terms": [
        {"termName": "S1", "courses": [
            {"courseName": "Chemistry Honors", "teacherDisplay": "Young, A", "gradingTasks": [
                {"taskName": "Semester Grade", "termName": "S1", "progressPercent": chem, "progressScore": "A-", "percent": None, "score": None},
                {"taskName": "Interim", "termName": "S1", "progressPercent": None, "progressScore": None, "percent": None, "score": None}]},
            {"courseName": "AP Calculus AB", "teacherDisplay": "Lee, B", "gradingTasks": [{"taskName": "Semester Grade", "progressPercent": 88.04, "progressScore": "B+", "percent": 89, "score": "B+"}]},
            {"courseName": "Dropped class", "dropped": True, "gradingTasks": [{"taskName": "Semester Grade", "progressPercent": 50}]},
            {"courseName": "Lunch", "gradingTasks": []}, "junk"]}]}]


class Web:
    def __init__(self, table):
        self.table, self.asked = table, []

    async def read(self, url, tab_mode=False):
        self.asked.append((url.split("?")[0], tab_mode))
        for key, val in self.table.items():
            if url.startswith(key):
                return dict(val, url=url)
        return {"status": 404, "ctype": "text/html", "body": "not found", "url": url}


class ReaderTests(unittest.IsolatedAsyncioTestCase):
    async def test_infinite_campus_grades_are_read_and_nothing_is_guessed(self):
        web = Web({"https://920.ncsis.gov/campus/resources/portal/grades": j(campus_feed())})
        check = pages.Check(web.read, NOW)
        kind, title = await check.run(IC)
        self.assertEqual((kind, title), ("campus", "Infinite Campus · 2 classes"))
        got = {i["key"]: i for i in check.items.values()}
        self.assertEqual(sorted(got), ["grade:AP Calculus AB:Semester Grade", "grade:Chemistry Honors:Semester Grade"])     # the empty task, the dropped class and the junk are skipped
        self.assertEqual(got["grade:Chemistry Honors:Semester Grade"]["title"], "Chemistry Honors: 91.2% A-")
        self.assertIn("Grade in progress", got["grade:Chemistry Honors:Semester Grade"]["text"])
        self.assertEqual(got["grade:AP Calculus AB:Semester Grade"]["title"], "AP Calculus AB: 89% B+")                    # a posted grade wins over the running one
        self.assertEqual(web.asked, [("https://920.ncsis.gov/campus/resources/portal/grades", False)])                       # one read, and only a read

    async def test_an_answer_in_an_unknown_form_saves_its_form_but_never_its_contents(self):
        web = Web({"https://920.ncsis.gov/campus/resources/portal/grades": j({"students": [{"name": "Secret Name", "marks": [{"subject": "Chemistry", "value": 97.5}]}]})})
        check = pages.Check(web.read, NOW)
        kind, title = await check.run(IC)
        self.assertEqual((title, list(check.items)), ("Infinite Campus · 0 classes", []))
        self.assertEqual(check.shapes["campus"], {"students": [{"name": "str", "marks": [{"subject": "str", "value": "float"}]}]})
        self.assertNotIn("Secret", json.dumps(check.shapes)); self.assertNotIn("97.5", json.dumps(check.shapes))
        self.assertIn("not in the form the hub expected", check.notes[0])

    async def test_signed_out_says_so(self):
        for url, table in ((IC, {"https://920.ncsis.gov/campus/": {"status": 401, "body": "", "signed_out": True}}), (BB, {"https://school.blackboard.com/learn/": {"status": 401, "body": ""}})):
            with self.assertRaises(pages.SignedOut):
                await pages.Check(Web(table).read, NOW).run(url)

    async def test_blackboard_courses_work_grades_and_calendar(self):
        base = "https://school.blackboard.com/learn/api/public"
        web = Web({
            base + "/v1/users/me/courses": j({"results": [{"course": {"id": "_7_1", "name": "ENG 111 Writing and Inquiry", "availability": {"available": "Yes"}}},
                                                          {"course": {"id": "_8_1", "name": "Old course", "availability": {"available": "No"}}}, {"nope": 1}]}),
            base + "/v2/courses/_7_1/gradebook/columns": j({"results": [
                {"id": "c1", "name": "Project 2 essay", "score": {"possible": 100}, "grading": {"type": "Manual", "due": "2026-11-28T04:59:00.000Z"}},
                {"id": "c2", "name": "Project 1 essay", "score": {"possible": 100}, "grading": {"type": "Manual", "due": "2026-10-01T04:59:00.000Z"}},
                {"id": "c9", "name": "Total", "score": {"possible": 200}, "grading": {"type": "Calculated"}}]}),
            base + "/v2/courses/_7_1/gradebook/users/me": j({"results": [{"columnId": "c2", "score": 94, "status": "Graded"}, {"columnId": "c9", "score": 188}]}),
            base + "/v1/calendars/items": j({"results": [{"id": "e1", "title": "Peer review workshop", "start": "2026-11-25T15:00:00.000Z", "calendarId": "_7_1", "type": "Course"},
                                                         {"id": "e2", "title": "Project 2 essay", "start": "2026-11-28T04:59:00.000Z", "type": "GradebookColumn"}]}),
        })
        check = pages.Check(web.read, NOW)
        kind, title = await check.run(BB)
        self.assertEqual((kind, title), ("blackboard", "Blackboard · 1 course"))
        got = {i["key"]: i for i in check.items.values()}
        self.assertEqual((got["bb:_7_1:c1"]["kind"], got["bb:_7_1:c1"]["done"], got["bb:_7_1:c1"]["course"]), ("assignment", False, "ENG 111 Writing and Inquiry"))
        import calendar
        self.assertEqual(got["bb:_7_1:c1"]["due"], calendar.timegm((2026, 11, 28, 4, 59, 0)))
        self.assertTrue(got["bb:_7_1:c2"]["done"]); self.assertIn("Your score: 94", got["bb:_7_1:c2"]["text"])
        self.assertEqual(got["grade:ENG 111 Writing and Inquiry:Total"]["title"], "ENG 111 Writing and Inquiry: 94.0%")
        self.assertEqual((got["bbcal:e1"]["kind"], got["bbcal:e1"]["course"]), ("event", "ENG 111 Writing and Inquiry"))
        self.assertNotIn("bbcal:e2", got)                                                        # the due date is already on the assignment
        self.assertTrue(all(not tab for _, tab in web.asked))

    async def test_a_site_with_no_feed_is_kept_as_its_words(self):
        page = "DeltaMath\nUnit 6 Integrals\nDue Nov 30 at 11:59 PM\n75% complete\nRelated Rates Review\nDue Dec 2 at 8:00 AM\nNot started"
        web = Web({"https://www.deltamath.com/app/student": {"status": 200, "ctype": "tab", "title": "DeltaMath", "text": page, "links": []}})
        check = pages.Check(web.read, NOW)
        kind, title = await check.run("https://www.deltamath.com/app/student")
        self.assertEqual((kind, title, web.asked), ("page", "DeltaMath", [("https://www.deltamath.com/app/student", True)]))
        titles = [i["title"] for i in check.items.values()]
        self.assertEqual(titles, ["DeltaMath", "DeltaMath: Unit 6 Integrals", "DeltaMath: Related Rates Review"])
        with self.assertRaises(pages.SignedOut):
            await pages.Check(Web({"https://www.deltamath.com/": {"status": 200, "ctype": "tab", "title": "Log In | DeltaMath", "text": "Welcome back, please log in to continue to your work", "links": []}}).read, NOW).run("https://www.deltamath.com/app/student")


class GradeChangeTests(Base):
    async def test_a_changed_grade_is_noticed_asked_about_and_fills_the_calculator(self):
        feed = {"chem": 91.2}

        async def fake_read(app, url, tab_mode=False):
            return dict(j(campus_feed(feed["chem"])), url=url) if "/resources/portal/grades" in url else {"status": 404, "body": "", "url": url}
        real, pi.page_read = pi.page_read, fake_read
        try:
            with pi.db() as c:
                sid = pages.add_source(c, IC)
            await pi.page_check(self.pi_server.app, sid)
            st, out = await self.call("GET", "/api/school/grades")
            self.assertEqual((sorted((g["course"], g["percent"]) for g in out["grades"]), out["changes"]), ([("AP Calculus AB", 89.0), ("Chemistry Honors", 91.2)], []))
            with pi.db() as c:
                first = {r["key"]: r["id"] for r in c.execute("SELECT id, key FROM school_items")}
            feed["chem"] = 89.6
            await pi.page_check(self.pi_server.app, sid)
            with pi.db() as c:
                self.assertEqual({r["key"]: r["id"] for r in c.execute("SELECT id, key FROM school_items")}, first)      # found again: same numbers, so links to them still work
            st, out = await self.call("GET", "/api/school/grades")
            self.assertEqual([(ch["course"], ch["was"], ch["now"]) for ch in out["changes"]], [("Chemistry Honors", "91.2% A-", "89.6% A-")])
            st, nxt = await self.call("GET", "/api/next")
            ask = next(a for a in nxt["asks"] if a["key"].startswith("grade:"))
            self.assertEqual(ask["q"], "Your Chemistry Honors grade changed: 91.2% A- to 89.6% A-. See what you need next?")
            self.assertEqual(ask["options"][0]["act"], {"open": "grade", "cls": "Chemistry Honors"})
            await self.call("POST", "/api/school/grades/seen", {})
            st, nxt = await self.call("GET", "/api/next")
            self.assertFalse([a for a in nxt["asks"] if a["key"].startswith("grade:")])
        finally:
            pi.page_read = real

    async def test_school_pages_go_only_through_the_chrome_profile_you_pick(self):
        seen = []

        async def fake_hub(app, method, path, body=None, timeout=45):
            seen.append((path, body))
            return {"versions": {"Family": "0.3.2", "Mine": "0.3.2"}} if path == "/api/state" else {"status": 200, "body": "{}", "ctype": "application/json"}
        real, pi.hub = pi.hub, fake_hub
        saved = pi.CFG.get("school_profile")
        try:
            st, nxt = await self.call("GET", "/api/next")
            ask = nxt["asks"][0]
            self.assertEqual((ask["key"], [o["label"] for o in ask["options"]]), ("school_profile", ["Family", "Mine", "Any of them"]))
            await pi.page_read(self.pi_server.app, "https://x.instructure.com/")
            self.assertNotIn("profile", seen[-1][1])
            st, out = await self.call("POST", "/api/school/profile", {"profile": "Mine"})
            await pi.page_read(self.pi_server.app, "https://x.instructure.com/")
            self.assertEqual(seen[-1][1]["profile"], "Mine")
            st, nxt = await self.call("GET", "/api/next")
            self.assertNotEqual(nxt["asks"][0]["key"], "school_profile")
        finally:
            pi.hub = real
            pi.CFG["school_profile"] = saved or ""


if __name__ == "__main__":
    unittest.main()
