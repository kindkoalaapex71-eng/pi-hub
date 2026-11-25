# Instant commands, reminders, plain-word dates, and the assistant's second batch of tools.
# No brain is used anywhere in the instant commands: the test fails if one is called. Everything is made up.

import datetime
import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_brain import Base  # noqa: E402
from test_assistant import Script, call, say  # noqa: E402

import app as pi  # noqa: E402
import assistant  # noqa: E402
import quick  # noqa: E402

TUE = datetime.datetime(2026, 11, 24, 15, 0).timestamp()        # a Tuesday afternoon


class WordsTests(unittest.TestCase):
    def test_dates_the_way_people_say_them(self):
        for text, want, rest in (
                ("lab report by friday", "2026-11-27 23:59", "lab report"), ("essay due tomorrow at 5pm", "2026-11-25 17:00", "essay"),
                ("call mom in 20 minutes", "2026-11-24 15:20", "call mom"), ("quiz nov 30", "2026-11-30 23:59", "quiz"), ("pset 12/3", "2026-12-03 23:59", "pset"),
                ("read ch 4 tonight", "2026-11-24 20:00", "read ch 4"), ("thing on 3rd of december", "2026-12-03 23:59", "thing"), ("submit form at 9am", "2026-11-25 09:00", "submit form"),
                ("SAT prep by thursday", "2026-11-26 23:59", "SAT prep"), ("may 5 party", "2027-05-05 23:59", "party"), ("meet at 14:30", "2026-11-25 14:30", "meet"),
                ("2026-12-01 project", "2026-12-01 23:59", "project"), ("next monday", "2026-11-30 23:59", "")):
            ts, left, _ = assistant.when(text, TUE)
            self.assertEqual((assistant.iso(ts), left), (want, rest), text)
        for text in ("nothing here", "pay 5 dollars", "finish the marathon notes", "sat down and read"):
            self.assertIsNone(assistant.when(text, TUE), text)
        with self.assertRaises(assistant.AssistantError):
            assistant.when("feb 31", TUE)

    def test_sums_run_nothing_but_sums(self):
        self.assertEqual([assistant.calc(x) for x in ("15% of 80", "2^10", "sqrt(16)+3x2", "(3+4)/2", "1,200*3")], [12, 1024, 10, 3.5, 3600])
        for bad in ("__import__('os')", "2**9999", "1/0", "open('x')", "a.b", ""):
            with self.assertRaises(assistant.AssistantError):
                assistant.calc(bad)
        self.assertEqual(assistant.grade_needed(85, 90, 50)["need"], 95)
        self.assertIn("out of reach", assistant.grade_needed(60, 95, 10)["words"]); self.assertIn("even with a zero", assistant.grade_needed(99, 70, 10)["words"])
        days = [assistant.iso(t) for t in assistant.plan_days(datetime.datetime(2026, 11, 30, 9).timestamp(), 3, TUE)]
        self.assertEqual(days, ["2026-11-24 17:00", "2026-11-26 17:00", "2026-11-29 17:00"])                           # spread out, the last one the day before
        with self.assertRaises(assistant.AssistantError):
            assistant.plan_days(TUE + 3600, 3, TUE)


