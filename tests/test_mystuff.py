# My stuff: files gathered on the PC become notes on the Pi, once, and show on the map.
# Every file here is made up for the test. Nothing real is read.

import json
import sqlite3
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))
from test_brain import Base  # noqa: E402

import app as pi  # noqa: E402
import mystuff  # noqa: E402  (the Pi side)

import importlib.util  # noqa: E402
_spec = importlib.util.spec_from_file_location("gather_stuff", Path(__file__).resolve().parent.parent / "hub" / "mystuff.py")
gather = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gather)


def stuff(*places):
    return {"places": [{"name": n, "kind": k, "files": [{"key": f"{n}/{t}".lower(), "title": t, "type": ty, "when": 1790000000.0 + i, "text": tx} for i, (t, ty, tx) in enumerate(files)]}
                       for n, k, files in places]}


class LoadTests(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.file = Path(self.tmp.name) / "mystuff.json"

    def put(self, data):
        self.file.write_text(json.dumps(data), encoding="utf-8")
        with pi.db() as c:
            return mystuff.load(c, self.file)

    async def test_files_become_notes_once_and_join_a_class_you_already_have(self):
        await self.call("POST", "/api/projects", {"name": "chemistry", "kind": "school"})
        data = stuff(("Chemistry", "school", [("Unit 4 Review", "PDF", "Moles and matter. " * 10), ("Bonding notes", "Word file", "Ionic and covalent. " * 10)]),
                     ("Fast-Deform", "research", [("Phase 2 results", "Write-up", "Twelve paired seeds. " * 10)]),
                     ("Kind Koalas", "office", [("Standard answers", "Write-up", "Mission and programs. " * 10)]),
                     ("Empty", "school", []), ("Odd", "nonsense", [("x", "PDF", "words " * 30)]))
        self.assertEqual(self.put(data)["added"], 4)
        self.assertEqual(self.put(data), {"added": 0, "updated": 0, "projects": []})          # loading again changes nothing
        st, out = await self.call("GET", "/api/projects")
        self.assertEqual(out["kinds"].get("chemistry"), "school")                              # joined yours, kept your spelling
        self.assertNotIn("Chemistry", out["kinds"]); self.assertNotIn("Empty", out["kinds"]); self.assertNotIn("Odd", out["kinds"])
        self.assertEqual((out["kinds"]["Fast-Deform"], out["kinds"]["Kind Koalas"]), ("research", "general"))
        st, notes = await self.call("GET", "/api/notes?project=chemistry")
        self.assertEqual(sorted(n["text"].splitlines()[0] for n in notes["notes"]), ["Bonding notes", "Unit 4 Review"])
        st, found = await self.call("GET", "/api/notes?q=paired+seeds")                         # searchable like any note
        self.assertEqual(len(found["notes"]), 1)
        with pi.db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 0)          # no AI was asked anything

    async def test_a_changed_file_swaps_its_note_and_a_deleted_note_stays_deleted(self):
        self.put(stuff(("Calculus", "school", [("Planner", "PDF", "Limits first. " * 10), ("Key", "PDF", "Answers here. " * 10)])))
        with pi.db() as c:
            gone = c.execute("SELECT note_id FROM mystuff WHERE key = 'calculus/key'").fetchone()[0]
            c.execute("DELETE FROM notes WHERE id = ?", (gone,))
        got = self.put(stuff(("Calculus", "school", [("Planner", "PDF", "Derivatives now. " * 10), ("Key", "PDF", "New answers. " * 10)])))
        self.assertEqual((got["added"], got["updated"]), (0, 1))
        st, notes = await self.call("GET", "/api/notes?project=Calculus")
        self.assertEqual(len(notes["notes"]), 1)
        self.assertIn("Derivatives now", notes["notes"][0]["text"])

    async def test_the_map_shows_them_with_their_kind_and_a_file_can_be_read(self):
        self.put(stuff(("Calculus", "school", [("Planner", "PDF", "Limits first. " * 10)]), ("Kind Koalas", "office", [("Standard answers", "Write-up", "Mission. " * 20)])))
        pi.add_note("Kind Koalas", "note", "a private scribble that is not a gathered file")
        st, out = await self.call("GET", "/api/map")
        calc = next(t for t in out["realms"]["school"] if t["name"] == "Calculus")
        self.assertEqual([(f["type"], f["title"]) for f in calc["files"]], [("PDF", "Planner")])
        office = out["realms"]["office"]
        self.assertEqual([(t["name"], t["count"], t["go"]) for t in office], [("Kind Koalas", 1, ["office"])])     # only the gathered files, not the scribble
        st, note = await self.call("GET", f"/api/notes/{calc['files'][0]['note']}")
        self.assertTrue(note["text"].startswith("Planner\nPDF from your PC\n\nLimits first."))
        st, out = await self.call("GET", "/api/notes/999999")
        self.assertEqual(st, 502)

    async def test_no_file_is_fine_and_tests_never_load_the_real_one(self):
        self.assertIsNone(pi.STUFF_FILE)
        with pi.db() as c:
            self.assertEqual(mystuff.load(c, Path(self.tmp.name) / "missing.json")["added"], 0)


class GatherTests(unittest.TestCase):
    def test_it_reads_words_out_of_each_kind_of_file_and_hides_keys(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "notes.md").write_text("# Plan\nUse the key.\napi_key = abc123SECRETvalue\nDone.", encoding="utf-8")
            (d / "page.html").write_text("<html><head><style>p{}</style></head><body><h1>Unit 4</h1><p>Moles &amp; matter</p><script>x()</script></body></html>", encoding="utf-8")
            with zipfile.ZipFile(d / "essay.docx", "w") as z:
                z.writestr("word/document.xml", "<w:document><w:p><w:r><w:t>First line</w:t></w:r></w:p><w:p><w:r><w:t>Second &amp; last</w:t></w:r></w:p></w:document>")
            (d / "nb.ipynb").write_text(json.dumps({"cells": [{"cell_type": "markdown", "source": ["# Results"]}, {"cell_type": "code", "source": ["print(1)"]}]}), encoding="utf-8")
            (d / "scan.pdf").write_bytes(b"not a real pdf")
            md = gather.read(d / "notes.md")
            self.assertIn("[hidden]", md); self.assertNotIn("abc123SECRETvalue", md)
            self.assertEqual(gather.read(d / "page.html").split(), ["Unit", "4", "Moles", "&", "matter"])
            self.assertEqual(gather.read(d / "essay.docx"), "First line\nSecond & last")
            self.assertIn("# Results", gather.read(d / "nb.ipynb")); self.assertIn("print(1)", gather.read(d / "nb.ipynb"))
            self.assertEqual(gather.read(d / "scan.pdf"), "")                                   # unreadable: skipped, not a crash
            self.assertEqual(gather._title(Path("Health Science 1 - 3.02 Notes.pptx (2).pdf")), "Health Science 1 - 3.02 Notes")

    def test_the_real_list_and_words_are_never_in_git(self):
        ignore = (Path(__file__).resolve().parent.parent / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("hub/mystuff_list.json", ignore); self.assertIn("pi/ui/mystuff.json", ignore)


if __name__ == "__main__":
    unittest.main()
