# Answer cards, the free-pool brain, falling back to the Pi's own brain, the words the mic should know, and offline voice.
# The brain is a script or a pretend web server. Nothing real is contacted.

import sys
import time
import unittest
from pathlib import Path

from aiohttp import web
from aiohttp.test_utils import TestServer

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_assistant import Script, call, say  # noqa: E402
from test_brain import Base  # noqa: E402

import app as pi  # noqa: E402
import assistant  # noqa: E402
import cards  # noqa: E402
import planner  # noqa: E402


class CardTests(Base):
    KEYS = ("assistant_url", "assistant_model", "assistant_key", "assistant_relay", "assistant_fallback", "llm_url", "voice_words")

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.real_chat = assistant.chat
        self.keep = {k: pi.CFG.get(k) for k in self.KEYS}
        pi.CFG.update({"assistant_url": "", "assistant_model": "", "assistant_key": "", "assistant_relay": False})
        assistant.FELL_BACK.clear()
        self.app = self.pi_server.app

    async def asyncTearDown(self):
        assistant.chat = self.real_chat
        assistant.FELL_BACK.clear()
        pi.CFG.update(self.keep)
        await super().asyncTearDown()

    def brain(self, *replies):
        assistant.chat = Script(*replies)
        return assistant.chat

    async def test_the_brain_names_a_card_and_never_sees_what_is_on_it(self):
        await self.call("POST", "/api/projects", {"name": "Chemistry", "kind": "school"})
        with pi.db() as c:
            planner.add_deadline(c, "Chemistry", "Titration lab report", time.time() + 2 * 86400)
        b = self.brain(call("show_card", card="due"), say("Here's what's coming up."))
        st, out = await self.call("POST", "/api/assistant", {"text": "show me what's due"})
        self.assertEqual(st, 200)
        self.assertEqual(len(out["cards"]), 1)
        card = out["cards"][0]
        self.assertEqual(card["kind"], "due")
        self.assertEqual([r["text"] for r in card["rows"]], ["Titration lab report"])
        self.assertIn("Chemistry", card["rows"][0]["sub"])
        told = b.tool_results()[0]
        self.assertEqual(told["shown"], True)
        self.assertNotIn("Titration", str(b.seen[-1]))             # the list went to the screen, not to the brain
        self.assertIn("show_card", {t["function"]["name"] for t in b.tools})

    async def test_cards_are_filled_from_what_is_saved_and_say_so_when_empty(self):
        await self.call("POST", "/api/projects", {"name": "Bio", "kind": "school"})
        pi.add_note("Bio", "note", "<b>Mitosis</b> has four phases")
        with pi.db() as c:
            notes = cards.build(c, "notes", "bio")
            self.assertEqual(notes["title"], "Newest notes: Bio")
            self.assertEqual(notes["rows"][0]["text"], "<b>Mitosis</b> has four phases")      # kept as plain text; the screen never treats it as HTML
            self.assertEqual(notes["route"], ["school", "Bio", "notes"])
            for kind in ("grades", "flashcards", "goals", "tasks", "due"):
                k = cards.build(c, kind)
                self.assertEqual(k["rows"], []); self.assertTrue(k["empty"])
            with self.assertRaises(cards.CardError):
                cards.build(c, "passwords")
            with self.assertRaises(cards.CardError):
                cards.build(c, "notes", "No Such Class")
            with self.assertRaises(cards.CardError):
                cards.build(c, "notes")
            for i in range(12):
                pi.add_note("Bio", "note", f"note {i}")
        with pi.db() as c:
            many = cards.build(c, "notes", "Bio")
            self.assertEqual((len(many["rows"]), many["more"]), (cards.ROWS, 1))

    async def test_done_on_a_row_ticks_your_own_task_or_deadline_and_undo_puts_it_back(self):
        with pi.db() as c:
            tid = planner.add_task(c, "Email Mr. Lee", "now")
            did = planner.add_deadline(c, "Chemistry", "Lab report", time.time() + 86400)
        st, card = await self.call("GET", "/api/card?card=tasks")
        self.assertEqual(card["rows"][0]["act"], {"what": "task", "id": tid})
        st, due = await self.call("GET", "/api/card?card=due")
        self.assertEqual(due["rows"][0]["act"], {"what": "deadline", "id": did})
        st, out = await self.call("POST", "/api/card/act", {"what": "task", "id": tid})
        self.assertEqual((st, out["said"], out["undo"]), (200, "Done: Email Mr. Lee", "now"))
        self.assertEqual((await self.call("GET", "/api/card?card=tasks"))[1]["rows"], [])
        st, back = await self.call("POST", "/api/card/act", {"what": "task", "id": tid, "undo": "now"})
        self.assertEqual([r["sub"] for r in (await self.call("GET", "/api/card?card=tasks"))[1]["rows"]], ["Now"])
        st, out = await self.call("POST", "/api/card/act", {"what": "deadline", "id": did})
        self.assertEqual((await self.call("GET", "/api/card?card=due"))[1]["rows"], [])
        await self.call("POST", "/api/card/act", {"what": "deadline", "id": did, "undo": out["undo"]})
        self.assertEqual(len((await self.call("GET", "/api/card?card=due"))[1]["rows"]), 1)
        for bad in ({"what": "task", "id": 999}, {"what": "grades", "id": 1}, {"what": "task", "id": "x"}):
            self.assertEqual((await self.call("POST", "/api/card/act", bad))[0], 502)

    async def test_a_wrong_card_name_is_told_to_the_brain_and_nothing_is_drawn(self):
        b = self.brain(call("show_card", card="secrets"), say("I can't show that."))
        st, out = await self.call("POST", "/api/assistant", {"text": "show secrets"})
        self.assertEqual(out["cards"], [])
        self.assertIn("no card called", b.tool_results()[0]["error"])

    async def test_a_free_pool_on_your_own_pc_still_counts_as_online(self):
        st, out = await self.call("POST", "/api/assistant/brain", {"pick": "pool", "url": "http://192.168.1.20:3001/v1"})
        self.assertEqual(st, 502)                                   # the pool's key is needed
        st, out = await self.call("POST", "/api/assistant/brain", {"pick": "pool", "url": "http://192.168.1.20:3001/v1", "key": "pool-key"})
        self.assertEqual(st, 200)
        self.assertEqual((out["brain"]["local"], out["brain"]["relay"], out["brain"]["model"]), (False, True, "auto"))
        self.assertIn("online", out["brain"]["name"])
        self.assertFalse(assistant.brain_cfg(pi.CFG)["local"])      # so office notes are held back, like any online brain
        st, out = await self.call("POST", "/api/assistant/brain", {"pick": "custom", "url": "http://192.168.1.20:11434", "model": "m"})
        self.assertEqual((out["brain"]["local"], out["brain"]["relay"]), (True, False))

    async def test_when_the_chosen_brain_is_down_the_pis_own_brain_answers(self):
        assistant.chat = self.real_chat
        hits = []

        async def own(request):
            hits.append((await request.json()).get("model"))
            return web.json_response({"choices": [{"message": {"role": "assistant", "content": "from the Pi"}}], "usage": {}})
        srv = web.Application(); srv.router.add_post("/v1/chat/completions", own)
        server = TestServer(srv); await server.start_server()
        try:
            cfg = dict(pi.CFG, assistant_url="http://127.0.0.1:9/v1", assistant_model="big", assistant_key="k", llm_url=str(server.make_url("")).rstrip("/"))
            msg, _ = await assistant.chat(self.app, cfg, [{"role": "user", "content": "hi"}], timeout=5)
            self.assertEqual(msg["content"], "from the Pi")
            self.assertEqual(hits, [None])                           # the Pi's brain was asked without the online model's name
            self.assertIn("isn't answering", assistant.FELL_BACK["why"])
            with self.assertRaises(assistant.AssistantError):        # switched off: the error is shown instead
                await assistant.chat(self.app, dict(cfg, assistant_fallback=False), [{"role": "user", "content": "hi"}], timeout=5)
            with self.assertRaises(assistant.AssistantError) as e:   # both down: the first brain's reason is the one shown
                await assistant.chat(self.app, dict(cfg, llm_url="http://127.0.0.1:9"), [{"role": "user", "content": "hi"}], timeout=5)
            self.assertIn("big", str(e.exception))
        finally:
            await server.close()

    async def test_the_mic_is_given_your_class_names_but_never_office_ones(self):
        await self.call("POST", "/api/projects", {"name": "AP Chemistry", "kind": "school"})
        await self.call("POST", "/api/projects", {"name": "RespSense", "kind": "research"})
        await self.call("POST", "/api/projects", {"name": "Grant tracker", "kind": "general"})
        pi.CFG["voice_words"] = "Coco, titration"
        words = pi.hotwords()
        self.assertEqual(words.split(", ")[:2], ["Coco", "titration"])
        self.assertIn("AP Chemistry", words); self.assertIn("RespSense", words)
        self.assertNotIn("Grant tracker", words)
        pi.CFG["voice_words"] = ", ".join(f"word{i}" for i in range(200))
        self.assertLessEqual(len(pi.hotwords()), 600)

    async def test_with_no_groq_key_the_pi_does_speech_to_text_itself(self):
        got = {}

        async def inference(request):
            data = await request.post()
            got.update(prompt=data.get("prompt"), fmt=data.get("response_format"), size=len(data["file"].file.read()))
            return web.json_response({"text": " what is due  tomorrow\n"})
        srv = web.Application(); srv.router.add_post("/inference", inference); srv.router.add_get("/", lambda r: web.Response(text="ok"))
        server = TestServer(srv); await server.start_server()
        keep = {k: pi.CFG.get(k) for k in ("groq_api_key", "stt_url")}
        try:
            pi.CFG.update(groq_api_key="", stt_url=str(server.make_url("")).rstrip("/"))
            pi.STT_SEEN.update(at=0)
            async with self.http.post(self.base + "/api/transcribe", data=b"fake-audio", headers={"Content-Type": "audio/webm"}) as r:
                out = await r.json()
            self.assertEqual((r.status, out), (200, {"text": "what is due tomorrow", "by": "pi"}))
            self.assertEqual((got["fmt"], got["size"]), ("json", 10))
            st, status = await self.call("GET", "/api/status")
            self.assertTrue(status["voice"])                         # the mic shows even with no key
            pi.CFG["stt_url"] = "http://127.0.0.1:9"                 # nothing there: the reason names both
            pi.STT_SEEN.update(at=0)
            async with self.http.post(self.base + "/api/transcribe", data=b"fake-audio") as r:
                err = await r.json()
            self.assertEqual(r.status, 502)
            self.assertIn("Groq key isn't set", err["error"]); self.assertIn("isn't answering", err["error"])
            pi.CFG["stt_url"] = ""
            st, status = await self.call("GET", "/api/status")
            self.assertFalse(status["voice"])
        finally:
            pi.CFG.update(keep); pi.STT_SEEN.update(at=0)
            await server.close()


if __name__ == "__main__":
    unittest.main()
