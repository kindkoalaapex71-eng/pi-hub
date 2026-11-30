# Any site: the Pi asks the PC hub, the hub asks api-anything's local server. Here a small aiohttp server
# stands in for api-anything serve (127.0.0.1:8787), and its CLI (used for revert) is swapped out.
# Nothing real is contacted.

import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_brain import Base  # noqa: E402

from aiohttp import web  # noqa: E402
from aiohttp.test_utils import TestServer  # noqa: E402

import app as pi  # noqa: E402
import apianything  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))
import apianything_pc  # noqa: E402

SECRET = "serve-secret-0f9e8d7c6b5a"
DOWN = "Start api-anything on the PC: hub\\start_apianything.cmd"


def op(name, args=(), write=False):
    o = {"name": name, "description": f"{name} on a test site",
         "inputSchema": {"type": "object", "properties": {a: {"type": "string", "examples": ["x"]} for a in args},
                         "required": list(args)}, "output": {}}
    if write:
        o["write"] = True
    return o


SITES = {"library": [op("searchBooks", ["q"]), op("myHolds")],
         "bus": [op("arrivals", ["stop"])],                       # left out of the OpenAPI document (its cap)
         "shop": [op("listItems"), op("placeOrder", ["item"], write=True)]}


class FakeServe:
    """Answers like api-anything serve 0.5.0: token on every route but /v1/health, reads on /v1/call only."""

    def __init__(self):
        self.calls, self.tokens, self.answers = [], [], {}

    def app(self):
        a = web.Application(middlewares=[self.auth])
        a.add_routes([web.get("/v1/health", lambda r: web.json_response({"ok": True, "version": "0.5.0"})),
                      web.get("/openapi.json", self.openapi), web.get("/v1/sites", self.sites),
                      web.get("/v1/sites/{site}", self.site), web.post("/v1/call/{site}/{op}", self.call),
                      web.get("/v1/jobs/{job}", self.job)])
        return a

    @web.middleware
    async def auth(self, request, handler):
        if request.path != "/v1/health":
            self.tokens.append(request.headers.get("Authorization", ""))
            if request.headers.get("Authorization") != "Bearer " + SECRET:
                return web.json_response({"ok": False, "error": "wrong token"}, status=401)
        return await handler(request)

    async def openapi(self, request):
        paths = {"/v1/call/{site}/{op}": {"post": {"operationId": "call"}}}
        for site in ("library", "shop"):
            for o in SITES[site]:
                if o.get("write"):
                    continue
                paths[f"/v1/call/{site}/{o['name']}"] = {"post": {"description": o["description"] + " Notes: none", "requestBody": {
                    "content": {"application/json": {"schema": {"properties": {"args": o["inputSchema"]}}}}}}}
        return web.json_response({"openapi": "3.1.0", "paths": paths})

    async def sites(self, request):
        return web.json_response([{"name": s, "description": f"the {s} site", "operations": len(o)} for s, o in SITES.items()])

    async def site(self, request):
        s = request.match_info["site"]
        if s not in SITES:
            return web.json_response({"ok": False, "error": "no site"}, status=404)
        return web.json_response({"site": s, "operations": SITES[s]})

    async def call(self, request):
        key = (request.match_info["site"], request.match_info["op"])
        body = await request.json()
        self.calls.append((key, body))
        queue = self.answers.get(key) or []
        if queue:
            return web.json_response(queue.pop(0))
        return web.json_response({"ok": True, "class": "ok", "tier": 1, "ms": 12,
                                  "data": [{"title": "The Left Hand of Darkness", "author": ["Ursula K. Le Guin"],
                                            "args": body.get("args")}]})

    async def job(self, request):
        return web.json_response({"ok": True, "class": "ok", "tier": 2, "data": {"due": "Dec 3", "item": "Piranesi"}})