class QuickTests(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.real_chat = assistant.chat

        async def no_brain(*a, **k):
            raise AssertionError("an instant command must not call the brain")
        assistant.chat = no_brain

    async def asyncTearDown(self):
        assistant.chat = self.real_chat
        await super().asyncTearDown()

    async def ask(self, text, project=""):
        st, out = await self.call("POST", "/api/assistant", {"text": text, "project": project})
        self.assertEqual(st, 200, out)
        self.assertTrue(out.get("instant"), text)
        return out

    async def test_school_commands_answer_from_what_is_saved(self):
        await self.call("POST", "/api/projects", {"name": "Calculus", "kind": "school"})
        self.assertEqual((await self.ask("due"))["reply"], "Nothing is due in the next 7 days.")
        self.assertIn("to-do list is empty", (await self.ask("what should I work on first?"))["reply"])
        await self.call("POST", "/api/deadlines", {"project": "Calculus", "title": "Unit 6 quiz", "kind": "exam", "due": time.time() + 30 * 3600})
        await self.call("POST", "/api/deadlines", {"project": "Calculus", "title": "Problem set 9", "kind": "assignment", "due": time.time() - 3 * 3600})
        out = await self.ask("What's due?")
        self.assertIn("2 things due", out["reply"]); self.assertIn("Problem set 9 (Calculus): late", out["reply"])
        self.assertEqual((await self.ask("late"))["reply"].splitlines()[0], "1 thing late:")
        out = await self.ask("next")
        self.assertIn("Start with Problem set 9 for Calculus. It's late", out["reply"]); self.assertEqual(out["go"], [{"label": "Open Calculus", "route": ["school", "Calculus"]}])
        self.assertIn("Late", (await self.ask("/week"))["reply"])
        self.assertIn("Calculus (class, 0 notes). Next: Problem set 9", (await self.ask("classes"))["reply"])
        self.assertIn("No grades have been read yet", (await self.ask("grades"))["reply"])
        self.assertRegex((await self.ask("days until unit 6"))["reply"], r"^(1 day|2 days) until Unit 6 quiz\.$")
        self.assertIn("No day is crowded", (await self.ask("busiest day?"))["reply"])
        self.assertIn("Due:", (await self.ask("today"))["reply"])

    async def test_a_deadline_typed_in_plain_words_waits_for_a_tap(self):
        await self.call("POST", "/api/projects", {"name": "English", "kind": "school"})
        await self.call("POST", "/api/projects", {"name": "Chemistry", "kind": "school"})
        out = await self.ask("deadline: essay draft for english by 2031-03-14", project="Chemistry")
        self.assertEqual(out["proposals"][0]["label"], 'Add "Essay draft" to English, due Fri 14 Mar')                 # the class named in the words wins over the one on screen
        self.assertEqual((await self.call("GET", "/api/deadlines"))[1]["deadlines"], [])
        await self.call("POST", "/api/assistant/do", {"id": out["proposals"][0]["id"]})
        out = await self.ask("deadline: lab report 2031-03-10 at 8am", project="Chemistry")
        self.assertEqual(out["proposals"][0]["label"], 'Add "Lab report" to Chemistry, due Mon 10 Mar 8:00 am')
        await self.call("POST", "/api/assistant/do", {"id": out["proposals"][0]["id"]})
        self.assertIn("Say what and when", (await self.ask("deadline: something"))["reply"])
        # a study plan: reminders on the days before, once you tap
        with pi.db() as c:
            c.execute("UPDATE deadlines SET due = ? WHERE title = 'Essay draft'", (time.time() + 6 * 86400,))
        out = await self.ask("plan: essay")
        self.assertRegex(out["proposals"][0]["label"], r'^Plan 3 study sessions for "Essay draft": ')
        self.assertEqual((await self.ask("reminders"))["reply"], "No reminders are waiting.")
        await self.call("POST", "/api/assistant/do", {"id": out["proposals"][0]["id"]})
        self.assertEqual((await self.ask("reminders"))["reply"].count("Study for Essay draft"), 3)
        # finishing one
        self.assertIn("No open deadline matches", (await self.ask("finished: history poster"))["reply"])
        out = await self.ask("finished: lab report")
        self.assertEqual(out["proposals"][0]["label"], 'Mark "Lab report" as done')
        await self.call("POST", "/api/assistant/do", {"id": out["proposals"][0]["id"]})
        st, dl = await self.call("GET", "/api/deadlines")
        self.assertEqual([d["title"] for d in dl["deadlines"]], ["Essay draft"])

    async def test_todos_habits_reminders_notes_and_memory(self):
        self.assertIn("Added to your to-do list: buy poster board", (await self.ask("todo: buy poster board"))["reply"])
        await self.ask("task - email coach")
        self.assertEqual((await self.ask("tasks"))["reply"], "Next\n• buy poster board\n• email coach")
        self.assertEqual((await self.ask("done: poster"))["reply"], "Ticked off: buy poster board")
        self.assertIn("No to-do or habit matches", (await self.ask("done: laundry"))["reply"])
        await self.call("POST", "/api/habits", {"title": "Read 20 minutes"})
        self.assertIn("Read 20 minutes: not yet today", (await self.ask("habits"))["reply"])
        self.assertEqual((await self.ask("done: read"))["reply"], "Ticked for today: Read 20 minutes (1 day in a row).")
        self.assertIn("already ticked", (await self.ask("did: read 20"))["reply"])

        out = await self.ask("remind me to email Ms Lee tomorrow at 4pm")
        self.assertEqual(out["reply"], "I'll remind you tomorrow 4:00 pm: email Ms Lee")
        self.assertIn("Say when too", (await self.ask("remind me to breathe"))["reply"])
        st, home = await self.call("GET", "/api/assistant/home")
        self.assertEqual([(r["text"], r["now"]) for r in home["reminders"]], [("Email Ms Lee", False)])
        rid = home["reminders"][0]["id"]
        with pi.db() as c:
            c.execute("UPDATE assistant_reminders SET due = ? WHERE id = ?", (time.time() - 5, rid))
        st, home = await self.call("GET", "/api/assistant/home")
        self.assertTrue(home["reminders"][0]["now"])                                                                   # its time has come
        st, out = await self.call("POST", "/api/assistant/reminder", {"id": rid, "act": "snooze", "minutes": 10})
        self.assertFalse(out["reminders"][0]["now"])
        st, out = await self.call("POST", "/api/assistant/reminder", {"id": rid, "act": "done"})
        self.assertEqual(out["reminders"], [])
        st, out = await self.call("POST", "/api/assistant/reminder", {"act": "add", "text": "Water plants", "when": "in 2 hours"})
        self.assertEqual(out["reminders"][0]["text"], "Water plants")
        for bad in ({"act": "add", "text": "x", "when": "whenever"}, {"act": "add", "text": " ", "when": "tomorrow"}, {"id": 1, "act": "explode"}):
            st, out = await self.call("POST", "/api/assistant/reminder", bad)
            self.assertEqual(st, 502, bad)

        await self.call("POST", "/api/projects", {"name": "Chemistry", "kind": "school"})
        self.assertEqual((await self.ask("note: ask about the lab makeup", project="Chemistry"))["reply"], "Saved as a note in Chemistry.")
        out = await self.ask("find lab makeup")
        self.assertEqual([s["project"] for s in out["sources"]], ["Chemistry"])
        self.assertIn("Nothing saved matches", (await self.ask("search for zebras"))["reply"])
        self.assertEqual(len((await self.ask("recent"))["sources"]), 1)
        self.assertEqual((await self.ask("remember Ms R takes late work until Sunday", project="Chemistry"))["remembered"], ["Ms R takes late work until Sunday"])
        self.assertEqual((await self.ask("memory"))["reply"], "• Ms R takes late work until Sunday (Chemistry)")
        self.assertEqual((await self.ask("forget late work"))["reply"], "Forgotten: Ms R takes late work until Sunday")
        self.assertIn("not remembering anything", (await self.ask("what do you remember?"))["reply"])

    async def test_small_tools(self):
        self.assertEqual((await self.ask("calc 15% of 80"))["reply"], "15% of 80 = 12")
        self.assertEqual((await self.ask("what's 12*12?"))["reply"], "12*12 = 144")
        self.assertIn("divide by zero", (await self.ask("5/0"))["reply"])
        self.assertEqual((await self.ask("grade: have 80 want 85 worth 25"))["reply"].split(" on it")[0], "You need 100%")
        self.assertIn("three numbers", (await self.ask("grade: have 80"))["reply"])
        self.assertEqual((await self.ask("convert 5 km to miles"))["reply"], "5 km = 3.1069 mi")
        self.assertEqual((await self.ask("100 f in celsius"))["reply"], "100 °F = 37.78 °C")
        self.assertIn("don't measure the same thing", (await self.ask("3 kg to miles"))["reply"])
        self.assertIn((await self.ask("pick: pizza, tacos, pasta"))["reply"], ("pizza.", "tacos.", "pasta."))
        self.assertIn((await self.ask("flip a coin"))["reply"], ("Heads.", "Tails."))
        self.assertEqual((await self.ask("timer 15"))["timer"], 15); self.assertEqual((await self.ask("focus"))["timer"], 25)
        self.assertRegex((await self.ask("time"))["reply"], r"^\w+day \d\d \w+ \d{4}, ")
        self.assertIn("answered 0 questions", (await self.ask("usage"))["reply"])
        out = await self.ask("help")
        self.assertIn("remind me to", out["reply"]); self.assertEqual(len(quick.COMMANDS), 39)
        for text in ("inbox", "goals", "activities", "cards"):
            self.assertTrue((await self.ask(text))["reply"])

    async def test_quiz_me_uses_your_own_flashcards(self):
        await self.call("POST", "/api/projects", {"name": "Biology", "kind": "school"})
        self.assertIn("Which class?", (await self.ask("quiz me"))["reply"])
        self.assertIn("no flashcards yet", (await self.ask("quiz me", project="Biology"))["reply"])
        with pi.db() as c:
            c.execute("INSERT INTO study_items (project, kind, title, content, made_by, created) VALUES ('Biology', 'cards', 'Cells', ?, 'test', 1)",
                      (json.dumps([{"q": "Powerhouse of the cell?", "a": "Mitochondria"}, {"q": "Where is DNA kept?", "a": "The nucleus"}]),))
        out = await self.ask("quiz me on bio")
        self.assertEqual(sorted(k["a"] for k in out["quiz"]), ["Mitochondria", "The nucleus"]); self.assertIn("2 cards from Biology", out["reply"])

    async def test_ordinary_questions_still_go_to_the_brain(self):
        for text in ("why is the sky blue?", "remember when we talked about limits?", "pick up where we left off", "find out why my grade dropped", "what is due process?",
                     "can you explain my week 3 notes", "I did the lab today, what now?", "2 weeks in advance is that enough?", "x" * 400):
            self.assertIsNone(quick.handle(pi.db, text, "", {"search": pi.search_notes, "add_note": pi.add_note}), text)
        assistant.chat = Script(say("Because of how air scatters light."))
        st, out = await self.call("POST", "/api/assistant", {"text": "why is the sky blue?"})
        self.assertEqual((out["reply"], out.get("instant")), ("Because of how air scatters light.", None))
        assistant.chat = Script(say("Looked at it properly."))                                                         # "ask the brain anyway" skips the rules
        st, out = await self.call("POST", "/api/assistant", {"text": "due", "brain_only": True})
        self.assertEqual(out["reply"], "Looked at it properly.")


class MoreToolTests(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.real_chat = assistant.chat
        self.keep = {k: pi.CFG.get(k, "") for k in ("assistant_url", "assistant_model", "assistant_key", "assistant_daily_tokens")}
        pi.CFG.update({"assistant_url": "", "assistant_model": "", "assistant_key": ""})

    async def asyncTearDown(self):
        assistant.chat = self.real_chat
        pi.CFG.update(self.keep)
        await super().asyncTearDown()

    async def test_the_brain_can_use_the_new_tools(self):
        await self.call("POST", "/api/projects", {"name": "Calculus", "kind": "school"})
        await self.call("POST", "/api/deadlines", {"project": "Calculus", "title": "Unit 6 quiz", "kind": "exam", "due": time.time() + 6 * 86400})
        await self.call("POST", "/api/habits", {"title": "Read 20 minutes"})
        nid = pi.add_note("Calculus", "note", "Chain rule: derivative of the outside times derivative of the inside. " * 20)
        b = assistant.chat = Script(call("add_task", title="Buy graph paper"), call("list_tasks"), call("finish_task", words="graph"), call("habits", tick="read"),
                                    call("calculate", expression="0.15*240"), say("All done."))
        st, out = await self.call("POST", "/api/assistant", {"text": "do a bunch of things"})
        res = b.tool_results()
        self.assertEqual((res[1], res[2], res[4]), ({"next": ["Buy graph paper"]}, {"done": "Buy graph paper"}, {"result": 36}))
        self.assertEqual(res[3], [{"habit": "Read 20 minutes", "done_today": True, "streak_days": 1}])
        b = assistant.chat = Script(call("grade_needed", have=85, want=90, weight=50), call("read_note", id=nid), call("set_reminder", text="start review", when="tomorrow at 5pm"),
                                    call("list_reminders"), call("set_reminder", text="x", when="whenever"), say("Set."))
        st, out = await self.call("POST", "/api/assistant", {"text": "more things", "style": "short"})
        res = b.tool_results()
        self.assertEqual(res[0]["need"], 95); self.assertTrue(res[1]["text"].startswith("Chain rule"))
        self.assertEqual((res[2], res[3]), ({"reminder_set_for": "tomorrow 5:00 pm"}, [{"text": "start review", "when": "tomorrow 5:00 pm"}])); self.assertIn("Say when", res[4]["error"])
        self.assertEqual([s["id"] for s in out["sources"]], [nid]); self.assertIn("one or two sentences", b.seen[0][-1]["content"])
        b = assistant.chat = Script(call("study_plan", deadline="unit 6", sessions=2), call("finish_deadline", words="unit 6"), call("finish_deadline", words="nope"), call("class_overview"), say("Tap to confirm."))
        st, out = await self.call("POST", "/api/assistant", {"text": "plan and finish"})
        self.assertRegex(out["proposals"][0]["label"], r'^Plan 2 study sessions for "Unit 6 quiz": '); self.assertEqual(out["proposals"][1]["label"], 'Mark "Unit 6 quiz" as done')
        self.assertIn("No open deadline", b.tool_results()[2]["error"]); self.assertEqual(b.tool_results()[3][0]["name"], "Calculus")
        self.assertEqual(len((await self.call("GET", "/api/assistant/home"))[1]["reminders"]), 1)                       # the plan is not set until tapped
        names = {t["function"]["name"] for t in b.tools}
        self.assertTrue({t["function"]["name"] for t in assistant.MORE_TOOLS} <= names); self.assertEqual(len(assistant.MORE_TOOLS), 13)

    async def test_an_online_brain_stops_at_the_daily_limit_but_commands_keep_working(self):
        pi.CFG.update({"assistant_url": "https://openrouter.ai/api", "assistant_model": "thinkingmachines/inkling-2-mini", "assistant_key": "k"})
        st, out = await self.call("POST", "/api/assistant/limit", {"tokens": 150})
        self.assertEqual(out["limit"], 150)
        assistant.chat = Script(say("one"), say("two"))
        st, out = await self.call("POST", "/api/assistant", {"text": "first question"})                                  # the fake brain reports 120 tokens a turn
        self.assertEqual(st, 200)
        st, out = await self.call("POST", "/api/assistant", {"text": "second question"})
        self.assertEqual(st, 200)
        st, out = await self.call("POST", "/api/assistant", {"text": "third question"})
        self.assertEqual(st, 502); self.assertIn("today's limit", out["error"])
        st, out = await self.call("POST", "/api/assistant", {"text": "due"})
        self.assertEqual((st, out["instant"]), (200, True))
        pi.CFG.update({"assistant_url": ""})                                                                           # a brain of your own has no limit
        assistant.chat = Script(say("fine"))
        st, out = await self.call("POST", "/api/assistant", {"text": "third question"})
        self.assertEqual(st, 200)
        st, out = await self.call("POST", "/api/assistant/limit", {"tokens": "lots"})
        self.assertEqual(st, 502)


if __name__ == "__main__":
    unittest.main()
