# Logins: the list of accounts, whether Chrome on the PC is signed in to each, and opening a sign-in page.
# Chrome is a stand-in here. No real site is contacted and no password exists anywhere in this feature.

import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_brain import Base  # noqa: E402

import app as pi  # noqa: E402
import logins  # noqa: E402


class LoginsTests(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.real_hub, self.read, self.opened, self.signed_in = pi.hub, [], [], {("main", "docs.google.com")}

        async def fake_hub(app, method, path, body=None, timeout=45):
            if path == "/api/read":
                self.read.append((body["profile"], body["url"]))
                host = body["url"].split("/")[2]
                ok = (body["profile"], host) in self.signed_in
                return {"status": 200 if ok else 401, "signed_out": not ok, "profile": body["profile"]}
            if path == "/api/open":
                self.opened.append((body["profile"], body["url"]))
                return {"opened": body["profile"]}
            return await self.real_hub(app, method, path, body, timeout)
        pi.hub = fake_hub

    async def asyncTearDown(self):
        pi.hub = self.real_hub
        await super().asyncTearDown()

    async def test_list_check_add_open_and_remove(self):
        st, v = await self.call("GET", "/api/logins")
        self.assertEqual((st, v["profiles"], [l["name"] for l in v["logins"]], v["checked"]), (200, ["main", "work"], ["Google", "GitHub"], None))
        st, v = await self.call("POST", "/api/logins/check")
        by = {l["name"]: l["status"] for l in v["logins"]}
        self.assertEqual(by["Google"], {"main": "in", "work": "out"})
        self.assertEqual(by["GitHub"], {"main": "out", "work": "out"})
        self.assertEqual(len(self.read), 4)

        st, v = await self.call("POST", "/api/logins", {"name": "", "url": "www.powerschool.example/home"})
        mine = v["logins"][-1]
        self.assertEqual((mine["name"], mine["custom"], mine["what"]), ("powerschool.example", True, "www.powerschool.example"))
        st, dup = await self.call("POST", "/api/logins", {"name": "again", "url": "https://www.powerschool.example/home"})
        self.assertEqual((st, dup["error"]), (502, "That site is already on your list"))

        st, out = await self.call("POST", "/api/logins/open", {"key": mine["key"], "profile": "work"})
        self.assertEqual((st, self.opened), (200, [("work", "https://www.powerschool.example/home")]))
        st, out = await self.call("POST", "/api/logins/open", {"key": "google", "profile": "main"})
        self.assertEqual(self.opened[-1], ("main", "https://accounts.google.com/"))
        st, out = await self.call("POST", "/api/logins/open", {"key": "custom:999"})
        self.assertEqual(st, 502)

        st, _ = await self.call("POST", f"/api/logins/{mine['id']}/delete")
        st, v = await self.call("GET", "/api/logins")
        self.assertEqual([l["name"] for l in v["logins"]], ["Google", "GitHub"])

    async def test_a_canvas_school_page_gets_its_own_login_and_nothing_secret_is_stored(self):
        await self.call("POST", "/api/logins", {"name": "Grades", "url": "https://grades.example.org"})
        c = sqlite3.connect(pi.DB_FILE)
        c.row_factory = sqlite3.Row
        c.execute("INSERT INTO school_sources (url, title, kind, status) VALUES ('https://school.instructure.com/courses/1', 'Canvas', 'canvas', 'ok')")
        c.commit()
        rows = logins.all_logins(c)
        canvas = next(r for r in rows if r["name"] == "Canvas")
        self.assertEqual((canvas["check"], canvas["open"]), ("https://school.instructure.com/api/v1/users/self", "https://school.instructure.com/login"))
        self.assertEqual([d[1] for d in c.execute("PRAGMA table_info(logins)")], ["id", "name", "url", "added"])      # a name and a link, nothing else
        c.close()

    async def test_an_old_extension_cannot_open_pages_and_says_why(self):
        async with self.http.post(str(self.hub_server.make_url("/api/open")), json={"url": "https://accounts.google.com/", "profile": "main"}, headers={"Authorization": "Bearer test-token"}) as r:
            self.assertEqual(r.status, 502)
            self.assertIn("Reload the Research Hub Relay extension", (await r.json())["error"])


if __name__ == "__main__":
    unittest.main()
