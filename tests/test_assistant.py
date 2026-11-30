# The assistant: it looks things up with tools, shows changes before making them, remembers what it's told,
# keeps office notes away from an online brain, and talks to whichever brain is set.
# The brain here is a script that answers in a fixed order, or a pretend web server. Nothing real is contacted.

import json
import sys
import time
import unittest
from pathlib import Path

from aiohttp import web
from aiohttp.test_utils import TestServer

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_brain import Base  # noqa: E402

import app as pi  # noqa: E402
import assistant  # noqa: E402


def call(tool, **args):
    return {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "function": {"name": tool, "arguments": json.dumps(args)}}]}


def say(text):
    return {"role": "assistant", "content": text}


class Script:
    """Stands in for the brain: gives its replies in order and keeps what it was sent."""
    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    async def __call__(self, app, cfg, messages, tools=None, **kw):
        self.seen.append([dict(m) for m in messages])
        self.tools = tools
        return self.replies.pop(0), {"prompt_tokens": 100, "completion_tokens": 20}

    def tool_results(self):
        return [json.loads(m["content"]) for m in self.seen[-1] if m["role"] == "tool"]


class AssistantTests(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.real_chat = assistant.chat
        self.keep = {k: pi.CFG.get(k, "") for k in ("assistant_url", "assistant_model", "assistant_key")}
        pi.CFG.update({"assistant_url": "", "assistant_model": "", "assistant_key": ""})

    async def asyncTearDown(self):
        assistant.chat = self.real_chat
        pi.CFG.update(self.keep)
        await super().asyncTearDown()

    def brain(self, *replies):
        assistant.chat = Script(*replies)
        return assistant.chat

    async def test_it_answers_from_saved_notes_and_says_where_they_came_from(self):
        await self.call("POST", "/api/projects", {"name": "Chemistry", "kind": "school"})
        nid = pi.add_note("Chemistry", "note", "Titration lab: the endpoint is the first pink that stays for 30 seconds")
        b = self.brain(call("search_memory", query="titration endpoint"), say("The endpoint is the first pink that stays 30 seconds (Chemistry)."))
        st, out = await self.call("POST", "/api/assistant", {"text": "when is the titration done?", "project": "Chemistry", "screen": "School > Chemistry",
                                                             "history": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}, {"role": "tool", "content": "x"}]})
        self.assertEqual(st, 200)
        self.assertIn("first pink", out["reply"])
        self.assertEqual([(s["id"], s["project"]) for s in out["sources"]], [(nid, "Chemistry")])
        first = b.seen[0]
        self.assertEqual([m["role"] for m in first], ["system", "user", "assistant", "user"])          # history kept, odd roles dropped
        self.assertIn("On screen: School > Chemistry", first[-1]["content"]); self.assertIn("'Chemistry'", first[-1]["content"])
        names = {t["function"]["name"] for t in b.tools}
        self.assertTrue({"search_memory", "whats_due", "add_deadline", "remember", "open_screen", "grades"} <= names)
        st, home = await self.call("GET", "/api/assistant/home")
        self.assertEqual((home["today"]["questions"], home["today"]["tokens_in"]), (1, 200))
        st, out = await self.call("POST", "/api/assistant", {"text": "  "})
        self.assertEqual(st, 502)

    async def test_a_change_waits_for_a_tap_and_happens_once(self):
        await self.call("POST", "/api/projects", {"name": "Chemistry", "kind": "school"})
        b = self.brain(call("add_deadline", title="Lab report", due="2031-03-14", project="chemistry", kind="assignment"), say("Tap to add it."))
        st, out = await self.call("POST", "/api/assistant", {"text": "add the lab report for march 14 2031"})
        self.assertEqual(len(out["proposals"]), 1)
        self.assertEqual(out["proposals"][0]["label"], 'Add "Lab report" to Chemistry, due Fri 14 Mar')                # the class name was matched to the real one
        self.assertIn("waiting", b.tool_results()[0])
        st, dl = await self.call("GET", "/api/deadlines")
        self.assertEqual(dl["deadlines"], [])                                                                          # nothing happened yet
        st, done = await self.call("POST", "/api/assistant/do", {"id": out["proposals"][0]["id"]})
        self.assertEqual((st, done["said"]), (200, 'Done: Add "Lab report" to Chemistry, due Fri 14 Mar'))
        st, dl = await self.call("GET", "/api/deadlines")
        self.assertEqual([(d["title"], d["project"]) for d in dl["deadlines"]], [("Lab report", "Chemistry")])
        st, again = await self.call("POST", "/api/assistant/do", {"id": out["proposals"][0]["id"]})
        self.assertEqual(st, 502)                                                                                      # a second tap does nothing
        self.assertEqual(len((await self.call("GET", "/api/deadlines"))[1]["deadlines"]), 1)

        self.brain(call("create_project", name="Robotics", kind="school"), say("ok"))
        st, out = await self.call("POST", "/api/assistant", {"text": "make a robotics class"})
        self.assertEqual(out["proposals"][0]["label"], "Make a new class called Robotics")
        await self.call("POST", "/api/assistant/drop", {"id": out["proposals"][0]["id"]})
        st, _ = await self.call("POST", "/api/assistant/do", {"id": out["proposals"][0]["id"]})
        self.assertEqual(st, 502)
        st, pr = await self.call("GET", "/api/projects")
        self.assertNotIn("Robotics", pr["projects"])

    async def test_bad_requests_from_the_brain_go_back_to_it_and_change_nothing(self):
        await self.call("POST", "/api/projects", {"name": "Chemistry", "kind": "school"})
        b = self.brain(call("add_deadline", title="Essay", due="sometime soon", project="Chemistry"),
                       call("add_deadline", title="Essay", due="2031-01-10", project="Underwater Basket Weaving"),
                       call("open_screen", realm="mars"), call("no_such_tool"), say("I couldn't add that."))
        st, out = await self.call("POST", "/api/assistant", {"text": "add an essay"})
        self.assertEqual((st, out["proposals"], out["go"]), (200, [], []))
        errors = [r["error"] for r in b.tool_results()]
        self.assertIn("Say when", errors[0]); self.assertIn("no class or project called", errors[1]); self.assertIn("realm must be", errors[2]); self.assertIn("No tool called", errors[3])
        b = self.brain(*[call("whats_due") for _ in range(8)])                                                         # a brain stuck in a loop is stopped
        st, out = await self.call("POST", "/api/assistant", {"text": "tell me everything about everything"})
        # the loop guard stops it on the third identical call with an identical answer, and says so (pi/loopguard.py)
        self.assertEqual((st, len(b.seen)), (200, 3)); self.assertIn("I stopped there", out["reply"])

    async def test_it_remembers_what_you_tell_it_and_you_can_make_it_forget(self):
        await self.call("POST", "/api/projects", {"name": "Chemistry", "kind": "school"})
        self.brain(call("remember", text="Ms R takes late work  until Sunday night"), say("Got it."))
        st, out = await self.call("POST", "/api/assistant", {"text": "by the way ms r takes late work until sunday night", "project": "Chemistry"})
        self.assertEqual(out["remembered"], ["Ms R takes late work until Sunday night"])
        b = self.brain(call("remember", text="Ms R takes late work until Sunday night"), say("Already had it."))
        await self.call("POST", "/api/assistant", {"text": "keep that in mind again"})
        self.assertIn("- Ms R takes late work until Sunday night (Chemistry)", b.seen[0][-1]["content"])                # it's in what the brain is told
        st, home = await self.call("GET", "/api/assistant/home")
        self.assertEqual([(m["text"], m["project"]) for m in home["memory"]], [("Ms R takes late work until Sunday night", "Chemistry")])     # not saved twice
        st, out = await self.call("POST", "/api/assistant/forget", {"id": home["memory"][0]["id"]})
        self.assertEqual(out["memory"], [])

    async def test_an_online_brain_never_gets_office_notes(self):
        nid = pi.add_note("Kind Koalas", "source", "Volunteer roster notes about the spring drive")
        pi.add_note("Bio", "note", "Spring drive poster idea for bio club")
        with pi.db() as c:
            c.execute("INSERT INTO mystuff (key, project, note_id, type, place, hash, added) VALUES ('k', 'Kind Koalas', ?, 'md', 'office', 'h', 1)", (nid,))
        b = self.brain(call("search_memory", query="spring drive"), call("get_brief", project="Kind Koalas"), say("Here's the poster idea."))
        st, out = await self.call("POST", "/api/assistant", {"text": "spring drive?"})
        self.assertEqual({s["project"] for s in out["sources"]}, {"Bio", "Kind Koalas"}); self.assertEqual(out["left_out"], "")      # the Pi's own brain may read everything
        pi.CFG.update({"assistant_url": "https://openrouter.ai/api", "assistant_model": "thinkingmachines/inkling-2-mini", "assistant_key": "sk-test"})
        b = self.brain(call("search_memory", query="spring drive"), call("get_brief", project="Kind Koalas"), say("Here's the poster idea."))
        st, out = await self.call("POST", "/api/assistant", {"text": "spring drive?"})
        self.assertEqual([s["project"] for s in out["sources"]], ["Bio"])
        self.assertNotIn("Volunteer roster", json.dumps(b.seen)); self.assertIn("can't be read by an online brain", json.dumps(b.seen))
        self.assertIn("left out", out["left_out"]); self.assertEqual(out["brain"], "inkling 2 mini (online)")

    async def test_the_rundown_uses_no_brain(self):
        await self.call("POST", "/api/projects", {"name": "Calculus", "kind": "school"})
        await self.call("POST", "/api/deadlines", {"project": "Calculus", "title": "Unit 6 quiz", "kind": "exam", "due": time.time() + 20 * 3600})
        await self.call("POST", "/api/deadlines", {"project": "Calculus", "title": "Problem set", "kind": "assignment", "due": time.time() + 5 * 86400})
        b = self.brain()
        st, home = await self.call("GET", "/api/assistant/home")
        self.assertEqual([d["title"] for d in home["rundown"]["due"]], ["Unit 6 quiz"]); self.assertEqual(home["rundown"]["later"], 1)
        self.assertIn(home["rundown"]["title"], ("This morning", "This afternoon", "This evening"))
        self.assertTrue(home["rundown"]["ask"]["q"]); self.assertEqual(b.seen, [])
        self.assertEqual(home["brain"], {"name": "The Pi's own brain", "local": True, "own": True, "model": "", "url": "", "has_key": False, "relay": False, "fell_back": ""})

    async def test_picking_a_brain(self):
        st, out = await self.call("POST", "/api/assistant/brain", {"pick": "inkling"})
        self.assertEqual(st, 502)                                                                                      # online needs a key
        st, out = await self.call("POST", "/api/assistant/brain", {"pick": "inkling", "key": "sk-secret-123"})
        self.assertEqual(out["brain"], {"name": "inkling 2 mini (online)", "local": False, "own": False, "model": "thinkingmachines/inkling-2-mini", "url": "https://openrouter.ai/api", "has_key": True, "relay": False, "fell_back": ""})
        st, home = await self.call("GET", "/api/assistant/home")
        st, settings = await self.call("GET", "/api/settings")
        self.assertNotIn("sk-secret-123", json.dumps(home) + json.dumps(settings))                                      # the key is never sent back
        st, out = await self.call("POST", "/api/assistant/brain", {"pick": "custom", "url": "http://192.168.1.20:11434", "model": "inkling-2-mini"})
        self.assertEqual((out["brain"]["local"], out["brain"]["name"], out["brain"]["has_key"]), (True, "inkling 2 mini", False))
        for bad in ({"pick": "custom", "url": "my pc"}, {"pick": "nope"}):
            st, out = await self.call("POST", "/api/assistant/brain", bad)
            self.assertEqual(st, 502)
        st, out = await self.call("POST", "/api/assistant/brain", {"pick": "own"})
        self.assertTrue(out["brain"]["own"])
        for url, local in (("http://127.0.0.1:8080", True), ("http://localhost:11434/v1", True), ("http://100.101.102.103:8080", True), ("http://desk.local:8080", True),
                           ("https://openrouter.ai/api", False), ("https://api.example.com/v1", False), ("http://8.8.8.8", False)):
            self.assertEqual(assistant.is_local(url), local, url)
        self.assertEqual(assistant.endpoint("https://openrouter.ai/api/"), "https://openrouter.ai/api/v1/chat/completions")
        self.assertEqual(assistant.endpoint("http://localhost:11434/v1"), "http://localhost:11434/v1/chat/completions")

    async def test_talking_to_a_real_shaped_brain(self):
        got = {}

        async def completions(request):
            got["auth"] = request.headers.get("Authorization"); got["body"] = await request.json()
            if got["auth"] != "Bearer good":
                return web.json_response({"error": {"message": "bad key"}}, status=401)
            return web.json_response({"choices": [{"message": {"role": "assistant", "content": "<think>they want one word</think>\nready"}}], "usage": {"prompt_tokens": 9, "completion_tokens": 3}})

        fake = web.Application(); fake.router.add_post("/v1/chat/completions", completions)
        server = TestServer(fake); await server.start_server()
        try:
            pi.CFG.update({"assistant_url": str(server.make_url("")).rstrip("/"), "assistant_model": "inkling-2-mini", "assistant_key": "good"})
            st, out = await self.call("POST", "/api/assistant/test", {})
            self.assertEqual((st, out["message"]), (200, "inkling 2 mini is working. It said: ready"))                   # its thinking is not shown
            self.assertEqual((got["auth"], got["body"]["model"]), ("Bearer good", "inkling-2-mini"))
            st, out = await self.call("POST", "/api/assistant", {"text": "hello"})
            self.assertEqual(out["reply"], "ready")
            pi.CFG["assistant_key"] = "wrong"
            st, out = await self.call("POST", "/api/assistant", {"text": "hello"})
            self.assertEqual(st, 502); self.assertIn("refused the key", out["error"])
        finally:
            await server.close()
        st, out = await self.call("POST", "/api/assistant", {"text": "hello"})                                           # nothing is listening there any more
        self.assertEqual(st, 502); self.assertIn("isn't answering", out["error"])


if __name__ == "__main__":
    unittest.main()
