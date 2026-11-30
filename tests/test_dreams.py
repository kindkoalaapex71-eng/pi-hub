# Dreams (pi/dreams.py): lessons mined from the day, promoted only when a blind replay proves them, and only approved
# ones reach the assistant. The brains are fakes; nothing leaves this test.
# Run from pi-hub/:  hub\.venv\Scripts\python -m unittest tests.test_dreams -v

import asyncio
import random
import re
import sqlite3
import sys
import time
import unittest
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pi"))

import brainhealth  # noqa: E402
import dreams  # noqa: E402
import smarts  # noqa: E402

DAY = 86400
NOW = time.mktime((2026, 11, 20, 2, 30, 0, 0, 0, -1))
LONG = "Here is a very long and detailed answer that goes on and on. " * 12


def make_app():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row

    @contextmanager
    def db():
        yield conn
        conn.commit()
    conn.execute("CREATE TABLE docs (project TEXT, kind TEXT, text TEXT, updated REAL, PRIMARY KEY (project, kind))")
    conn.execute("CREATE TABLE projects (name TEXT PRIMARY KEY, kind TEXT DEFAULT 'general')")
    conn.execute("CREATE TABLE mystuff (key TEXT PRIMARY KEY, project TEXT, note_id INTEGER, type TEXT, place TEXT, hash TEXT, added REAL)")
    conn.execute("INSERT INTO mystuff (key, project, place) VALUES ('x', 'Office Stuff', 'office')")
    dreams.init(conn)
    brainhealth.init(conn)
    return {"db": db, "cfg": {}, "calls": []}, conn


class FakeBrains:
    """Writer: short when told to keep it short, long otherwise. Judge: prefers the shorter answer when Hari asked
    for shorter, and calls it a tie when the two answers are the same."""

    def __init__(self, app, out=()):
        self.app, self.out = app, set(out)

    async def __call__(self, app, method, path, body=None, timeout=45):
        assert path == "/api/brains/ask"
        b, p = body["brain"], body["prompt"]
        self.app["calls"].append((b, p))
        if b in self.out:
            raise RuntimeError("You've hit your usage limit. Try again in 3 hours.")
        if p.startswith("You compare two answers"):
            a = re.search(r"Answer A:\n(.*?)\n\nAnswer B:", p, re.S).group(1)
            bb = re.search(r"Answer B:\n(.*?)\n\nWhich answer", p, re.S).group(1)
            if a == bb:
                return {"text": '{"pick": "tie", "why": "Same answer."}'}
            short = "A" if len(a) < len(bb) else "B"
            return {"text": '{"pick": "%s", "why": "He asked for shorter."}' % short if "shorter" in p else '{"pick": "tie", "why": "Both fine."}'}
        return {"text": "Short." if "Keep answers short" in p else LONG}


def chat(c, text, prev_text="", prev_reply="", ts=None, project=""):
    hist = ([{"role": "user", "content": prev_text}] if prev_text else []) + ([{"role": "assistant", "content": prev_reply}] if prev_reply else [])
    return dreams.tap(c, {"text": text, "history": hist, "project": project}, ts)


def seed(c):
    """Three times Hari asked something, got a long answer, said 'shorter', and accepted the short one.
    And on three days he asked what's due today (answers accepted)."""
    for i, topic in enumerate(("explain photosynthesis", "what is a derivative", "summarize the french revolution")):
        t = NOW - (i + 1) * DAY
        chat(c, topic, ts=t)
        chat(c, "shorter please", topic, LONG, ts=t + 60)
        chat(c, "thanks", "shorter please", "Short.", ts=t + 120)
    for i in range(3):
        t = NOW - (i + 1) * DAY + 3600 * 5
        chat(c, "what's due today", ts=t)
        chat(c, "ok cool", "what's due today", "Lab report, 11:59 pm.", ts=t + 60)
    chat(c, "shorter", "office budget plan", LONG, ts=NOW - DAY, project="Office Stuff")     # office: never used


class Mining(unittest.TestCase):
    def test_candidates_cite_evidence(self):
        app, c = make_app()
        self.addCleanup(c.close)
        seed(c)
        found = {f["sig"]: f for f in dreams.mine(c, NOW)}
        self.assertIn("corr:short", found)
        self.assertEqual(len(found["corr:short"]["evidence"]), 3)                  # the office one isn't counted
        self.assertTrue(all("chat" in e and e["said"] for e in found["corr:short"]["evidence"]))
        habit = [f for s, f in found.items() if s.startswith("ask:")]
        self.assertEqual(len(habit), 1)
        self.assertIn("what's due today", habit[0]["text"])
        self.assertNotIn("Office", str(found))

    def test_one_correction_is_not_a_lesson(self):
        app, c = make_app()
        self.addCleanup(c.close)
        chat(c, "simpler please", "explain entropy", LONG, ts=NOW - DAY)
        self.assertFalse(any(f["sig"] == "corr:simple" for f in dreams.mine(c, NOW)))