class AnySiteTests(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.fake = FakeServe()
        self.serve = TestServer(self.fake.app())
        await self.serve.start_server()
        token = Path(self.tmp.name) / "serve-token"
        token.write_text(SECRET + "\n")
        self.saved_pc = {k: getattr(apianything_pc, k) for k in ("BASE", "ALLOW_FILE", "TOKEN_FILE", "_cli")}
        apianything_pc.BASE = str(self.serve.make_url("")).rstrip("/")
        apianything_pc.ALLOW_FILE = Path(self.tmp.name) / "apianything_allow.json"
        apianything_pc.TOKEN_FILE = token
        apianything_pc.cache.update(at=0.0, sites=None)
        apianything_pc.site_ops.clear()
        self.reverts = []

        async def fake_cli(args, timeout=60):
            self.reverts.append(args)
            return 0, {"ok": True, "reverted": True}
        apianything_pc._cli = fake_cli
        # pi/app.py may not call apianything.setup yet: build a Pi app that has it.
        await self.pi_server.close()
        papp = pi.make_app()
        if not any(getattr(r.resource, "canonical", "") == "/api/aa/saved" for r in papp.router.routes()):
            apianything.setup(papp, pi.db)
        self.pi_server = TestServer(papp)
        await self.pi_server.start_server()
        self.base = str(self.pi_server.make_url("")).rstrip("/")
        self.seen = []                # every body the Pi sent back, to look for the serve token

    async def asyncTearDown(self):
        for k, v in self.saved_pc.items():
            setattr(apianything_pc, k, v)
        await self.serve.close()
        await super().asyncTearDown()

    async def call(self, method, path, body=None, headers=None):
        async with self.http.request(method, self.base + path, json=body, headers=headers) as r:
            text = await r.text()
            self.seen.append(text)
            import json
            return r.status, json.loads(text)

    async def tick(self, site, o, on=True):
        st, out = await self.call("POST", "/api/aa/allow", {"site": site, "op": o, "on": on})
        return st, out

    async def test_only_ticked_read_ops_can_be_called(self):
        st, out = await self.call("POST", "/api/aa/call", {"site": "library", "op": "searchBooks", "args": {"q": "piranesi"}})
        self.assertGreaterEqual(st, 400)
        self.assertIn("isn't ticked", out["error"])
        self.assertEqual(self.fake.calls, [])                                       # nothing reached the site
        st, out = await self.tick("library", "searchBooks")
        self.assertEqual((st, out["allowed"]), (200, {"library": ["searchBooks"]}))
        st, out = await self.call("POST", "/api/aa/call", {"site": "library", "op": "searchBooks", "args": {"q": "piranesi"}, "fields": ["title"]})
        self.assertEqual(st, 200, out)
        self.assertEqual(out["class"], "ok")
        self.assertEqual(self.fake.calls[-1], (("library", "searchBooks"), {"args": {"q": "piranesi"}, "view": {"maxChars": 20000, "fields": ["title"]}}))
        st, out = await self.call("POST", "/api/aa/call", {"site": "library", "op": "myHolds"})
        self.assertIn("isn't ticked", out["error"])                                 # ticking one op isn't ticking the site
        await self.tick("library", "searchBooks", on=False)
        st, out = await self.call("POST", "/api/aa/call", {"site": "library", "op": "searchBooks", "args": {"q": "x"}})
        self.assertIn("isn't ticked", out["error"])
        self.assertEqual(len(self.fake.calls), 1)
        # a write can't be ticked, by the server's own mark...
        st, out = await self.tick("shop", "placeOrder")
        self.assertGreaterEqual(st, 400)
        self.assertIn("only reads", out["error"])
        # ...or, when the server can't say, by its name
        st, out = await self.tick("ghost", "sendMessage")
        self.assertIn("only reads", out["error"])
        st, out = await self.tick("ghost", "getThing")
        self.assertEqual(out["allowed"], {"ghost": ["getThing"]})
        self.assertNotIn("shop", apianything_pc.load_allowed())
        # someone edits the file by hand: a write is still refused at call time
        apianything_pc.save_allowed({"shop": ["placeOrder"]})
        st, out = await self.call("POST", "/api/aa/call", {"site": "shop", "op": "placeOrder", "args": {"item": "1"}})
        self.assertIn("only reads", out["error"])
        self.assertFalse(any(k == ("shop", "placeOrder") for k, _ in self.fake.calls))

    async def test_the_sites_list_has_every_site_and_the_token_never_reaches_the_pi(self):
        st, out = await self.call("GET", "/api/aa/sites")
        self.assertEqual(st, 200, out)
        names = {s["name"]: [o["name"] for o in s["ops"]] for s in out["sites"]}
        self.assertEqual(names["library"], ["myHolds", "searchBooks"])
        self.assertEqual(names["bus"], ["arrivals"])                                # filled in from /v1/sites/bus
        shop = {o["name"]: o for s in out["sites"] if s["name"] == "shop" for o in s["ops"]}
        self.assertFalse(shop["listItems"]["write"])
        self.assertEqual(next(s for s in out["sites"] if s["name"] == "library")["ops"][1]["args"][0]["name"], "q")
        await self.tick("library", "searchBooks")
        await self.call("POST", "/api/aa/call", {"site": "library", "op": "searchBooks", "args": {"q": "dune"}})
        await self.call("POST", "/api/aa/saved", {"name": "Dune", "site": "library", "op": "searchBooks", "args": {"q": "dune"}})
        await self.call("GET", "/api/aa/saved")
        self.assertTrue(self.fake.tokens and all(t == "Bearer " + SECRET for t in self.fake.tokens))
        for body in self.seen:
            self.assertNotIn(SECRET, body)
        self.assertNotIn(SECRET.encode(), Path(pi.DB_FILE).read_bytes())
        self.assertNotIn(SECRET, apianything_pc.ALLOW_FILE.read_text())
        # the hub itself wants its own token, not the serve one
        async with self.http.get(str(self.hub_server.make_url("/api/aa/sites")), headers={"Authorization": "Bearer " + SECRET}) as r:
            self.assertEqual(r.status, 401)

    async def test_a_self_repair_shows_and_undo_reverts_it(self):
        await self.tick("library", "myHolds")
        heal = {"ok": True, "class": "ok", "tier": 1, "data": [{"item": "Piranesi"}], "healed": True,
                "heal": {"strategy": "rescan", "changes": ["path: /api/v1/holds -> /api/v2/holds"]}}
        self.fake.answers[("library", "myHolds")] = [dict(heal), dict(heal)]
        st, out = await self.call("POST", "/api/aa/call", {"site": "library", "op": "myHolds"})
        self.assertEqual(out["healed"]["strategy"], "rescan")
        self.assertEqual(out["healed"]["changes"], ["path: /api/v1/holds -> /api/v2/holds"])
        st, out = await self.call("POST", "/api/aa/saved", {"name": "library: my holds", "site": "library", "op": "myHolds"})
        card = out["cards"][0]
        self.assertTrue(card["healed"])                                             # the card shows the repair (and Undo)
        st, out = await self.call("POST", "/api/aa/revert", {"site": "library", "op": "myHolds"})
        self.assertEqual(st, 200, out)
        self.assertEqual(self.reverts, [["revert", "library", "myHolds"]])
        st, out = await self.call("GET", "/api/aa/saved")
        self.assertIsNone(out["cards"][0]["healed"])
        st, out = await self.call("POST", "/api/aa/revert", {"site": "library", "op": "searchBooks"})
        self.assertIn("isn't ticked", out["error"])                                 # only ticked ops

    async def test_sign_in_bot_checks_and_paused_readers_are_explained(self):
        await self.tick("library", "myHolds")
        self.fake.answers[("library", "myHolds")] = [
            {"ok": False, "class": "auth", "reason": "the site answered 401", "next": "api-anything login library --window"},
            {"ok": False, "class": "blocked", "reason": "a challenge page"},
            {"ok": False, "class": "drift", "reason": "the shape changed; stale until 2026-11-30T05:00:00Z: drifted again"},
            {"ok": False, "class": "rate", "reason": "429", "retryAfterMs": 180000},
            {"ok": False, "class": "pending", "job": "job-1"}]
        expect = [("auth", "Sign in again on the PC"), ("blocked", "bot check"), ("stale", "paused"), ("rate", "3 min")]
        for cls, words in expect:
            st, out = await self.call("POST", "/api/aa/call", {"site": "library", "op": "myHolds"})
            self.assertEqual(st, 200, out)
            self.assertEqual(out["class"], cls)
            self.assertFalse(out["ok"])
            self.assertIn(words, out["needs"])
            self.assertIsNone(out["data"])
        st, out = await self.call("POST", "/api/aa/call", {"site": "library", "op": "myHolds"})
        self.assertEqual((out["class"], out["data"]["item"]), ("ok", "Piranesi"))   # a slow call is waited on, not sent twice
        self.assertEqual(len([k for k, _ in self.fake.calls if k == ("library", "myHolds")]), 5)

    async def test_saved_cards_refresh_on_their_schedule_and_keep_the_as_of_time(self):
        await self.tick("bus", "arrivals")
        app = self.pi_server.app
        t0 = time.time()
        with pi.db() as c:
            cid = apianything.add(c, "bus 42 arrival", "bus", "arrivals", {"stop": "42"})
            with self.assertRaises(apianything.AAError):
                apianything.add(c, "x", "bus", "arrivals", {}, every=2)                # too often
        done = await apianything.refresh_due(app, t0)
        self.assertEqual([d["as_of"] for d in done], [t0])
        self.assertTrue(done[0]["fresh"])
        self.assertEqual(self.fake.calls[-1][1]["args"], {"stop": "42"})
        self.assertEqual(await apianything.refresh_due(app, t0 + 10 * 60), [])        # default: every 30 min
        done = await apianything.refresh_due(app, t0 + 31 * 60)
        self.assertEqual(done[0]["as_of"], t0 + 31 * 60)
        # the next try fails: the old answer stays, with its old time, and is not called fresh
        self.fake.answers[("bus", "arrivals")] = [{"ok": False, "class": "auth", "reason": "401"}]
        done = await apianything.refresh_due(app, t0 + 62 * 60)
        card = done[0]
        self.assertEqual((card["status"], card["as_of"], card["checked"]), ("auth", t0 + 31 * 60, t0 + 62 * 60))
        self.assertFalse(card["fresh"])
        self.assertIn("Sign in again on the PC", card["needs"])
        self.assertEqual(card["data"][0]["title"], "The Left Hand of Darkness")
        st, out = await self.call("POST", f"/api/aa/saved/{cid}/set", {"every": 120})
        self.assertEqual(out["cards"][0]["every"], 120)
        self.assertEqual(await apianything.refresh_due(app, t0 + 150 * 60), [])       # 88 min later: not due at 2 hours
        self.assertEqual(len(await apianything.refresh_due(app, t0 + 183 * 60)), 1)
        st, out = await self.call("POST", f"/api/aa/saved/{cid}/set", {"every": 1})
        self.assertEqual(st, 400)
        st, out = await self.call("GET", "/api/aa/saved")
        self.assertEqual(out["cards"][0]["as_of"], t0 + 183 * 60)

    async def test_a_clear_message_when_api_anything_isnt_running(self):
        await self.tick("bus", "arrivals")
        with pi.db() as c:
            cid = apianything.add(c, "bus 42 arrival", "bus", "arrivals", {"stop": "42"})
        t0 = time.time()
        await apianything.refresh_due(self.pi_server.app, t0)
        await self.serve.close()                                                    # serve stops
        apianything_pc.site_ops.clear()
        st, out = await self.call("POST", "/api/aa/call", {"site": "bus", "op": "arrivals", "args": {"stop": "42"}})
        self.assertGreaterEqual(st, 500)
        self.assertEqual(out["error"], DOWN)
        st, out = await self.call("GET", "/api/aa/sites?fresh=1")
        self.assertEqual(out["error"], DOWN)
        done = await apianything.refresh_due(self.pi_server.app, t0 + 31 * 60)
        self.assertEqual((done[0]["status"], done[0]["needs"], done[0]["as_of"]), ("down", DOWN, t0))
        self.assertEqual(done[0]["data"][0]["args"], {"stop": "42"})              # the old answer is still there
        self.assertFalse(done[0]["fresh"])
        async with self.http.get(str(self.hub_server.make_url("/api/aa/status")), headers={"Authorization": "Bearer test-token"}) as r:
            self.assertFalse((await r.json())["up"])
        # no token file yet (never started) says the same thing
        apianything_pc.TOKEN_FILE = Path(self.tmp.name) / "nope" / "serve-token"
        st, out = await self.call("POST", "/api/aa/call", {"site": "bus", "op": "arrivals", "args": {"stop": "42"}})
        self.assertIn(DOWN, out["error"])
        self.assertEqual(cid, 1)


class WordsTests(unittest.TestCase):
    def test_write_sounding_names(self):
        for name in ("postComment", "send_message", "deleteItem", "placeOrder", "orderFood", "renewLoan"):
            self.assertTrue(apianything_pc.looks_like_write(name), name)
        for name in ("searchBooks", "getHolds", "arrivals", "listItems", "myHolds"):
            self.assertFalse(apianything_pc.looks_like_write(name), name)

    def test_args_are_checked(self):
        self.assertEqual(apianything.clean_args({"q": " dune ", "page": 2, "empty": "", "none": None}), {"q": "dune", "page": 2})
        for bad in ([1, 2], {"q": {"a": 1}}, {"q": "x" * 501}):
            with self.assertRaises(apianything.AAError):
                apianything.clean_args(bad)


if __name__ == "__main__":
    unittest.main()
