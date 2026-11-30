# Resource Vault paste importer (pi/vault_import.py): links pulled out of a pasted video summary with their context,
# tracking bits taken off and duplicates merged, GitHub repos found, kinds tagged, the paste kept as a notebook page,
# importing twice adds nothing, and the route and command line work. The fixture is a short excerpt of a real paste.
# Pure parsing: no network. Run from pi-hub/:  hub\.venv\Scripts\python -W ignore -m unittest tests.test_vault_import -v

import io
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

os.environ["HUB_TOKEN"] = "test-token"
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "hub"))
sys.path.insert(0, str(ROOT / "pi"))

from aiohttp import ClientSession  # noqa: E402
from aiohttp.test_utils import TestServer  # noqa: E402

import app as pi  # noqa: E402
import vault  # noqa: E402
import vault_import as vi  # noqa: E402

EXCERPT = (ROOT / "tests" / "fixtures" / "vault_paste_excerpt.md").read_text(encoding="utf-8")

MESSY = """## Tools I liked
* **Sign You Doc:** open-source DocuSign alternative, repo at https://github.com/someone/sign-you-doc/blob/main/README.md?utm_source=yt
* Same repo again: [github.com/someone/sign-you-doc](https://github.com/someone/sign-you-doc.git)
* Video: https://youtu.be/9oPorHRKsoY?si=abc123 and later [02:26](https://www.youtube.com/watch?v=9oPorHRKsoY&t=146)
* **Qwen 3.5** weights: https://huggingface.co/Qwen/Qwen3.5-4B
* Setup guide: https://docs.example.dev/install/?utm_medium=email&lang=en&fbclid=XYZ
* Paper: https://arxiv.org/abs/2601.00001
* An article (https://blog.example.com/why-local-ai/).
"""


def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    vault.init(c)
    return c


class Parsing(unittest.TestCase):
    def test_excerpt_links_carry_their_heading_and_description(self):
        links = {x["url"]: x for x in vi.extract(EXCERPT, "Video summaries", "2026-11-29")}
        fish = links["https://fish.audio/"]
        self.assertEqual(fish["title"], "Fish Audio (TTS, Speech-to-Text & HAL 9000 Voice)")
        self.assertIn("Section: Links & Resources Mentioned", fish["note"])
        self.assertIn("From: Video summaries (2026-11-29)", fish["note"])
        self.assertEqual(links["https://fish.audio/m/314f04a45242495b9a0768f4f7d5e71a"]["kind"], "model")
        self.assertEqual(links["https://fish.audio/m/314f04a45242495b9a0768f4f7d5e71a"]["title"], "HAL 9000 Voice Model")
        repo = links["https://github.com/storytold/photocraft"]
        self.assertEqual((repo["kind"], repo["repo"]), ("github", "storytold/photocraft"))
        self.assertTrue(repo["title"].startswith("storytold/photocraft · "))           # "Links:" says nothing; the heading does
        self.assertIn("PhotoCraft", repo["title"])
        self.assertEqual(repo["tags"], ["github", "repo", "Video summaries", "2026-11-29", "import"])

    def test_escaped_links_and_timestamp_links_become_one_video(self):
        links = {x["url"]: x for x in vi.extract(EXCERPT)}
        self.assertIn("https://www.youtube.com/watch?v=qFAbevIeJN0", links)             # was written http\://www\.youtube.com
        self.assertEqual(links["https://www.youtube.com/watch?v=qFAbevIeJN0"]["title"], "Google Just Killed the Chatbot Reply (A2UI)")
        video = links["https://www.youtube.com/watch?v=9oPorHRKsoY"]                     # the episode link plus two timestamp links
        self.assertEqual(sum(1 for u in links if "9oPorHRKsoY" in u), 1)
        self.assertEqual(video["title"], "The Next New Thing")
        self.assertIn("[00:29]", video["note"]); self.assertIn("DocuSign", video["note"]); self.assertIn("Last Book", video["note"])

    def test_tracking_bits_come_off_and_duplicates_merge(self):
        links = vi.extract(MESSY)
        urls = [x["url"] for x in links]
        self.assertEqual(len(urls), len(set(urls)))
        self.assertEqual(urls.count("https://github.com/someone/sign-you-doc"), 1)       # blob link, .git link, utm: one repo
        repo = next(x for x in links if x["kind"] == "github")
        self.assertIn("Also linked: https://github.com/someone/sign-you-doc/blob/main/README.md", repo["note"])
        self.assertEqual(urls.count("https://www.youtube.com/watch?v=9oPorHRKsoY"), 1)   # youtu.be?si= and watch&t= are one video
        self.assertIn("https://docs.example.dev/install/?lang=en", urls)                  # utm_* and fbclid gone, lang kept
        kinds = {x["url"]: x["kind"] for x in links}
        self.assertEqual(kinds["https://huggingface.co/Qwen/Qwen3.5-4B"], "model")
        self.assertEqual(kinds["https://docs.example.dev/install/?lang=en"], "docs")
        self.assertEqual(kinds["https://arxiv.org/abs/2601.00001"], "paper")
        self.assertEqual(kinds["https://blog.example.com/why-local-ai/"], "article")       # the closing ")." isn't part of it

    def test_url_key_ignores_scheme_www_slash_and_query_order(self):
        self.assertEqual(vi.url_key("https://www.a.com/x/?b=2&a=1"), vi.url_key("http://a.com/x?a=1&b=2"))
        self.assertNotEqual(vi.url_key("https://a.com/x"), vi.url_key("https://a.com/y"))
        self.assertIsNone(vi.clean_url("ftp://a.com/file"))
        self.assertIsNone(vi.clean_url("https://localhost:8080/"))


