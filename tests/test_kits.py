# Tool kits (pi/kits.py): all forty tools. Every answer here was worked by hand first.
# Run: hub\.venv\Scripts\python -m unittest tests.test_kits -v

import asyncio
import datetime
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pi"))

import blocks  # noqa: E402
import kits  # noqa: E402
import trash  # noqa: E402

NOW = datetime.datetime(2026, 12, 9, 10, 15)         # a Wednesday


def mem():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    kits.init(c)
    return c


def add(c, kit, rows, scope=""):
    for r in rows:
        data = kits.clean(kits.KITS[kit], r)
        c.execute("INSERT INTO kit_rows (kit, project, title, data, created) VALUES (?,?,?,?,0)", (kit, scope, "t", json.dumps(data)))


def text_of(found):
    return blocks.as_text(found) if found else ""


def summ(kit, rows, scope=""):
    c = mem()
    add(c, kit, rows, scope)
    return text_of(kits.summary(c, kit, scope, NOW))


def calc(kit, data, c=None):
    return text_of(kits.work_out(c or mem(), kit, data, NOW))


class Shape(unittest.TestCase):
    def test_forty_tools_ten_per_realm_each_complete(self):
        self.assertEqual(len(kits.KITS), 40)
        for realm in kits.REALMS:
            self.assertEqual(sum(1 for k in kits.KITS.values() if k["realm"] == realm), 10, realm)
        for kid, k in kits.KITS.items():
            self.assertIn(k["kind"], ("list", "calc"), kid)
            self.assertTrue(callable(k.get("summary" if k["kind"] == "list" else "calc")), kid)
            self.assertEqual(len({f["k"] for f in k["fields"]}), len(k["fields"]), kid)
            json.dumps(kits.public(kid))

    def test_clean_checks_every_field_type(self):
        k = kits.KITS["exams"]
        self.assertEqual(kits.clean(k, {"what": " Bio ", "date": "2026-12-20", "hours": "1,000"}), {"what": "Bio", "class": "", "date": "2026-12-20", "hours": 1000.0})
        for bad, why in (({"date": "2026-12-20"}, "Exam is needed"), ({"what": "x"}, "Date is needed"), ({"what": "x", "date": "soon"}, "must be a date"),
                         ({"what": "x", "date": "2026-12-20", "hours": "lots"}, "must be a number")):
            with self.assertRaises(kits.KitError) as e:
                kits.clean(k, bad)
            self.assertIn(why, str(e.exception))
        with self.assertRaises(kits.KitError):
            kits.clean(kits.KITS["gpa"], {"class": "x", "grade": "Z"})
        with self.assertRaises(kits.KitError):
            kits.clean(kits.KITS["timetable"], {"what": "x", "start": "8", "end": "09:00"})
        self.assertIs(kits.clean(kits.KITS["democheck"], {"what": "x", "done": 1})["done"], True)


