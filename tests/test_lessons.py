# Lessons (pi/lessons.py): the lesson checker and repair, the background job with a stand-in brain, the office /
# online privacy rule, progress and score, "To notes", path editing, wiring steps, and what happens when no brain
# answers. Runs against a temp database; the brain is faked, nothing touches the network.
# Run from pi-hub/:  hub\.venv\Scripts\python -W ignore -m unittest tests.test_lessons -v

import asyncio
import json
import sqlite3
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pi"))

import assistant  # noqa: E402
import lessons  # noqa: E402
import planner  # noqa: E402

ONLINE = {"assistant_url": "https://api.example.com/v1", "assistant_model": "acme/big-brain"}
LOCAL = {"assistant_url": "http://192.168.1.20:8080/v1", "assistant_model": "small"}


def make_db(folder):
    path = str(Path(folder) / "memory.db")

    @contextmanager
    def db():
        conn = sqlite3.connect(path, timeout=2)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    with db() as c:
        c.execute("CREATE TABLE projects (name TEXT PRIMARY KEY, kind TEXT DEFAULT 'general')")
        c.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, project TEXT, kind TEXT, text TEXT, created REAL)")
        c.execute("CREATE TABLE mystuff (id INTEGER PRIMARY KEY, project TEXT, place TEXT)")
        planner.init(c)
        lessons.init(c)
    return db


def lesson_json(n=5, **extra):
    steps = [{"say": f"Step {i} says something."} for i in range(n)]
    steps[1]["show"] = {"kind": "list", "items": ["one", "two"]}
    steps[2]["predict"] = {"ask": "Which is bigger?", "choices": ["2", "3"], "answer": 1, "why": "3 is more."}
    steps[3]["predict"] = {"ask": "Pick A", "choices": ["A", "B", "C"], "answer": 0, "why": ""}
    return json.dumps({"title": "Fractions", "steps": steps, **extra})


class FakeBrain:
    """Stands in for assistant.chat: records every message list and answers from a script."""

    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    async def __call__(self, app, cfg, messages, tools=None, timeout=240, max_tokens=1500, on_delta=None):
        self.calls.append(messages)
        r = self.replies.pop(0) if self.replies else lesson_json()
        if isinstance(r, Exception):
            raise r
        return {"role": "assistant", "content": r}, {}

    def sent(self, i=-1):
        return "\n".join(m["content"] for m in self.calls[i])


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = make_db(self.tmp.name)
        self.app = {"db": self.db, "cfg": {}}

    def tearDown(self):
        self.tmp.cleanup()

    def sql(self, q, *a):
        with self.db() as c:
            return [dict(r) for r in c.execute(q, a)]

    def note(self, project, text, at=None):
        with self.db() as c:
            c.execute("INSERT INTO notes (project, kind, text, created) VALUES (?, 'note', ?, ?)", (project, text, at or time.time()))

    def run_job(self, fake, kind="lesson", project="", topic="fractions", node=None):
        with self.db() as c:
            jid = lessons.new_job(c, kind, project, topic, node)
        with mock.patch.object(assistant, "chat", fake):
            return asyncio.run(lessons.run_job(self.app, jid))


