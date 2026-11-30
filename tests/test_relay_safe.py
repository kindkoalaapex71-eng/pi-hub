# Relay robustness (hub + extension 0.4.1): request ids end to end, late answers dropped, uncertain sends never
# re-sent by themselves, failed watches held for Retry / Skip / Cancel. Plus the hub's tab-tool routes.
# Stand-in Chrome profiles only.  Run from pi-hub/:  hub\.venv\Scripts\python -m unittest tests.test_relay_safe -v

import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_hub  # noqa: E402
from test_hub import FakeProfile  # noqa: E402

import hub  # noqa: E402

TOOLS = ("list_tabs", "focus_tab", "group_tabs", "sleep_group", "lock_group", "group_pages")


class SafeProfile(FakeProfile):
    """The 0.4.1 extension: echoes the request id, says whether the send was confirmed, refuses cancelled
    or expired requests, and knows the tab tools. Commands run side by side, so delays overlap like the real thing."""

    version = "0.4.1"

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.cancels, self.cmds, self.tool_cmds = [], [], []
        self.confirm, self.answers, self.send_delay, self.grab_delay = True, True, 0, 0
        self.web = [{"id": 1, "title": "Docs", "url": "https://docs.python.org/3/", "host": "docs.python.org", "group": "", "ours": False},
                    {"id": 2, "title": "Inbox", "url": "https://mail.google.com/x", "host": "mail.google.com", "group": "", "ours": False},
                    {"id": 3, "title": "Settings", "url": "chrome://settings", "host": "", "group": "", "ours": False}]
        self.locked = set()
        self.counts, self.same_answer = True, None      # report how many replies the tab shows; answer every question with this text

    async def write(self, tab, prompt):
        if self.same_answer is None:
            return await super().write(tab, prompt)
        tab["busy"] = True
        tab["replies"].append("")
        await asyncio.sleep(self.step * self.write_steps)          # writing takes a few checks, like a real chat
        tab["replies"][-1] = self.same_answer
        tab["busy"] = False

    async def connect(self, session, base):
        self.ws = await session.ws_connect(f"{base}/ws?profile={self.name}&token=test-token")
        await self.ws.send_json({"type": "tabs", "tabs": [{"name": n, "host": "x", "open": True} for n in self.tabs], "version": self.version})
        self.task = asyncio.create_task(self.loop())

    async def loop(self):
        async for msg in self.ws:
            cmd = msg.json()
            if cmd.get("type") == "cancel":
                self.cancels.append(cmd["req"])
                continue
            asyncio.create_task(self.one(cmd))

    async def one(self, cmd):
        self.cmds.append(cmd)
        if cmd["action"] in TOOLS:
            out = self.tool(cmd)
        else:
            tab = self.tabs.get(cmd["tab"])
            if tab is None:
                out = {"ok": False, "error": f'No tab is registered as "{cmd["tab"]}" in this Chrome profile'}
            elif cmd["action"] == "grab":
                await asyncio.sleep(self.grab_delay)
                out = {"ok": True, "text": tab["replies"][-1], "busy": tab["busy"], **({"count": len(tab["replies"])} if self.counts else {})} if tab["replies"] else {"ok": False, "error": "Couldn't find a reply"}
            elif cmd.get("req") in self.cancels:
                out = {"ok": False, "error": "That request was cancelled, so nothing was typed"}
            else:
                await asyncio.sleep(self.send_delay)
                self.sent.append((cmd["tab"], cmd["text"], cmd["submit"]))
                if cmd["submit"] and self.answers:
                    asyncio.create_task(self.write(tab, cmd["text"]))
                out = {"ok": True, "submitted": "button", "confirmed": self.confirm}
        try:
            await self.ws.send_json({"type": "result", "id": cmd["id"], **({"req": cmd["req"]} if cmd.get("req") else {}), **out})
        except Exception:
            pass

    def tool(self, cmd):
        self.tool_cmds.append(cmd)
        a = cmd["action"]
        if a == "list_tabs":
            return {"ok": True, "tabs": self.web}
        if a == "focus_tab":
            return {"ok": True, "tabId": cmd["tabId"]}
        if a == "group_tabs":
            return {"ok": True, "grouped": sum(len(g["tabIds"]) for g in cmd["groups"]), "skipped": 0, "groups": [g["title"] for g in cmd["groups"]]}
        if a == "sleep_group":
            return {"ok": True, "title": cmd["title"], "slept": 2, "awake": 1, "already": 0}
        if a == "lock_group":
            (self.locked.add if cmd["locked"] else self.locked.discard)(cmd["title"])
            return {"ok": True, "title": cmd["title"], "locked": cmd["locked"]}
        return {"ok": True, "title": cmd["title"], "pages": [{"url": "https://a.com/1", "title": "A"}, {"url": "file:///x", "title": "bad"}]}


