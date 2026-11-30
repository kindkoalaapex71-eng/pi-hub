# "Open my tabs": a task's pages opened on the PC in one named, coloured Chrome tab group (pi/workspace.py, the hub's
# /api/groups routes and the Relay extension 0.4.0). The Chrome profiles are test_brain's fakes, taught the three
# group commands. Nothing real is opened, and the tests check that nothing is ever typed into a tab.

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_brain  # noqa: E402
from test_brain import Base  # noqa: E402
from test_hub import FakeProfile  # noqa: E402

import app as pi  # noqa: E402
import assistant  # noqa: E402
import coding  # noqa: E402
import factory  # noqa: E402
import hub  # noqa: E402
import vault  # noqa: E402
import workspace  # noqa: E402


class GroupProfile(FakeProfile):
    """A fake Chrome profile on extension 0.4.0: it also opens, closes and lists tab groups. Opening a chat item
    registers it under its name, like the real extension, so it shows up as an open tab in the hub's state."""

    version = "0.4.0"

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.groups, self.group_cmds = {}, []

    async def connect(self, session, base):
        self.ws = await session.ws_connect(f"{base}/ws?profile={self.name}&token=test-token")
        await self.push()
        self.task = asyncio.create_task(self.loop())

    async def push(self):
        await self.ws.send_json({"type": "tabs", "tabs": [{"name": n, "host": t.get("host", "x"), "open": t.get("open", True)} for n, t in self.tabs.items()], "version": self.version})

    async def loop(self):
        async for msg in self.ws:
            cmd = msg.json()
            if cmd["action"] not in ("open_group", "close_group", "list_groups"):
                await self._one(cmd)
                continue
            self.group_cmds.append(cmd)
            if cmd["action"] == "open_group":
                g = self.groups.setdefault(cmd["title"], {"color": cmd["color"], "urls": [], "collapsed": False})
                for it in cmd["urls"]:
                    url = it["url"] if isinstance(it, dict) else it
                    if url not in g["urls"]:
                        g["urls"].append(url)
                    if isinstance(it, dict) and it.get("name"):
                        self.tabs.setdefault(it["name"], {"replies": [], "busy": False})["open"] = True
                out = {"ok": True, "title": cmd["title"], "opened": len(cmd["urls"]), "reused": 0, "refused": [], "skipped": [], "chats": []}
                await self.push()
            elif cmd["action"] == "close_group":
                g = self.groups.get(cmd["title"])
                n = len(g["urls"]) if g else 0
                if g and cmd["mode"] == "collapse":
                    g["collapsed"] = True
                elif g:
                    del self.groups[cmd["title"]]
                out = {"ok": True, "groups": 1 if g else 0, "tabs": 0 if cmd["mode"] == "collapse" else n, "mode": cmd["mode"]}
            else:
                out = {"ok": True, "groups": [{"title": t, "color": g["color"], "collapsed": g["collapsed"], "tabs": len(g["urls"]), "hosts": []} for t, g in self.groups.items()]}
            await self.ws.send_json({"type": "result", "id": cmd["id"], **out})

    async def _one(self, cmd):
        tab = self.tabs.get(cmd.get("tab"))
        if tab is None or tab.get("open") is False:
            out = {"ok": False, "error": f'The tab "{cmd.get("tab")}" is not open in this Chrome profile'}
        elif cmd["action"] == "grab":
            out = {"ok": True, "text": (tab["replies"] or [""])[-1], "busy": tab["busy"]}
        else:
            self.sent.append((cmd["tab"], cmd["text"], cmd["submit"]))
            if cmd["submit"]:
                asyncio.create_task(self.write(tab, cmd["text"]))
            out = {"ok": True, "submitted": "button"}
        await self.ws.send_json({"type": "result", "id": cmd["id"], **out})


class WorkspaceBase(Base):
    async def asyncSetUp(self):
        old, test_brain.FakeProfile = test_brain.FakeProfile, GroupProfile
        try:
            await super().asyncSetUp()
        finally:
            test_brain.FakeProfile = old
        pi.CFG.update(workspace_wait=2, workspace_poll=0.05, workspace_auto=False)
        self.addCleanup(pi.CFG.pop, "workspace_auto", None)

    def group(self, profile, part):
        return next((t for t in profile.groups if part in t), None)

    def nothing_typed(self):
        self.assertEqual(self.a.sent + self.b.sent, [], "a workspace must never type into a tab")


