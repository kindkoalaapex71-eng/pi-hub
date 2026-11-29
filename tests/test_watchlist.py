# Watchlist (pi/watchlist.py): link parsing and de-dup, find extraction, document splitting, the RSS feed, follow /
# dismiss / save, "To notes", search, and the brain call (local and online wording). Runs against a temp database
# and a fake HTTP session; any real network use fails the test.
# Run from pi-hub/:  hub\.venv\Scripts\python -W ignore -m unittest tests.test_watchlist -v

import asyncio
import json
import socket
import sqlite3
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pi"))

import assistant  # noqa: E402
import watchlist as wl  # noqa: E402

CID = "UC" + "a" * 22
CID2 = "UC" + "b" * 22


def feed_xml(cid=CID, title="Tool Time", vids=("AAAAAAAAAAA", "BBBBBBBBBBB")):
    entries = "".join(f"""
 <entry>
  <id>yt:video:{v}</id>
  <yt:videoId>{v}</yt:videoId>
  <yt:channelId>{cid}</yt:channelId>
  <title>Upload {v[:3]}</title>
  <link rel="alternate" href="https://www.youtube.com/watch?v={v}"/>
  <author><name>{title}</name><uri>https://www.youtube.com/channel/{cid}</uri></author>
  <published>2026-11-{20 - i:02d}T10:00:00+00:00</published>
 </entry>""" for i, v in enumerate(vids))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns:media="http://search.yahoo.com/mrss/" xmlns="http://www.w3.org/2005/Atom">
 <link rel="self" href="http://www.youtube.com/feeds/videos.xml?channel_id={cid}"/>
 <id>yt:channel:{cid[2:]}</id>
 <yt:channelId>{cid[2:]}</yt:channelId>
 <title>{title}</title>
 <link rel="alternate" href="https://www.youtube.com/channel/{cid}"/>
 <author><name>{title}</name><uri>https://www.youtube.com/channel/{cid}</uri></author>
{entries}
</feed>"""


class Resp:
    def __init__(self, status=200, text="", data=None):
        self.status, self._text, self._data = status, text, data

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def text(self):
        return self._text

    async def json(self, content_type=None):
        if isinstance(self._data, Exception):
            raise self._data
        return self._data


class FakeHTTP:
    """Stands in for app["http"]. routes: url-prefix -> Resp or Exception or callable(url). Unknown urls fail loudly."""

    def __init__(self, routes=None, offline=False):
        self.routes, self.offline, self.calls = dict(routes or {}), offline, []

    def get(self, url, **kw):
        self.calls.append(url)
        if self.offline:
            raise ConnectionError("no internet")
        for prefix, r in self.routes.items():
            if url.startswith(prefix):
                r = r(url) if callable(r) else r
                if isinstance(r, Exception):
                    raise r
                return r
        raise AssertionError(f"Unexpected fetch: {url}")

    def post(self, url, **kw):
        raise AssertionError(f"Unexpected post: {url}")


def oembed_route(titles):
    def answer(url):
        inner = parse_qs(urlsplit(url).query)["url"][0]
        v = wl.video_id(inner)
        if v not in titles:
            return Resp(404, data={})
        return Resp(200, data={"title": titles[v], "author_name": "Chan " + v[:2], "author_url": "https://www.youtube.com/@chan"})
    return answer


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
        wl.init(c)
    return db


def run(coro):
    return asyncio.run(coro)


def _no_network(*a, **k):
    raise AssertionError("A test tried to use the real network")


class Base(unittest.TestCase):
    def setUp(self):
        # Any real fetch needs a name lookup or an outbound connection; both fail the test. (socket.connect itself is
        # left alone: the asyncio loop on Windows uses it for its own loopback pipe.)
        for target in ("socket.create_connection", "socket.getaddrinfo", "asyncio.base_events.BaseEventLoop.create_connection",
                       "asyncio.base_events.BaseEventLoop.getaddrinfo"):
            p = mock.patch(target, _no_network)
            p.start()
            self.addCleanup(p.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = make_db(self.tmp.name)
        self.http = FakeHTTP({wl.OEMBED.split("?")[0]: oembed_route({"dQw4w9WgXcQ": "Ten tools I use", "abcdefghijk": "Another one"})})
        self.app = {"db": self.db, "cfg": {}, "http": self.http}
        wl._LOCK.clear()

    def sql(self, q, *a):
        with self.db() as c:
            return c.execute(q, a).fetchall()


class Links(Base):
    def test_video_ids_from_every_link_shape(self):
        for u in ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "https://youtube.com/watch?v=dQw4w9WgXcQ&t=42s",
                  "https://m.youtube.com/watch?feature=share&v=dQw4w9WgXcQ", "https://youtu.be/dQw4w9WgXcQ?si=xyz",
                  "youtu.be/dQw4w9WgXcQ", "https://www.youtube.com/shorts/dQw4w9WgXcQ", "https://www.youtube.com/embed/dQw4w9WgXcQ",
                  "https://www.youtube.com/live/dQw4w9WgXcQ?feature=x", "www.youtube.com/watch?v=dQw4w9WgXcQ"):
            self.assertEqual(wl.video_id(u), "dQw4w9WgXcQ", u)

    def test_not_videos(self):
        for u in ("https://www.youtube.com/@somebody", "https://www.youtube.com/watch?v=short", "https://vimeo.com/123456",
                  "https://notyoutube.com/watch?v=dQw4w9WgXcQ", "", "hello", "https://www.youtube.com/channel/" + CID):
            self.assertIsNone(wl.video_id(u), u)

    def test_save_fetches_title_and_dedupes_by_id(self):
        v, said = run(wl.save_link(self.app, "https://youtu.be/dQw4w9WgXcQ"))
        self.assertEqual((v["title"], v["channel"], v["fetched"]), ("Ten tools I use", "Chan dQ", True))
        self.assertEqual(said, "Saved.")
        v2, said2 = run(wl.save_link(self.app, "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10"))
        self.assertEqual(v2["id"], v["id"])
        self.assertIn("Already", said2)
        self.assertEqual(len(self.sql("SELECT * FROM watch_videos")), 1)

    def test_offline_still_saves_and_fills_in_later(self):
        self.app["http"] = FakeHTTP(offline=True)
        v, said = run(wl.save_link(self.app, "https://youtu.be/dQw4w9WgXcQ"))
        self.assertEqual(v["title"], "")
        self.assertFalse(v["fetched"])
        self.assertIn("fills in", said)
        self.app["http"] = self.http
        self.assertEqual(run(wl.fill_missing(self.app)), 1)
        self.assertEqual(self.sql("SELECT title FROM watch_videos")[0]["title"], "Ten tools I use")

    def test_bad_link_is_refused(self):
        with self.assertRaises(wl.WatchError):
            run(wl.save_link(self.app, "https://example.com/video"))
        self.assertEqual(self.http.calls, [])


class Finds(Base):
    NOTES = """He shows [markitdown](https://github.com/microsoft/markitdown) and also github.com/astral-sh/uv.git.
Docs at https://docs.astral.sh/uv/. (See https://example.com/page_(one)) and https://example.com/page_(one).
Repo again: https://github.com/microsoft/markitdown/tree/main/src, plus the video https://youtu.be/dQw4w9WgXcQ.
Not repos: https://github.com/features/actions and https://github.com/torvalds and www.ollama.com."""

    def test_extracts_repos_and_links(self):
        f = wl.finds_in(self.NOTES)
        repos = [x["label"] for x in f if x["kind"] == "repo"]
        links = [x["url"] for x in f if x["kind"] == "link"]
        self.assertEqual(repos, ["microsoft/markitdown", "astral-sh/uv"])
        self.assertIn("https://docs.astral.sh/uv/", links)
        self.assertIn("https://example.com/page_(one)", links)
        self.assertIn("https://github.com/features/actions", links)
        self.assertIn("https://github.com/torvalds", links)
        self.assertIn("https://www.ollama.com", links)
        self.assertFalse(any("youtu" in u for u in links))
        self.assertEqual(len(links), len(set(links)))

    def test_notes_save_keeps_marked_finds(self):
        v, _ = run(wl.save_link(self.app, "https://youtu.be/dQw4w9WgXcQ"))
        with self.db() as c:
            out = wl.save_notes(c, v["id"], "Try https://github.com/a/b and https://github.com/c/d")
            self.assertEqual(len(out["finds"]), 2)
            fid = [f for f in out["finds"] if f["label"] == "a/b"][0]["id"]
            wl.set_status(c, fid, "tried")
            out = wl.save_notes(c, v["id"], "Only text now")
            self.assertEqual([f["label"] for f in out["finds"]], ["a/b"])       # marked one stays, unmarked one goes
            with self.assertRaises(wl.WatchError):
                wl.set_status(c, fid, "maybe")

    def test_to_notes_writes_the_notes_table(self):
        v, _ = run(wl.save_link(self.app, "https://youtu.be/dQw4w9WgXcQ"))
        with self.db() as c:
            out = wl.save_notes(c, v["id"], "https://github.com/a/b")
            fid = out["finds"][0]["id"]
            wl.to_notes(c, fid, "Science Fair")
            with self.assertRaises(wl.WatchError):
                wl.to_notes(c, fid, "  ")
        n = self.sql("SELECT * FROM notes")[0]
        self.assertEqual((n["project"], n["kind"]), ("Science Fair", "link"))
        self.assertIn("https://github.com/a/b", n["text"])
        self.assertIn("Ten tools I use", n["text"])
        self.assertEqual(self.sql("SELECT name FROM projects")[0]["name"], "Science Fair")
        self.assertEqual(self.sql("SELECT noted FROM watch_finds")[0]["noted"], "Science Fair")


DOC = """Intro line before any heading, no video here.

# Coding agents
Watched https://www.youtube.com/watch?v=dQw4w9WgXcQ today.

It uses https://github.com/owner/agent-kit for the loop.

## Two in one
First one: https://youtu.be/abcdefghijk talks about https://github.com/x/fast

Second: https://www.youtube.com/shorts/ZZZZZZZZZZZ covers https://example.org/tool

## Just thoughts
Should try local models on the Pi. https://ollama.com

## Empty heading

# Coding agents again
More on https://youtu.be/dQw4w9WgXcQ here.
"""


class Documents(Base):
    def test_split(self):
        e = wl.split_document(DOC)
        kinds = [(x["kind"], x["vid"]) for x in e]
        self.assertEqual(kinds, [("notes", None), ("video", "dQw4w9WgXcQ"), ("video", "abcdefghijk"), ("video", "ZZZZZZZZZZZ"), ("notes", None)])
        first = e[1]
        self.assertEqual(first["title"], "Coding agents")
        self.assertIn("agent-kit", first["notes"])
        self.assertIn("More on", first["notes"])                     # the same video later on joins the same entry
        self.assertEqual([f["label"] for f in first["finds"]], ["owner/agent-kit"])
        self.assertEqual([f["label"] for f in e[2]["finds"]], ["x/fast"])
        self.assertEqual([f["url"] for f in e[3]["finds"]], ["https://example.org/tool"])
        self.assertEqual(e[4]["title"], "Just thoughts")
        self.assertEqual(e[0]["title"], "Intro line before any heading, no video here.")

    def test_preview_then_import(self):
        with self.db() as c:
            p = wl.preview_import(c, DOC)
        self.assertFalse(any(x["exists"] for x in p))
        self.assertEqual(self.sql("SELECT COUNT(*) AS n FROM watch_videos")[0]["n"], 0)     # preview saves nothing
        r = run(wl.do_import(self.app, DOC, skip=[0]))
        self.assertEqual(r["made"], 4)
        self.assertIn("1 title will fill in", r["said"])              # ZZZ... has no oEmbed answer in the fake
        titles = {x["vid"]: (x["title"], x["fetched"]) for x in self.sql("SELECT vid, title, fetched FROM watch_videos")}
        self.assertEqual(titles["dQw4w9WgXcQ"], ("Ten tools I use", 1))
        self.assertEqual(titles["ZZZZZZZZZZZ"][1], 0)
        self.assertEqual(len(self.sql("SELECT * FROM watch_finds")), 4)
        r2 = run(wl.do_import(self.app, DOC))                           # again: nothing doubles up
        self.assertEqual(r2["made"], 1)                                 # only the intro we skipped the first time
        self.assertEqual(self.sql("SELECT COUNT(*) AS n FROM watch_videos")[0]["n"], 5)

    def test_import_adds_to_existing_video(self):
        run(wl.save_link(self.app, "https://youtu.be/dQw4w9WgXcQ"))
        r = run(wl.do_import(self.app, "# x\nhttps://youtu.be/dQw4w9WgXcQ uses https://github.com/q/r"))
        self.assertEqual((r["made"], r["updated"]), (0, 1))
        self.assertIn("q/r", self.sql("SELECT notes FROM watch_videos")[0]["notes"])

    def test_empty_import(self):
        with self.assertRaises(wl.WatchError):
            run(wl.do_import(self.app, "   "))


class Channels(Base):
    def test_parse_feed(self):
        f = wl.parse_feed(feed_xml())
        self.assertEqual((f["channel_id"], f["title"]), (CID, "Tool Time"))
        self.assertEqual([e["vid"] for e in f["entries"]], ["AAAAAAAAAAA", "BBBBBBBBBBB"])
        self.assertEqual(f["entries"][0]["title"], "Upload AAA")
        for bad in ("", "<feed", "<!DOCTYPE x [<!ENTITY a 'b'>]><feed/>"):
            with self.assertRaises(wl.WatchError):
                wl.parse_feed(bad)

    def test_channel_links(self):
        self.assertEqual(wl.channel_from_link("https://www.youtube.com/channel/" + CID), ("id", CID))
        self.assertEqual(wl.channel_from_link(CID), ("id", CID))
        self.assertEqual(wl.channel_from_link("https://www.youtube.com/@ToolTime/videos"), ("page", "https://www.youtube.com/@ToolTime"))
        self.assertEqual(wl.channel_from_link("@ToolTime"), ("page", "https://www.youtube.com/@ToolTime"))
        for bad in ("https://example.com/@x", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"):
            with self.assertRaises(wl.WatchError):
                wl.channel_from_link(bad)
        page = f'<html>"channelId":"{CID2}" ... <link rel="canonical" href="https://www.youtube.com/channel/{CID}"></html>'
        self.assertEqual(wl.channel_id_in_page(page), CID)

    def test_follow_check_save_dismiss(self):
        vids = ["V%010d" % i for i in range(6)]
        feed = {"xml": feed_xml(vids=vids)}
        self.http.routes["https://www.youtube.com/@ToolTime"] = Resp(200, f'<link rel="canonical" href="https://www.youtube.com/channel/{CID}">')
        self.http.routes[wl.FEED.format(CID)] = lambda url: Resp(200, feed["xml"])
        r = run(wl.follow(self.app, "https://www.youtube.com/@ToolTime"))
        self.assertIn("Following Tool Time", r["said"])
        with self.db() as c:
            ov = wl.overview(c)
        self.assertEqual([u["vid"] for u in ov["uploads"]], vids[:wl.FIRST_LOOK_NEW])  # first look doesn't flood
        self.assertEqual(ov["videos"], [])                                                 # never saved on its own
        self.assertIn("already", run(wl.follow(self.app, "https://www.youtube.com/channel/" + CID))["said"])

        feed["xml"] = feed_xml(vids=["NEWNEWNEW01"] + vids)
        out = run(wl.check_channels(self.app))
        self.assertEqual((out["checked"], out["fresh"], out["problems"]), (1, 1, []))
        with self.db() as c:
            wl.save_upload(c, "NEWNEWNEW01")
            wl.dismiss_upload(c, vids[0])
            ov = wl.overview(c)
        self.assertEqual([u["vid"] for u in ov["uploads"]], vids[1:3])
        self.assertEqual([(v["vid"], v["title"], v["channel"], v["source"]) for v in ov["videos"]], [("NEWNEWNEW01", "Upload NEW", "Tool Time", "channel")])
        self.assertEqual(run(wl.check_channels(self.app))["fresh"], 0)                     # dismissed stays dismissed

        self.app["http"] = FakeHTTP(offline=True)
        out = run(wl.check_channels(self.app))
        self.assertEqual(len(out["problems"]), 1)
        self.assertIn("Couldn't reach YouTube", self.sql("SELECT last_error FROM watch_channels")[0]["last_error"])
        with self.db() as c:
            wl.unfollow(c, ov["channels"][0]["id"])
            self.assertEqual(wl.overview(c)["uploads"], [])

    def test_follow_offline_handle_says_so(self):
        self.app["http"] = FakeHTTP(offline=True)
        with self.assertRaises(wl.WatchError) as e:
            run(wl.follow(self.app, "@ToolTime"))
        self.assertIn("Couldn't look up", str(e.exception))
        self.assertEqual(self.sql("SELECT * FROM watch_channels"), [])

    def test_follow_by_id_offline_still_follows(self):
        self.app["http"] = FakeHTTP(offline=True)
        r = run(wl.follow(self.app, "https://www.youtube.com/channel/" + CID))
        self.assertIn("next check", r["said"])
        self.assertEqual(len(self.sql("SELECT * FROM watch_channels")), 1)


class Search(Base):
    def test_search_titles_notes_and_finds(self):
        v, _ = run(wl.save_link(self.app, "https://youtu.be/dQw4w9WgXcQ"))
        with self.db() as c:
            wl.save_notes(c, v["id"], "talks about https://github.com/microsoft/markitdown")
            self.assertEqual(len(wl.search(c, "ten tools")["videos"]), 1)
            self.assertEqual(len(wl.search(c, "Chan dQ")["videos"]), 1)
            s = wl.search(c, "markitdown")
            self.assertEqual((len(s["videos"]), len(s["finds"])), (1, 1))
            self.assertEqual(wl.search(c, "nothing like this"), {"videos": [], "finds": []})
            self.assertEqual(len(wl.finds_list(c, status="")), 1)


class FakeBrain:
    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.messages = reply, error, None

    async def __call__(self, app, cfg, messages, tools=None, timeout=240, max_tokens=1500, on_delta=None):
        self.messages = messages
        if self.error:
            raise assistant.AssistantError(self.error)
        return {"role": "assistant", "content": self.reply}, {}


class Brain(Base):
    def setUp(self):
        super().setUp()
        with self.db() as c:
            c.execute("INSERT INTO projects (name) VALUES ('TARS'), ('Traffic bot')")
        v, _ = run(wl.save_link(self.app, "https://youtu.be/dQw4w9WgXcQ"))
        self.rid = v["id"]

    def notes(self, text="Shows a voice pipeline with whisper.cpp and a small TTS."):
        with self.db() as c:
            wl.save_notes(c, self.rid, text)

    def test_needs_notes_first(self):
        fake = FakeBrain("{}")
        with mock.patch.object(assistant, "chat", fake), self.assertRaises(wl.WatchError) as e:
            run(wl.ask_help(self.app, self.rid))
        self.assertIn("Paste a summary", str(e.exception))
        self.assertIsNone(fake.messages)

    def test_local_brain_answers(self):
        self.notes()
        reply = "<think>hmm</think>```json\n" + json.dumps({"gist": "A voice pipeline on small hardware.", "matches": [
            {"idea": "Use whisper.cpp for TARS ears", "project": "tars"}, {"idea": "Something", "project": "Not a project"},
            {"idea": ""}] + [{"idea": f"idea {i}", "project": ""} for i in range(9)]}) + "\n```"
        fake = FakeBrain(reply)
        info = wl.brain_info({})
        self.assertTrue(info["local"])
        self.assertIn("stay here", info["line"])
        with mock.patch.object(assistant, "chat", fake):
            v = run(wl.ask_help(self.app, self.rid))
        self.assertEqual(v["help"]["gist"], "A voice pipeline on small hardware.")
        self.assertEqual(v["help"]["matches"][0], {"idea": "Use whisper.cpp for TARS ears", "project": "TARS"})
        self.assertEqual(v["help"]["matches"][1]["project"], "")
        self.assertEqual(len(v["help"]["matches"]), 5)
        sent = fake.messages[-1]["content"]
        self.assertIn("Ten tools I use", sent)
        self.assertIn("whisper.cpp", sent)
        self.assertIn("TARS, Traffic bot", sent)

    def test_online_brain_asks_first(self):
        self.notes()
        self.app["cfg"] = {"assistant_url": "https://api.example-ai.com/v1", "assistant_model": "acme/big-model"}
        info = wl.brain_info(self.app["cfg"])
        self.assertFalse(info["local"])
        self.assertIn("(online)", info["name"])
        self.assertIn("go to that company", info["line"])
        fake = FakeBrain(json.dumps({"gist": "ok gist", "matches": []}))
        with mock.patch.object(assistant, "chat", fake):
            with self.assertRaises(wl.WatchError) as e:
                run(wl.ask_help(self.app, self.rid))
            self.assertIn("online brain", str(e.exception))
            self.assertIsNone(fake.messages)                     # nothing sent without the go-ahead
            v = run(wl.ask_help(self.app, self.rid, ok_online=True))
        self.assertEqual(v["help"]["gist"], "ok gist")
        self.assertIn("online", v["help_brain"])

    def test_brain_down_keeps_everything_else(self):
        self.notes()
        with mock.patch.object(assistant, "chat", FakeBrain(error="The Pi's own brain isn't answering.")):
            with self.assertRaises(wl.BrainDown) as e:
                run(wl.ask_help(self.app, self.rid))
        self.assertIn("isn't answering", str(e.exception))
        self.assertIn("whisper", self.sql("SELECT notes FROM watch_videos")[0]["notes"])

    def test_unreadable_reply(self):
        self.notes()
        with mock.patch.object(assistant, "chat", FakeBrain("Sure! Here are some thoughts.")):
            with self.assertRaises(wl.WatchError):
                run(wl.ask_help(self.app, self.rid))


class Routes(Base):
    """The real aiohttp app with the fake session: the routes answer and errors come back as plain JSON."""

    def test_routes(self):
        from aiohttp import web

        app = web.Application()
        wl.setup(app, self.db)
        paths = sorted({r.resource.canonical for r in app.router.routes()})
        self.assertIn("/api/watchlist", paths)
        self.assertIn("/api/watchlist/videos/{id}/help", paths)
        self.assertIn("/api/watchlist/uploads/{vid}/dismiss", paths)

        fake_app = {"db": self.db, "cfg": {}, "http": self.http}

        async def go():
            class Req:
                def __init__(self, body=None, match=None, query=None):
                    self.app = fake_app
                    self._b, self.match_info, self.query = body, match or {}, query or {}
                    self.can_read_body = body is not None

                async def json(self):
                    return self._b
            h = wl._err(wl.api_save)
            r = await h(Req({"url": "nope"}))
            self.assertEqual(r.status, 400)
            self.assertIn("YouTube video link", json.loads(r.body)["error"])
            r = await h(Req({"url": "https://youtu.be/dQw4w9WgXcQ"}))
            self.assertEqual(r.status, 200)
            r = await wl._err(wl.api_get)(Req())
            d = json.loads(r.body)
            self.assertEqual(len(d["videos"]), 1)
            self.assertEqual(d["finds_total"], 0)
            r = await wl._err(wl.api_check)(Req({}))
            self.assertIn("don't follow", json.loads(r.body)["said"])
        run(go())


if __name__ == "__main__":
    unittest.main()
