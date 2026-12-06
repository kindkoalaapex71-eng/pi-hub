# Papers (DOI/arXiv/PubMed lookup, citations, retraction watch), the recycle bin, and Anki export.
# Run from pi-hub/:  hub\.venv\Scripts\python -m unittest tests.test_papers_trash -v

import json
import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pi"))

import papers  # noqa: E402
import study  # noqa: E402
import trash  # noqa: E402

WORK = {"id": "https://openalex.org/W2919115771", "doi": "https://doi.org/10.1038/nature14539", "title": "Deep learning",
        "publication_year": 2015, "cited_by_count": 50000, "is_retracted": False, "type": "article",
        "authorships": [{"author": {"display_name": "Yann LeCun"}}, {"author": {"display_name": "Yoshua Bengio"}}, {"author": {"display_name": "Geoffrey Hinton"}}],
        "primary_location": {"source": {"display_name": "Nature"}}, "open_access": {"oa_url": ""},
        "abstract_inverted_index": {"Deep": [0], "learning": [1], "allows": [2], "models.": [3]}}


def mem():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    return c


class PaperBits(unittest.TestCase):
    def test_every_way_of_naming_a_paper_becomes_one_lookup(self):
        self.assertEqual(papers.lookup_path("10.1038/nature14539"), ("work", "/works/doi:10.1038/nature14539"))
        self.assertEqual(papers.lookup_path("https://doi.org/10.1038/NATURE14539."), ("work", "/works/doi:10.1038/nature14539"))
        self.assertEqual(papers.lookup_path("PMID: 26017442"), ("work", "/works/pmid:26017442"))
        self.assertEqual(papers.lookup_path("https://pubmed.ncbi.nlm.nih.gov/26017442/"), ("work", "/works/pmid:26017442"))
        self.assertEqual(papers.lookup_path("https://arxiv.org/abs/1706.03762v7"), ("work", "/works/doi:10.48550/arxiv.1706.03762"))
        self.assertEqual(papers.lookup_path("1706.03762"), ("work", "/works/doi:10.48550/arxiv.1706.03762"))
        self.assertEqual(papers.lookup_path("Attention is all you need"), ("search", "Attention is all you need"))
        with self.assertRaises(papers.PaperError):
            papers.lookup_path("  ")

    def test_a_work_turns_into_a_paper_with_citations(self):
        p = papers.from_work(WORK)
        self.assertEqual((p["openalex"], p["doi"], p["venue"], p["abstract"]), ("W2919115771", "10.1038/nature14539", "Nature", "Deep learning allows models."))
        self.assertEqual(papers.apa(p), "LeCun, Y., Bengio, Y., & Hinton, G. (2015). Deep learning. *Nature*. https://doi.org/10.1038/nature14539")
        bib = papers.bibtex(p)
        self.assertTrue(bib.startswith("@article{lecun2015deep,"))
        self.assertIn("author = {Yann LeCun and Yoshua Bengio and Geoffrey Hinton}", bib)
        self.assertIn("RETRACTED", papers.source_text({**p, "retracted": True}))

    def test_saving_twice_keeps_one_and_retractions_alert_once(self):
        c = mem()
        c.execute("CREATE TABLE projects (name TEXT PRIMARY KEY)")
        papers.init(c)
        p = papers.from_work(WORK)
        pid, new = papers.save(c, "Research", p)
        self.assertTrue(new)
        self.assertEqual(papers.save(c, "Research", p), (pid, False))
        out = papers.row_out(c.execute("SELECT * FROM papers WHERE id = ?", (pid,)).fetchone())
        self.assertEqual(out["authors"][0], "Yann LeCun")
        a = papers.retraction_alert({**out, "project": "Research"})
        self.assertEqual(a["kind"], "paper-retracted")
        self.assertIn("Research", a["key"])