class School(unittest.TestCase):
    def test_gpa(self):
        t = summ("gpa", [{"class": "Bio", "grade": "A", "credits": 1, "level": "AP / IB"}, {"class": "Art", "grade": "B", "credits": 1, "level": "Regular"}])
        self.assertIn("Unweighted GPA: 3.50", t)             # (4 + 3) / 2
        self.assertIn("Weighted GPA: 4.00", t)               # (5 + 3) / 2
        self.assertIn("Art (B)", t)
        self.assertIn("add 0.50", t)                         # B -> A is +1 point over 2 credits

    def test_exams(self):
        t = summ("exams", [{"what": "Chem final", "date": "2026-12-14", "hours": 10}, {"what": "Old quiz", "date": "2026-12-01"}, {"what": "Cram", "date": "2026-12-10", "hours": 8}])
        self.assertIn("Exams ahead: 2", t)
        self.assertIn("Chem final: 5 days left, 2 h a day", t)
        self.assertIn("More than 3 hours a day needed for: Cram", t)
        self.assertNotIn("Old quiz", t)

    def test_formulas_and_glossary_are_per_class(self):
        c = mem()
        add(c, "formulas", [{"what": "Speed", "formula": "d / t"}], "Physics")
        add(c, "formulas", [{"what": "Area", "formula": "l * w"}], "Math")
        self.assertIn("Speed | d / t", text_of(kits.summary(c, "formulas", "Physics", NOW)))
        self.assertNotIn("Area", text_of(kits.summary(c, "formulas", "Physics", NOW)))
        g = kits.work_out  # noqa: F841
        add(c, "glossary", [{"what": "Mitosis", "meaning": "A cell splits in two"}], "Bio")
        s = kits.summary(c, "glossary", "Bio", NOW)
        self.assertEqual(s["blocks"][0]["rows"], [["Mitosis", "A cell splits in two"]])      # two columns: the screen offers flashcards

    def test_outline(self):
        t = calc("outline", {"thesis": "Zoos help", "points": "They breed rare animals\n- They teach", "words": 500})
        self.assertIn("Introduction (about 50 words)", t)
        self.assertIn("Body 2: They teach (about 200 words)", t)                             # (500 - 100) / 2
        with self.assertRaises(kits.KitError):
            calc("outline", {"thesis": "x", "points": " \n "})

    def test_timetable_now_and_next(self):
        rows = [{"what": "Math", "day": "Wed", "start": "10:00", "end": "10:50", "room": "204"}, {"what": "Lunch", "day": "Every day", "start": "11:30", "end": "12:00"},
                {"what": "Gym", "day": "Thu", "start": "10:00", "end": "11:00"}]
        t = summ("timetable", rows)
        self.assertIn("Now: Math (until 10:50, 204)", t)
        self.assertIn("Next: Lunch (at 11:30)", t)
        self.assertNotIn("Gym", t)

    def test_reading(self):
        t = summ("reading", [{"what": "Dune", "pages": 600, "at": 100, "by": "2026-12-19"}])
        self.assertIn("Dune: 100 / 600 (50 pages a day)", t)                                 # 500 pages over 10 days

    def test_group(self):
        t = summ("group", [{"what": "Slides", "who": "Sam", "due": "2026-12-01", "status": "Doing"}, {"what": "Script", "status": "To do"}, {"what": "Data", "who": "Sam", "status": "Done"}], "History")
        self.assertIn("Done: 1 of 3", t)
        self.assertIn("Late: Slides (Sam)", t)
        self.assertIn("1 task(s) have nobody", t)

    def test_labreport(self):
        t = calc("labreport", {"question": "Does salt change boiling?", "hypothesis": "Salt raises it"})
        self.assertIn("[ ] Materials", t)
        self.assertIn("If (what you change), then", t)
        full = {k: "If salt is added then the hypothesis holds" for k in ("question", "hypothesis", "materials", "method", "data", "analysis", "conclusion")}
        self.assertIn("All seven sections", calc("labreport", full))

    def test_sigfig_and_units(self):
        self.assertEqual(kits.round_sig("0.004567", 2), "0.0046")
        self.assertEqual(kits.round_sig("12345", 2), "12000")
        self.assertEqual(kits.round_sig("2.5", 3), "2.50")
        self.assertAlmostEqual(kits.convert(100, "C", "F"), 212)
        self.assertAlmostEqual(kits.convert(1, "mi", "km"), 1.609344)
        self.assertIn("3 sig figs: 3.14", calc("sigfig", {"value": "3.14159", "figs": 3}))
        self.assertIn("2.54", calc("sigfig", {"value": "1", "figs": 3, "from": "in", "to": "cm"}))
        with self.assertRaises(kits.KitError):
            calc("sigfig", {"value": "5", "from": "kg", "to": "m"})


