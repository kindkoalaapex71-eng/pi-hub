# World map: a town exists for every class, project and thing School pages found, and its files are listed there.

import sqlite3
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_brain import Base  # noqa: E402

import app as pi  # noqa: E402


class MapTests(Base):
    async def test_towns_and_their_files(self):
        st, out = await self.call("GET", "/api/map")
        self.assertEqual((st, out["realms"]), (200, {"school": [], "research": [], "office": []}))          # nothing saved: no towns, none invented
        c = sqlite3.connect(pi.DB_FILE)
        now = time.time()
        c.executemany("INSERT INTO projects (name, kind) VALUES (?, ?)", [("Biology", "school"), ("Sleep study", "research"), ("Odds", "general")])
        c.execute("INSERT INTO notes (project, kind, text, created) VALUES ('Biology', 'note', '\n  Cells have walls\nmore', ?)", (now - 500,))
        c.execute("INSERT INTO study_items (project, kind, title, content, made_by, created) VALUES ('Biology', 'cards', 'Flashcards: cells', '[]', 'test', ?)", (now - 900,))
        c.execute("INSERT INTO deadlines (project, title, kind, due, created) VALUES ('Biology', 'Lab report', 'assignment', ?, ?)", (now + 9000, now))
        c.execute("INSERT INTO flows (project, question, status, created) VALUES ('Sleep study', 'Does sleep help memory?', 'done', ?)", (now,))
        c.execute("INSERT INTO school_sources (id, url, title, kind, status, added) VALUES (1, 'https://x.instructure.com', 'Canvas', 'canvas', 'ok', ?)", (now,))
        c.executemany("INSERT INTO school_items (source_id, kind, course, title, url, done, text, key) VALUES (1, ?, ?, ?, '', 0, '', ?)",
                      [("doc", "biology", "Weekly schedule", "a"), ("assignment", "Algebra 2", "Quadratics quiz", "b")])
        c.commit(); c.close()
        st, out = await self.call("GET", "/api/map")
        school = {t["name"]: t for t in out["realms"]["school"]}
        self.assertEqual(sorted(school), ["Algebra 2", "Biology"])                              # the general project is not a town
        bio = school["Biology"]
        self.assertEqual((bio["count"], bio["kind"], bio["go"]), (4, "class", ["school", "Biology"]))
        self.assertAlmostEqual(bio["founded"], now - 900, delta=2)
        self.assertEqual({(f["type"], f["title"]) for f in bio["files"]}, {("Note", "Cells have walls"), ("Flashcards", "Flashcards: cells"), ("Deadline", "Lab report"), ("Doc", "Weekly schedule")})
        self.assertEqual((school["Algebra 2"]["kind"], school["Algebra 2"]["files"][0]["go"][:3]), ("found", ["school", "School pages", "item"]))
        research = out["realms"]["research"]
        self.assertEqual([(t["name"], t["files"][0]["type"], t["files"][0]["go"][:3]) for t in research], [("Sleep study", "Research answer", ["research", "Sleep study", "ask"])])


if __name__ == "__main__":
    unittest.main()
