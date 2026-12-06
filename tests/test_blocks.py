# Answer blocks (pi/blocks.py): the checker, plain-text copy, the assistant hook, and the Boards / cards / tasks routes.
# Run: hub\.venv\Scripts\python -m unittest tests.test_blocks -v

import asyncio
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pi"))

import blocks  # noqa: E402
import planner  # noqa: E402
import trash  # noqa: E402

GOOD = [
    {"type": "heading", "text": "Science fair week"},
    {"type": "callout", "tone": "warning", "text": "Judging starts at 9"},
    {"type": "table", "title": "Terms", "columns": ["Word", "Meaning"], "rows": [["Mitosis", "Cell splits in two"], ["ATP", "Energy carrier", "extra cell"]]},
    {"type": "checklist", "title": "Pack", "items": ["Poster", "Laptop"]},
    {"type": "steps", "title": "Setup", "items": [{"title": "Tape poster", "detail": "Top corners first"}, "Plug in"]},
    {"type": "chart", "title": "Trials", "kind": "line", "labels": ["A", "B"], "values": [3, "4.5"], "unit": "s"},
    {"type": "stats", "items": [{"label": "Trials", "value": 12}]},
    {"type": "compare", "title": "Boards", "options": [{"name": "Foam", "pros": ["Light"], "cons": []}, {"name": "Card", "pros": [], "cons": ["Bends"]}], "pick": "Foam"},
    {"type": "timeline", "items": [{"when": "Mon", "what": "Print"}]},
    {"type": "quiz", "questions": [{"q": "2+2?", "choices": ["3", "4"], "answer": 1, "why": "Counting"}]},
    {"type": "buttons", "buttons": [{"label": "More", "do": "ask", "value": "Tell me more"}, {"label": "Site", "do": "link", "value": "https://example.org"}]},
]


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
        c.execute("CREATE TABLE study_items (id INTEGER PRIMARY KEY, project TEXT, kind TEXT, title TEXT, content TEXT, made_by TEXT, created REAL)")
        planner.init(c)
        blocks.init(c)
        trash.init(c)
    return db


class Checker(unittest.TestCase):
    def test_every_kind_passes_and_is_cleaned(self):
        out = blocks.check(GOOD, ["Why foam?", "", 7, "What next?"])
        self.assertEqual([b["type"] for b in out["blocks"]], [b["type"] for b in GOOD])
        self.assertEqual(out["next"], ["Why foam?", "What next?"])          # blanks and non-text dropped
        table = out["blocks"][2]
        self.assertEqual(table["rows"][1], ["ATP", "Energy carrier"])        # extra cell dropped
        self.assertEqual(out["blocks"][5]["values"], [3.0, 4.5])             # numeric text accepted
        self.assertEqual(out["blocks"][4]["items"][1]["title"], "Plug in")   # bare step title accepted
        self.assertEqual(out["blocks"][6]["items"][0]["value"], "12")

    def test_bad_blocks_are_refused_with_a_reason(self):
        bad = [
            ([], "non-empty"),
            ([{"type": "html", "text": "<b>x</b>"}], "unknown block type"),
            ([{"type": "chart", "labels": ["a", "b"], "values": [1]}], "one value per label"),
            ([{"type": "compare", "options": [{"name": "Only"}]}], "at least two"),
            ([{"type": "quiz", "questions": [{"q": "?", "choices": ["a", "b"], "answer": 5}]}], "counting from 0"),
            ([{"type": "quiz", "questions": [{"q": "?", "choices": ["a", "b"], "answer": True}]}], "counting from 0"),
            ([{"type": "buttons", "buttons": [{"label": "Go", "do": "link", "value": "javascript:alert(1)"}]}], "https"),
            ([{"type": "buttons", "buttons": [{"label": "Go", "do": "run", "value": "rm"}]}], ""),
            ([{"type": "text", "text": "   "}], "needs text"),
        ]
        for blk, why in bad:
            with self.subTest(blk=blk), self.assertRaises(blocks.BlockError) as e:
                blocks.check(blk)
            self.assertIn(why, str(e.exception))

    def test_limits_clip_instead_of_failing(self):
        out = blocks.check([{"type": "text", "text": "x" * 5000}] + [{"type": "heading", "text": "h"}] * 30)
        self.assertEqual(len(out["blocks"]), blocks.LIMITS["blocks"])
        self.assertLessEqual(len(out["blocks"][0]["text"]), blocks.LIMITS["text"])
        self.assertTrue(out["blocks"][0]["text"].endswith("…"))
        out = blocks.check([{"type": "callout", "tone": "shout", "text": "hi"}])
        self.assertEqual(out["blocks"][0]["tone"], "note")

    def test_plain_text_copy(self):
        txt = blocks.as_text(blocks.check(GOOD))
        for bit in ("Science fair week", "Warning: Judging starts at 9", "Word | Meaning", "[ ] Poster", "1. Tape poster: Top corners first",
                    "A: 3s", "Trials: 12", "Pick: Foam", "Mon: Print", "(answer: 4)"):
            self.assertIn(bit, txt)


