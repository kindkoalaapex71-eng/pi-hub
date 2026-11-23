# Study tests: sources -> guide / flashcards / quiz / answer, by the Pi's own model or by a chat tab.

import asyncio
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
import brains  # noqa: E402
import hub  # noqa: E402
import study  # noqa: E402
from test_hub import FakeProfile  # noqa: E402

CARDS = {"cards": [{"q": "What makes ATP?", "a": "Mitochondria", "src": "S1"}, {"q": "", "a": "dropped: no question"}, {"q": "Where is DNA kept?", "a": "The nucleus"}]}
QUIZ = {"quiz": [{"q": "ATP is made in the…", "choices": ["nucleus", "mitochondria", "ribosome", "wall"], "answer": 1, "why": "See [S1]"},
                 {"q": "bad one", "choices": ["only"], "answer": 0}, {"q": "out of range", "choices": ["a", "b"], "answer": 5}]}


FAKE_BRAIN = (
    "import sys, json; p = sys.stdin.read(); "
    "print(json.dumps({'title': 'Cells', 'children': [{'title': 'Energy', 'children': [{'title': 'ATP'}]}, {'title': 'bad', 'children': 'x'}]}) "
    "if 'mind map' in p else 'GUIDE from subscription. Sources seen: ' + str(p.count('[S')))"
)


def docx_bytes(*paras):
    import io, zipfile
    W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f'<w:p><w:r><w:t>{p}</w:t></w:r></w:p>' for p in paras)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", f'<w:document xmlns:w="{W}"><w:body>{body}</w:body></w:document>')
    return buf.getvalue()


def pptx_bytes(*slides):
    import io, zipfile
    A = "http://schemas.openxmlformats.org/drawingml/2006/main"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for i, text in enumerate(slides, 1):
            z.writestr(f"ppt/slides/slide{i}.xml", f'<p:sld xmlns:p="x" xmlns:a="{A}"><a:p><a:r><a:t>{text}</a:t></a:r></a:p></p:sld>')
    return buf.getvalue()