class Saving(unittest.TestCase):
    def test_import_saves_links_and_one_page_and_the_second_time_adds_nothing(self):
        c = conn()
        first = vi.run(c, EXCERPT, "Video summaries", "Research", "2026-11-29")
        self.assertGreater(first["added"], 5)
        self.assertEqual(first["skipped"], 0); self.assertTrue(first["page_new"])
        rows = vault.list_links(c, project="Research")
        self.assertEqual(len(rows), first["added"])
        hit = vault.list_links(c, "DocuSign")                                            # "what was that open-source DocuSign thing"
        self.assertEqual([r["url"] for r in hit], ["https://www.youtube.com/watch?v=9oPorHRKsoY"])
        page = c.execute("SELECT * FROM notebook_pages").fetchone()
        self.assertEqual(page["title"], "Source: Video summaries (2026-11-29)")
        self.assertIn("Kevin Rose", page["content"]); self.assertEqual(page["project"], "Research")
        again = vi.run(c, EXCERPT, "Video summaries", "Research", "2026-11-30")
        self.assertEqual((again["added"], again["skipped"], again["page_new"]), (0, first["total"], False))
        self.assertEqual(again["page_id"], first["page_id"])
        self.assertEqual(c.execute("SELECT COUNT(*) FROM vault_links").fetchone()[0], first["added"])
        self.assertEqual(c.execute("SELECT COUNT(*) FROM notebook_pages").fetchone()[0], 1)

    def test_links_already_saved_by_hand_are_skipped_even_written_differently(self):
        c = conn()
        vault.add_link(c, {"url": "http://www.tailscale.com", "title": "Mine", "note": "saved by hand"})
        out = vi.run(c, EXCERPT, "x")
        self.assertEqual(out["skipped"], 1)
        self.assertFalse(next(x for x in out["links"] if "tailscale" in x["url"])["new"])
        self.assertEqual(c.execute("SELECT note FROM vault_links WHERE url LIKE '%tailscale%'").fetchone()[0], "saved by hand")

    def test_preview_saves_nothing_and_bad_input_is_refused(self):
        c = conn()
        out = vi.run(c, EXCERPT, dry_run=True)
        self.assertGreater(out["added"], 0); self.assertIsNone(out["page_id"])
        self.assertEqual(c.execute("SELECT COUNT(*) FROM vault_links").fetchone()[0], 0)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM notebook_pages").fetchone()[0], 0)
        with self.assertRaises(vault.VaultError): vi.run(c, "   ")
        with self.assertRaises(vault.VaultError): vi.run(c, "x" * (vi.MAX_TEXT + 1))
        with self.assertRaises(vault.VaultError): vi.run(c, EXCERPT, date="29/11/2026")
        self.assertEqual(vi.run(c, EXCERPT, dry_run=True)["source"], "Links & Resources Mentioned")   # first heading by default

    def test_command_line_imports_into_the_given_database(self):
        with tempfile.TemporaryDirectory() as d:
            db, md = Path(d) / "memory.db", Path(d) / "paste.md"
            md.write_text(EXCERPT, encoding="utf-8")
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertEqual(vi.main([str(md), "--source", "CLI test", "--db", str(db), "--date", "2026-11-29"]), 0)
            self.assertIn("Added", buf.getvalue())
            c = sqlite3.connect(db)
            n = c.execute("SELECT COUNT(*) FROM vault_links").fetchone()[0]
            c.close()
            with redirect_stdout(io.StringIO()):
                self.assertEqual(vi.main([str(md), "--source", "CLI test", "--db", str(db)]), 0)
            c = sqlite3.connect(db)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM vault_links").fetchone()[0], n)
            c.close()