class Checker(unittest.TestCase):
    def test_good_lesson_passes(self):
        out, dropped = lessons.clean_lesson(json.loads(lesson_json()))
        self.assertEqual(dropped, 0)
        self.assertEqual(out["title"], "Fractions")
        self.assertEqual(len(out["steps"]), 5)
        self.assertEqual(out["steps"][2]["predict"]["answer"], 1)

    def test_unknown_kinds_dropped_step_kept(self):
        d = json.loads(lesson_json())
        d["steps"][0]["show"] = {"kind": "html", "html": "<script>x</script>"}
        d["steps"][1]["show"] = {"kind": "video", "url": "http://x"}
        out, _ = lessons.clean_lesson(d)
        self.assertNotIn("show", out["steps"][0])
        self.assertNotIn("show", out["steps"][1])
        self.assertEqual(len(out["steps"]), 5)

    def test_missing_fields_and_bad_steps_dropped(self):
        d = json.loads(lesson_json())
        d["steps"] += ["just a string", {"show": {"kind": "text", "text": "no say"}}, {"say": ""}]
        out, dropped = lessons.clean_lesson(d)
        self.assertEqual(len(out["steps"]), 5)
        self.assertEqual(dropped, 3)

    def test_bad_predicts_dropped(self):
        d = json.loads(lesson_json())
        d["steps"][0]["predict"] = {"ask": "?", "choices": ["only one"], "answer": 0}
        d["steps"][1]["predict"] = {"ask": "Q", "choices": ["a", "b"], "answer": 5}
        d["steps"][4]["predict"] = {"ask": "Q", "choices": ["a", "b", "c", "d", "e"], "answer": 0}
        out, _ = lessons.clean_lesson(d)
        for i in (0, 1, 4):
            self.assertNotIn("predict", out["steps"][i])

    def test_answer_written_as_the_choice(self):
        p = lessons.clean_predict({"ask": "Q", "choices": ["red", "blue"], "answer": "Blue"})
        self.assertEqual(p["answer"], 1)

    def test_oversize_is_capped(self):
        d = {"title": "T" * 500, "steps": [{"say": "x" * 2000, "show": {"kind": "list", "items": [f"i{n}" for n in range(50)]}} for _ in range(20)]}
        d["steps"][0]["show"] = {"kind": "code", "text": "\n".join(["print(1)" * 40] * 100)}
        d["steps"][1]["show"] = {"kind": "table", "rows": [[str(c) for c in range(20)] for _ in range(30)]}
        out, dropped = lessons.clean_lesson(d)
        self.assertEqual(len(out["steps"]), lessons.MAX_STEPS)
        self.assertEqual(dropped, 20 - lessons.MAX_STEPS)
        self.assertLessEqual(len(out["title"]), 80)
        self.assertLessEqual(len(out["steps"][0]["say"]), 400)
        code = out["steps"][0]["show"]["text"].split("\n")
        self.assertLessEqual(len(code), 30)
        self.assertTrue(all(len(x) <= 120 for x in code))
        rows = out["steps"][1]["show"]["rows"]
        self.assertEqual((len(rows), len(rows[0])), (8, 5))
        self.assertEqual(len(out["steps"][2]["show"]["items"]), 8)

    def test_html_stays_plain_text(self):
        d = json.loads(lesson_json())
        d["steps"][0]["say"] = "<b>Bold</b> & <img src=x onerror=alert(1)>"
        d["steps"][1]["show"] = {"kind": "text", "text": "<i>hi</i>"}
        out, _ = lessons.clean_lesson(d)
        self.assertEqual(out["steps"][0]["say"], "<b>Bold</b> & <img src=x onerror=alert(1)>")
        self.assertEqual(out["steps"][1]["show"]["text"], "<i>hi</i>")

    def test_all_kinds(self):
        shows = [{"kind": "text", "text": "t"}, {"kind": "list", "items": ["a"]}, {"kind": "code", "text": "x = 1\ny = 2"},
                 {"kind": "math", "lines": ["2x = 8", "x = 4"]}, {"kind": "table", "rows": [["a", "b"], ["1", "2"]]},
                 {"kind": "compare", "left": {"title": "Mitosis", "items": ["2 cells"]}, "right": {"title": "Meiosis", "items": ["4 cells"]}}]
        for s in shows:
            self.assertEqual(lessons.clean_show(s)["kind"], s["kind"])
        self.assertEqual(lessons.clean_show({"type": "math", "text": "a\nb"})["lines"], ["a", "b"])
        self.assertIsNone(lessons.clean_show({"kind": "table", "rows": [["only a header"]]}))
        self.assertIsNone(lessons.clean_show({"kind": "compare", "left": {"title": "x"}}))

    def test_too_short_fails(self):
        with self.assertRaises(lessons.LessonError):
            lessons.clean_lesson({"steps": [{"say": "one"}]})
        with self.assertRaises(lessons.LessonError):
            lessons.clean_lesson(None)

    def test_bare_list_reply(self):
        out, _ = lessons.clean_lesson({"_list": [{"say": "a"}, {"say": "b"}, {"say": "c"}]}, "Cells")
        self.assertEqual(out["title"], "Cells")


