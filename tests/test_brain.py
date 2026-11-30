# Second-brain tests: teams with standing orders, the Organizer agent, playbooks,
# disagreement flags, notebook, inbox, markdown export, morning card, remote lock.
# The Organizer (local llama-server) is replaced by a fake that answers by job type.

import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ["HUB_TOKEN"] = "test-token"
os.environ["HUB_WATCH_INTERVAL"] = "0.05"
os.environ["HUB_WATCH_TIMEOUT"] = "3"
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "hub"))
sys.path.insert(0, str(ROOT / "pi"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from aiohttp import ClientSession  # noqa: E402
from aiohttp.test_utils import TestServer  # noqa: E402

import app as pi  # noqa: E402
import brain  # noqa: E402
import hub  # noqa: E402
from test_hub import FakeProfile  # noqa: E402


class FakeOrganizer:
    def __init__(self):
        self.calls = []
        self.down = False

    async def __call__(self, app, cfg, system, user, as_json=False, images=None, **kw):
        self.calls.append(system[:40])
        if self.down:
            return None
        if "status brief" in system:
            return "## Goal\nFind out X\n## Where it stands\nTwo replies in."
        if "research notebook" in system:
            return {"findings": [{"text": "Sleep improves recall", "source": "gemini"}], "questions": ["How much sleep?"], "sources": ["Walker 2017"]}
        if "disagreements" in system:
            return {"conflicts": [{"point": "dose", "sides": ["claude says 5mg", "perplexity says 50mg"]}]}
        if "Pick the project" in system:
            return {"project": "Bio", "title": "Cell notes"}
        return "ORGANIZED: " + user[:40]


class Base(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        pi.DB_FILE = Path(self.tmp.name) / "memory.db"
        pi.CONFIG_FILE = Path(self.tmp.name) / "config.json"
        hub.LOG_FILE = Path(self.tmp.name) / "relays.jsonl"
        hub.profiles.clear(); hub.pending.clear(); hub.watches.clear(); hub.waiting.clear()
        self.org = FakeOrganizer()
        self._orig = brain.organizer
        brain.organizer = self.org
        self.hub_server = TestServer(hub.make_app())
        await self.hub_server.start_server()
        pi.CFG.update(hub_url=str(self.hub_server.make_url("")).rstrip("/"), hub_token="test-token",
                      llm_url="http://127.0.0.1:9", brain_dir=str(Path(self.tmp.name) / "brain"), backup_dir=str(Path(self.tmp.name) / "backups"), warm_up=False, worker_idle=0.05, pi_token="", assistant_auto=False, autopilot_on=False,
                      photo_ocr=False)     # the real words reader is slow; test_photoread turns it on with a fake
        self.pi_server = TestServer(pi.make_app())
        await self.pi_server.start_server()
        self.base = str(self.pi_server.make_url("")).rstrip("/")
        self.http = ClientSession()
        self.a = FakeProfile("main", {"gemini": {"replies": ["Gemini findings"], "busy": False}})
        self.b = FakeProfile("work", {"claude": {"replies": ["old"], "busy": False}, "perplexity": {"replies": [], "busy": False}})
        hub_base = str(self.hub_server.make_url("")).rstrip("/")
        await self.a.connect(self.http, hub_base)
        await self.b.connect(self.http, hub_base)
        while len(hub.profiles) < 2 or not all(p["tabs"] for p in hub.profiles.values()):
            await asyncio.sleep(0.02)

    async def asyncTearDown(self):
        brain.organizer = self._orig
        for p in (self.a, self.b):
            await p.ws.close()
        await self.http.close()
        await self.pi_server.close()
        await self.hub_server.close()
        self.tmp.cleanup()

    async def call(self, method, path, body=None, headers=None):
        async with self.http.request(method, self.base + path, json=body, headers=headers) as r:
            return r.status, await r.json()

    async def member(self, project, name, kind="tab", target="", role="", orders=""):
        st, out = await self.call("POST", "/api/team", {"project": project, "name": name, "kind": kind, "target": target, "role": role, "orders": orders})
        self.assertEqual(st, 200, out)
        return out["id"]

    async def until(self, check, tries=200):
        for _ in range(tries):
            got = await check()
            if got:
                return got
            await asyncio.sleep(0.03)
        self.fail("timed out waiting")

    async def jobs_settled(self):
        async def check():
            _, j = await self.call("GET", "/api/jobs")
            return all(x["status"] != "pending" for x in j["jobs"]) and j["jobs"]
        return await self.until(check)


class TeamTests(Base):
    async def test_each_member_gets_its_own_standing_orders(self):
        await self.call("POST", "/api/projects", {"name": "Sleep", "kind": "research"})
        c = await self.member("Sleep", "Auditor", target="work/claude", role="auditor", orders="Audit for errors.")
        p = await self.member("Sleep", "Checker", target="work/perplexity", role="fact-checker", orders="Fact-check with sources.")
        st, item = await self.call("POST", "/api/relay", {"from": "main/gemini", "members": [c, p], "project": "Sleep"})
        self.assertEqual(st, 200, item)
        st, _ = await self.call("POST", f"/api/relay/{item['id']}/confirm", {"project": "Sleep"})
        self.assertEqual(st, 200)
        sent = {tab: text for tab, text, _ in self.b.sent}
        self.assertTrue(sent["claude"].startswith("Audit for errors.\n\nGemini findings"))
        self.assertTrue(sent["perplexity"].startswith("Fact-check with sources.\n\nGemini findings"))

    async def test_bad_members_refused(self):
        st, out = await self.call("POST", "/api/team", {"project": "X", "name": "Nope", "kind": "tab", "target": "no-slash"})
        self.assertEqual(st, 400)
        st, out = await self.call("POST", "/api/team", {"project": "X", "name": "", "kind": "agent"})
        self.assertEqual(st, 400)

    async def test_organizer_member_runs_locally_and_feeds_the_notebook(self):
        await self.call("POST", "/api/projects", {"name": "Sleep", "kind": "research"})
        o = await self.member("Sleep", "Organizer", kind="agent", role="organizer", orders="Sort this into findings.")
        st, item = await self.call("POST", "/api/relay", {"from": "main/gemini", "members": [o], "project": "Sleep"})
        self.assertEqual(st, 200, item)
        self.assertTrue(item["id"].startswith("local-"))
        _, state = await self.call("GET", "/api/hub/state")
        self.assertIn(item["id"], [p["id"] for p in state["pending"]])
        await self.call("POST", f"/api/relay/{item['id']}/confirm", {"project": "Sleep"})
        await self.jobs_settled()
        _, notes = await self.call("GET", "/api/notes?project=Sleep")
        self.assertIn("agent", [n["kind"] for n in notes["notes"]])
        _, view = await self.call("GET", "/api/brain?project=Sleep")
        self.assertIn("Sleep improves recall", view["notebook"])
        self.assertIn("Walker 2017", view["notebook"])
        self.assertIn("Where it stands", view["brief"])
        folder = Path(self.tmp.name) / "brain" / "Sleep"
        self.assertIn("Sleep improves recall", (folder / "notebook.md").read_text(encoding="utf-8"))
        self.assertIn("Organizer", (folder / "team.md").read_text(encoding="utf-8"))


class FlowTests(Base):
    async def test_fan_out_disagreement_is_flagged(self):
        await self.call("POST", "/api/projects", {"name": "Dose", "kind": "research"})
        _, item = await self.call("POST", "/api/relay", {"from": "main/gemini", "to": ["work/claude", "work/perplexity"], "project": "Dose"})
        await self.call("POST", f"/api/relay/{item['id']}/confirm", {"project": "Dose"})

        async def flagged():
            await self.call("GET", "/api/hub/state")   # the Pi screen polls this; it files replies
            _, v = await self.call("GET", "/api/brain?project=Dose")
            return v if v["flags"] else None
        view = await self.until(flagged)
        self.assertEqual(view["flags"][0]["conflicts"][0]["point"], "dose")
        self.assertIn("Disagreements to check", view["notebook"])
        await self.call("POST", f"/api/flags/{view['flags'][0]['id']}/resolve", {})
        _, v = await self.call("GET", "/api/brain?project=Dose")
        self.assertEqual(v["flags"], [])

    async def test_playbook_one_tap_per_step(self):
        g = await self.member("Sleep", "Researcher", target="main/gemini", orders="Research this:")
        c = await self.member("Sleep", "Auditor", target="work/claude", orders="Audit:")
        st, pb = await self.call("POST", "/api/playbooks", {"project": "Sleep", "name": "Research then audit",
                                                            "steps": [{"members": [g]}, {"members": [c], "instruction": "Be strict."}]})
        self.assertEqual(st, 200, pb)
        st, run = await self.call("POST", "/api/runs", {"playbook": pb["id"], "question": "Does sleep help memory?"})
        self.assertEqual(st, 200, run)
        await self.call("POST", f"/api/relay/{run['pending']['id']}/confirm", {"project": "Sleep"})
        self.assertEqual(self.a.sent[-1][1], "Research this:\n\nDoes sleep help memory?")
        await asyncio.sleep(0.3)  # gemini "writes"
        st, nxt = await self.call("POST", f"/api/runs/{run['run']}/next", {})
        self.assertEqual(st, 200, nxt)
        self.assertEqual(nxt["pending"]["from"], "main/gemini")
        await self.call("POST", f"/api/relay/{nxt['pending']['id']}/confirm", {"project": "Sleep"})
        self.assertTrue(self.b.sent[-1][1].startswith("Audit:\n\nBe strict.\n\nanswer to: Research this:"))
        _, runs = await self.call("GET", "/api/runs?project=Sleep")
        self.assertEqual(runs["runs"], [])  # finished
        st, _ = await self.call("POST", f"/api/runs/{run['run']}/next", {})
        self.assertNotEqual(st, 200)

    async def test_cancelling_a_step_rewinds_the_run(self):
        g = await self.member("Sleep", "Researcher", target="main/gemini")
        _, pb = await self.call("POST", "/api/playbooks", {"project": "Sleep", "name": "one", "steps": [{"members": [g]}]})
        _, run = await self.call("POST", "/api/runs", {"playbook": pb["id"], "question": "Q?"})
        await self.call("POST", f"/api/relay/{run['pending']['id']}/cancel", {})
        _, runs = await self.call("GET", "/api/runs?project=Sleep")
        self.assertEqual([(r["step"], r["status"]) for r in runs["runs"]], [(0, "running")])
        st, again = await self.call("POST", f"/api/runs/{run['run']}/next", {})
        self.assertEqual(st, 200, again)

    async def test_playbook_rejects_members_from_other_projects(self):
        g = await self.member("Other", "Researcher", target="main/gemini")
        st, out = await self.call("POST", "/api/playbooks", {"project": "Sleep", "name": "x", "steps": [{"members": [g]}]})
        self.assertEqual(st, 400)


class InboxTests(Base):
    async def test_inbox_suggests_a_project_then_files_it(self):
        await self.call("POST", "/api/projects", {"name": "Bio", "kind": "school"})
        await self.call("POST", "/api/projects", {"name": "TARS"})
        st, out = await self.call("POST", "/api/inbox/text", {"kind": "voice", "text": "mitochondria make ATP"})
        self.assertEqual(st, 200)

        async def suggested():
            _, i = await self.call("GET", "/api/inbox")
            return i["items"][0] if i["items"] and i["items"][0]["suggested"] else None
        item = await self.until(suggested)
        self.assertEqual(item["suggested"], "Bio")
        st, _ = await self.call("POST", f"/api/inbox/{item['id']}/file", {"project": "Bio"})
        self.assertEqual(st, 200)
        _, notes = await self.call("GET", "/api/notes?project=Bio")
        self.assertEqual(notes["notes"][0]["kind"], "voice")
        _, i = await self.call("GET", "/api/inbox")
        self.assertEqual(i["items"], [])

    async def test_photo_is_saved_and_moved_into_the_project(self):
        await self.call("POST", "/api/projects", {"name": "Bio", "kind": "school"})
        async with self.http.post(self.base + "/api/inbox/photo?caption=Cell%20diagram", data=b"\xff\xd8fakejpeg",
                                  headers={"Content-Type": "image/jpeg"}) as r:
            iid = (await r.json())["id"]
        st, _ = await self.call("POST", f"/api/inbox/{iid}/file", {"project": "Bio"})
        self.assertEqual(st, 200)
        files = list((Path(self.tmp.name) / "brain" / "Bio" / "files").iterdir())
        self.assertEqual(len(files), 1)
        _, notes = await self.call("GET", "/api/notes?project=Bio")
        self.assertIn(f"![[{files[0].name}]]", notes["notes"][0]["text"])


class OrganizerDownAndAccess(Base):
    async def test_jobs_wait_when_the_organizer_is_down(self):
        self.org.down = True
        await self.call("POST", "/api/notes", {"project": "TARS", "text": "servo jitter at 5V"})

        async def tried():
            _, j = await self.call("GET", "/api/jobs")
            return j["jobs"] if j["jobs"] and all(x["tries"] >= 1 for x in j["jobs"]) else None
        jobs = await self.until(tried)
        self.assertTrue(all(x["status"] == "pending" for x in jobs))
        self.assertIn("didn't answer", jobs[0]["error"])

    async def test_morning_card_lists_changed_projects(self):
        await self.call("POST", "/api/notes", {"project": "TARS", "text": "new gearbox"})
        _, m = await self.call("GET", "/api/morning?since=0")
        self.assertEqual([p["project"] for p in m["projects"]], ["TARS"])
        self.assertEqual(m["projects"][0]["counts"], {"note": 1})

    async def test_remote_access_needs_the_token(self):
        fwd = {"X-Forwarded-For": "100.64.0.9"}
        st, out = await self.call("GET", "/api/projects", headers=fwd)
        self.assertEqual(st, 403)  # no pi_token set: remote is off
        pi.CFG["pi_token"] = "secret-pi"
        st, _ = await self.call("GET", "/api/projects", headers={**fwd, "Authorization": "Bearer wrong"})
        self.assertEqual(st, 401)
        st, _ = await self.call("GET", "/api/projects", headers={**fwd, "Authorization": "Bearer secret-pi"})
        self.assertEqual(st, 200)
        st, _ = await self.call("GET", "/api/projects")  # the Pi's own screen
        self.assertEqual(st, 200)


if __name__ == "__main__":
    unittest.main()