class Research(unittest.TestCase):
    def test_runs(self):
        rows = [{"what": "Cloth", "result": v, "unit": "s"} for v in (4, 5, 6)] + [{"what": "Foil", "result": 3}]
        t = summ("runs", rows, "Parachutes")
        self.assertIn("Cloth | 3 | 5 | 1 | 4 | 6", t)                                        # mean 5, SD 1
        self.assertIn("Fewer than 3 trials for: Foil", t)

    def test_hypotheses(self):
        t = summ("hypotheses", [{"what": "Bigger falls slower", "status": "Supported"}, {"what": "Colour matters"}], "P")
        self.assertIn("Supported: 1", t)
        self.assertIn("Untested: 1", t)
        self.assertIn("no evidence written down: Bigger falls slower", t)

    def test_stats_matches_known_values(self):
        self.assertAlmostEqual(kits.t_p(2.0, 10), 0.07339, places=4)                         # textbook value
        self.assertAlmostEqual(kits.t_p(2.776, 4), 0.05, places=3)
        w = kits.welch([1, 2, 3, 4, 5], [2, 4, 6, 8, 10])                                    # means 3 and 6, variances 2.5 and 10
        self.assertAlmostEqual(w["t"], -1.8974, places=3)
        self.assertAlmostEqual(w["df"], 5.882, places=2)
        t = calc("stats", {"a": "10, 11, 12, 11, 10, 12", "b": "20 21 22 21 20 22"})
        self.assertIn("statistically significant", t)
        self.assertIn("A is lower than B by 10", t)
        self.assertIn("could easily be chance", calc("stats", {"a": "1 2 3 4 5 6", "b": "2 3 4 5 6 1"}))
        self.assertIn("A | 3 | 2 | 2 | 1 | 1 to 3", calc("stats", {"a": "1 2 3"}))
        with self.assertRaises(kits.KitError):
            calc("stats", {"a": "1 two 3"})

    def test_litmatrix(self):
        self.assertIn("Smith 2020 | Does X? | RCT", summ("litmatrix", [{"what": "Smith 2020", "question": "Does X?", "method": "RCT"}], "P"))

    def test_word_limit(self):
        t = calc("limits", {"text": "one two three four five six.", "limit": 4})
        self.assertIn("Words: 6 (limit 4)", t)
        self.assertIn("2 words over", t)
        self.assertIn("Inside the limit", calc("limits", {"text": "Short one.", "limit": 250}))

    def test_pitch(self):
        t = summ("pitch", [{"what": "Why this topic?", "answer": "Because", "confidence": "Solid"}, {"what": "What would you change?"}], "P")
        self.assertIn("Solid: 1", t)
        self.assertIn("[ ] What would you change?", t)

    def test_chart(self):
        c = kits.work_out(mem(), "chart", {"data": "Paper 3.4\nCloth, 4.6\nFoil: 3.1", "kind": "Line"}, NOW)
        self.assertEqual((c["blocks"][0]["kind"], c["blocks"][0]["labels"], c["blocks"][0]["values"]), ("line", ["Paper", "Cloth", "Foil"], [3.4, 4.6, 3.1]))
        self.assertIn("Highest: 4.6 (Cloth)", text_of(c))
        with self.assertRaises(kits.KitError):
            calc("chart", {"data": "no numbers here"})

    def test_variables(self):
        bad = summ("variables", [{"what": "Size", "kind": "Independent", "how": "cut"}, {"what": "Shape", "kind": "Independent", "how": "cut"}], "P")
        self.assertIn("2 independent variables", bad)
        self.assertIn("No dependent variable", bad)
        good = summ("variables", [{"what": "Size", "kind": "Independent", "how": "a"}, {"what": "Time", "kind": "Dependent", "how": "b"}] + [{"what": f"C{i}", "kind": "Controlled", "how": "c"} for i in range(3)], "P")
        self.assertIn("fair test", good)

    def test_samplesize(self):
        self.assertIn("Trials per group: 16", calc("samplesize", {"diff": 1, "sd": 1}))      # 2 * (2.8016)^2 = 15.7
        self.assertIn("Trials per group: 63", calc("samplesize", {"diff": 1, "sd": 2}))      # 15.7 * 4 = 62.8
        with self.assertRaises(kits.KitError):
            calc("samplesize", {"diff": 0, "sd": 1})

    def test_milestones(self):
        t = summ("milestones", [{"what": "Poster", "due": "2026-12-12", "days": 5}, {"what": "Trials", "due": "2026-12-01"}, {"what": "Plan", "due": "2026-11-01", "done": True}], "P")
        self.assertIn("Done: 1 of 3", t)
        self.assertIn("Poster (start by Dec 7)", t)
        self.assertIn("Past due: Trials", t)
        self.assertIn("Start now to finish on time: Poster", t)