class RelaySafe(test_hub.HubTests):
    HOLD = 30

    async def asyncSetUp(self):
        await self._setup_with(SafeProfile)
        self._timeout = hub.WATCH_TIMEOUT
        self.addCleanup(setattr, hub, "WATCH_TIMEOUT", self._timeout)
        self._cmd_timeout = hub.COMMAND_TIMEOUT
        self.addCleanup(setattr, hub, "COMMAND_TIMEOUT", self._cmd_timeout)

    async def _setup_with(self, cls):
        hub.profiles.clear(); hub.pending.clear(); hub.watches.clear(); hub.waiting.clear(); hub.cancelled_reqs.clear()
        self._hold, hub.HOLD_SECONDS = hub.HOLD_SECONDS, self.HOLD
        self.addCleanup(setattr, hub, "HOLD_SECONDS", self._hold)
        import tempfile
        from aiohttp import ClientSession
        from aiohttp.test_utils import TestServer
        self.tmp = tempfile.TemporaryDirectory()
        hub.LOG_FILE = Path(self.tmp.name) / "relays.jsonl"
        self.server = TestServer(hub.make_app())
        await self.server.start_server()
        self.base = str(self.server.make_url("")).rstrip("/")
        self.http = ClientSession()
        self.a = cls("main", {"gemini": {"replies": ["Gemini's research summary"], "busy": False}})
        self.b = cls("work", {"claude": {"replies": ["old claude reply"], "busy": False}, "perplexity": {"replies": [], "busy": False}})
        await self.a.connect(self.http, self.base)
        await self.b.connect(self.http, self.base)
        await self.wait_for(lambda: len(hub.profiles) == 2 and all(p["tabs"] for p in hub.profiles.values()))

    async def send(self, to, text="Question one", **kw):
        return await self.call("POST", "/api/send", {"to": to, "text": text, **kw})

    def watch(self, wid):
        return hub.watches[wid]

    async def choose(self, wid, choice, **kw):
        return await self.call("POST", f"/api/watches/{wid}/choose", {"choice": choice, **kw})

    # ---------------- request ids ----------------

    async def test_every_send_carries_a_request_id_into_its_watch_and_reply_log(self):
        st, out = await self.send("main/gemini")
        self.assertEqual(st, 200, out)
        r = out["results"][0]
        send = next(c for c in self.a.cmds if c["action"] == "send")
        self.assertEqual(send["req"], r["req"])
        self.assertGreater(send["deadline"], 0)                       # the extension won't type it after this
        w = self.watch(r["watch"])
        self.assertEqual((w["req"], r["delivery"], w["needs"]), (r["req"], "sent", None))
        await self.wait_for(lambda: w["status"] == "done")
        self.assertIn("part 3", w["reply"])
        grabs = [c for c in self.a.cmds if c["action"] == "grab" and c.get("req")]
        self.assertTrue(grabs and all(c["req"] == r["req"] for c in grabs))

    async def test_an_answer_for_an_older_request_id_is_dropped(self):
        st, out = await self.send("work/perplexity")
        w = self.watch(out["results"][0]["watch"])
        self.b.grab_delay = 0.3
        await self.wait_for(lambda: any(c["action"] == "grab" and c.get("req") == w["req"] for c in self.b.cmds[-3:]))
        self.b.tabs["perplexity"]["replies"][-1] = "late answer from the old question"
        w["req"] = "a-newer-request"                                  # as if Hari retried while that read was in flight
        await asyncio.sleep(0.8)
        self.assertEqual((w["status"], w["reply"]), ("waiting", ""))
        # and a result echoing a different request id is refused outright
        with self.assertRaises(hub.HubError):
            orig = self.b.one

            async def wrong(cmd):
                cmd = {**cmd, "req": "someone-else"} if cmd.get("req") else cmd
                await orig(cmd)
            self.b.one = wrong
            await hub.command("work/claude", "grab", req="mine")

    async def test_the_same_words_as_an_earlier_reply_still_finish_a_new_request(self):
        self.b.tabs["claude"]["replies"] = ["OK"]
        self.b.same_answer = "OK"
        for counts in (True, False):                              # by reply count, and (older extension) by seeing it write
            self.b.counts = counts
            st, out = await self.send("work/claude", f"Say OK ({counts})")
            w = self.watch(out["results"][0]["watch"])
            await self.wait_for(lambda: w["status"] == "done")
            self.assertEqual(w["reply"], "OK")

    async def test_a_repeat_reply_for_a_cancelled_request_is_still_dropped(self):
        self.b.tabs["claude"]["replies"] = ["OK"]
        self.b.answers = False
        hub.WATCH_TIMEOUT = 0.3
        st, out = await self.send("work/claude")
        w = self.watch(out["results"][0]["watch"])
        await self.wait_for(lambda: w["needs"] == "choice")
        await self.choose(w["id"], "skip")
        self.b.tabs["claude"]["replies"].append("OK")              # the old question's answer turns up late
        await asyncio.sleep(0.4)
        self.assertEqual((w["status"], w["reply"]), ("error", ""))

    # ---------------- uncertain delivery ----------------

    async def test_an_unconfirmed_send_is_marked_uncertain_and_never_resent_by_itself(self):
        self.b.confirm, self.b.answers = False, False
        hub.WATCH_TIMEOUT = 0.3
        st, out = await self.send("work/claude")
        r = out["results"][0]
        self.assertEqual((st, r["ok"], r["delivery"]), (200, True, "uncertain"))
        w = self.watch(r["watch"])
        self.assertEqual(w["needs"], "uncertain")
        self.assertEqual(w["choices"], ["sent", "retry", "skip", "cancel"])
        await asyncio.sleep(0.8)                                      # it gave up waiting: still held, still sent only once
        self.assertEqual((w["status"], len(self.b.sent)), ("waiting", 1))
        st, err = await self.choose(w["id"], "retry")
        self.assertEqual(st, 502)
        self.assertIn("may already be in that tab", err["error"])
        self.assertEqual(len(self.b.sent), 1)
        old = w["req"]
        self.b.confirm, self.b.answers = True, True
        hub.WATCH_TIMEOUT = 3
        st, again = await self.choose(w["id"], "retry", sure=True)
        self.assertEqual(st, 200, again)
        self.assertEqual((len(self.b.sent), again["attempt"], again["delivery"]), (2, 2, "sent"))
        self.assertNotEqual(again["req"], old)
        self.assertIn(old, self.b.cancels)
        await self.wait_for(lambda: w["status"] == "done")
        self.assertIn("part 3", w["reply"])

    async def test_a_send_the_extension_never_answers_is_uncertain_not_retried(self):
        hub.COMMAND_TIMEOUT = 0.2
        self.b.send_delay = 0.5
        st, out = await self.send("work/claude", watch=False)
        self.assertEqual(st, 502)                                     # nothing confirmed, nothing watched
        self.assertIn("may or may not have been typed", out["error"])
        req = next(c for c in self.b.cmds if c["action"] == "send")["req"]
        self.assertIn(req, self.b.cancels)                            # the extension is told not to type it
        await asyncio.sleep(0.6)
        self.assertEqual(len([c for c in self.b.cmds if c["action"] == "send"]), 1)
        st, out = await self.call("POST", "/api/relay", {"from": "main/gemini", "to": "work/claude", "watch": False})
        self.assertEqual(st, 200)
        st, _ = await self.call("POST", f"/api/pending/{out['id']}/confirm")
        self.assertEqual(st, 502)
        st, _ = await self.call("POST", f"/api/pending/{out['id']}/confirm")   # no blind second Send of an uncertain item
        self.assertEqual(st, 502)
        self.assertEqual(len([c for c in self.b.cmds if c["action"] == "send"]), 2)

    async def test_a_watched_send_that_times_out_waits_for_hari_marked_uncertain(self):
        hub.COMMAND_TIMEOUT = 0.2
        self.b.send_delay = 0.5
        st, out = await self.send("work/claude")
        r = out["results"][0]
        self.assertEqual((st, r["ok"], r["delivery"]), (200, True, "uncertain"))
        self.assertEqual(self.watch(r["watch"])["needs"], "uncertain")

    # ---------------- Retry / Skip / Cancel ----------------

    async def test_a_failed_watch_is_held_then_skip_one_and_cancel_the_rest(self):
        self.a.answers = self.b.answers = False
        hub.WATCH_TIMEOUT = 0.3
        st, out = await self.send(["main/gemini", "work/claude", "work/perplexity"])
        ws = [self.watch(r["watch"]) for r in out["results"]]
        await self.wait_for(lambda: all(w["needs"] == "choice" for w in ws))
        self.assertTrue(all(w["status"] == "waiting" and w["choices"] == ["retry", "skip", "cancel"] for w in ws))
        st, skipped = await self.choose(ws[0]["id"], "skip")
        self.assertEqual((st, skipped["status"], skipped["error"]), (200, "error", "Skipped by Hari"))
        self.assertEqual([w["status"] for w in ws[1:]], ["waiting", "waiting"])
        st, cancelled = await self.choose(ws[1]["id"], "cancel")
        self.assertEqual(sorted(cancelled["affected"]), sorted([ws[1]["id"], ws[2]["id"]]))
        self.assertEqual([w["error"] for w in ws[1:]], ["Cancelled by Hari"] * 2)
        st, err = await self.choose(ws[1]["id"], "retry")
        self.assertEqual(st, 502)                                      # nothing left to choose

    async def test_retry_resends_under_a_new_request_and_the_old_text_is_never_the_reply(self):
        self.b.answers = False
        hub.WATCH_TIMEOUT = 0.3
        st, out = await self.send("work/perplexity")
        w = self.watch(out["results"][0]["watch"])
        await self.wait_for(lambda: w["needs"] == "choice")
        self.b.tabs["perplexity"]["replies"].append("a reply to the old attempt")   # turned up late, before the retry
        old = w["req"]
        self.b.answers = True
        hub.WATCH_TIMEOUT = 3
        st, again = await self.choose(w["id"], "retry")
        self.assertEqual((st, again["attempt"], again["needs"]), (200, 2, None))
        self.assertIn(old, self.b.cancels)
        await self.wait_for(lambda: w["status"] == "done")
        self.assertNotEqual(w["reply"], "a reply to the old attempt")
        self.assertIn("part 3", w["reply"])
        self.assertEqual(len(self.b.sent), 2)

    async def test_retry_is_refused_while_the_chat_is_still_writing(self):
        self.b.answers = False
        hub.WATCH_TIMEOUT = 0.3
        st, out = await self.send("work/claude")
        w = self.watch(out["results"][0]["watch"])
        await self.wait_for(lambda: w["needs"] == "choice")
        self.b.tabs["claude"]["busy"] = True
        st, err = await self.choose(w["id"], "retry")
        self.assertEqual(st, 502)
        self.assertIn("still writing", err["error"])
        self.assertEqual(len(self.b.sent), 1)

    async def test_when_nobody_picks_the_original_failure_goes_through(self):
        hub.HOLD_SECONDS = 0.3
        self.b.answers = False
        hub.WATCH_TIMEOUT = 0.2
        st, out = await self.send("work/claude")
        w = self.watch(out["results"][0]["watch"])
        await self.wait_for(lambda: w["status"] == "timeout")
        self.assertIn("no choice was made", w["error"])

    async def test_a_manual_watch_offers_wait_instead_of_retry(self):
        hub.WATCH_TIMEOUT = 0.2
        st, w = await self.call("POST", "/api/watch", {"target": "work/claude"})
        await self.wait_for(lambda: hub.watches[w["id"]]["needs"] == "choice")
        self.assertEqual(hub.watches[w["id"]]["choices"], ["wait", "skip", "cancel"])
        hub.WATCH_TIMEOUT = 3
        st, again = await self.choose(w["id"], "wait")
        self.assertEqual((st, again["needs"]), (200, None))
        self.b.tabs["claude"]["replies"].append("finally done")
        await self.wait_for(lambda: hub.watches[w["id"]]["status"] == "done")
        self.assertEqual(self.b.sent, [])                              # waiting never sends anything

    # ---------------- tab tools ----------------

    async def test_tab_tools_list_only_web_tabs_and_pass_through(self):
        st, out = await self.call("GET", "/api/tabs/list?profile=main")
        self.assertEqual(st, 200, out)
        self.assertEqual([t["id"] for t in out["tabs"]], [1, 2])     # chrome:// never leaves
        st, out = await self.call("POST", "/api/tabs/focus", {"profile": "main", "tabId": 2})
        self.assertEqual((st, out["tabId"]), (200, 2))
        st, out = await self.call("POST", "/api/tabs/group", {"profile": "main", "groups": [{"title": "Docs", "color": "nope", "tabIds": [1]}]})
        self.assertEqual(st, 200, out)
        g = self.a.tool_cmds[-1]["groups"][0]
        self.assertEqual((g["title"], g["color"]), ("PiHub · Docs", "blue"))
        st, out = await self.call("POST", "/api/groups/lock", {"profile": "main", "title": "Docs", "locked": True})
        self.assertEqual(out["done"][0]["locked"], True)
        st, out = await self.call("POST", "/api/groups/sleep", {"profile": "main", "title": "Docs"})
        self.assertEqual(out["done"][0]["slept"], 2)
        st, out = await self.call("GET", "/api/groups/pages?profile=main&title=Docs")
        self.assertEqual([p["url"] for p in out["pages"]], ["https://a.com/1"])
        self.assertEqual(self.a.sent, [])                              # nothing typed anywhere

    async def test_tab_tools_need_extension_041(self):
        hub.profiles["main"]["version"] = "0.4.0"
        st, out = await self.call("POST", "/api/tabs/focus", {"profile": "main", "tabId": 1})
        self.assertEqual(st, 502)
        self.assertIn("0.4.1", out["error"])


# The plain hub tests already run in test_hub; don't run them twice under holding.
for _name in [n for n in dir(test_hub.HubTests) if n.startswith("test_")]:
    if _name not in RelaySafe.__dict__:
        setattr(RelaySafe, _name, None)


if __name__ == "__main__":
    unittest.main()
