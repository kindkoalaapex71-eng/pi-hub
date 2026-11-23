# Local brain + connectors tests. A fake llama-server (OpenAI-style API with tool
# calls), a fake feed, calendar and Telegram all run on one local test server.

import asyncio
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

os.environ["HUB_TOKEN"] = "test-token"
os.environ["HUB_WATCH_INTERVAL"] = "0.05"
os.environ["HUB_WATCH_TIMEOUT"] = "3"
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "hub"))
sys.path.insert(0, str(ROOT / "pi"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from aiohttp import ClientSession, web  # noqa: E402
from aiohttp.test_utils import TestServer  # noqa: E402

import app as pi  # noqa: E402
import connectors  # noqa: E402
import hub  # noqa: E402
from test_hub import FakeProfile  # noqa: E402

FEED = """<?xml version="1.0"?><rss version="2.0"><channel><title>J</title>""" + "".join(
    f"<item><title>Paper {i}</title><link>https://x/{i}</link><guid>g{i}</guid><description>&lt;p&gt;About {i}&lt;/p&gt;</description></item>"
    for i in range(8)) + "</channel></rss>"


def ics(now):
    d = now.strftime("%Y%m%d")
    return ("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART;VALUE=DATE:" + d + "\r\nSUMMARY:Science fair\\, day 1\r\nEND:VEVENT\r\n"
            "BEGIN:VEVENT\r\nDTSTART:" + d + "T235900\r\nSUMMARY:Late call\r\nEND:VEVENT\r\n"
            "BEGIN:VEVENT\r\nDTSTART:20200101T100000\r\nSUMMARY:Old\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")


class Fakes:
    """llama-server + feed + calendar + Telegram, all in one aiohttp app."""

    def __init__(self):
        self.replies = []        # scripted chat-completion messages, used in order
        self.requests = []       # what the Pi sent to the model
        self.updates = []        # Telegram updates waiting
        self.sent = []           # Telegram messages the bot sent
        self.page = "<html><title>Bio 101</title><script>var t=1</script><h2>Assignments</h2><p>Lab 1 due Monday</p><footer>(c) 2026</footer></html>"
        self.api_items = [{"id": i, "title": f"Result {i}"} for i in range(8)]

    def app(self):
        a = web.Application()
        a.router.add_get("/health", lambda r: web.json_response({"status": "ok"}))
        a.router.add_post("/v1/chat/completions", self.chat)
        a.router.add_get("/feed.xml", lambda r: web.Response(text=FEED, content_type="application/rss+xml"))
        a.router.add_get("/cal.ics", lambda r: web.Response(text=ics(datetime.now()), content_type="text/calendar"))
        a.router.add_get("/page.html", lambda r: web.Response(text=self.page, content_type="text/html"))
        a.router.add_get("/blog.html", lambda r: web.Response(
            text='<html><head><title>Lab blog</title><link rel="alternate" type="application/rss+xml" href="/feed.xml"></head><body>hi</body></html>',
            content_type="text/html"))
        a.router.add_get("/api.json", lambda r: web.json_response({"data": {"results": self.api_items}}))
        a.router.add_post("/botGOOD/{method}", self.tg)
        a.router.add_post("/botBAD/{method}", lambda r: web.json_response({"ok": False, "error_code": 401}))
        return a

    async def chat(self, request):
        body = await request.json()
        self.requests.append(body)
        msg = self.replies.pop(0) if self.replies else {"role": "assistant", "content": "ok"}
        return web.json_response({"choices": [{"message": msg}]})

    async def tg(self, request):
        m = request.match_info["method"]
        body = await request.json() if request.can_read_body else {}
        if m == "getMe":
            return web.json_response({"ok": True, "result": {"username": "hari_brain_bot"}})
        if m == "getUpdates":
            ups = [u for u in self.updates if u["update_id"] >= body.get("offset", 0)]
            return web.json_response({"ok": True, "result": ups})
        if m == "sendMessage":
            self.sent.append(body)
            return web.json_response({"ok": True, "result": {}})
        return web.json_response({"ok": False, "description": "?"})


def call(name, args, cid="c1"):
    return {"role": "assistant", "content": "", "tool_calls": [{"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


class Base(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        pi.DB_FILE = Path(self.tmp.name) / "memory.db"
        pi.CONFIG_FILE = Path(self.tmp.name) / "config.json"
        hub.LOG_FILE = Path(self.tmp.name) / "relays.jsonl"
        hub.profiles.clear(); hub.pending.clear(); hub.watches.clear(); hub.waiting.clear()
        self.fakes = Fakes()
        self.fake_server = TestServer(self.fakes.app()); await self.fake_server.start_server()
        self.fake = str(self.fake_server.make_url("")).rstrip("/")
        self.hub_server = TestServer(hub.make_app()); await self.hub_server.start_server()
        hub_base = str(self.hub_server.make_url("")).rstrip("/")
        pi.CFG.update(hub_url=hub_base, hub_token="test-token", llm_url=self.fake, brain_dir=str(Path(self.tmp.name) / "brain"), backup_dir=str(Path(self.tmp.name) / "backups"), warm_up=False,
                      worker_idle=30, connector_tick=3600, pi_token="", groq_api_key="")
        self.pi_server = TestServer(pi.make_app()); await self.pi_server.start_server()
        self.base = str(self.pi_server.make_url("")).rstrip("/")
        self.http = ClientSession()
        self.a = FakeProfile("main", {"gemini": {"replies": ["Gemini findings"], "busy": False}})
        self.b = FakeProfile("work", {"claude": {"replies": ["old"], "busy": False}})
        await self.a.connect(self.http, hub_base); await self.b.connect(self.http, hub_base)
        while len(hub.profiles) < 2 or not all(p["tabs"] for p in hub.profiles.values()):
            await asyncio.sleep(0.02)

    async def asyncTearDown(self):
        for p in (self.a, self.b):
            await p.ws.close()
        await self.http.close()
        await self.pi_server.close(); await self.hub_server.close(); await self.fake_server.close()
        self.tmp.cleanup()

    async def call(self, method, path, body=None, raw=None):
        async with self.http.request(method, self.base + path, json=body, data=raw) as r:
            return r.status, await r.json(content_type=None)


class LocalBrainTests(Base):
    async def test_status_sees_the_local_model(self):
        _, s = await self.call("GET", "/api/status")
        self.assertTrue(s["brain"])

    async def test_json_answers_in_code_fences_are_understood(self):
        import brain
        self.assertEqual(brain.parse_json('Sure!\n```json\n{"a": 1}\n```'), {"a": 1})
        self.assertIsNone(brain.parse_json("no json here"))

    async def test_clear_commands_skip_the_model(self):
        _, out = await self.call("POST", "/api/command", {"text": "remember to buy servos"})
        self.assertEqual((out["action"], out["source"]), ("note", "rules"))
        _, out = await self.call("POST", "/api/command", {"text": "send gemini to claude"})
        self.assertEqual((out["action"], out["to"]), ("relay", ["work/claude"]))
        self.assertEqual(self.fakes.requests, [])

    def test_several_steps_spotted(self):
        self.assertTrue(pi.several_steps("save that idea and get claude to audit it"))
        self.assertTrue(pi.several_steps("make a project, then file my inbox"))
        self.assertFalse(pi.several_steps("send gemini to claude and perplexity"))
        self.assertFalse(pi.several_steps("note: salt and pepper"))

    def test_quick_audit_rule(self):
        tabs = ["main/gemini", "work/claude", "work/perplexity"]
        out = pi.rule_based("get claude to audit what gemini said", tabs)
        self.assertEqual((out["from"], out["to"]), ("main/gemini", ["work/claude"]))
        self.assertTrue(out["prefix"].startswith("Audit"))
        out = pi.rule_based("have claude and perplexity fact-check gemini", tabs)
        self.assertEqual(out["to"], ["work/claude", "work/perplexity"])
        self.assertEqual(pi.rule_based("remember to order PLA", tabs)["text"], "order PLA")

    def test_lists_sent_as_text_are_understood(self):
        self.assertEqual(pi.as_list("['work/claude', 'main/gemini']"), ["work/claude", "main/gemini"])
        self.assertEqual(pi.as_list("claude and perplexity"), ["claude", "perplexity"])
        self.assertEqual(pi.as_list(["x"]), ["x"])

    async def test_question_with_model_down_falls_back_to_note_search(self):
        pi.CFG["llm_url"] = "http://127.0.0.1:9"
        _, out = await self.call("POST", "/api/command", {"text": "what did gemini say about sleep"})
        self.assertEqual(out["action"], "ask")

    async def test_assistant_uses_tools_and_only_prepares_relays(self):
        self.fakes.replies += [
            call("save_note", {"text": "Try 6V for the servo", "project": "TARS"}),
            call("prepare_relay", {"source": "gemini", "to": "['claude']", "instruction": "Audit this."}, "c2"),
            call("prepare_relay", {"source": "claude", "to": ["gemini"]}, "c3"),   # over-eager extra send: never reached
        ]
        _, out = await self.call("POST", "/api/command", {"text": "save that servo idea and get claude to audit gemini", "project": "TARS"})
        self.assertEqual(out["action"], "agent")
        self.assertEqual(out["actions"], ["save_note", "prepare_relay"])
        self.assertEqual(out["reply"], "Done: saved a note in TARS; got a send ready for you to check below. Tap Send if it looks right.")
        self.assertEqual(self.fakes.requests[0]["tools"][0]["function"]["name"], "search_memory")
        self.assertEqual(len(self.fakes.requests), 2)  # stopped as soon as a send was prepared
        _, notes = await self.call("GET", "/api/notes?project=TARS")
        self.assertIn("Try 6V", notes["notes"][0]["text"])
        _, st = await self.call("GET", "/api/hub/state")
        self.assertEqual([p["to"] for p in st["pending"]], [["work/claude"]])
        self.assertEqual(self.b.sent, [])  # nothing sent until you tap Send

    async def test_assistant_tool_errors_go_back_to_the_model(self):
        self.fakes.replies += [call("prepare_relay", {"source": "chatgpt", "to": ["claude"]}),
                               {"role": "assistant", "content": "There's no ChatGPT tab open."}]
        _, out = await self.call("POST", "/api/agent", {"text": "send chatgpt to claude"})
        self.assertEqual(out["actions"], ["prepare_relay (failed)"])
        tool_msg = [m for m in self.fakes.requests[-1]["messages"] if m["role"] == "tool"][0]
        self.assertIn("not an open chat", tool_msg["content"])

    async def test_model_down_gives_a_plain_answer(self):
        pi.CFG["llm_url"] = "http://127.0.0.1:9"
        st, out = await self.call("POST", "/api/agent", {"text": "hello"})
        self.assertEqual(st, 502)
        self.assertIn("isn't answering", out["error"])


class ConnectorTests(Base):
    async def test_page_lists_types_and_hides_secrets(self):
        st, out = await self.call("POST", "/api/connectors", {"type": "telegram", "config": {"bot_token": "GOOD"}})
        self.assertEqual(st, 200, out)
        _, lst = await self.call("GET", "/api/connectors")
        self.assertEqual({t["type"] for t in lst["types"]}, {"gmail", "rss", "calendar", "webhook", "telegram", "page", "json"})
        self.assertEqual(lst["connectors"][0]["config"], {"bot_token": ""})
        self.assertEqual(lst["connectors"][0]["secrets_set"], ["bot_token"])
        async with self.http.get(self.base + "/connectors") as r:
            self.assertIn("Paste anything", await r.text())
        async with self.http.get(self.base + "/classic") as r:
            self.assertIn("data-enter=\"research\"", await r.text())  # the classic screen with the three worlds

    async def test_missing_field_refused(self):
        st, out = await self.call("POST", "/api/connectors", {"type": "rss", "config": {}})
        self.assertEqual(st, 400)
        self.assertIn("Feed address", out["error"])

    async def test_webhook_drops_text_into_the_inbox(self):
        _, out = await self.call("POST", "/api/connectors", {"type": "webhook"})
        path = out["connector"]["path"]
        st, r = await self.call("POST", path, raw="Idea: test the gripper\nmore detail")
        self.assertEqual((st, r["ok"]), (200, True))
        st, _ = await self.call("POST", "/in/wrong-key", raw="x")
        self.assertEqual(st, 404)
        _, inbox = await self.call("GET", "/api/inbox")
        self.assertEqual(inbox["items"][0]["title"], "Idea: test the gripper")

    async def test_feed_first_check_brings_five(self):
        st, out = await self.call("POST", "/api/connectors", {"type": "rss", "config": {"url": self.fake + "/feed.xml"}})
        self.assertIn("8 posts", out["message"])
        await self.call("POST", "/api/inbox/gmail", {})   # "check connectors now"
        await self.call("POST", "/api/inbox/gmail", {})   # again: no duplicates
        _, inbox = await self.call("GET", "/api/inbox?reading=1")         # feed posts live in Reading
        self.assertEqual(len(inbox["items"]), 5)
        self.assertIn("About", inbox["items"][0]["text"])

    async def test_bad_feed_is_explained(self):
        _, out = await self.call("POST", "/api/connectors", {"type": "rss", "config": {"url": self.fake + "/health"}})
        self.assertIn("test failed", out["message"])
        _, lst = await self.call("GET", "/api/connectors")
        self.assertTrue(lst["connectors"][0]["last_error"])

    async def test_calendar_events_reach_the_morning_card(self):
        await self.call("POST", "/api/connectors", {"type": "calendar", "config": {"ics_url": self.fake + "/cal.ics"}})
        await self.call("POST", "/api/inbox/gmail", {})
        _, m = await self.call("GET", "/api/morning?since=0")
        self.assertEqual([e["summary"] for e in m["events"]], ["Science fair, day 1", "Late call"])

    async def test_telegram_only_talks_to_the_approved_chat(self):
        _, out = await self.call("POST", "/api/connectors", {"type": "telegram", "config": {"bot_token": "GOOD"}})
        cid = out["id"]
        with pi.db() as c:  # point the bot at the fake Telegram
            cfg = json.loads(c.execute("SELECT config FROM connectors WHERE id=?", (cid,)).fetchone()[0])
            c.execute("UPDATE connectors SET config=? WHERE id=?", (json.dumps({**cfg, "api": self.fake}), cid))
        self.fakes.updates.append({"update_id": 1, "message": {"message_id": 1, "chat": {"id": 42, "first_name": "Hari"}, "text": "hi"}})
        await self.call("POST", "/api/inbox/gmail", {})
        _, lst = await self.call("GET", "/api/connectors")
        self.assertEqual(lst["connectors"][0]["waiting_chat"]["name"], "Hari")
        self.assertEqual(self.fakes.sent, [])           # nothing sent before you approve
        await self.call("POST", f"/api/connectors/{cid}/approve", {})
        self.fakes.updates += [
            {"update_id": 2, "message": {"message_id": 2, "chat": {"id": 42}, "text": "buy more PLA"}},
            {"update_id": 3, "message": {"message_id": 3, "chat": {"id": 999}, "text": "spam from a stranger"}},
        ]
        await self.call("POST", "/api/inbox/gmail", {})
        _, inbox = await self.call("GET", "/api/inbox")
        self.assertEqual([i["text"] for i in inbox["items"]], ["buy more PLA"])
        self.assertEqual([(m["chat_id"], m["text"]) for m in self.fakes.sent], [(42, "Saved to your inbox ✅")])

    async def test_bad_bot_token_explained(self):
        _, out = await self.call("POST", "/api/connectors", {"type": "telegram", "config": {"bot_token": "BAD"}})
        self.assertIn("test failed", out["message"])


class SettingsTests(Base):
    async def test_secrets_hidden_and_kept_when_blank(self):
        await self.call("POST", "/api/settings", {"groq_api_key": "gsk_secret", "hub_url": "http://pc:8794", "nope": "x"})
        _, s = await self.call("GET", "/api/settings")
        groq = next(x for x in s["settings"] if x["key"] == "groq_api_key")
        self.assertEqual((groq["value"], groq["set"]), ("", True))
        await self.call("POST", "/api/settings", {"groq_api_key": "", "llm_vision": True})
        saved = json.loads(pi.CONFIG_FILE.read_text())
        self.assertEqual((saved["groq_api_key"], saved["llm_vision"]), ("gsk_secret", True))
        self.assertNotIn("nope", saved)

    async def test_local_brain_test_button(self):
        self.fakes.replies.append({"role": "assistant", "content": "Ready"})
        st, out = await self.call("POST", "/api/settings/test", {"group": "Local brain"})
        self.assertEqual(st, 200)
        self.assertIn("Ready", out["message"])


class IcsUnit(unittest.TestCase):
    def test_folded_lines_and_utc(self):
        now = datetime(2026, 11, 11, 9, 0)
        text = ("BEGIN:VCALENDAR\nBEGIN:VEVENT\nDTSTART:20261111T150000Z\nSUMMARY:Long\n  title\nEND:VEVENT\n"
                "BEGIN:VEVENT\nDTSTART;TZID=America/New_York:20261113T100000\nSUMMARY:Too far\nEND:VEVENT\nEND:VCALENDAR")
        ev = connectors.parse_ics(text, now=now)
        self.assertEqual([e["summary"] for e in ev], ["Long title"])


if __name__ == "__main__":
    unittest.main()


class Pi5Tests(Base):
    async def test_backup_now_keeps_the_last_seven(self):
        await self.call("POST", "/api/notes", {"project": "TARS", "text": "keep me"})
        for _ in range(9):
            st, out = await self.call("POST", "/api/backup", {})
            self.assertEqual(st, 200)
            await asyncio.sleep(1.01)  # backups are named by the second
        files = sorted((Path(self.tmp.name) / "backups").glob("memory-*.db"))
        self.assertEqual(len(files), 7)
        import sqlite3
        c = sqlite3.connect(files[-1])
        self.assertEqual(c.execute("SELECT text FROM notes").fetchone()[0], "keep me")
        c.close()

    async def test_fixed_part_of_the_prompt_never_changes(self):
        self.fakes.replies += [{"role": "assistant", "content": "a"}, {"role": "assistant", "content": "b"}]
        await self.call("POST", "/api/agent", {"text": "hello", "project": "A"})
        await self.call("POST", "/api/agent", {"text": "something else", "project": "B"})
        r1, r2 = self.fakes.requests
        self.assertEqual(r1["messages"][0], r2["messages"][0])     # same instructions...
        self.assertEqual(r1["tools"], r2["tools"])                 # ...and tools, so llama-server reuses them
        self.assertIn("'B'", r2["messages"][1]["content"])         # the project goes with the request instead

    async def test_warm_up_asks_for_one_token(self):
        await pi.warm_up(self.pi_server.app)
        self.assertEqual(self.fakes.requests[-1]["max_tokens"], 1)
        self.assertEqual(self.fakes.requests[-1]["messages"][0]["content"], pi.AGENT_SYSTEM_TEXT)

    async def test_status_reports_system_block(self):
        _, s = await self.call("GET", "/api/status")
        self.assertIn("system", s)
        self.assertIn("disk_free_gb", s["system"])


class EasyConnectorTests(Base):
    async def detect(self, text):
        st, out = await self.call("POST", "/api/connectors/detect", {"text": text})
        self.assertEqual(st, 200, out)
        return out

    async def test_paste_anything_works_out_the_type(self):
        f = self.fake
        self.assertEqual((await self.detect(f + "/feed.xml"))["type"], "rss")
        blog = await self.detect(f + "/blog.html")
        self.assertEqual((blog["type"], blog["config"]["url"]), ("rss", f + "/feed.xml"))   # found the page's feed
        self.assertEqual((await self.detect(f + "/cal.ics"))["type"], "calendar")
        self.assertEqual((await self.detect(f + "/api.json"))["type"], "json")
        self.assertEqual((await self.detect(f + "/page.html"))["type"], "page")
        self.assertEqual((await self.detect("123456789:" + "A" * 35))["type"], "telegram")
        self.assertEqual((await self.detect("someone@gmail.com"))["config"], {"address": "someone@gmail.com"})
        self.assertIn("releases.atom", (await self.detect("ggml-org/llama.cpp"))["config"]["url"])
        self.assertIn("news.google.com", (await self.detect("brain imaging"))["config"]["url"])
        self.assertIn("channel_id=UC" + "x" * 22, (await self.detect("https://www.youtube.com/channel/UC" + "x" * 22))["config"]["url"])
        _, lst = await self.call("GET", "/api/connectors")
        self.assertEqual(lst["connectors"], [])   # detecting never saves

    async def test_page_watcher_reports_what_changed(self):
        _, out = await self.call("POST", "/api/connectors", {"type": "page", "config": {"url": self.fake + "/page.html", "contains": "Assignments"}})
        self.assertIn("Works", out["message"])
        await self.call("POST", "/api/inbox/gmail", {})          # first check: just remembers
        _, inbox = await self.call("GET", "/api/inbox")
        self.assertEqual(inbox["items"], [])
        self.fakes.page = self.fakes.page.replace("<p>Lab 1 due Monday</p>", "<p>Lab 1 due Monday</p><p>Lab 2 due Friday</p>")
        await self.call("POST", "/api/inbox/gmail", {})
        _, inbox = await self.call("GET", "/api/inbox")
        self.assertEqual(inbox["items"][0]["title"], "Changed: Bio 101")
        self.assertIn("Lab 2 due Friday", inbox["items"][0]["text"])
        self.assertNotIn("var t", inbox["items"][0]["text"])

    async def test_json_api_finds_the_list_and_titles(self):
        _, out = await self.call("POST", "/api/connectors", {"type": "json", "config": {"url": self.fake + "/api.json"}})
        self.assertIn("8 items", out["message"])
        await self.call("POST", "/api/inbox/gmail", {})
        self.fakes.api_items.insert(0, {"id": 99, "title": "Brand new"})
        await self.call("POST", "/api/inbox/gmail", {})
        _, inbox = await self.call("GET", "/api/inbox?reading=1")
        self.assertEqual(len(inbox["items"]), 6)                  # 5 on the first check + the new one
        self.assertEqual(inbox["items"][0]["title"], "Brand new")

    async def test_recipe_is_one_tap(self):
        import connectors
        out = connectors.recipe_config("arxiv", "brain imaging")
        self.assertEqual(out["type"], "rss")
        self.assertIn("search_query=all:brain+imaging", out["config"]["url"])
        self.assertEqual(connectors.recipe_config("hn", "")["config"]["url"], "https://hnrss.org/frontpage")
        with self.assertRaises(connectors.ConnectorError):
            connectors.recipe_config("arxiv", "")
        st, r = await self.call("POST", "/api/connectors/recipe", {"recipe": "github", "value": "https://github.com/a/b"})
        self.assertEqual(st, 200)   # saved (the test fails offline, which is reported, not an error)
        _, lst = await self.call("GET", "/api/connectors")
        self.assertEqual(lst["connectors"][0]["config"]["url"], "https://github.com/a/b/releases.atom")
        self.assertTrue(lst["recipes"])


class RealTabNameTests(unittest.TestCase):
    """Hari's real tabs: long names, and Claude Science runs on a local address."""
    TABS = ["Nagammai/Claude Science Brain Imaging", "Nagammai/clade", "Kindkoala/Gemini Brain Imaging"]

    def setUp(self):
        pi.TAB_HOSTS.clear()
        pi.TAB_HOSTS.update({self.TABS[0]: "127.0.0.1:8000", self.TABS[1]: "claude.ai", self.TABS[2]: "gemini.google.com"})

    def test_first_word_finds_long_tab_names(self):
        out = pi.rule_based("get claude to audit what gemini said", self.TABS)
        self.assertEqual((out["action"], out["from"], out["to"]), ("relay", self.TABS[2], [self.TABS[0]]))

    def test_send_and_watch(self):
        out = pi.rule_based("send gemini to claude", self.TABS)
        self.assertEqual((out["from"], out["to"]), (self.TABS[2], [self.TABS[0]]))
        self.assertEqual(pi.rule_based("tell me when gemini is done", self.TABS)["target"], self.TABS[2])
        self.assertEqual(pi.rule_based("watch clade", self.TABS)["target"], self.TABS[1])

    def test_agent_names_resolve(self):
        self.assertEqual(pi.resolve_tab("claude", self.TABS), self.TABS[0])
        self.assertEqual(pi.resolve_tab("Gemini", self.TABS), self.TABS[2])
        self.assertEqual(pi.resolve_tab("gemini brain imaging", self.TABS), self.TABS[2])
        self.assertIsNone(pi.resolve_tab("chatgpt", self.TABS))

    def test_brand(self):
        self.assertEqual([pi.brand(h) for h in ("claude.ai", "gemini.google.com", "www.perplexity.ai", "127.0.0.1:8000")],
                         ["claude", "gemini", "perplexity", ""])

    def test_context_line_never_sent(self):
        self.assertEqual(pi.strip_context("[Current project: 'X'. Open chats: ['a/b']]\nhello"), "hello")
