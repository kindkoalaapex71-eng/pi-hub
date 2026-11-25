# The live assistant: what it's doing and the answer so far arrive as they happen.
# The brain is a pretend web server that streams the way real ones do. Nothing real is contacted.

import json
import sys
import unittest
from pathlib import Path

from aiohttp import web
from aiohttp.test_utils import TestServer

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_brain import Base  # noqa: E402

import app as pi  # noqa: E402
import assistant  # noqa: E402


def sse(*chunks):
    return "".join("data: " + (c if isinstance(c, str) else json.dumps(c)) + "\n\n" for c in chunks)


def words(*pieces):
    return [{"choices": [{"delta": {"content": p}}]} for p in pieces]


class StreamTests(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.keep = {k: pi.CFG.get(k, "") for k in ("assistant_url", "assistant_model", "assistant_key")}
        self.turns, self.got = [], []

        async def completions(request):
            body = await request.json()
            self.got.append(body)
            turn = self.turns.pop(0)
            if isinstance(turn, tuple):                                   # (status, json): an error, or a brain that answers in one piece
                return web.json_response(turn[1], status=turn[0])
            resp = web.StreamResponse(headers={"Content-Type": "text/event-stream"})
            await resp.prepare(request)
            await resp.write(turn.encode())
            return resp

        fake = web.Application(); fake.router.add_post("/v1/chat/completions", completions)
        self.brain = TestServer(fake); await self.brain.start_server()
        pi.CFG.update({"assistant_url": str(self.brain.make_url("")).rstrip("/"), "assistant_model": "inkling-2-mini", "assistant_key": "good"})

    async def asyncTearDown(self):
        await self.brain.close()
        pi.CFG.update(self.keep)
        await super().asyncTearDown()

    async def ask(self, body):
        async with self.http.post(self.base + "/api/assistant/stream", json=body) as r:
            self.assertEqual(r.status, 200)
            return [json.loads(line) for line in (await r.text()).splitlines() if line.strip()]

    async def test_steps_and_words_arrive_as_they_happen(self):
        nid = pi.add_note("Chemistry", "note", "Titration: the endpoint is the first pink that stays 30 seconds")
        self.turns = [
            sse({"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "call_1", "function": {"name": "search_memory", "arguments": ""}}]}}]},      # a tool call arrives in pieces
                {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "{\"query\": \"titra"}}]}}]},
                {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "tion endpoint\"}"}}]}}]},
                {"choices": [], "usage": {"prompt_tokens": 800, "completion_tokens": 12}}, "[DONE]"),
            sse(*words("<think>the note says", " pink</think>", "The first pink", " that stays", " 30 seconds."), {"choices": [], "usage": {"prompt_tokens": 900, "completion_tokens": 20}}, "[DONE]"),
        ]
        ev = await self.ask({"text": "when is a titration finished?", "project": "Chemistry"})
        self.assertEqual([e["type"] for e in ev][:1] + [ev[-1]["type"]], ["step", "done"])
        self.assertEqual(ev[0]["text"], 'Searching your notes for "titration endpoint"')
        shown = [e["text"] for e in ev if e["type"] == "text"]
        self.assertEqual(shown, ["", "", "The first pink", "The first pink that stays", "The first pink that stays 30 seconds."])      # its thinking is never shown
        out = ev[-1]["result"]
        self.assertEqual((out["reply"], [s["id"] for s in out["sources"]]), ("The first pink that stays 30 seconds.", [nid]))
        self.assertTrue(self.got[0]["stream"]); self.assertEqual(self.got[0]["model"], "inkling-2-mini")
        self.assertEqual(json.loads(self.got[1]["messages"][-1]["content"])[0]["project"], "Chemistry")                    # the tool result went back to the brain
        st, home = await self.call("GET", "/api/assistant/home")
        self.assertEqual((home["today"]["tokens_in"], home["today"]["tokens_out"]), (1700, 32))

    async def test_commands_errors_and_a_brain_that_does_not_stream(self):
        ev = await self.ask({"text": "tasks"})                                                                           # an instant command: one line, no brain
        self.assertEqual(([e["type"] for e in ev], ev[0]["result"]["instant"], self.got), (["done"], True, []))
        self.turns = [(200, {"choices": [{"message": {"role": "assistant", "content": "All in one piece."}}], "usage": {}})]
        ev = await self.ask({"text": "say something"})
        self.assertEqual((ev[-1]["type"], ev[-1]["result"]["reply"]), ("done", "All in one piece."))
        self.turns = [(401, {"error": {"message": "bad key"}})]
        ev = await self.ask({"text": "say something"})
        self.assertEqual(ev[-1]["type"], "error"); self.assertIn("refused the key", ev[-1]["error"])
        self.turns = [sse(*words("Half an ans"))]                                                                         # the stream just stops: what arrived is the answer
        ev = await self.ask({"text": "say something"})
        self.assertEqual(ev[-1]["result"]["reply"], "Half an ans")
        async with self.http.post(self.base + "/api/assistant/stream", json={"text": " "}) as r:
            self.assertEqual(r.status, 502)
        self.assertEqual(assistant.visible("<think>hmm"), ""); self.assertEqual(assistant.visible("<think>hmm</think>Yes"), "Yes"); self.assertEqual(assistant.visible("Plain"), "Plain")
        self.assertEqual(assistant.step_words("whats_due", {}), "Checking what's due"); self.assertEqual(assistant.step_words("brand_new_tool", {}), "Working on it")


if __name__ == "__main__":
    unittest.main()