class Bin(unittest.TestCase):
    def setUp(self):
        self.c = mem()
        self.c.execute("CREATE TABLE projects (name TEXT PRIMARY KEY)")
        self.c.execute("CREATE TABLE tasks (id INTEGER PRIMARY KEY, title TEXT, col TEXT)")
        self.c.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, project TEXT, kind TEXT, text TEXT, created REAL)")
        trash.init(self.c)

    def test_every_delete_keeps_a_copy_that_restores_exactly(self):
        c = self.c
        c.execute("INSERT INTO tasks (id, title, col) VALUES (7, 'Finish lab report', 'next')")
        c.execute("INSERT INTO notes (project, kind, text, created) VALUES ('Chem', 'note', 'Molar mass of water is 18.02', 1.0)")
        c.execute("INSERT INTO projects VALUES ('Chem')")
        c.execute("DELETE FROM tasks WHERE id = 7")
        c.execute("DELETE FROM notes")
        c.execute("DELETE FROM projects WHERE name = 'Chem'")
        items = trash.listing(c)
        self.assertEqual([(i["kind"], i["label"], i["project"]) for i in items],
                         [("Project", "Chem", "Chem"), ("Note", "Molar mass of water is 18.02", "Chem"), ("Task", "Finish lab report", "")])
        for i in items:
            trash.restore(c, i["id"])
        self.assertEqual(tuple(c.execute("SELECT id, title, col FROM tasks").fetchone()), (7, "Finish lab report", "next"))
        self.assertEqual(c.execute("SELECT text FROM notes").fetchone()[0], "Molar mass of water is 18.02")
        self.assertEqual(c.execute("SELECT name FROM projects").fetchone()[0], "Chem")
        self.assertEqual(trash.listing(c), [])

    def test_a_reused_id_comes_back_as_a_new_row_and_old_copies_get_pruned(self):
        c = self.c
        c.execute("INSERT INTO tasks (id, title) VALUES (1, 'old')")
        c.execute("DELETE FROM tasks WHERE id = 1")
        c.execute("INSERT INTO tasks (id, title) VALUES (1, 'new one took the id')")
        trash.restore(c, trash.listing(c)[0]["id"])
        self.assertEqual(sorted(r[0] for r in c.execute("SELECT title FROM tasks")), ["new one took the id", "old"])
        with self.assertRaises(LookupError):
            trash.restore(c, 999)
        old = trash.KEEP
        trash.KEEP = 2
        try:
            for i in range(5):
                c.execute("INSERT INTO tasks (title) VALUES (?)", (f"t{i}",))
            c.execute("DELETE FROM tasks")
            trash.prune(c)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM trash").fetchone()[0], 2)
        finally:
            trash.KEEP = old

    def test_a_table_that_gains_a_column_is_copied_whole_after_restart(self):
        c = self.c
        c.execute("ALTER TABLE tasks ADD COLUMN due REAL")
        trash.init(c)
        c.execute("INSERT INTO tasks (title, due) VALUES ('x', 99.5)")
        c.execute("DELETE FROM tasks")
        self.assertEqual(json.loads(c.execute("SELECT row FROM trash").fetchone()[0])["due"], 99.5)


class Anki(unittest.TestCase):
    def test_cards_and_quizzes_become_tab_separated_lines(self):
        cards = {"kind": "cards", "project": "AP Chem!", "content": [{"q": "Avogadro's\tnumber", "a": "6.022 x 10^23\nper mol"}, {"q": ""}]}
        self.assertEqual(study.anki_text(cards), "#separator:tab\n#html:false\n#tags column:3\nAvogadro's number\t6.022 x 10^23 per mol\tAP_Chem\n")
        quiz = {"kind": "quiz", "project": "Bio", "content": [{"q": "Powerhouse?", "choices": ["Nucleus", "Mitochondria"], "answer": 1}]}
        self.assertTrue(study.anki_text(quiz).endswith("Powerhouse? | Nucleus / Mitochondria\tMitochondria\tBio\n"))
        with self.assertRaises(study.StudyError):
            study.anki_text({"kind": "guide", "content": []})
        with self.assertRaises(study.StudyError):
            study.anki_text({"kind": "cards", "content": []})


if __name__ == "__main__":
    unittest.main()
