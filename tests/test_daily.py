# The morning page, the weekly review with its one-tap plan, photo to notes, and the phone page.
# The brain that reads photos is a pretend one. Everything is made up.

import base64
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_brain import Base  # noqa: E402

import app as pi  # noqa: E402
import assistant  # noqa: E402

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


class DailyTests(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.real_chat = assistant.chat
        self.keep = {k: pi.CFG.get(k, "") for k in ("assistant_url", "assistant_model", "assistant_key", "llm_vision", "brain_dir")}
        pi.CFG.update({"assistant_url": "", "assistant_model": "", "assistant_key": "", "llm_vision": False, "brain_dir": str(Path(self.tmp.name) / "brain")})

        async def no_brain(*a, **k):
            raise AssertionError("this must not call the brain")
        assistant.chat = no_brain

    async def asyncTearDown(self):
        assistant.chat = self.real_chat
        pi.CFG.update(self.keep)
        await super().asyncTearDown()

    async def test_the_morning_page_is_today_at_a_glance(self):
        st, m = await self.call("GET", "/api/assistant/morning")
        self.assertEqual(st, 200)
        self.assertEqual((m["late"], m["today"], m["tomorrow"], m["reminders"], m["habits"], m["cards"]), ([], [], [], [], [], 0))
        self.assertIn("Nothing is due this week", m["first"]["text"]); self.assertIn(m["hello"], ("Good morning", "Good afternoon", "Good evening"))
        await self.call("POST", "/api/projects", {"name": "Calculus", "kind": "school"})
        await self.call("POST", "/api/deadlines", {"project": "Calculus", "title": "Problem set 9", "kind": "assignment", "due": time.time() - 3600})
        await self.call("POST", "/api/deadlines", {"project": "Calculus", "title": "Unit 6 quiz", "kind": "exam", "due": time.time() + 20 * 3600})      # today or tomorrow, whatever the hour
        await self.call("POST", "/api/habits", {"title": "Read 20 minutes"})
        await self.call("POST", "/api/assistant/reminder", {"act": "add", "text": "Email Ms Lee", "when": "in 1 minute"})
        st, m = await self.call("GET", "/api/assistant/morning")
        self.assertEqual([x["title"] for x in m["late"]], ["Problem set 9"])
        self.assertIn("Unit 6 quiz", [x["title"] for x in m["today"] + m["tomorrow"]])
        self.assertIn("Start with Problem set 9 for Calculus", m["first"]["text"]); self.assertEqual(m["first"]["go"][0]["route"], ["school", "Calculus"])
        self.assertEqual((m["reminders"][0]["text"], m["habits"]), ("Email Ms Lee", [{"title": "Read 20 minutes", "done": False, "streak": 0}]))
        st, out = await self.call("POST", "/api/assistant", {"text": "morning"})
        self.assertEqual((out["instant"], out["open"]), (True, "morning"))
        st, out = await self.call("POST", "/api/assistant", {"text": "weekly review"})
        self.assertEqual(out["open"], "week")

    async def test_the_weekly_review_and_its_one_tap_plan(self):
        await self.call("POST", "/api/projects", {"name": "Biology", "kind": "school"})
        now = time.time()
        for title, kind, due in (("Cell lab report", "assignment", now - 2 * 86400), ("Old reading", "reading", now - 86400), ("Unit 3 test", "exam", now + 5 * 86400),
                                 ("Poster", "project", now + 6 * 86400), ("Vocab sheet", "assignment", now + 3 * 86400), ("Far away test", "exam", now + 20 * 86400)):
            await self.call("POST", "/api/deadlines", {"project": "Biology", "title": title, "kind": kind, "due": due})
        st, dl = await self.call("GET", "/api/deadlines")
        await self.call("POST", f"/api/deadlines/{next(d['id'] for d in dl['deadlines'] if d['title'] == 'Cell lab report')}/done", {})
        await self.call("POST", "/api/assistant", {"text": "todo: buy poster board"}); await self.call("POST", "/api/assistant", {"text": "done: poster board"})
        pi.add_note("Biology", "note", "Mitosis has four phases")
        with pi.db() as c:
            tid = c.execute("INSERT INTO nfc_tags (name, kind, arg, created) VALUES ('Bench', 'clock', 'Science Olympiad', 1)").lastrowid
            c.execute("INSERT INTO nfc_sessions (tag_id, label, start, stop) VALUES (?, 'Science Olympiad', ?, ?)", (tid, now - 9000, now - 3600))
        st, w = await self.call("GET", "/api/assistant/week")
        self.assertEqual((w["finished"], w["tasks"], [s["title"] for s in w["slipped"]]), (["Cell lab report"], ["buy poster board"], ["Old reading"]))
        self.assertEqual((w["hours"], w["notes"]), ([{"what": "Science Olympiad", "time": "1 h 30 min"}], [{"project": "Biology", "n": 1}]))
        self.assertEqual([a["title"] for a in w["ahead"]], ["Vocab sheet", "Unit 3 test", "Poster"])                    # this week only, soonest first
        self.assertEqual([(p["kind"], p["text"]) for p in w["plan"]], [("study", "Study for Unit 3 test"), ("study", "Study for Poster"), ("late", "Catch up: Old reading")])
        st, home = await self.call("GET", "/api/assistant/home")
        self.assertEqual(home["reminders"], [])                                                                        # looking at the review sets nothing
        st, out = await self.call("POST", "/api/assistant/week/accept", {"items": w["plan"][:1] + w["plan"][2:]})        # keep the test and the catch-up, drop the poster
        self.assertEqual((out["set"], out["said"]), (4, "4 reminders set."))
        st, home = await self.call("GET", "/api/assistant/home")
        texts = sorted(r["text"] for r in home["reminders"])
        self.assertEqual(texts, ["Catch up: Old reading", "Study for Unit 3 test (1 of 3)", "Study for Unit 3 test (2 of 3)", "Study for Unit 3 test (3 of 3)"])
        self.assertEqual([p["text"] for p in out["week"]["plan"]], ["Study for Poster"])                                 # what's planned isn't offered again
        st, again = await self.call("POST", "/api/assistant/week/accept", {"items": w["plan"][:1] + [{"kind": "study", "deadline": 99999}, {"kind": "explode", "deadline": 1}]})
        self.assertEqual((again["set"], again["said"]), (0, "Nothing new to set: those were planned already."))

    async def test_a_photo_is_read_into_a_class_and_always_kept(self):
        await self.call("POST", "/api/projects", {"name": "Chemistry", "kind": "school"})
        st, out = await self.post_photo("/api/assistant/photo?project=chemistry")                                       # the Pi's small brain can't read photos
        self.assertEqual((st, out["read"], out["project"]), (200, False, "Chemistry")); self.assertIn("can't read photos", out["why"])
        st, notes = await self.call("GET", "/api/notes?project=Chemistry")
        self.assertIn("This photo wasn't read", notes["notes"][0]["text"]); self.assertIn("![[", notes["notes"][0]["text"])
        self.assertEqual(len(list((Path(pi.CFG["brain_dir"]) / "Chemistry" / "files").iterdir())), 1)                    # the picture itself is there

        seen = {}

        async def reader(app, cfg, messages, tools=None, **kw):
            seen["m"] = messages
            return {"role": "assistant", "content": "<think>a worksheet</think>Molarity = moles / liters\nQ1: 0.5 M"}, {"prompt_tokens": 900, "completion_tokens": 40}
        assistant.chat = reader
        pi.CFG.update({"assistant_url": "http://192.168.1.20:11434", "assistant_model": "inkling-2-mini"})
        st, out = await self.post_photo("/api/assistant/photo?project=Chemistry")
        self.assertEqual((out["read"], out["text"]), (True, "Molarity = moles / liters\nQ1: 0.5 M"))
        img = seen["m"][1]["content"][1]["image_url"]["url"]
        self.assertTrue(img.startswith("data:image/png;base64,")); self.assertIn("Chemistry class", seen["m"][1]["content"][0]["text"])
        st, found = await self.call("POST", "/api/assistant", {"text": "find molarity"})
        self.assertEqual([s["project"] for s in found["sources"]], ["Chemistry"])                                       # it can be searched like any note
        st, home = await self.call("GET", "/api/assistant/home")
        self.assertEqual(home["today"]["tokens_in"], 900)

        async def broken(*a, **k):
            raise assistant.AssistantError("inkling 2 mini isn't answering (TimeoutError).")
        assistant.chat = broken
        st, out = await self.post_photo("/api/assistant/photo?project=Chemistry")
        self.assertEqual((st, out["read"]), (200, False)); self.assertIn("isn't answering", out["why"])                  # still saved
        self.assertEqual(len((await self.call("GET", "/api/notes?project=Chemistry"))[1]["notes"]), 3)

        pi.add_note("Kind Koalas", "source", "office"); nid = 1
        with pi.db() as c:
            c.execute("INSERT INTO mystuff (key, project, note_id, type, place, hash, added) VALUES ('k', 'Kind Koalas', ?, 'md', 'office', 'h', 1)", (nid,))
        pi.CFG.update({"assistant_url": "https://openrouter.ai/api", "assistant_key": "k"})

        async def must_not(*a, **k):
            raise AssertionError("an office photo must not go to an online brain")
        assistant.chat = must_not
        st, out = await self.post_photo("/api/assistant/photo?project=Kind+Koalas")
        self.assertEqual(out["read"], False); self.assertIn("never sent to an online brain", out["why"])
        st, out = await self.post_photo("/api/assistant/photo?project=Underwater+Basket+Weaving")
        self.assertEqual(st, 502)
        async with self.http.post(self.base + "/api/assistant/photo", data=b"") as r:
            self.assertEqual(r.status, 502)

    async def test_tonight_is_laid_out_in_blocks_and_accepting_sets_reminders(self):
        import datetime
        import daily
        await self.call("POST", "/api/projects", {"name": "Calculus", "kind": "school"})
        four_pm = datetime.datetime.now().replace(hour=16, minute=2, second=0, microsecond=0).timestamp()
        for title, kind, due in (("Problem set 9", "assignment", four_pm - 3600), ("Unit 6 test", "exam", four_pm + 30 * 3600), ("History project", "project", four_pm + 40 * 3600),
                                 ("Far away essay", "assignment", four_pm + 9 * 86400)):
            await self.call("POST", "/api/deadlines", {"project": "Calculus", "title": title, "kind": kind, "due": due})
        with pi.db() as c:
            t = daily.tonight(c, {"bedtime": "22:00"}, four_pm)
            self.assertEqual((t["day"], t["from"], t["until"]), ("tonight", "4:05 pm", "10:00 pm"))
            self.assertEqual([(b["time"], b["mins"], b["title"]) for b in t["blocks"]],
                             [("4:05 pm", 40, "Problem set 9"), ("4:55 pm", 45, "Unit 6 test"), ("5:50 pm", 45, "History project (part 1 of 2)"), ("6:45 pm", 5, "History project (part 2 of 2)")])
            self.assertTrue(t["blocks"][0]["late"]); self.assertEqual((t["spill"], t["minutes"], t["done_by"]), ([], 135, "6:50 pm"))        # late work first, a break after each stretch
            short = daily.tonight(c, {"bedtime": "17:30"}, four_pm)                                                     # an early night: what doesn't fit is said, not hidden
            self.assertEqual([b["title"] for b in short["blocks"]], ["Problem set 9"]); self.assertEqual([s["title"] for s in short["spill"]], ["Unit 6 test", "History project"])
            late = daily.tonight(c, {"bedtime": "22:00"}, four_pm + 5.8 * 3600)                                         # nearly bedtime: plan tomorrow after school
            self.assertEqual((late["day"], late["from"]), ("tomorrow", "4:00 pm"))
            self.assertEqual(daily.bedtime({"bedtime": "banana"}), (22, 0)); self.assertEqual(daily.bedtime({"bedtime": "03:00"}), (22, 0))
        st, t = await self.call("GET", "/api/assistant/tonight")
        self.assertEqual(st, 200); self.assertIn(t["day"], ("tonight", "tomorrow"))
        now = time.time()
        blocks = [{"at": now + 600, "mins": 40, "title": "Problem set 9"}, {"at": now + 3600, "mins": 45, "title": "Unit 6 test"},
                  {"at": now + 9 * 86400, "mins": 30, "title": "too far off"}, {"at": "soon", "mins": 30, "title": "bad"}, {"at": now + 900, "mins": 999, "title": "too long"}, {"at": now + 900, "mins": 30, "title": " "}]
        st, out = await self.call("POST", "/api/assistant/tonight/accept", {"blocks": blocks})
        self.assertEqual((out["set"], out["said"]), (2, "2 reminders set, one at the start of each block."))
        st, home = await self.call("GET", "/api/assistant/home")
        self.assertEqual([r["text"] for r in home["reminders"]], ["Start: Problem set 9 (40 min)", "Start: Unit 6 test (45 min)"])
        st, out = await self.call("POST", "/api/assistant/tonight/accept", {"blocks": blocks})
        self.assertEqual(out["set"], 0)                                                                                 # tapping twice doesn't double them
        st, out = await self.call("POST", "/api/assistant/bedtime", {"time": "21:30"})
        self.assertEqual((st, out["bedtime"]), (200, "21:30"))
        st, out = await self.call("POST", "/api/assistant/bedtime", {"time": "4am"})
        self.assertEqual(st, 502)
        for text, opens in (("plan tonight", "tonight"), ("what should I do tonight?", "tonight"), ("focus on lab report for 40 minutes", "focus")):
            st, out = await self.call("POST", "/api/assistant", {"text": text})
            self.assertEqual((out["instant"], out["open"]), (True, opens), text)
        self.assertEqual(out["focus"], {"title": "Lab report", "mins": 40})

    async def post_photo(self, path):
        async with self.http.post(self.base + path, data=PNG, headers={"Content-Type": "image/png"}) as r:
            return r.status, await r.json()

    async def test_the_phone_page(self):
        async with self.http.get(self.base + "/phone") as r:
            html = await r.text()
            self.assertEqual(r.status, 200); self.assertIn("Pi Hub", html); self.assertNotIn("http://", html.replace("http://www.w3.org", ""))       # nothing is loaded from anywhere else
        st, info = await self.call("GET", "/api/phone")
        self.assertTrue(info["wifi"].endswith("/phone")); self.assertIn("remote_on", info)
        async with self.http.get(self.base + "/api/assistant/morning", headers={"X-Forwarded-For": "100.64.0.9"}) as r:  # from outside without the token: no
            self.assertIn(r.status, (401, 403))


if __name__ == "__main__":
    unittest.main()