class Office(unittest.TestCase):
    STOCK = [{"what": "Toothbrush", "have": 50, "per_kit": 1, "low": 60, "cost": 0.5}, {"what": "Floss", "have": 30, "per_kit": 2, "cost": 1}, {"what": "Banner", "have": 1}]

    def test_stock(self):
        t = summ("stock", self.STOCK)
        self.assertIn("Kits you can make now: 15 (Floss runs out first)", t)                 # 30 // 2
        self.assertIn("Cost of one kit: $2.50", t)
        self.assertIn("Running low: Toothbrush (50 left)", t)

    def test_kit_goal_reads_the_stock(self):
        c = mem()
        add(c, "stock", self.STOCK)
        t = calc("kitgoal", {"kits": 40}, c)
        self.assertIn("Floss | 80 | 30 | 50 | $50.00", t)
        self.assertIn("Toothbrush | 40 | 50 | 0 | $0.00", t)
        self.assertIn("Cost to get there: $50.00", t)
        with self.assertRaises(kits.KitError):
            calc("kitgoal", {"kits": 5})                                                      # empty stock

    def test_events(self):
        t = summ("events", [{"what": "Kit drive", "date": "2026-12-20", "place": "Library", "status": "Planning"}, {"what": "Old", "date": "2026-01-01"}, {"what": "Someday"}])
        self.assertIn("12-20: Kit drive at Library [Planning]", t)
        self.assertIn("no date: Someday", t)
        self.assertNotIn("Old", t)
        self.assertIn("Nobody is leading", t)

    def test_meetings(self):
        t = summ("meetings", [{"what": "Budget", "date": "2026-12-01", "action": "Email treasurer", "owner": "Ava", "due": "2026-12-05"}, {"what": "Chat"}, {"what": "X", "action": "Done thing", "done": True}])
        self.assertIn("Open actions: 1", t)
        self.assertIn("Late: 1", t)
        self.assertIn("Email treasurer | Ava | 2026-12-05", t)

    def test_thanks_never_sends(self):
        t = summ("thanks", [{"what": "Smile Dental", "for": "brushes", "date": "2026-11-20"}, {"what": "Rotary", "status": "Sent by Hari"}])
        self.assertIn("To write: 1", t)
        self.assertIn("Waiting more than a week: Smile Dental", t)
        self.assertIn("never sends", t)

    def test_ledger(self):
        t = summ("ledger", [{"what": "Grant", "amount": 500, "date": "2026-11-02"}, {"what": "Brushes", "amount": "-120.50", "category": "Supplies", "date": "2026-12-03"}])
        self.assertIn("Balance: $379.50", t)
        self.assertIn("This month: -$120.50 (1 entries)", t)
        self.assertIn("Supplies: 120.5$", t)

    def test_grantdocs(self):
        t = summ("grantdocs", [{"what": "IRS letter", "have": True}, {"what": "Board list"}, {"what": "Insurance", "have": True, "expires": "2027-01-15"}])
        self.assertIn("Ready: 2 of 3", t)
        self.assertIn("[ ] Board list", t)
        self.assertIn("Insurance (2027-01-15)", t)

    def test_wishlist(self):
        t = summ("wishlist", [{"what": "Bags", "priority": "Low"}, {"what": "Toothpaste", "qty": 200, "priority": "High", "status": "Asked"}, {"what": "Got", "status": "Received"}])
        self.assertLess(t.index("Toothpaste | 200 | High"), t.index("Bags | - | Low"))
        self.assertIn("Received: 1", t)

    def test_roles(self):
        t = summ("roles", [{"what": "Treasurer", "who": "Ava", "ends": "2027-01-10"}, {"what": "Secretary"}])
        self.assertIn("Open seats: 1", t)
        self.assertIn("Treasurer (Ava, 2027-01-10)", t)

    def test_monthly_report_uses_only_what_was_entered(self):
        c = mem()
        add(c, "ledger", [{"what": "Grant", "amount": 500, "date": "2026-11-02"}, {"what": "Brushes", "amount": -120, "date": "2026-11-09"}, {"what": "Other month", "amount": 999, "date": "2026-10-01"}])
        add(c, "events", [{"what": "Kit drive", "date": "2026-11-15", "status": "Done"}])
        add(c, "stock", self.STOCK)
        t = calc("monthly", {"month": "2026-11"}, c)
        for bit in ("In: $500.00", "Out: $120.00", "2026-11-15: Kit drive [Done]", "- None recorded", "today: 15 (Floss runs out first)", "Check every figure"):
            self.assertIn(bit, t)
        self.assertNotIn("999", t)
        self.assertIn("Nothing was entered for 2026-09", calc("monthly", {"month": "2026-09"}, c))