class HubGroupRoutes(WorkspaceBase):
    async def hub_call(self, path, body=None, token="test-token"):
        base = str(self.hub_server.make_url("")).rstrip("/")
        async with self.http.request("POST" if body is not None else "GET", base + path, json=body,
                                     headers={"Authorization": "Bearer " + token} if token else {}) as r:
            return r.status, await r.json()

    async def test_only_web_pages_open_capped_at_twelve_in_a_named_group(self):
        urls = ["file:///C:/secret.txt", "chrome://settings", "javascript:alert(1)", "data:text/html,hi", "https://user:pw@evil.com/"]
        urls += [f"https://site{i}.com/page" for i in range(14)]
        st, out = await self.hub_call("/api/groups/open", {"profile": "main", "title": "Essay", "color": "green", "urls": urls})
        self.assertEqual(st, 200, out)
        self.assertEqual(len(out["refused"]), 5)
        self.assertTrue(out["cut"])
        cmd = self.a.group_cmds[-1]
        self.assertEqual(cmd["title"], "PiHub · Essay")
        self.assertEqual(cmd["color"], "green")
        self.assertEqual(len(cmd["urls"]), hub.GROUP_MAX)
        self.assertTrue(all(u.startswith("https://site") for u in cmd["urls"]))
        st, out = await self.hub_call("/api/groups/open", {"profile": "main", "title": "x", "urls": ["javascript:alert(1)"]})
        self.assertEqual(st, 400)
        self.assertIn("http and https", out["error"])

    async def test_same_token_and_a_new_enough_extension_are_required(self):
        st, _ = await self.hub_call("/api/groups/open", {"profile": "main", "title": "x", "urls": ["https://a.com"]}, token="")
        self.assertEqual(st, 401)
        st, _ = await self.hub_call("/api/groups", token="wrong")
        self.assertEqual(st, 401)
        hub.profiles["main"]["version"] = "0.3.2"
        st, out = await self.hub_call("/api/groups/open", {"profile": "main", "title": "x", "urls": ["https://a.com"]})
        self.assertEqual(st, 502)
        self.assertIn("Reload the Research Hub Relay extension", out["error"])

    async def test_close_collapse_and_list(self):
        await self.hub_call("/api/groups/open", {"profile": "work", "title": "Lab", "urls": ["https://a.com"]})
        st, out = await self.hub_call("/api/groups")
        self.assertEqual([g["title"] for g in out["groups"]], ["PiHub · Lab"])
        st, out = await self.hub_call("/api/groups/close", {"title": "Lab", "mode": "collapse"})
        self.assertEqual(st, 200, out)
        self.assertTrue(self.b.groups["PiHub · Lab"]["collapsed"])
        await self.hub_call("/api/groups/close", {"title": "Lab"})
        self.assertEqual(self.b.groups, {})
        self.nothing_typed()

    def test_github_page_never_carries_a_token(self):
        self.assertEqual(hub.github_page("https://x-access-token:abc123@github.com/hari/tars.git"), "https://github.com/hari/tars")
        self.assertEqual(hub.github_page("git@github.com:hari/traffic-bot.git"), "https://github.com/hari/traffic-bot")
        self.assertEqual(hub.github_page("https://gitlab.com/hari/x.git"), "")

    async def test_repo_links_from_the_remote_and_configured_previews(self):
        tmp = Path(self.tmp.name) / "code" / "site"
        tmp.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(tmp)], check=True)
        subprocess.run(["git", "-C", str(tmp), "remote", "add", "origin", "https://tok:secret@github.com/hari/site.git"], check=True)
        cfg = Path(self.tmp.name) / "repos.json"
        cfg.write_text(json.dumps({"roots": [], "repos": [{"name": "site", "path": str(tmp)}],
                                   "previews": {"site": ["http://localhost:5173", "https://example.com", "file:///x"]}}))
        old, coding.CONFIG = coding.CONFIG, cfg
        self.addCleanup(setattr, coding, "CONFIG", old)
        st, out = await self.hub_call("/api/repo-links?name=site")
        self.assertEqual(st, 200, out)
        self.assertEqual(out, {"github": "https://github.com/hari/site", "previews": ["http://localhost:5173"]})