class Jobs(Base):
    def test_lesson_job_end_to_end(self):
        fake = FakeBrain("Sure! Here it is:\n```json\n" + lesson_json() + "\n```")
        job = self.run_job(fake)
        self.assertEqual(job["status"], "ready")
        rows = self.sql("SELECT * FROM lessons")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], job["result"])
        self.assertEqual(rows[0]["title"], "Fractions")
        self.assertTrue(rows[0]["made_by"])
        self.assertIn("Topic: fractions", fake.sent())

    def test_thinking_text_stripped(self):
        job = self.run_job(FakeBrain("<think>hmm {not json}</think>" + lesson_json()))
        self.assertEqual(job["status"], "ready")

    def test_jumbled_reply_fails_with_reason(self):
        job = self.run_job(FakeBrain("I don't know"))
        self.assertEqual(job["status"], "failed")
        self.assertIn("Try again", job["error"])
        self.assertEqual(self.sql("SELECT * FROM lessons"), [])

    def test_dropped_steps_are_reported(self):
        d = json.loads(lesson_json()); d["steps"].append({"show": {"kind": "text", "text": "no say"}})
        job = self.run_job(FakeBrain(json.dumps(d)))
        self.assertIn("Left out 1 step", job["said"])

    def test_duplicate_job_refused(self):
        with self.db() as c:
            lessons.new_job(c, "lesson", "", "cells")
            with self.assertRaises(lessons.LessonError):
                lessons.new_job(c, "lesson", "", "cells")
            with self.assertRaises(lessons.LessonError):
                lessons.new_job(c, "lesson", "", "  ")

    def test_routes_start_job_in_background(self):
        from aiohttp import web
        from aiohttp.test_utils import TestClient, TestServer
        fake = FakeBrain(lesson_json())

        async def go():
            w = web.Application()
            w["db"], w["cfg"] = self.db, {}
            lessons.setup(w, self.db)
            async with TestClient(TestServer(w)) as cl:
                r = await cl.post("/api/lessons/make", json={"topic": "fractions"})
                job = (await r.json())["job"]
                self.assertEqual(job["status"], "working")
                for _ in range(50):
                    job = (await (await cl.get("/api/lessons/job", params={"id": job["id"]})).json())["job"]
                    if job["status"] != "working":
                        break
                    await asyncio.sleep(0.02)
                self.assertEqual(job["status"], "ready")
                lib = await (await cl.get("/api/lessons")).json()
                self.assertEqual(len(lib["lessons"]), 1)
                self.assertNotIn("steps", lib["lessons"][0])
                r = await cl.post("/api/lessons/make", json={"topic": ""})
                self.assertEqual(r.status, 400)
                self.assertIn("topic", (await r.json())["error"])
        with mock.patch.object(assistant, "chat", fake):
            asyncio.run(go())

    def test_restart_marks_cut_off_jobs(self):
        from aiohttp import web
        with self.db() as c:
            jid = lessons.new_job(c, "lesson", "", "cells")
        lessons.setup(web.Application(), self.db)
        job = self.sql("SELECT * FROM lesson_jobs WHERE id = ?", jid)[0]
        self.assertEqual(job["status"], "failed")
        self.assertIn("restarted", job["error"])


