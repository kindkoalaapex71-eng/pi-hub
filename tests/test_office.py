# Kind Koalas HQ: the touchscreen reaches only a fixed list of office routes, with the office's main key.
# The office here is a stand-in. Nothing real is contacted.

import sys
import unittest
from pathlib import Path

from aiohttp import web
from aiohttp.test_utils import TestServer

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_brain import Base  # noqa: E402

import app as pi  # noqa: E402


class OfficeTests(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.got = []

        async def any_route(request):
            self.got.append((request.method, request.path_qs, request.headers.get("Authorization"), await request.json() if request.can_read_body else None))
            if request.headers.get("Authorization") != "Bearer owner-key":
                return web.json_response({"error": "office token required"}, status=401)
            return web.json_response({"ok": True, "path": request.path})
        office = web.Application()
        office.router.add_route("*", "/{tail:.*}", any_route)
        self.office = TestServer(office)
        await self.office.start_server()
        self.saved = (pi.CFG.get("office_url"), pi.CFG.get("office_token"))
        pi.CFG.update(office_url=str(self.office.make_url("")).rstrip("/"), office_token="owner-key")

    async def asyncTearDown(self):
        pi.CFG["office_url"], pi.CFG["office_token"] = self.saved
        await self.office.close()
        await super().asyncTearDown()

    async def test_allowed_routes_pass_with_the_key_and_others_never_reach_the_office(self):
        st, out = await self.call("GET", "/api/office/approvals?status=pending")
        self.assertEqual((st, out["path"]), (200, "/api/approvals"))
        self.assertEqual(self.got[-1][:3], ("GET", "/api/approvals?status=pending", "Bearer owner-key"))
        st, out = await self.call("POST", "/api/office/approvals/apr_abc123/decide", {"decision": "approved"})
        self.assertEqual((st, self.got[-1][3]), (200, {"decision": "approved"}))
        st, out = await self.call("POST", "/api/office/team/answer", {"id": "q1", "answer": "yes"})
        self.assertEqual(st, 200)
        for path in ("outreach", "outreach/sent", "today/held-emails", "artifacts/art_9f2c", "calendar/entries", "spend-watch", "janitor"):
            st, out = await self.call("GET", "/api/office/" + path)                  # the Outreach, Work and Health tabs: reading only
            self.assertEqual((st, out["path"]), (200, "/api/" + path), path)
        n = len(self.got)
        for method, path in [("POST", "/api/office/today/held-emails/release"), ("POST", "/api/office/outreach/config"), ("POST", "/api/office/outreach/contact"), ("GET", "/api/office/ai"), ("GET", "/api/office/contacts"),
                             ("GET", "/api/office/settings"), ("POST", "/api/office/messages"), ("POST", "/api/office/inbox"), ("GET", "/api/office/approvals/../settings"),
                             ("POST", "/api/office/autonomy"), ("POST", "/api/office/safe-mode"), ("GET", "/api/office/audit")]:
            st, out = await self.call(method, path, {} if method == "POST" else None)
            self.assertEqual(st, 502, path)
            self.assertIn("can't do that in the office", out["error"], path)
        self.assertEqual(len(self.got), n)                                   # none of those reached the office

    async def test_a_chat_only_key_or_no_key_says_so(self):
        pi.CFG["office_token"] = "device-key"
        st, out = await self.call("GET", "/api/office/today")
        self.assertEqual((st, out["error"]), (502, "NOT_OWNER"))
        pi.CFG["office_token"] = ""
        st, out = await self.call("GET", "/api/office/today")
        self.assertEqual((st, out["error"]), (502, "NO_TOKEN"))

    async def test_the_full_office_link_is_for_this_screen_only(self):
        st, out = await self.call("GET", "/api/office-link?go=grants")
        self.assertEqual((st, out["url"]), (200, pi.CFG["office_url"] + "/#token=owner-key&go=grants"))
        pi.CFG["pi_token"] = "phone-key"
        async with self.http.get(self.base + "/api/office-link", headers={"Authorization": "Bearer phone-key", "X-Forwarded-For": "100.1.2.3"}) as r:
            self.assertEqual(r.status, 502)
            self.assertIn("only on the Pi's own screen", (await r.json())["error"])

    async def test_feed_posts_go_to_reading_not_the_inbox(self):
        import asyncio, contextlib, sqlite3, time
        # The app's housekeeping loop drops two-week-old feed items on its own (tidy_reading). It first runs
        # once llm_up() gives up on the model (about 2 s on Windows, longer when the full suite is busy), so it
        # could drop "Old paper" in the middle of this test. Stop it here: this test checks tidy_reading itself.
        hk = self.pi_server.app["housekeeping"]
        hk.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await hk
        c = sqlite3.connect(pi.DB_FILE)
        try:                                                                # closed even when an assert fails, so the temp folder can go
            old = time.time() - 20 * 86400
            c.executemany("INSERT INTO inbox (kind, title, text, status, ext_id, created) VALUES (?,?,?,?,?,?)", [
                ("link", "A paper", "", "new", "rss:1:a", time.time()), ("link", "Old paper", "", "new", "rss:1:b", old),
                ("link", "API item", "", "new", "json:2:c", time.time()), ("text", "My note", "", "new", None, time.time()), ("email", "A mail", "", "new", "gm1", time.time())])
            c.commit()
            st, mine = await self.call("GET", "/api/inbox")
            self.assertEqual(([i["title"] for i in mine["items"]], mine["reading"]), (["A mail", "My note"], 3))
            st, reading = await self.call("GET", "/api/inbox?reading=1")
            self.assertEqual(sorted(i["title"] for i in reading["items"]), ["A paper", "API item", "Old paper"])
            st, now = await self.call("GET", "/api/now")
            self.assertEqual(now["inbox"], 2)
            c.row_factory = sqlite3.Row
            self.assertEqual(pi.tidy_reading(c), 1); c.commit()                 # two weeks unfiled: gone
            st, out = await self.call("POST", "/api/inbox/reading/clear")
            self.assertEqual(out["cleared"], 2)
            st, mine = await self.call("GET", "/api/inbox")
            self.assertEqual((len(mine["items"]), mine["reading"]), (2, 0))
        finally:
            c.close()


if __name__ == "__main__":
    unittest.main()
