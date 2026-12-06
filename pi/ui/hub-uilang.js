/* Pi Hub - rich answers. The assistant can answer with a small screen card (a table, a chart, a short form) written in the
   office's UI language: one plain sentence, then the script in a ```ui block (pi/uiprompt.py tells the brain how).
   The drawing library (vendor/uilang/uilang.js + .css, a copy of the office's, see tools/sync_uilang.py) is loaded only the
   first time an answer has a script, so the hub stays light. It builds the card with safe DOM calls only (it never parses model text as HTML).
   Taps never act on their own: follow-up chips and buttons send their text as your next message, and a form's values come
   back to the assistant the same way, so its tools and the tap-to-confirm cards work exactly as for typed messages.
   Pure helpers (uiSplit, uiPlain, uiLive, uiHas) are exported for tests/uilang_ui_test.js. */

const UI_FENCE = /```[ \t]*(?:ui|uilang)[ \t]*\r?\n([\s\S]*?)(?:\r?\n[ \t]*```[ \t]*(?=\r?\n|$)|$)/gi;
const UI_STMT = /^[A-Za-z_]\w*\s*=(?!=)/;

/* the whole answer is a bare script: same test as UiLang.isUiLang, kept here so nothing loads until it's needed */
function uiBare(text) {
  const lines = String(text || "").replace(/\r\n?/g, "\n").split("\n").map((l) => l.trim()).filter((l) => l && !/^```/.test(l));
  return lines.length > 0 && UI_STMT.test(lines[0]) && lines.some((l) => /^root\s*=(?!=)/.test(l));
}

/* an answer -> { text: the words around it, scripts: [each UI script] } */
function uiSplit(text) {
  const t = String(text || "");
  if (uiBare(t)) return { text: "", scripts: [t.trim()] };
  const scripts = [];
  const rest = t.replace(UI_FENCE, (_, body) => { if (body.trim()) scripts.push(body.trim()); return "\n"; });
  return { text: scripts.length ? rest.replace(/\n{3,}/g, "\n\n").trim() : t, scripts };
}
const uiHas = (text) => uiSplit(text).scripts.length > 0;
/* what to read aloud, copy or save: never the script */
const uiPlain = (text) => uiSplit(text).text;
/* the answer while it is still arriving: the words so far, and a note instead of half a script */
function uiLive(raw) {
  const t = String(raw || "");
  if (uiBare(t) || UI_STMT.test(t.trim().split("\n")[0] || "") && /\broot\s*=/.test(t)) return "Drawing it…";
  const at = t.search(/```/);
  if (at < 0) return t;
  const before = t.slice(0, at).trim();
  return (before ? before + "\n\n" : "") + "Drawing it…";
}

/* load the library once, on the first answer that needs it */
let uiLib = null;
function uiLoad(doc = document) {
  if (uiLib) return uiLib;
  const css = (href) => new Promise((ok) => { const l = doc.createElement("link"); l.rel = "stylesheet"; l.href = href; l.onload = l.onerror = ok; doc.head.appendChild(l); });
  uiLib = Promise.all([css("vendor/uilang/uilang.css"), css("hub-uilang.css"), new Promise((ok, bad) => {
    if (typeof window !== "undefined" && window.UiLang) return ok();
    const s = doc.createElement("script"); s.src = "vendor/uilang/uilang.js"; s.onload = ok; s.onerror = () => bad(new Error("The card library didn't load"));
    doc.head.appendChild(s);
  })]).then(() => window.UiLang).catch((e) => { uiLib = null; throw e; });
  return uiLib;
}

/* what a tap does: everything goes back to the assistant as your next message */
function uiAction(a, ask) {
  if (!a) return true;
  if (a.type === "assistant") ask(a.text, {});
  else if (a.type === "form") ask(a.text, { brain_only: true });        // a form's answer is for the brain, never an instant command
  else if (typeof toast === "function") toast("That button opens an office page. Open it on the PC.", "", 4000);
  return true;                                                          // handled: the hub never follows a link from a card
}

/* the cards for one message. m.uiState keeps tabs, filters and "form sent" across repaints and restarts. */
function asstUi(m, { ask, load = uiLoad, doc = typeof document !== "undefined" ? document : null } = {}) {
  const { scripts } = uiSplit(m && m.them);
  if (!scripts.length || !doc || m.failed) return null;
  m.uiState = Array.isArray(m.uiState) ? m.uiState : [];
  const box = doc.createElement("div");
  box.className = "asstui";
  scripts.forEach((script, i) => {
    const slot = doc.createElement("div");
    slot.className = "asstui-card";
    slot.textContent = "Drawing it…";
    box.appendChild(slot);
    const state = m.uiState[i] = m.uiState[i] && typeof m.uiState[i] === "object" ? m.uiState[i] : {};
    load(doc).then((U) => {
      slot.textContent = "";
      const handle = U.render(slot, script, { state, onAction: (a) => uiAction(a, ask) });
      if (!slot.textContent.trim() && handle.errors().length) slot.textContent = "This card couldn't be drawn.";
    }).catch(() => { slot.textContent = "This answer has a card, but the card library didn't load. Try again in a moment."; });
  });
  return box;
}

if (typeof module !== "undefined" && module.exports) module.exports = { uiSplit, uiPlain, uiLive, uiHas, uiBare, uiAction, asstUi, _reset: () => { uiLib = null; } };
