# PC control: the Pi's signed requests, the PC hub passing them on, and the Windows PIN for unlocking.
# Run from pi-hub/:  hub\.venv\Scripts\python -m unittest tests.test_pclink -v

import hashlib
import hmac
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "hub"))
sys.path.insert(0, str(ROOT / "pi"))

from aiohttp import ClientSession, web  # noqa: E402
from aiohttp.test_utils import TestServer  # noqa: E402

import pclink  # noqa: E402
import cocolink_pc  # noqa: E402
import signins  # noqa: E402


def pclink_routes():
    app = web.Application()
    saved = dict(pclink._hooks)
    pclink.setup(app, None, {}, None, lambda r: True, lambda ch: None)
    pclink._hooks.clear(); pclink._hooks.update(saved)
    return list(app.router.routes())


class SignTests(unittest.TestCase):
    def test_header_is_time_nonce_and_a_mac_over_the_exact_request(self):
        secret = "ab" * 32
        h = pclink.sign_header(secret, "POST", "/remote/decide", b'{"x":1}', now=1000.0)
        ts, nonce, mac = h.split(".")
        self.assertEqual(ts, "1000000")
        want = hmac.new(bytes.fromhex(secret), f"POST\n/remote/decide\n{ts}\n{nonce}\n{hashlib.sha256(b'{\"x\":1}').hexdigest()}".encode(), hashlib.sha256).hexdigest()
        self.assertEqual(mac, want)
        self.assertNotEqual(nonce, pclink.sign_header(secret, "POST", "/remote/decide", b"", now=1000.0).split(".")[1])


class Bridge(unittest.IsolatedAsyncioTestCase):
    """A fake CocoClicky on a test port, the PC hub's routes, and pclink pointed at them."""

    async def asyncSetUp(self):
        self.dir = tempfile.TemporaryDirectory()
        signins.FILE = Path(self.dir.name) / "signins.json"
        cocolink_pc.LOG = Path(self.dir.name) / "unlock_log.jsonl"
        cocolink_pc._last["at"] = 0
        self.seen = []

        async def fake_coco(request):
            raw = await request.read()
            self.seen.append((request.method, request.path, request.headers.get("X-Remote-Sign", ""), raw))
            if request.path == "/remote/pair":
                return web.json_response({"ok": True, "code": "123456"})
            if request.path == "/remote/state":
                return web.json_response({"ok": True, "pending": [{"kind": "plan", "id": "p1", "hash": "h"}]})
            return web.json_response({"ok": True, "status": "approved"})

        coco = web.Application()
        coco.router.add_route("*", "/{tail:.*}", fake_coco)
        self.coco = TestServer(coco, host="127.0.0.1")
        await self.coco.start_server()
        cocolink_pc.COCO = f"http://127.0.0.1:{self.coco.port}"

        hub = web.Application()
        hub.add_routes(cocolink_pc.ROUTES)
        self.hub = TestServer(hub, host="127.0.0.1")
        await self.hub.start_server()

        self.cfg = {"hub_url": f"http://127.0.0.1:{self.hub.port}", "hub_token": "t", "pc_link_secret": ""}
        written = {}

        async def hub_call(app, method, path, body=None, timeout=45):
            async with app["http"].request(method, self.cfg["hub_url"] + path, json=body) as r:
                return await r.json()

        self.http = ClientSession()
        self.app = {"http": self.http}
        pclink._hooks.update(cfg=self.cfg, hub=hub_call, is_local=lambda r: True,
                             write_config=lambda ch: (self.cfg.update(ch), written.update(ch)), log=lambda *a: None, savings=None)

    async def asyncTearDown(self):
        await self.http.close()
        await self.hub.close()
        await self.coco.close()
        self.dir.cleanup()

    async def test_pairing_is_unsigned_then_every_call_is_signed_and_passed_on_unchanged(self):
        with self.assertRaises(pclink.LinkError):
            await pclink.coco(self.app, "GET", "/remote/state")          # not paired: nothing sent
        self.assertEqual(self.seen, [])
        out = await pclink.coco(self.app, "POST", "/remote/pair", {"device": "Pi Hub", "secret": "cd" * 32}, signed=False)
        self.assertEqual(out["code"], "123456")
        self.assertEqual(self.seen[-1][2], "")
        self.cfg["pc_link_secret"] = "cd" * 32
        await pclink.coco(self.app, "POST", "/remote/decide", {"kind": "plan", "id": "p1", "decision": "approve"})
        method, path, header, raw = self.seen[-1]
        ts, nonce, mac = header.split(".")
        want = hmac.new(bytes.fromhex("cd" * 32), pclink.signing_string("POST", "/remote/decide", ts, nonce, raw).encode(), hashlib.sha256).hexdigest()
        self.assertEqual((method, path, mac), ("POST", "/remote/decide", want))

    async def test_away_mode_goes_to_the_pc_signed(self):
        self.cfg["pc_link_secret"] = "cd" * 32
        out = await pclink.coco(self.app, "POST", "/remote/away", {"on": True, "by": "phone"})
        self.assertTrue(out["ok"])
        method, path, header, raw = self.seen[-1]
        self.assertEqual((method, path, json.loads(raw)), ("POST", "/remote/away", {"on": True, "by": "phone"}))
        self.assertEqual(len(header.split(".")), 3)
        self.assertIn("/api/pclink/away", [r.resource.canonical for r in pclink_routes()])

    async def test_the_hub_only_passes_on_remote_routes(self):
        async with self.http.get(self.cfg["hub_url"] + "/api/coco/kill") as r:
            self.assertEqual(r.status, 404)
        async with self.http.get(self.cfg["hub_url"] + "/api/coco/remote/../kill") as r:
            self.assertIn(r.status, (404, 400))

    @unittest.skipUnless(sys.platform == "win32", "Windows lock")
    async def test_the_pin_is_locked_on_the_pc_and_released_at_most_once_a_minute(self):
        async with self.http.post(self.cfg["hub_url"] + "/api/pc-unlock/save", json={"pin": "482913"}) as r:
            self.assertEqual((await r.json())["saved"], True)
        self.assertNotIn("482913", signins.FILE.read_text())
        async with self.http.post(self.cfg["hub_url"] + "/api/pc-unlock/release", json={"by": "phone"}) as r:
            self.assertEqual((await r.json())["pin"], "482913")
        async with self.http.post(self.cfg["hub_url"] + "/api/pc-unlock/release", json={"by": "phone"}) as r:
            self.assertEqual(r.status, 429)
        self.assertIn("pin-released", cocolink_pc.LOG.read_text())
        self.assertNotIn("482913", cocolink_pc.LOG.read_text())


if __name__ == "__main__":
    unittest.main()