class Privacy(Base):
    def setUp(self):
        super().setUp()
        with self.db() as c:
            c.execute("INSERT INTO mystuff (project, place) VALUES ('KK Office', 'office')")
        self.note("KK Office", "Donor list: the Smith family gave 500.")
        self.note("Biology", "Mitochondria make ATP for the cell.")
        with self.db() as c:
            planner.add_deadline(c, "KK Office", "Grant report", time.time() + 86400)
            planner.add_deadline(c, "Biology", "Cell quiz", time.time() + 86400)

    def test_online_brain_gets_no_office_notes(self):
        self.app["cfg"] = ONLINE
        fake = FakeBrain(lesson_json())
        job = self.run_job(fake, project="KK Office", topic="grant writing")
        self.assertEqual(job["status"], "ready")
        self.assertIn(assistant.OFFICE_NOTE, job["said"])
        expected_user = lessons.lesson_prompt("grant writing", "KK Office", [])
        self.assertEqual(fake.calls[0], [{"role": "system", "content": lessons.SYSTEM}, {"role": "user", "content": expected_user}])
        self.assertNotIn("Smith", fake.sent())
        self.assertNotIn("Notes from this class", fake.sent())

    def test_online_path_gets_no_office_notes_or_deadlines(self):
        self.app["cfg"] = ONLINE
        fake = FakeBrain(json.dumps({"topics": ["a", "b", "c"]}))
        self.run_job(fake, kind="path", project="KK Office", topic="path")
        self.assertEqual(fake.calls[0][1]["content"], lessons.path_prompt("KK Office", [], []))
        self.assertNotIn("Grant report", fake.sent())
        self.assertNotIn("Smith", fake.sent())

    def test_online_school_class_gets_its_own_notes_only(self):
        self.app["cfg"] = ONLINE
        fake = FakeBrain(lesson_json())
        self.run_job(fake, project="Biology", topic="cells")
        self.assertEqual(fake.calls[0][1]["content"], lessons.lesson_prompt("cells", "Biology", ["Mitochondria make ATP for the cell."]))
        self.assertNotIn("Smith", fake.sent())

    def test_local_brain_may_use_office_notes(self):
        self.app["cfg"] = LOCAL
        fake = FakeBrain(lesson_json())
        job = self.run_job(fake, project="KK Office", topic="grant writing")
        self.assertIn("Smith", fake.sent())
        self.assertNotIn(assistant.OFFICE_NOTE, job["said"])

    def test_no_project_no_notes(self):
        self.app["cfg"] = LOCAL
        fake = FakeBrain(lesson_json())
        self.run_job(fake, project="", topic="cells")
        self.assertEqual(fake.calls[0][1]["content"], lessons.lesson_prompt("cells", "", []))

    def test_wiring_draft_sends_no_notes(self):
        self.app["cfg"] = ONLINE
        fake = FakeBrain(json.dumps({"title": "LED", "steps": [{"part": "LED", "from": "E12", "to": "E13"}]}))
        self.run_job(fake, kind="wiring", project="KK Office", topic="LED on GPIO17")
        self.assertEqual(fake.calls[0][1]["content"], lessons.wiring_prompt("LED on GPIO17"))