def pdf_bytes(text):
    """A tiny one-page PDF with real text in it."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out)); out += str(i).encode() + b" 0 obj\n" + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    return out + b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n" + str(xref).encode() + b"\n%%EOF\n"


class FileTests(unittest.TestCase):
    def test_word_powerpoint_pdf_and_text(self):
        self.assertEqual(study.file_text("notes.docx", docx_bytes("Osmosis moves water.", "Diffusion moves solutes.")), "Osmosis moves water.\nDiffusion moves solutes.")
        self.assertIn("Slide 2\nThe Calvin cycle fixes carbon", study.file_text("deck.pptx", pptx_bytes("Light reactions make ATP", "The Calvin cycle fixes carbon")))
        self.assertIn("Mitochondria make ATP for the cell", study.file_text("chapter.pdf", pdf_bytes("Mitochondria make ATP for the cell")))
        self.assertEqual(study.file_text("a.txt", b"Plain text notes about enzymes."), "Plain text notes about enzymes.")

    def test_unreadable_files_are_explained(self):
        for name, data, word in (("x.docx", b"not a zip", "couldn't be read"), ("x.xyz", b"data here", "isn't supported"), ("scan.pdf", pdf_bytes(""), "No readable text")):
            with self.assertRaises(study.StudyError) as e:
                study.file_text(name, data)
            self.assertIn(word, str(e.exception))

    def test_mind_map_parse(self):
        tree = study.parse("map", '{"title":"Cells","children":[{"title":"Energy","children":[{"title":"ATP"},{"nope":1}]},{"title":""}]}')
        self.assertEqual(tree, {"title": "Cells", "children": [{"title": "Energy", "children": [{"title": "ATP", "children": []}]}]})
        with self.assertRaises(study.StudyError):
            study.parse("map", '{"title":"Alone","children":[]}')


class ParseTests(unittest.TestCase):
    def test_cards_in_a_code_fence(self):
        import json
        cards = study.parse("cards", "Here you go:\n```json\n" + json.dumps(CARDS) + "\n```")
        self.assertEqual([c["q"] for c in cards], ["What makes ATP?", "Where is DNA kept?"])

    def test_quiz_drops_broken_questions(self):
        import json
        quiz = study.parse("quiz", json.dumps(QUIZ))
        self.assertEqual(len(quiz), 1)
        self.assertEqual(quiz[0]["choices"][quiz[0]["answer"]], "mitochondria")

    def test_placeholder_choices_are_refused(self):
        with self.assertRaises(study.StudyError):
            study.parse("quiz", '{"quiz":[{"q":"Where?","choices":["a","b","c","d"],"answer":2}]}')

    def test_unusable_replies_are_refused(self):
        for kind, text in (("cards", "I can't do that"), ("quiz", '{"quiz": []}'), ("guide", "ok")):
            with self.assertRaises(study.StudyError):
                study.parse(kind, text)

    def test_question_needed_for_ask(self):
        with self.assertRaises(study.StudyError):
            study.prompt("answer", "Bio", [], "")
        system, user = study.prompt("quiz", "Bio", [{"n": 1, "kind": "note", "text": "cells"}], "membranes")
        self.assertIn("Focus on: membranes", system); self.assertIn("Use only the numbered sources", system); self.assertIn("[S1] (note)\ncells", user)


class StudyFlow(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(); t = Path(self.tmp.name)
        pi.DB_FILE, pi.CONFIG_FILE, hub.LOG_FILE = t / "memory.db", t / "config.json", t / "relays.jsonl"
        hub.profiles.clear(); hub.pending.clear(); hub.watches.clear(); hub.waiting.clear()
        self.asked = []

        async def fake(app, cfg, system, user, as_json=False, images=None, **kw):
            self.asked.append((system, user))
            if "flashcards" in system: return CARDS
            if "multiple-choice quiz" in system: return QUIZ
            if "ONE multiple-choice question" in system:   # the Pi writes its quiz one question at a time
                n = user.count("\n- ")
                return {"q": f"Question {n + 1}?", "choices": ["red", "green", "blue", "none"], "answer": n % 4, "why": "See [S1]"}
            if "study guide" in system: return "## Big picture\nCells make energy in mitochondria [S1]."
            if "Answer this question" in system: return "Mitochondria make ATP [S1]."
            return {} if as_json else "ok"
        self._orig = brain.organizer; brain.organizer = fake
        # Stand-in subscription brain: a tiny script instead of the real Claude / ChatGPT apps (tests never touch your accounts).
        self._engines = dict(brains.ENGINES); brains.ENGINES.clear()
        brains.ENGINES['claude'] = {'name': 'Claude (your subscription)', 'exe': sys.executable, 'login': 'sign in',
                                    'args': ['-c', FAKE_BRAIN]}
        brains.ENGINES['codex'] = {'name': 'ChatGPT (your subscription)', 'exe': sys.executable, 'login': 'Type codex login.',
                                   'args': ['-c', 'import sys; print("ERROR: You have hit your usage limit. try again at Nov 19th"); sys.exit(1)']}
        self.hub_server = TestServer(hub.make_app()); await self.hub_server.start_server()
        hub_base = str(self.hub_server.make_url("")).rstrip("/")
        pi.CFG.update(hub_url=hub_base, hub_token="test-token", llm_url="http://127.0.0.1:9", brain_dir=str(t / "brain"), backup_dir=str(t / "backups"),
                      warm_up=False, worker_idle=0.05, connector_tick=3600, pi_token="")
        self.pi_server = TestServer(pi.make_app()); await self.pi_server.start_server()
        self.base = str(self.pi_server.make_url("")).rstrip("/")
        self.http = ClientSession()
        self.chat = FakeProfile("work", {"claude": {"replies": ["old"], "busy": False}})
        await self.chat.connect(self.http, hub_base)
        while not hub.profiles.get("work", {}).get("tabs"):
            await asyncio.sleep(0.02)
        await self.call("POST", "/api/projects", {"name": "Bio", "kind": "school"})

    async def asyncTearDown(self):
        brain.organizer = self._orig
        brains.ENGINES.clear(); brains.ENGINES.update(self._engines)
        await self.chat.ws.close(); await self.http.close()
        await self.pi_server.close(); await self.hub_server.close(); self.tmp.cleanup()

    async def call(self, method, path, body=None):
        async with self.http.request(method, self.base + path, json=body) as r:
            return r.status, await r.json(content_type=None)

    async def until(self, check, tries=200):
        for _ in range(tries):
            got = await check()
            if got: return got
            await asyncio.sleep(0.03)
        self.fail("timed out waiting")

    async def test_rated_cards_come_back_later_and_the_harder_ones_sooner(self):
        import time
        with pi.db() as c:
            deck = study.save_item(c, "Bio", "cards", [{"q": "What makes ATP?", "a": "Mitochondria"}, {"q": "Where is DNA?", "a": "Nucleus"}, {"q": "Unseen?", "a": "Yes"}], "test")
        _, v = await self.call("GET", "/api/study?project=Bio")
        self.assertEqual(v["review"], {"due": 0, "new": 3, "next": None})              # nothing is due until you've seen a card once
        _, again = await self.call("POST", f"/api/study/item/{deck}/rate", {"i": 0, "rating": "again"})
        _, easy = await self.call("POST", f"/api/study/item/{deck}/rate", {"i": 1, "rating": "easy"})
        self.assertLess(again["due"], time.time() + 300)                               # forgotten: back within minutes
        self.assertGreater(easy["due"], time.time() + 86400)                           # easy: not for days
        st, bad = await self.call("POST", f"/api/study/item/{deck}/rate", {"i": 9, "rating": "good"})
        self.assertNotEqual(st, 200)
        st, bad = await self.call("POST", f"/api/study/item/{deck}/rate", {"i": 0, "rating": "perfect"})
        self.assertNotEqual(st, 200)
        with pi.db() as c:
            soon = study.review(c, "Bio", now=time.time() + 600, with_cards=True)
            self.assertEqual((soon["due"], soon["new"], [x["q"] for x in soon["cards"]]), (1, 1, ["What makes ATP?"]))
            self.assertEqual(study.review_everywhere(c, now=time.time() + 30 * 86400), [{"project": "Bio", "kind": "school", "due": 2}])
        await self.call("POST", f"/api/study/item/{deck}/delete", {})
        with pi.db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM card_reviews").fetchone()[0], 0)

    async def items(self):
        return (await self.call("GET", "/api/study?project=Bio"))[1]["items"]

    async def test_no_sources_is_explained(self):
        st, out = await self.call("POST", "/api/study/make", {"project": "Bio", "kind": "cards"})
        self.assertNotEqual(st, 200); self.assertIn("no sources yet", out["error"])

    async def test_pi_makes_flashcards_quiz_guide_and_answer(self):
        await self.call("POST", "/api/study/source", {"project": "Bio", "text": "Mitochondria make ATP. DNA is kept in the nucleus."})
        for kind, topic in (("cards", ""), ("quiz", "energy"), ("guide", ""), ("answer", "What makes ATP?")):
            st, out = await self.call("POST", "/api/study/make", {"project": "Bio", "kind": kind, "engine": "local", "topic": topic})
            self.assertEqual((st, out["status"]), (200, "working"), out)

        async def four():
            got = await self.items(); return got if len(got) == 4 else None
        got = {i["kind"]: i for i in await self.until(four)}
        self.assertEqual((got["cards"]["size"], got["quiz"]["size"], got["quiz"]["title"], got["cards"]["made_by"]), ("2 cards", "5 questions", "Quiz: energy", "This Pi"))
        _, cards = await self.call("GET", f"/api/study/item/{got['cards']['id']}")
        self.assertEqual(cards["content"][0], {"q": "What makes ATP?", "a": "Mitochondria", "src": "S1"})
        _, ans = await self.call("GET", f"/api/study/item/{got['answer']['id']}")
        self.assertIn("[S1]", ans["content"])
        self.assertTrue(any("Mitochondria make ATP" in user for _, user in self.asked))   # the sources really were given to the model
        _, view = await self.call("GET", "/api/study?project=Bio")
        self.assertEqual(view["jobs"], [])
        self.assertEqual([e["id"] for e in view["engines"]], ["cli:claude", "cli:codex", "work/claude", "local"])   # subscriptions first, the Pi last

    async def test_subscription_brain_makes_a_guide_and_a_mind_map_without_a_send_tap(self):
        async with self.http.post(self.base + "/api/study/file?project=Bio&name=cells.docx", data=docx_bytes("Mitochondria make ATP.", "DNA lives in the nucleus.")) as r:
            self.assertEqual(r.status, 200, await r.text())
        for kind in ("guide", "map"):
            st, out = await self.call("POST", "/api/study/make", {"project": "Bio", "kind": kind, "engine": "cli:claude"})
            self.assertEqual((st, out["status"]), (200, "working"), out)

        async def two():
            got = await self.items(); return got if len(got) == 2 else None
        got = {i["kind"]: i for i in await self.until(two)}
        self.assertEqual((got["guide"]["made_by"], got["map"]["size"]), ("Claude", "2 branches"))
        _, guide = await self.call("GET", f"/api/study/item/{got['guide']['id']}")
        self.assertTrue(guide["content"].startswith("GUIDE from subscription. Sources seen:"))   # the file's text reached it as a numbered source
        _, state = await self.call("GET", "/api/hub/state")
        self.assertEqual(state["pending"], [])                                                     # nothing waits for a tap on this route

    async def test_subscription_usage_limit_is_said_plainly(self):
        await self.call("POST", "/api/study/source", {"project": "Bio", "text": "Cells have membranes."})
        await self.call("POST", "/api/study/make", {"project": "Bio", "kind": "guide", "engine": "cli:codex"})

        async def failed():
            _, v = await self.call("GET", "/api/study?project=Bio")
            return v if v["jobs"] and v["jobs"][0]["status"] == "failed" else None
        view = await self.until(failed)
        self.assertIn("ChatGPT has hit its usage limit", view["jobs"][0]["error"])
        self.assertIn("Nov 19th", view["jobs"][0]["error"])

    async def test_ask_needs_a_question(self):
        await self.call("POST", "/api/study/source", {"project": "Bio", "text": "Cells have membranes."})
        st, out = await self.call("POST", "/api/study/make", {"project": "Bio", "kind": "answer", "engine": "local"})
        self.assertNotEqual(st, 200); self.assertIn("question", out["error"])

    async def test_chat_tab_route_waits_for_send_then_reply_becomes_the_guide(self):
        await self.call("POST", "/api/study/source", {"project": "Bio", "text": "Osmosis moves water across a membrane."})
        st, out = await self.call("POST", "/api/study/make", {"project": "Bio", "kind": "guide", "engine": "work/claude"})
        self.assertEqual((st, out["status"]), (200, "confirm"))
        self.assertEqual(self.chat.sent, [])                                    # nothing goes out before the tap
        _, state = await self.call("GET", "/api/hub/state")
        pending = state["pending"][0]
        self.assertIn("Osmosis moves water", pending["text"]); self.assertIn("[S1]", pending["text"])
        _, view = await self.call("GET", "/api/study?project=Bio")
        self.assertEqual(view["jobs"][0]["status"], "confirm")
        await self.call("POST", f"/api/relay/{pending['id']}/confirm", {"project": "Bio"})
        self.assertEqual(len(self.chat.sent), 1)

        async def made():
            await self.call("GET", "/api/hub/state")            # the screen polls this; finished replies are picked up here
            got = await self.items(); return got or None
        got = await self.until(made)
        self.assertEqual((got[0]["kind"], got[0]["made_by"]), ("guide", "claude"))
        _, item = await self.call("GET", f"/api/study/item/{got[0]['id']}")
        self.assertTrue(item["content"].startswith("answer to:"))
        _, notes = await self.call("GET", "/api/notes?project=Bio")
        self.assertEqual([n["kind"] for n in notes["notes"]], ["source"])        # the study reply isn't filed as a note or re-used as a source

    async def test_cancel_removes_the_request(self):
        await self.call("POST", "/api/study/source", {"project": "Bio", "text": "Cells."})
        await self.call("POST", "/api/study/make", {"project": "Bio", "kind": "guide", "engine": "work/claude"})
        _, state = await self.call("GET", "/api/hub/state")
        await self.call("POST", f"/api/relay/{state['pending'][0]['id']}/cancel", {})
        _, view = await self.call("GET", "/api/study?project=Bio")
        self.assertEqual((view["jobs"], view["items"]), ([], []))

    async def test_unusable_chat_reply_is_reported_not_saved(self):
        await self.call("POST", "/api/study/source", {"project": "Bio", "text": "Cells."})
        await self.call("POST", "/api/study/make", {"project": "Bio", "kind": "cards", "engine": "work/claude"})
        _, state = await self.call("GET", "/api/hub/state")
        await self.call("POST", f"/api/relay/{state['pending'][0]['id']}/confirm", {"project": "Bio"})

        async def failed():
            await self.call("GET", "/api/hub/state")
            _, v = await self.call("GET", "/api/study?project=Bio")
            return v if v["jobs"] and v["jobs"][0]["status"] == "failed" else None
        view = await self.until(failed)                      # the stand-in chat answers in plain words, not flashcards
        self.assertIn("format", view["jobs"][0]["error"]); self.assertEqual(view["items"], [])


if __name__ == "__main__":
    unittest.main()