class Projects(unittest.TestCase):
    def test_bom(self):
        t = summ("bom", [{"what": "ESP32", "qty": 2, "each": 6}, {"what": "LED", "qty": 10, "each": 0.1, "have": True}, {"what": "Case"}], "Bot")
        self.assertIn("Whole build: $13.00", t)
        self.assertIn("Still to buy: $12.00 (2 parts)", t)
        self.assertIn("No price yet for: Case", t)

    def test_pins(self):
        t = summ("pins", [{"what": "GPIO4", "to": "LED"}, {"what": "gpio4", "to": "Button", "mode": "In"}, {"what": "GND", "to": "LED", "mode": "Ground"}, {"what": "GND", "to": "Button", "mode": "Ground"}], "Bot")
        self.assertIn("Used twice: gpio4: LED and Button", t)
        self.assertEqual(t.count("Used twice"), 1)

    def test_bugs(self):
        t = summ("bugs", [{"what": "Crash on start", "severity": "High"}, {"what": "Typo", "severity": "Low", "steps": "open it", "status": "Fixed"}], "Bot")
        self.assertIn("Open: 1", t)
        self.assertIn("High: 1", t)
        self.assertIn("No steps to make it happen for: Crash on start", t)

    def test_changelog(self):
        t = summ("changelog", [{"what": "1.1", "change": "Dark mode", "kind": "Added", "date": "2026-12-01"}, {"what": "1.1", "change": "Login crash", "kind": "Fixed", "date": "2026-12-01"}, {"what": "1.0", "change": "First", "kind": "Added", "date": "2026-11-01"}], "Bot")
        self.assertLess(t.index("## 1.1 (2026-12-01)"), t.index("## 1.0 (2026-11-01)"))
        self.assertIn("### Fixed\n- Login crash", t)

    def test_buildlog(self):
        t = summ("buildlog", [{"what": f"try {i}", "result": "Failed", "next": "check wiring", "date": f"2026-12-0{i}"} for i in (1, 2, 3)], "Bot")
        self.assertIn("Failed: 3", t)
        self.assertIn("Three failed tries in a row", t)
        self.assertIn("(2026-12-03): check wiring", t)

    def test_led_and_divider(self):
        t = calc("ohm", {"vs": 5, "vf": 2, "ma": 20})                                        # (5-2)/0.02 = 150 ohms exactly
        self.assertIn("Resistor: 150 Ω", t)
        self.assertIn("LED current: 20 mA", t)
        self.assertIn("Resistor: 180 Ω", calc("ohm", {"vs": 5, "vf": 2, "ma": 18}))          # 166.7 -> next E12 up
        t = calc("ohm", {"vs": 5, "r1": 10000, "r2": 10000})
        self.assertIn("Divider output: 2.5 V", t)
        self.assertIn("too high for a 3.3 V pin", calc("ohm", {"vs": 5, "r1": 1000, "r2": 4000}))
        self.assertIn("must be higher than", calc("ohm", {"vs": 3, "vf": 3.2, "ma": 20}))
        with self.assertRaises(kits.KitError):
            calc("ohm", {"vs": 5})

    def test_battery(self):
        self.assertIn("Runs for about: 16 h", calc("battery", {"mah": 2000, "active": 100}))  # 1600 / 100
        t = calc("battery", {"mah": 2000, "active": 100, "sleep": 0.1, "pct": 10})           # avg 10.09 mA -> 158.6 h = 6.6 days
        self.assertIn("6.6 days", t)
        with self.assertRaises(kits.KitError):
            calc("battery", {"mah": 2000, "active": 0})

    def test_democheck(self):
        self.assertIn("[ ] Charged", summ("democheck", [{"what": "Charged"}, {"what": "Code flashed", "done": True}], "Bot"))
        self.assertIn("Ready to demo", summ("democheck", [{"what": "Charged", "done": True}], "Bot"))

    def test_spec(self):
        t = calc("spec", {"name": "Plant bot", "problem": "Plants die", "must": "\n".join(f"m{i}" for i in range(6))})
        self.assertIn("6 must-haves", t)
        self.assertIn("Nothing under 'not doing'", t)
        self.assertIn("No 'done when'", t)
        self.assertIn("Project: Plant bot", t)

    def test_commands(self):
        self.assertIn("Run tests | npm test | overlay", summ("commands", [{"what": "Run tests", "command": "npm test", "where": "overlay"}], "Clicky"))


