# Study: the mistake notebook (cards rated Again, wrong quiz picks, its own review schedule) and recite mode
# (say or type the answer; the Pi's model or offline matching grades it; Hari confirms the rating).
# Run from pi-hub/:  hub\.venv\Scripts\python -m unittest tests.test_study_mistakes -v

import sqlite3
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pi"))

from aiohttp import ClientSession, web  # noqa: E402
from aiohttp.test_utils import TestServer  # noqa: E402

import brain  # noqa: E402
import study  # noqa: E402

CARDS = [{"q": "What makes ATP?", "a": "The mitochondria", "src": "S1"}, {"q": "Where is DNA kept?", "a": "In the nucleus of the cell"}]
QUIZ = [{"q": "ATP is made in the…", "choices": ["nucleus", "mitochondria", "ribosome"], "answer": 1, "why": "See [S1]"}]


class Notebook(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(":memory:")
        self.c.row_factory = sqlite3.Row
        study.init(self.c)
        self.deck = study.save_item(self.c, "Bio", "cards", CARDS, "test")
        self.quiz = study.save_item(self.c, "Bio", "quiz", QUIZ, "test")

    @unittest.skipIf(study.fsrs is None, "fsrs not installed")
    def test_again_files_the_card_with_its_stored_answer(self):
        out = study.rate_card(self.c, self.deck, 0, "again")
        self.assertIn("mistake", out)
        study.rate_card(self.c, self.deck, 1, "good")                       # not a mistake
        nb = study.mistakes(self.c, "Bio", now=time.time() + 2 * 86400)
        self.assertEqual(nb["due"], 1)
        m = nb["mistakes"][0]
        self.assertEqual((m["question"], m["right_answer"], m["kind"]), ("What makes ATP?", "The mitochondria", "card"))
        self.assertIn("Again", m["what_went_wrong"])
        study.rate_card(self.c, self.deck, 0, "again")                      # again: same entry, counted twice
        self.assertEqual(self.c.execute("SELECT count FROM study_mistakes").fetchone()[0], 2)

    def test_a_wrong_quiz_pick_is_filed_with_the_right_choice_and_why(self):
        self.assertIsNone(study.quiz_mistake(self.c, self.quiz, 0, 1))       # right: nothing filed
        mid = study.quiz_mistake(self.c, self.quiz, 0, 2)
        m = dict(self.c.execute("SELECT * FROM study_mistakes WHERE id = ?", (mid,)).fetchone())
        self.assertEqual(m["right_answer"], "mitochondria (See [S1])")
        self.assertEqual(m["what_went_wrong"], 'You picked "ribosome".')
        for bad in ((self.quiz, 5, 0), (self.quiz, 0, 9), (self.deck, 0, 0)):
            with self.assertRaises(study.StudyError):
                study.quiz_mistake(self.c, *bad)

    def test_review_mode_expands_then_beats_it_and_wrong_starts_over(self):
        now = time.time()
        mid = study.quiz_mistake(self.c, self.quiz, 0, 0, now=now)
        self.assertEqual(study.mistakes(self.c, "Bio", now=now)["due"], 0)  # not due until tomorrow
        self.assertEqual(study.mistakes(self.c, "Bio", now=now, everything=True)["open"], 1)
        r = study.review_mistake(self.c, mid, True, now=now)
        self.assertAlmostEqual(r["due"], now + 3 * 86400, delta=1)
        r = study.review_mistake(self.c, mid, False, now=now)
        self.assertAlmostEqual(r["due"], now + 86400, delta=1)
        for days in (3, 7, 16, 35):
            r = study.review_mistake(self.c, mid, True, now=now)
            self.assertAlmostEqual(r["due"], now + days * 86400, delta=1)
        self.assertEqual(study.review_mistake(self.c, mid, True, now=now), {"beaten": True, "due": None})
        nb = study.mistakes(self.c, "Bio", now=now + 999 * 86400, everything=True)
        self.assertEqual((nb["open"], nb["beaten"]), (0, 1))

    def test_deleting_the_material_deletes_its_mistakes(self):
        study.quiz_mistake(self.c, self.quiz, 0, 0)
        study.delete_item(self.c, self.quiz)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM study_mistakes").fetchone()[0], 0)


class Matching(unittest.TestCase):
    def test_offline_grading(self):
        self.assertEqual(study.fuzzy_grade("mitochondria", "The mitochondria")["verdict"], "right")
        self.assertEqual(study.fuzzy_grade("the mitocondria", "The mitochondria")["verdict"], "right")      # a typo is fine
        close = study.fuzzy_grade("the nucleus", "In the nucleus of the cell")
        self.assertEqual(close["verdict"], "close")
        self.assertIn("cell", close["missing"])
        self.assertEqual(study.fuzzy_grade("ribosomes", "The mitochondria")["verdict"], "wrong")
        self.assertEqual(study.fuzzy_grade("", "x")["verdict"], "wrong")


class Routes(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        path = Path(self.tmp.name) / "t.db"

        @contextmanager
        def db():
            conn = sqlite3.connect(path)
            conn.row_factory = sqlite3.Row
            try:
                with conn:
                    yield conn
            finally:
                conn.close()
        self.db = db
        with db() as c:
            study.init(c)
            self.deck = study.save_item(c, "Bio", "cards", CARDS, "test")
            self.quiz = study.save_item(c, "Bio", "quiz", QUIZ, "test")
        app = web.Application()
        app["cfg"] = {}
        study.setup(app, db)
        self.server = TestServer(app)
        await self.server.start_server()
        self.http = ClientSession()
        self.model = None                                                   # what the Pi's model answers (None: not running)
        self._org = brain.organizer

        async def fake(app, cfg, system, user, as_json=False, **kw):
            self.asked = user
            return self.model
        brain.organizer = fake

    async def asyncTearDown(self):
        brain.organizer = self._org
        await self.http.close()
        await self.server.close()
        self.tmp.cleanup()

    async def call(self, method, path, body=None):
        async with self.http.request(method, str(self.server.make_url(path)), json=body) as r:
            text = await r.text()
            return r.status, (__import__("json").loads(text) if r.status == 200 else text)   # errors: the real app's middleware makes them JSON

    async def test_recite_offline_suggests_a_rating_and_again_files_what_you_said(self):
        st, g = await self.call("POST", "/api/study/recite", {"item": self.deck, "i": 1, "said": "the nucleus"})
        self.assertEqual(st, 200, g)
        self.assertEqual((g["graded_by"], g["verdict"], g["suggested"], g["right_answer"]), ("match", "close", "hard", "In the nucleus of the cell"))
        if study.fsrs is None:
            return
        with self.db() as c:                                                # Hari confirms Again
            study.rate_card(c, self.deck, 1, "again")
        st, nb = await self.call("GET", "/api/study/mistakes?project=Bio&all=1")
        m = nb["mistakes"][0]
        self.assertEqual((m["kind"], m["right_answer"]), ("recite", "In the nucleus of the cell"))
        self.assertIn('"the nucleus"', m["what_went_wrong"])

    async def test_recite_uses_the_brain_when_it_answers_but_only_against_the_stored_answer(self):
        self.model = {"verdict": "right", "missing": ""}
        st, g = await self.call("POST", "/api/study/recite", {"item": self.deck, "i": 0, "said": "the powerhouse organelle"})
        self.assertEqual((g["graded_by"], g["verdict"], g["suggested"]), ("brain", "right", "good"))
        self.assertIn("Stored answer: The mitochondria", self.asked)
        self.model = {"verdict": "brilliant"}                              # nonsense: falls back to matching
        st, g = await self.call("POST", "/api/study/recite", {"item": self.deck, "i": 0, "said": "ribosome"})
        self.assertEqual((g["graded_by"], g["suggested"]), ("match", "again"))
        st, err = await self.call("POST", "/api/study/recite", {"item": self.deck, "i": 0, "said": "  "})
        self.assertNotEqual(st, 200)

    async def test_quiz_mistake_and_review_routes(self):
        st, out = await self.call("POST", "/api/study/mistake", {"item": self.quiz, "i": 0, "picked": 0})
        self.assertEqual(st, 200, out)
        st, nb = await self.call("GET", "/api/study/mistakes?project=Bio")
        self.assertEqual((nb["due"], nb["open"]), (0, 1))
        st, r = await self.call("POST", f"/api/study/mistakes/{out['mistake']}/review", {"result": "right"})
        self.assertFalse(r["beaten"])
        st, _ = await self.call("POST", f"/api/study/mistakes/{out['mistake']}/delete", {})
        st, nb = await self.call("GET", "/api/study/mistakes?project=Bio&all=1")
        self.assertEqual(nb["open"], 0)


if __name__ == "__main__":
    unittest.main()