class Replay(unittest.TestCase):
    def setUp(self):
        self.app, self.c = make_app()
        self.addCleanup(self.c.close)
        seed(self.c)

    def test_helpful_promoted_useless_not_and_nothing_reaches_the_assistant_unapproved(self):
        self.app["hub_call"] = FakeBrains(self.app)
        rep = asyncio.run(dreams.night(self.app, NOW, rng=random.Random(4)))
        got = {l["sig"]: l for l in dreams.lessons(self.c)}
        self.assertEqual(got["corr:short"]["status"], "proposed")
        self.assertGreaterEqual(got["corr:short"]["wins"], 2)
        habit = next(l for s, l in got.items() if s.startswith("ask:"))
        self.assertEqual(habit["status"], "not_proven")                          # ties are not a clear win
        self.assertEqual(rep["promoted"], 1)
        self.assertLessEqual(rep["calls"], dreams.NIGHT_BUDGET)
        judges = {b for b, p in self.app["calls"] if p.startswith("You compare")}
        writers = {b for b, p in self.app["calls"] if not p.startswith("You compare")}
        self.assertTrue(judges and writers and not judges & writers)           # a different brain judged
        self.assertFalse(any("office budget" in p for _, p in self.app["calls"]))
        self.assertEqual(dreams.lessons_text(self.c), "")                         # proposed is not enough
        self.assertEqual(smarts.context_text(self.c), "")
        with self.assertRaises(ValueError):
            dreams.decide(self.c, habit["id"], "approve")                         # an unproven lesson can't be approved
        dreams.decide(self.c, got["corr:short"]["id"], "approve", "Keep answers short; Hari prefers brief replies.")
        self.assertIn("Keep answers short; Hari prefers brief replies.", dreams.lessons_text(self.c))
        self.assertIn("Keep answers short", smarts.context_text(self.c))
        dreams.decide(self.c, got["corr:short"]["id"], "forget")
        self.assertEqual(dreams.lessons_text(self.c), "")

    def test_no_brain_nothing_promoted(self):
        self.app["hub_call"] = FakeBrains(self.app, out=("cli:claude", "cli:gemini", "cli:codex"))
        rep = asyncio.run(dreams.night(self.app, NOW))
        self.assertEqual(rep["promoted"], 0)
        self.assertTrue(all(l["status"] in ("candidate", "not_proven") for l in dreams.lessons(self.c)))
        self.assertTrue(rep["stopped"])

    def test_budget_caps_calls(self):
        self.app["hub_call"] = FakeBrains(self.app)
        rep = asyncio.run(dreams.night(self.app, NOW, budget_calls=4))
        self.assertLessEqual(len(self.app["calls"]), 4)
        self.assertEqual(rep["promoted"], 0)

    def test_retest_only_with_new_evidence_and_contradiction_flag(self):
        self.app["hub_call"] = FakeBrains(self.app)
        asyncio.run(dreams.night(self.app, NOW, rng=random.Random(4)))
        n = len(self.app["calls"])
        asyncio.run(dreams.night(self.app, NOW + 60, rng=random.Random(4)))
        self.assertEqual(len(self.app["calls"]), n)                               # nothing new to test
        sid = next(l["id"] for l in dreams.lessons(self.c) if l["sig"] == "corr:short")
        dreams.decide(self.c, sid, "approve")
        for i in range(2):
            chat(self.c, "more detail please", "explain gravity", "Short.", ts=NOW + 100 + i)
        dreams.file_candidates(self.c, dreams.mine(self.c, NOW + 200), NOW + 200)
        flagged = next(l for l in dreams.lessons(self.c) if l["id"] == sid)
        self.assertIn("opposite", flagged["flag"])

    def test_verdict_rule(self):
        self.assertEqual(dreams.verdict(2, 0, 3)[0], "proposed")
        self.assertEqual(dreams.verdict(2, 1, 3)[0], "not_proven")
        self.assertEqual(dreams.verdict(1, 0, 1)[0], "not_proven")
        self.assertEqual(dreams.parse_pick('```json\n{"pick": "B", "why": "x"}\n```'), "B")


class Listener(unittest.TestCase):
    def test_middleware_notes_the_message_and_passes_it_on(self):
        from aiohttp import web
        from aiohttp.test_utils import TestClient, TestServer
        app, c = make_app()
        self.addCleanup(c.close)
        seen = []

        async def handler(request):
            seen.append((await request.json())["text"])
            return web.json_response({"reply": "ok"})

        async def run():
            w = web.Application(middlewares=[smarts.chat_tap])
            w["db"] = app["db"]
            w.add_routes([web.post("/api/assistant", handler), web.post("/api/other", handler)])
            async with TestClient(TestServer(w)) as cl:
                r = await cl.post("/api/assistant", json={"text": "shorter", "history": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello there"}]})
                self.assertEqual((await r.json())["reply"], "ok")
                await cl.post("/api/other", json={"text": "not noted"})
        asyncio.run(run())
        self.assertEqual(seen, ["shorter", "not noted"])
        rows = dreams.chats(c)
        self.assertEqual([(r["text"], r["prev_text"], r["prev_reply"]) for r in rows], [("shorter", "hi", "hello there")])


if __name__ == "__main__":
    unittest.main()
