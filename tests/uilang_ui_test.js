// Answer cards on the touchscreen (pi/ui/hub-uilang.js + the office's UI language copied into pi/ui/vendor/uilang/).
// Run with: node --test tests/uilang_ui_test.js   (no browser, no npm packages: tests/uilang_fakedom.js stands in for the page;
// it is a copy of the office's tests/js/fakedom.js, and it throws if anything touches innerHTML)
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { Document, all, byTag, fire } = require("./uilang_fakedom.js");

const UI = path.join(__dirname, "..", "pi", "ui");
const UiLang = require(path.join(UI, "vendor", "uilang", "uilang.js"));
const H = require(path.join(UI, "hub-uilang.js"));
const read = (f) => fs.readFileSync(path.join(UI, f), "utf8");

const SCRIPT = 'root = Card([CardHeader("Due this week"), t, more])\nt = Table([Col("Class"), Col("Due", "due", "date")], [["English", "2026-12-08"]])\nmore = FollowUps(["Plan Monday"])';
const ANSWER = "Two things are due this week.\n\n```ui\n" + SCRIPT + "\n```";

// ---------------------------------------------------------------- splitting an answer
test("a ```ui block is taken out of the words", () => {
  const s = H.uiSplit(ANSWER);
  assert.equal(s.text, "Two things are due this week.");
  assert.deepEqual(s.scripts, [SCRIPT]);
  assert.equal(H.uiHas(ANSWER), true);
});

test("a bare script (the office's form) is all card, no words", () => {
  assert.deepEqual(H.uiSplit(SCRIPT), { text: "", scripts: [SCRIPT] });
  assert.equal(H.uiPlain(SCRIPT), "");
  assert.equal(UiLang.isUiLang(SCRIPT), H.uiBare(SCRIPT), "same test as the library's isUiLang");
});

test("plain answers and other code blocks are left alone", () => {
  const code = "Try this:\n```python\nx = 1\nroot = 2\n```";
  assert.deepEqual(H.uiSplit(code), { text: code, scripts: [] });
  assert.equal(H.uiPlain("Just words. x = 3 is fine"), "Just words. x = 3 is fine");
  assert.equal(H.uiHas(""), false);
  assert.equal(H.uiPlain(undefined), "");
});

test("words after the block are kept, and an unclosed block still counts", () => {
  const s = H.uiSplit("Here.\n```ui\n" + SCRIPT + "\n```\nChanged on the hub: added a deadline.");
  assert.equal(s.text, "Here.\n\nChanged on the hub: added a deadline.");
  assert.equal(H.uiSplit("Here.\n```ui\nroot = Card([])").scripts[0], "root = Card([])");
});

test("while it streams, half a script is never shown", () => {
  assert.equal(H.uiLive("Two things"), "Two things");
  assert.equal(H.uiLive("Two things.\n\n```u"), "Two things.\n\nDrawing it…");
  assert.equal(H.uiLive("Two things.\n\n```ui\nroot = Card([Card"), "Two things.\n\nDrawing it…");
  assert.equal(H.uiLive("root = Card([Stat(\"Due\", 2)])"), "Drawing it…");
});

// ---------------------------------------------------------------- drawing it, lazily
function mount(m, opts = {}) {
  const doc = new Document();
  const asked = [], loads = [];
  const load = () => { loads.push(1); return Promise.resolve(UiLang); };
  const el = H.asstUi(m, { ask: (t, o) => asked.push([t, o]), load, doc, ...opts });
  if (el) doc.body.appendChild(el);
  return { doc, el, asked, loads };
}
const tick = () => new Promise((r) => setImmediate(r));

test("no card, no library: plain answers never load it", () => {
  const { el, loads } = mount({ me: "hi", them: "Hello!" });
  assert.equal(el, null);
  assert.equal(loads.length, 0);
});

test("a failed answer draws nothing", () => {
  assert.equal(mount({ me: "x", them: ANSWER, failed: true }).el, null);
});

test("a card answer loads the library and draws with safe DOM only", async () => {
  const { el, loads } = mount({ me: "what's due", them: ANSWER });
  assert.equal(el.textContent, "Drawing it…");
  await tick();
  assert.equal(loads.length, 1);
  assert.match(el.textContent, /Due this week/);
  assert.match(el.textContent, /English/);
  assert.equal(byTag(el, "table").length, 1);
});