class Routes(unittest.TestCase):
    def test_add_edit_list_delete_and_calc(self):
        from aiohttp import web
        from aiohttp.test_utils import TestClient, TestServer
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "m.db")

            @contextmanager
            def db():
                conn = sqlite3.connect(path, timeout=2)
                conn.row_factory = sqlite3.Row
                try:
                    yield conn
                    conn.commit()
                finally:
                    conn.close()
            with db() as c:
                kits.init(c)
                trash.init(c)
            app = web.Application()
            kits.setup(app, db)

            async def go():
                async with TestClient(TestServer(app)) as cl:
                    self.assertEqual(len((await (await cl.get("/api/kits")).json())["kits"]), 40)
                    self.assertEqual((await cl.get("/api/kits/nope")).status, 404)
                    r = await cl.post("/api/kits/bom/row", json={"scope": "Bot", "data": {"what": "ESP32", "qty": 1, "each": 6}})
                    rid = (await r.json())["id"]
                    self.assertEqual((await cl.post("/api/kits/bom/row", json={"scope": "Bot", "data": {"qty": 1}})).status, 400)
                    await cl.post("/api/kits/bom/row", json={"id": rid, "scope": "Bot", "data": {"what": "ESP32", "qty": 2, "each": 6}})
                    one = await (await cl.get("/api/kits/bom?scope=Bot")).json()
                    self.assertEqual(len(one["rows"]), 1)
                    self.assertIn("$12.00", blocks.as_text(one["summary"]))
                    self.assertEqual(one["scopes"], ["Bot"])
                    self.assertEqual((await (await cl.get("/api/kits/bom?scope=Other")).json())["rows"], [])
                    await cl.post(f"/api/kits/bom/row/{rid}/delete", json={})
                    self.assertIsNone((await (await cl.get("/api/kits/bom?scope=Bot")).json())["summary"])
                    with db() as c:
                        self.assertEqual(trash.listing(c)[0]["label"], "ESP32")
                    r = await cl.post("/api/kits/battery/calc", json={"data": {"mah": 2000, "active": 100}})
                    self.assertIn("16 h", blocks.as_text((await r.json())["set"]))
                    self.assertEqual((await cl.post("/api/kits/battery/calc", json={"data": {"mah": 2000}})).status, 400)
                    self.assertEqual((await cl.post("/api/kits/bom/calc", json={"data": {}})).status, 400)
                    self.assertEqual((await cl.post("/api/kits/battery/row", json={"data": {"mah": 1}})).status, 400)
            asyncio.run(go())


if __name__ == "__main__":
    unittest.main()