class TaskWorkspaces(WorkspaceBase):
    async def test_a_flow_opens_its_teammates_chat_sites_and_waits_for_a_missing_one(self):
        await self.call("POST", "/api/projects", {"name": "Sleep", "kind": "research"})
        await self.member("Sleep", "Gemini", target="main/gemini")
        await self.member("Sleep", "Claude", target="work/claude")
        await self.member("Sleep", "ChatGPT", target="main/chatgpt")          # never connected: not open in Chrome
        _, f = await self.call("POST", "/api/flows", {"project": "Sleep", "question": "How does sleep affect memory?", "kind": "everyone"})
        fid = f["flow"]["id"]
        st, p = await self.call("GET", f"/api/workspace/plan?kind=flow&id={fid}")
        self.assertEqual(st, 200, p)
        self.assertEqual(p["title"], "PiHub · Research: How does sleep affect memory?")
        self.assertEqual(p["missing"], ["main/chatgpt"])
        self.assertIn({"url": "https://chatgpt.com/", "label": "ChatGPT", "chat": "main/chatgpt"}, p["tabs"])
        st, out = await self.call("POST", "/api/workspace/open", {"kind": "flow", "id": fid, "carry_on": True})
        self.assertEqual(st, 200, out)
        self.assertEqual(out["still_missing"], [])
        self.assertEqual(out["carried_on"], "The tabs are open. Tap Go when you're ready.")
        main = self.a.group_cmds[-1]
        self.assertEqual(sorted(i["name"] for i in main["urls"]), ["chatgpt", "gemini"])     # each chat tab in its own profile
        self.assertEqual([i["name"] for i in self.b.group_cmds[-1]["urls"]], ["claude"])
        _, p = await self.call("GET", f"/api/workspace/plan?kind=flow&id={fid}&groups=1")
        self.assertEqual(p["missing"], [])
        self.assertTrue(p["group_open"])
        self.nothing_typed()

    async def test_a_flow_that_failed_for_a_missing_tab_carries_on_once_it_is_open(self):
        await self.call("POST", "/api/projects", {"name": "Bio", "kind": "research"})
        await self.member("Bio", "ChatGPT", target="main/chatgpt")
        _, f = await self.call("POST", "/api/flows", {"project": "Bio", "question": "What is ATP?", "kind": "everyone"})
        fid = f["flow"]["id"]
        st, out = await self.call("POST", f"/api/flows/{fid}/go", {})
        self.assertNotEqual(st, 200)                                            # its only tab isn't open
        st, out = await self.call("POST", "/api/workspace/open", {"kind": "flow", "id": fid, "carry_on": True})
        self.assertEqual(st, 200, out)
        self.assertIn("sent again", out["carried_on"])
        self.assertEqual([t for t, _, _ in self.a.sent], ["chatgpt"])           # the flow's own step, sent once, by the flow
        with pi.db() as c:
            self.assertEqual(c.execute("SELECT status FROM flows WHERE id=?", (fid,)).fetchone()[0], "running")

    async def test_a_ticket_opens_its_crew_tabs_and_a_failed_one_goes_back_in_line(self):
        with pi.db() as c:
            tid = factory.add(c, "site", "Fix the header", "- header fits")
            c.execute("UPDATE factory_tickets SET mode='crew', crew=?, state='failed', why=? WHERE id=?",
                      (json.dumps({"mode": "crew", "builder": "agent:claude", "members": ["tab:main/gemini", "tab:main/chatgpt", "cli:gemini"]}),
                       "No one in the crew could do it: ChatGPT chat tab (main) its tab isn't open", tid))
        _, p = await self.call("GET", f"/api/workspace/plan?kind=ticket&id={tid}")
        self.assertEqual(p["chats"], ["main/gemini", "main/chatgpt"])
        self.assertEqual(p["missing"], ["main/chatgpt"])
        self.assertEqual(p["color"], "green")
        st, out = await self.call("POST", "/api/workspace/open", {"kind": "ticket", "id": tid, "carry_on": True})
        self.assertEqual(st, 200, out)
        self.assertEqual(out["carried_on"], "Back in line with the tab open.")
        with pi.db() as c:
            self.assertIn("Back in line", c.execute("SELECT text FROM factory_events WHERE ticket=? ORDER BY id DESC", (tid,)).fetchone()[0])
        self.nothing_typed()

    async def test_a_mission_opens_its_links_and_the_projects_vault_links(self):
        await self.call("POST", "/api/projects", {"name": "TARS", "kind": "general"})
        st, out = await self.call("POST", "/api/missions", {"project": "TARS", "goal": "Walk"})
        self.assertEqual(st, 200, out)
        st, out = await self.call("POST", "/api/workspace/links", {"project": "TARS", "url": "javascript:alert(1)"})
        self.assertEqual(st, 400)
        st, out = await self.call("POST", "/api/workspace/links", {"project": "TARS", "url": "https://docs.example.com/servo", "title": "Servo docs"})
        self.assertEqual([x["title"] for x in out["links"]], ["Servo docs"])
        with pi.db() as c:
            vault.add_link(c, {"url": "https://parts.example.com/legs", "title": "Legs", "project": "General", "tags": "tars, robots"})
            vault.add_link(c, {"url": "https://other.example.com/", "title": "Unrelated", "project": "General"})
        _, p = await self.call("GET", "/api/workspace/plan?kind=mission&id=TARS")
        self.assertEqual([t["url"] for t in p["tabs"]], ["https://docs.example.com/servo", "https://parts.example.com/legs"])
        st, out = await self.call("POST", "/api/workspace/open", {"kind": "mission", "id": "TARS", "profile": "work"})
        self.assertEqual(st, 200, out)
        self.assertEqual(self.b.group_cmds[-1]["title"], "PiHub · Mission: TARS")
        self.assertEqual(self.b.group_cmds[-1]["color"], "purple")
        st, out = await self.call("POST", "/api/workspace/close", {"kind": "mission", "id": "TARS", "mode": "collapse"})
        self.assertEqual(st, 200, out)
        self.assertTrue(self.b.groups["PiHub · Mission: TARS"]["collapsed"])
        st, out = await self.call("POST", "/api/workspace/close", {"kind": "mission", "id": "TARS"})
        self.assertNotIn("PiHub · Mission: TARS", self.b.groups)
        self.nothing_typed()

    async def assistant_tool(self, args):
        state = {"workspaces": [], "app": self.pi_server.app}
        said = await assistant.one_tool(pi.db, None, "open_workspace", args, "General", [], state, set())
        return said, state["workspaces"]

    async def test_the_assistant_proposes_tabs_and_they_open_on_a_tap(self):
        said, cards = await self.assistant_tool({"title": "Science fair poster", "urls": ["https://canva.com/", "file:///C:/x", "docs.google.com/document/d/1"]})
        self.assertIn("waiting", said)
        card = cards[0]
        self.assertFalse(card["opened"])
        self.assertEqual([t["url"] for t in card["tabs"]], ["https://canva.com/", "https://docs.google.com/document/d/1"])
        self.assertEqual(len(card["refused"]), 1)
        self.assertEqual(self.a.group_cmds + self.b.group_cmds, [])           # nothing opens until the tap
        st, out = await self.call("POST", "/api/workspace/open", {"kind": "assistant", "id": card["id"]})
        self.assertEqual(st, 200, out)
        self.assertIn("PiHub · Science fair poster", self.a.groups)
        self.assertIn("open_workspace", [t["function"]["name"] for t in [workspace.TOOL]])

    async def test_with_the_setting_on_the_assistants_tabs_open_right_away(self):
        pi.CFG["workspace_auto"] = True
        said, cards = await self.assistant_tool({"title": "TARS build", "urls": ["https://github.com/"]})
        self.assertIn("done", said)
        self.assertTrue(cards[0]["opened"])
        self.assertIn("PiHub · TARS build", self.a.groups)
        self.nothing_typed()

    async def test_the_setting_is_on_the_settings_page_and_off_by_default(self):
        _, out = await self.call("GET", "/api/settings")
        s = next(x for x in out["settings"] if x["key"] == "workspace_auto")
        self.assertEqual(s["type"], "bool")
        self.assertFalse(s["set"])


class Pieces(unittest.TestCase):
    def test_addresses(self):
        for bad in ("file:///etc/passwd", "chrome://settings", "javascript:alert(1)", "data:text/html,x", "https://a:b@x.com/", "", "ftp://x.com"):
            with self.assertRaises(workspace.WorkspaceError, msg=bad):
                workspace.clean_url(bad)
        self.assertEqual(workspace.clean_url("github.com/hari/tars"), "https://github.com/hari/tars")
        kept, refused = workspace.clean_tabs([f"https://a.com/{i}" for i in range(20)] + ["https://a.com/1/"])
        self.assertEqual(len(kept), workspace.MAX_TABS)
        self.assertEqual(workspace.chat_url("main/gemini", "gemini.google.com"), "https://gemini.google.com/")
        self.assertEqual(workspace.chat_url("work/my-gpt", ""), "https://chatgpt.com/")
        self.assertEqual(workspace.chat_url("work/notes", "x"), "")
        self.assertEqual(workspace.full_title("PiHub · PiHub · x"[8:]), "PiHub · x")


if __name__ == "__main__":
    unittest.main()