test("follow-up chips and @ToAssistant buttons send their text as the next message", async () => {
  const m = { me: "q", them: "Pick one.\n```ui\nroot = Stack([FollowUps([\"Plan Monday\"]), Button(\"Quiz me\", @ToAssistant(\"Quiz me on English\"))])\n```" };
  const { el, asked } = mount(m);
  await tick();
  byTag(el, "button").forEach((b) => fire(b, "click"));
  assert.deepEqual(asked, [["Plan Monday", {}], ["Quiz me on English", {}]]);
});

test("@Open never navigates from the hub", async () => {
  const { el, asked } = mount({ me: "q", them: '```ui\nroot = Button("Approvals", @Open("#/approvals"))\n```' });
  await tick();
  const ev = fire(byTag(el, "button")[0], "click");
  assert.equal(asked.length, 0);
  assert.equal(ev.defaultPrevented, true);
});

test("a form posts back to the assistant as a message (brain only), once, and stays sent after a repaint", async () => {
  const m = { me: "add a test", them: 'Fill this in.\n```ui\nroot = Form("deadline", [Input("what", "What", "text", null, {required: true}), DatePicker("due", "Due")], "Add it")\n```' };
  let { el, asked } = mount(m);
  await tick();
  const form = byTag(el, "form")[0];
  fire(form, "submit");
  assert.equal(asked.length, 0, "required field empty: nothing sent");
  all(el, (e) => e.getAttribute("data-uil-name") === "what")[0].value = "Bio test";
  all(el, (e) => e.getAttribute("data-uil-name") === "due")[0].value = "2026-12-09";
  fire(form, "submit");
  assert.deepEqual(asked, [['Form deadline submitted: {"what":"Bio test","due":"2026-12-09"}', { brain_only: true }]]);
  fire(form, "submit");
  assert.equal(asked.length, 1, "never sent twice");
  const saved = JSON.parse(JSON.stringify(m));                      // asstKeep saves the log as JSON
  ({ el } = mount(saved));
  await tick();
  assert.equal(byTag(el, "fieldset")[0].hasAttribute("disabled"), true, "still locked after a repaint or a restart");
});

test("a script with only unknown parts says so instead of an empty box", async () => {
  const { el } = mount({ me: "q", them: '```ui\nroot = Rocket("x")\n```' });
  await tick();
  assert.match(el.textContent, /couldn't be (drawn|shown)/);
});

test("the library failing to load leaves a note, not a blank", async () => {
  const { el } = mount({ me: "q", them: ANSWER }, { load: () => Promise.reject(new Error("offline")) });
  await tick();
  assert.match(el.textContent, /didn't load/);
});

// ---------------------------------------------------------------- wiring in the page
test("the page loads only the small helper; the library is fetched on demand", () => {
  const html = read("hub.html");
  assert.match(html, /<script src="hub-uilang\.js"><\/script>/);
  assert.doesNotMatch(html, /vendor\/uilang/);
  const src = read("hub-uilang.js");
  assert.match(src, /"vendor\/uilang\/uilang\.js"/);
  assert.match(src, /"vendor\/uilang\/uilang\.css"/);
  assert.match(src, /"hub-uilang\.css"/);
  assert.doesNotMatch(src, /innerHTML|insertAdjacentHTML|eval\(|new Function/);
});

test("the assistant sheet draws cards and never reads, copies or saves a script", () => {
  const a = read("hub-assistant.js");
  assert.match(a, /asstUi\(m, \{ ask: \(q, o\) => ask\(q, o\) \}\)/);
  assert.match(a, /function asstSpeak\(text\) \{\r?\n  text = asstWords\(text\);/);
  assert.match(a, /clipboard\.writeText\(asstWords\(m\.them\)\)/);
  assert.match(a, /\$\{m\.me\}\\n\\n\$\{asstWords\(m\.them\)\}/);
  assert.match(a, /asstLiveWords\(m\.live\)/);
  assert.match(a, /detail: asstWords\(reply\.reply\)/);
  const isle = read("hub-island.js");
  assert.match(isle, /uiLive\(a\.live\)/);
  assert.match(isle, /uiPlain\(r\.reply\)/);
});

test("touch sizes: 48px tap targets and charts that fit 800x480", () => {
  const css = read("hub-uilang.css");
  assert.match(css, /\.uil-btn, \.asstui \.uil-chip, \.asstui \.uil-tab[^{]*\{\s*min-height: 48px/);
  const chart = /\.uil-chart svg \{ max-height: (\d+)px/.exec(css);
  assert.ok(chart && Number(chart[1]) <= 240, "a chart leaves room for the question and the buttons on a 480px screen");
});