class Progress(Base):
    def setUp(self):
        super().setUp()
        job = self.run_job(FakeBrain(lesson_json()), project="Math")
        self.lid = job["result"]

    def test_progress_is_remembered(self):
        with self.db() as c:
            lessons.progress(c, self.lid, 3, {"2": 1, "0": 1, "3": 9, "x": 1})
            d = lessons.get_lesson(c, self.lid)
        self.assertEqual(d["pos"], 3)
        self.assertEqual(d["answers"], {"2": 1})     # only real questions, only real choices
        with self.db() as c:
            self.assertEqual(lessons.progress(c, self.lid, 99)["pos"], 5)
            self.assertEqual(lessons.get_lesson(c, self.lid)["answers"], {"2": 1})

    def test_finish_scores_on_the_pi(self):
        with self.db() as c:
            r = lessons.finish(c, self.lid, {"2": 1, "3": 2})
            d = lessons.get_lesson(c, self.lid)
            lib = lessons.list_lessons(c, "Math")
        self.assertEqual(r, {"right": 1, "total": 2})
        self.assertEqual((d["score"], d["total"], d["plays"], d["pos"]), (1, 2, 1, 0))
        self.assertTrue(d["done"])
        self.assertEqual(lib[0]["score"], 1)
        with self.db() as c:
            self.assertEqual(lessons.list_lessons(c, "Other"), [])

    def test_finish_uses_saved_answers(self):
        with self.db() as c:
            lessons.progress(c, self.lid, 4, {"2": 1, "3": 0})
            self.assertEqual(lessons.finish(c, self.lid), {"right": 2, "total": 2})

    def test_to_notes(self):
        with self.db() as c:
            r = lessons.to_notes(c, self.lid)
            again = lessons.to_notes(c, self.lid)
        notes = self.sql("SELECT * FROM notes")
        self.assertEqual(len(notes), 1)
        self.assertEqual(r["note"], again["note"])
        self.assertIn("already", again["said"])
        n = notes[0]
        self.assertEqual((n["project"], n["kind"]), ("Math", "note"))
        self.assertTrue(n["text"].startswith("Lesson: Fractions"))
        self.assertIn("   - one", n["text"])
        self.assertIn("Q: Which is bigger? Answer: 3. 3 is more.", n["text"])

    def test_delete_unlinks_path(self):
        with self.db() as c:
            lessons.path_add(c, "Math", "Fractions")
            nid = lessons.path(c, "Math")[0]["id"]
            lessons.link_node(c, nid, self.lid)
            self.assertEqual(lessons.path(c, "Math")[0]["status"], "ready")
            lessons.delete_lesson(c, self.lid)
            self.assertEqual(lessons.path(c, "Math")[0]["status"], "new")
            with self.assertRaises(lessons.LessonError):
                lessons.get_lesson(c, self.lid)


class Paths(Base):
    def test_hand_made_path(self):
        with self.db() as c:
            for t in ("Atoms", "Bonds", "Moles"):
                lessons.path_add(c, "Chem", t)
            with self.assertRaises(lessons.LessonError):
                lessons.path_add(c, "Chem", "atoms")
            with self.assertRaises(lessons.LessonError):
                lessons.path_add(c, "", "Atoms")
            p = lessons.path(c, "Chem")
            self.assertEqual([n["title"] for n in p], ["Atoms", "Bonds", "Moles"])
            self.assertEqual({n["status"] for n in p}, {"new"})
            p = lessons.path_move(c, p[2]["id"], -1)
            self.assertEqual([n["title"] for n in p], ["Atoms", "Moles", "Bonds"])
            p = lessons.path_move(c, p[0]["id"], -1)                  # already first: stays
            self.assertEqual(p[0]["title"], "Atoms")
            p = lessons.path_rename(c, p[0]["id"], "Atoms and ions")
            self.assertEqual(p[0]["title"], "Atoms and ions")
            p = lessons.path_remove(c, p[1]["id"])
            self.assertEqual([n["title"] for n in p], ["Atoms and ions", "Bonds"])

    def test_node_lesson_and_done(self):
        with self.db() as c:
            lessons.path_add(c, "Chem", "Atoms")
            nid = lessons.path(c, "Chem")[0]["id"]
        job = self.run_job(FakeBrain(lesson_json()), project="Chem", topic="Atoms", node=nid)
        with self.db() as c:
            self.assertEqual(lessons.path(c, "Chem")[0]["status"], "ready")
            lessons.finish(c, job["result"], {"2": 1})
            n = lessons.path(c, "Chem")[0]
        self.assertEqual((n["status"], n["score"], n["total"]), ("done", 1, 2))

    def test_brain_path_adds_without_losing_hand_edits(self):
        with self.db() as c:
            lessons.path_add(c, "Chem", "Atoms")
        job = self.run_job(FakeBrain(json.dumps({"topics": ["atoms", "Bonds", {"title": "Moles"}, 7, "Bonds", "Gas laws"]})), kind="path", project="Chem")
        self.assertEqual(job["status"], "ready")
        with self.db() as c:
            self.assertEqual([n["title"] for n in lessons.path(c, "Chem")], ["Atoms", "Bonds", "Moles", "7", "Gas laws"])

    def test_path_job_needs_a_class(self):
        with self.db() as c:
            with self.assertRaises(lessons.LessonError):
                lessons.new_job(c, "path", "", "path")