class AssistantHook(unittest.TestCase):
    def test_from_assistant_keeps_at_most_two_sets(self):
        state = {}
        self.assertTrue(blocks.from_assistant({"blocks": GOOD[:2]}, state)["shown"])
        self.assertTrue(blocks.from_assistant({"blocks": GOOD[2:4]}, state)["shown"])
        self.assertIn("error", blocks.from_assistant({"blocks": GOOD[:1]}, state))
        self.assertEqual(len(state["blocks"]), 2)

    def test_refusal_goes_back_to_the_brain_not_the_screen(self):
        state = {}
        r = blocks.from_assistant({"blocks": [{"type": "script"}]}, state)
        self.assertTrue(r["error"].startswith("Blocks refused"))
        self.assertEqual(state.get("blocks", []), [])

    def test_tool_is_well_formed(self):
        self.assertEqual(blocks.TOOL["function"]["name"], "show_blocks")
        self.assertIn("blocks", blocks.TOOL["function"]["parameters"]["required"])


class Routes(unittest.TestCase):
    def run_routes(self, fn):
        from aiohttp import web
        from aiohttp.test_utils import TestClient, TestServer
        with tempfile.TemporaryDirectory() as d:
            db = make_db(d)
            app = web.Application()
            blocks.setup(app, db)

            async def go():
                async with TestClient(TestServer(app)) as cl:
                    await fn(cl, db)
            asyncio.run(go())

    def test_pin_list_unpin_and_recycle_bin(self):
        async def fn(cl, db):
            r = await cl.post("/api/blocks/pin", json={"set": {"blocks": GOOD, "next": ["More?"]}, "question": "Plan my fair week", "project": "Science"})
            pin = await r.json()
            self.assertEqual(pin["title"], "Science fair week")
            r = await cl.post("/api/blocks/pin", json={"set": {"blocks": [{"type": "bogus"}]}})
            self.assertEqual(r.status, 400)
            pins = (await (await cl.get("/api/blocks/pins")).json())["pins"]
            self.assertEqual(len(pins), 1)
            self.assertEqual(pins[0]["content"]["next"], ["More?"])
            await cl.post(f"/api/blocks/pins/{pin['id']}/delete", json={})
            self.assertEqual((await (await cl.get("/api/blocks/pins")).json())["pins"], [])
            with db() as c:
                self.assertEqual(trash.listing(c)[0]["kind"], "Pinned answer")
        self.run_routes(fn)

    def test_table_to_flashcards(self):
        async def fn(cl, db):
            r = await cl.post("/api/blocks/cards", json={"project": "Bio", "title": "Terms", "rows": [["Mitosis", "Cell splits"], ["", "skip"], ["one"]]})
            out = await r.json()
            self.assertEqual((out["count"], out["project"]), (1, "Bio"))
            with db() as c:
                row = c.execute("SELECT * FROM study_items").fetchone()
                self.assertEqual(row["kind"], "cards")
                self.assertEqual(json.loads(row["content"])[0]["q"], "Mitosis")
                self.assertTrue(c.execute("SELECT 1 FROM projects WHERE name = 'Bio'").fetchone())
            r = await cl.post("/api/blocks/cards", json={"rows": [["only one column"]]})
            self.assertEqual(r.status, 400)
        self.run_routes(fn)

    def test_checklist_to_tasks(self):
        async def fn(cl, db):
            r = await cl.post("/api/blocks/tasks", json={"items": ["Print poster", "  ", "Charge laptop"]})
            self.assertEqual((await r.json())["added"], 2)
            with db() as c:
                titles = {x["title"] for x in c.execute("SELECT title FROM tasks")}
            self.assertEqual(titles, {"Print poster", "Charge laptop"})
            self.assertEqual((await cl.post("/api/blocks/tasks", json={"items": []})).status, 400)
        self.run_routes(fn)


if __name__ == "__main__":
    unittest.main()
