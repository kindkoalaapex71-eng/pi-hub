# What next: the hub's own questions come from what is really saved, answers stick, and the activities list works.
# Everything here is made up for the test.

import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_brain import Base  # noqa: E402

import app as pi  # noqa: E402
import nextup  # noqa: E402


class NextTests(Base):
    async def keys(self):
        st, out = await self.call("GET", "/api/next")
        self.assertEqual(st, 200)
        out["asks"] = [a for a in out["asks"] if a["key"] != "school_profile"]      # the test hub has two Chrome profiles, so it asks which is for school (checked in test_sites)
        return [a["key"] for a in out["asks"]], out

    async def test_an_empty_hub_asks_for_the_first_sites_and_nothing_made_up(self):
        keys, out = await self.keys()
        self.assertEqual(keys[:2], ["site:canvas", "site:campus"])                       # one or two sites at a time, most useful first
        self.assertIn("activities", keys); self.assertIn("keeper", keys)
        self.assertFalse([k for k in keys if k.startswith(("prep:", "brief:", "study:", "stale:", "flow:"))])      # no classes or projects: no work questions
        canvas = out["asks"][0]
        self.assertEqual(canvas["q"], "Where is your Canvas?")
        self.assertTrue(all(o["label"] and o["act"] for o in canvas["options"]))
        self.assertEqual({f["state"] for f in out["features"]}, {"works", "needs", "later"})

    async def test_answering_a_site_saves_the_link_and_the_question_goes_away(self):
        st, out = await self.call("POST", "/api/next/answer", {"key": "site:canvas", "answer": "text", "value": "https://myschool.instructure.com/"})
        self.assertEqual(st, 200); self.assertIn("sign in to it once", out["said"])
        st, pages_ = await self.call("GET", "/api/school/pages")
        self.assertIn("myschool.instructure.com", str(pages_))                           # the hub now follows it
        st, out = await self.call("POST", "/api/next/answer", {"key": "site:campus", "answer": "never"})
        keys, out = await self.keys()
        self.assertEqual(keys[:2], ["site:deltamath", "site:apclassroom"])
        self.assertEqual(out["asks"][0]["q"], "Connect DeltaMath?")                      # a site with a known address offers it
        st, out = await self.call("POST", "/api/next/answer", {"key": "site:deltamath", "answer": "connect", "value": "https://www.deltamath.com/app/student"})
        st, lg = await self.call("GET", "/api/logins")
        self.assertIn("DeltaMath", str(lg))
        st, out = await self.call("POST", "/api/next/answer", {"key": "site:nope", "answer": "text", "value": "https://x.example/"})
        self.assertEqual(st, 502)
        st, out = await self.call("POST", "/api/next/answer", {"key": "site:band", "answer": "text", "value": "not a link"})
        self.assertEqual(st, 502)

    async def test_later_comes_back_tomorrow_and_never_does_not(self):
        with pi.db() as c:
            nextup.answer(c, "activities", "later", now=1000.0)
            nextup.answer(c, "keeper", "never", now=1000.0)
            soon = [a["key"] for a in nextup.asks(c, now=1000.0 + 3600, limit=50)]
            tomorrow = [a["key"] for a in nextup.asks(c, now=1000.0 + 2 * 86400, limit=50)]
        self.assertNotIn("activities", soon); self.assertIn("activities", tomorrow)
        self.assertNotIn("keeper", soon); self.assertNotIn("keeper", tomorrow)

    async def test_work_questions_come_from_real_notes_and_deadlines(self):
        await self.call("POST", "/api/projects", {"name": "Calculus", "kind": "school"})
        await self.call("POST", "/api/projects", {"name": "Deform", "kind": "research"})
        for i in range(3):
            pi.add_note("Calculus", "note", f"limits note {i}")
            pi.add_note("Deform", "note", f"phase {i} results")
        await self.call("POST", "/api/deadlines", {"project": "Calculus", "title": "Unit 6 quiz", "kind": "exam", "due": time.time() + 5 * 3600})
        with pi.db() as c:
            c.execute("DELETE FROM docs")                                                # no brief written yet
            asks = {a["key"].split(":")[0]: a for a in nextup.asks(c, limit=50)}
            old = {a["key"].split(":")[0]: a for a in nextup.asks(c, now=time.time() + 20 * 86400, limit=50)}
        self.assertIn("Unit 6 quiz is due in 5 h", asks["prep"]["q"])
        self.assertEqual(asks["prep"]["options"][0]["act"], {"go": ["school", "Calculus", "study"]})
        self.assertEqual(asks["brief"]["options"][0]["act"]["body"], {"project": "Deform"})
        self.assertIn("Calculus has 3 notes", asks["study"]["q"])
        self.assertIn("sections", asks)                                                  # there are classes now, so it asks how to group them
        self.assertIn("hasn't moved in 20 days", old["stale"]["q"])
        st, out = await self.call("POST", "/api/next/answer", {"key": old["stale"]["key"], "answer": "text", "value": "rerun the dose test"})
        self.assertEqual(out["said"], "Saved in the project")
        st, notes = await self.call("GET", "/api/notes?project=Deform&q=dose")
        self.assertIn("Next step: rerun the dose test", [n["text"] for n in notes["notes"]])

    async def test_sections_and_activities(self):
        await self.call("POST", "/api/projects", {"name": "English", "kind": "school"})
        st, out = await self.call("POST", "/api/next/section", {"cls": "English", "section": "Wake Tech"})
        self.assertEqual(out["sections"], {"English": "Wake Tech"})
        st, out = await self.call("POST", "/api/next/section", {"cls": "English", "section": "Mars"})
        self.assertEqual(st, 502)
        st, out = await self.call("POST", "/api/activities", {"name": "Robotics", "role": "Captain", "started": "2025", "ended": "2026", "hours_week": "4", "weeks_year": "30", "stats": "2 regional wins"})
        self.assertEqual((out["activities"][0]["name"], out["activities"][0]["total_hours"]), ("Robotics", 240))           # 4 h x 30 weeks x 2 years
        st, out = await self.call("POST", "/api/activities", {"id": out["activities"][0]["id"], "name": "Robotics team", "hours_week": "5", "weeks_year": "30", "started": "2026"})
        self.assertEqual((len(out["activities"]), out["activities"][0]["name"], out["activities"][0]["total_hours"]), (1, "Robotics team", 150))
        st, bad = await self.call("POST", "/api/activities", {"name": "  "})
        self.assertEqual(st, 502)
        st, bad = await self.call("POST", "/api/activities", {"name": "X", "hours_week": "lots"})
        self.assertEqual(st, 502)
        keys, _ = await self.keys()
        self.assertNotIn("activities", keys)
        st, out = await self.call("POST", f"/api/activities/{out['activities'][0]['id']}/delete", {})
        self.assertEqual(out["activities"], [])

    async def test_a_class_says_what_it_needs_and_takes_it_right_there(self):
        await self.call("POST", "/api/projects", {"name": "AP Calculus", "kind": "school"})
        st, out = await self.call("GET", "/api/class-needs?project=AP+Calculus")
        self.assertEqual([(n["key"], n["have"]) for n in out["needs"]], [("page", False), ("syllabus", False), ("grading", False), ("teacher", False), ("tool", False)])
        self.assertIn("DeltaMath", out["needs"][4]["label"])                             # a math class is asked for its math site
        keys, nxt = await self.keys()
        ask = next(a for a in nxt["asks"] if a["key"].startswith("needs:AP Calculus"))
        self.assertIn("AP Calculus is missing 5 things", ask["q"]); self.assertEqual(ask["options"][0]["act"], {"go": ["school", "AP Calculus"]})
        st, out = await self.call("POST", "/api/class-needs", {"project": "AP Calculus", "slot": "grading", "value": "Tests 60%, quizzes 25%, homework 15%"})
        self.assertEqual((st, out["said"]), (200, "How it's graded saved in AP Calculus"))
        st, out = await self.call("POST", "/api/class-needs", {"project": "AP Calculus", "slot": "page", "value": "https://myschool.instructure.com/courses/42"})
        self.assertEqual([n["key"] for n in out["needs"] if n["have"]], ["page", "grading"])
        st, notes = await self.call("GET", "/api/notes?project=AP+Calculus")
        self.assertEqual(sorted(n["text"].splitlines()[0] for n in notes["notes"]), ["Class page", "How it's graded"])       # both are in the class's memory
        st, pages_ = await self.call("GET", "/api/school/pages")
        self.assertIn("courses/42", str(pages_))                                         # and the hub follows the class page
        for slot, value in (("tool", "not a link"), ("nope", "x"), ("teacher", "  ")):
            st, out = await self.call("POST", "/api/class-needs", {"project": "AP Calculus", "slot": slot, "value": value})
            self.assertEqual(st, 502, slot)
        await self.call("POST", "/api/next/section", {"cls": "AP Calculus", "section": "Wake Tech"})
        st, out = await self.call("GET", "/api/class-needs?project=AP+Calculus")
        self.assertEqual(out["needs"][0]["label"], "Blackboard course page")


if __name__ == "__main__":
    unittest.main()