class Wiring(unittest.TestCase):
    def test_ends(self):
        e = lessons.wire_end
        self.assertEqual(e("e12"), {"at": "E12", "kind": "hole"})
        self.assertEqual(e("12E"), {"at": "E12", "kind": "hole"})
        self.assertEqual(e("J30"), {"at": "J30", "kind": "hole"})
        self.assertEqual(e("+")["kind"], "rail")
        self.assertEqual(e("top -"), {"at": "T-", "kind": "rail"})
        self.assertEqual(e("B+"), {"at": "B+", "kind": "rail"})
        self.assertEqual(e("−"), {"at": "-", "kind": "rail"})
        self.assertEqual(e("Pi GPIO17 (pin 11)"), {"at": "Pi GPIO17 (pin 11)", "kind": "label"})
        self.assertEqual(e("Arduino D7")["kind"], "label")
        for bad in ("A31", "K5", "A0", "E0"):
            with self.assertRaises(lessons.LessonError):
                e(bad)
        with self.assertRaises(lessons.LessonError):
            e("")

    def test_strict_and_lenient(self):
        steps = [{"part": "LED", "from": "E12", "to": "E13", "note": "long leg in E12"}, {"part": "Wire", "from": "A40", "to": "+"}, {"from": "A1", "to": "A2"}]
        with self.assertRaises(lessons.LessonError) as cm:
            lessons.clean_wiring(steps, strict=True)
        self.assertIn("Step 2", str(cm.exception))
        out, dropped = lessons.clean_wiring(steps, strict=False)
        self.assertEqual(dropped, 2)
        self.assertEqual(out, [{"part": "LED", "from": "E12", "to": "E13", "note": "long leg in E12"}])

    def test_too_many_steps(self):
        many = [{"part": "Wire", "from": "A1", "to": "A2"}] * 45
        with self.assertRaises(lessons.LessonError):
            lessons.clean_wiring(many, strict=True)
        out, dropped = lessons.clean_wiring(many, strict=False)
        self.assertEqual((len(out), dropped), (40, 5))


class WiringGuides(Base):
    def test_hand_guide_save_and_edit(self):
        with self.db() as c:
            g = lessons.save_wiring(c, {"project": "Robot", "title": "LED", "steps": [{"part": "LED", "from": "e12", "to": "Pi GPIO17"}]})
            self.assertEqual(g["drafted_by"], "")
            self.assertEqual(g["check"], "")
            self.assertEqual(g["label"], "Made by hand")
            self.assertEqual((g["steps"][0]["from"], g["steps"][0]["from_kind"], g["steps"][0]["to_kind"]), ("E12", "hole", "label"))
            g = lessons.save_wiring(c, {"id": g["id"], "title": "LED v2", "steps": g["steps"] + [{"part": "Wire", "from": "E16", "to": "-"}]})
            self.assertEqual((g["title"], g["count"]), ("LED v2", 2))
            with self.assertRaises(lessons.LessonError):
                lessons.save_wiring(c, {"id": g["id"], "steps": [{"part": "Wire", "from": "Z9", "to": "-"}]})
            self.assertEqual(lessons.get_wiring(c, g["id"])["count"], 2)
            self.assertEqual(len(lessons.list_wiring(c, "Robot")), 1)

    def test_brain_draft_is_marked_not_checked(self):
        self.app["cfg"] = LOCAL
        draft = {"title": "LED on GPIO17", "steps": [{"part": "LED", "from": "E12", "to": "E13"}, {"part": "220 ohm resistor", "from": "D12", "to": "Q99"},
                                                     {"part": "Wire", "from": "Pi GPIO17 (pin 11)", "to": "A12"}]}
        job = self.run_job(FakeBrain(json.dumps(draft)), kind="wiring", project="Robot", topic="LED on GPIO17 with a 220 ohm resistor")
        self.assertEqual(job["status"], "ready")
        self.assertIn("Left out 1 step", job["said"])
        with self.db() as c:
            g = lessons.get_wiring(c, job["result"])
        self.assertEqual(g["drafted_by"], "small")
        self.assertEqual(g["label"], "Drafted by small, not checked")
        self.assertIn("datasheet", g["check"])
        self.assertEqual(g["count"], 2)
        with self.db() as c:                 # editing by hand keeps the "not checked" mark
            g = lessons.save_wiring(c, {"id": g["id"], "title": g["title"], "steps": g["steps"][:1]})
        self.assertIn("datasheet", g["check"])

    def test_wiring_draft_with_nothing_usable_fails(self):
        job = self.run_job(FakeBrain(json.dumps({"steps": [{"part": "x", "from": "K1", "to": "K2"}]})), kind="wiring", topic="LED")
        self.assertEqual(job["status"], "failed")
        self.assertIn("by hand", job["error"])