class Route(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(); t = Path(self.tmp.name)
        pi.DB_FILE, pi.CONFIG_FILE = t / "memory.db", t / "config.json"
        pi.CFG.update(hub_url="http://127.0.0.1:9", hub_token="test-token", llm_url="http://127.0.0.1:9", brain_dir=str(t / "brain"),
                      backup_dir=str(t / "backups"), warm_up=False, worker_idle=0.05, connector_tick=3600, pi_token="")
        self.server = TestServer(pi.make_app()); await self.server.start_server()
        self.base = str(self.server.make_url("")).rstrip("/")
        self.http = ClientSession()

    async def asyncTearDown(self):
        await self.http.close(); await self.server.close(); self.tmp.cleanup()

    async def post(self, path, body, headers=None):
        async with self.http.post(self.base + path, json=body, headers=headers or {}) as r:
            return r.status, await r.json()

    async def test_import_route_then_search_finds_links_and_the_page(self):
        st, out = await self.post("/api/vault/import", {"text": EXCERPT, "source": "Route test", "dry_run": True})
        self.assertEqual(st, 200); self.assertTrue(out["dry_run"])
        st, out = await self.post("/api/vault/import", {"text": EXCERPT, "source": "Route test"})
        self.assertEqual(st, 200); self.assertGreater(out["added"], 0)
        async with self.http.get(self.base + "/api/vault/links?q=Route%20test") as r:
            self.assertEqual(len((await r.json())["links"]), out["added"])
        async with self.http.get(self.base + "/api/notebook/pages?q=Kevin%20Rose") as r:
            self.assertEqual([p["title"] for p in (await r.json())["pages"]], [f"Source: Route test ({out['date']})"])
        st, again = await self.post("/api/vault/import", {"text": EXCERPT, "source": "Route test"})
        self.assertEqual((st, again["added"]), (200, 0))
        st, bad = await self.post("/api/vault/import", {"text": ""})
        self.assertGreaterEqual(st, 400); self.assertIn("Paste", bad["error"])

    async def test_remote_callers_still_need_the_pi_token(self):
        st, _ = await self.post("/api/vault/import", {"text": EXCERPT}, headers={"X-Forwarded-For": "100.64.0.9"})
        self.assertEqual(st, 403)                                                         # no pi_token set: remote access is off
        pi.CFG["pi_token"] = "secret"
        try:
            st, _ = await self.post("/api/vault/import", {"text": EXCERPT}, headers={"X-Forwarded-For": "100.64.0.9"})
            self.assertEqual(st, 401)
        finally:
            pi.CFG["pi_token"] = ""


if __name__ == "__main__":
    unittest.main()