class BrainDown(Base):
    def test_reason_is_shown_and_nothing_saved(self):
        job = self.run_job(FakeBrain(assistant.AssistantError("The Pi's own brain isn't answering. It may still be loading; try again in a minute.")))
        self.assertEqual(job["status"], "failed")
        self.assertIn("isn't answering", job["error"])
        self.assertEqual(self.sql("SELECT * FROM lessons"), [])

    def test_unexpected_error_does_not_hang(self):
        job = self.run_job(FakeBrain(RuntimeError("boom")))
        self.assertEqual(job["status"], "failed")
        self.assertIn("Try again", job["error"])

    def test_no_brain_set_up_reason(self):
        self.app["cfg"] = {}                         # no assistant_url and no llm_url: the real chat() refuses with a reason
        with self.db() as c:
            jid = lessons.new_job(c, "lesson", "", "cells")
        job = asyncio.run(lessons.run_job(self.app, jid))
        self.assertEqual(job["status"], "failed")
        self.assertIn("No brain", job["error"])

    def test_hand_made_things_work_without_brain(self):
        def nope(*a, **k):
            raise AssertionError("the brain was called")
        with mock.patch.object(assistant, "chat", nope), self.db() as c:
            lessons.path_add(c, "Chem", "Atoms")
            lessons.save_wiring(c, {"title": "LED", "steps": [{"part": "LED", "from": "E1", "to": "E2"}]})
            lid = lessons.save_lesson(c, "Chem", "atoms", {"title": "Atoms", "steps": [{"say": "a"}, {"say": "b"}, {"say": "c"}]}, "x")
            lessons.progress(c, lid, 2)
            lessons.finish(c, lid)
            lessons.to_notes(c, lid)
            self.assertEqual(len(lessons.path(c, "Chem")), 1)


class NoHtml(unittest.TestCase):
    def test_ui_never_uses_innerhtml_and_registers(self):
        js = (ROOT / "pi" / "ui" / "hub-lessons.js").read_text(encoding="utf-8")
        self.assertNotIn("innerHTML", js)
        self.assertNotIn("insertAdjacentHTML", js)
        self.assertIn('APPS.push(["lessons", "Lessons"', js)
        for name in ("function openLessons", "function openWiring"):
            self.assertIn(name, js)
        for route in ("/api/lessons/make", "/api/lessons/job", "/api/lessons/progress", "/api/lessons/finish", "/api/lessons/to_notes",
                      "/api/lessons/path", "/api/lessons/wiring/save", "/api/lessons/wiring/draft"):
            self.assertIn(route, js)


if __name__ == "__main__":
    unittest.main()
