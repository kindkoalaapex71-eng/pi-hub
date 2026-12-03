/* Pi Hub - Byte, the token koala: a tiny pixel-art pet in Home's bottom-left corner, fed by Claude Code tokens.
   Food: today's tokens from the existing Claude usage read (GET /api/pc/claude-usage, hub/ccusage_pc.py, cached 5 min
   on the PC; the pet asks every 20 min). Mood and size come from today against a typical day (the average of the
   other days in the last two weeks that had any use). Sleepy: no Claude session working or waiting in the last
   20 minutes (from the sessions board, hub-ccsessions.js), or night time when nothing is going on.
   Drawn on a 16x16 canvas from the sprite below, scaled up with pixelated edges: no images, no outside services.
   petState is pure (tests/tokenpet_test.js runs it in node). Idea from the borrow list's "Pixel Pet" extra. */
"use strict";

const PET_USAGE_EVERY = 20 * 60000;
const PET_AWAKE_FOR = 20 * 60;          /* seconds after the last session activity */
const PET_MOODS = {
  unknown: "Can't see the PC right now, so Byte is waiting by the door.",
  hungry: "Nothing to eat yet today. Byte's tummy is rumbling.",
  peckish: "A little snack so far. Byte could eat more.",
  happy: "A good day's munching. Byte is happy.",
  full: "A big day. Byte is pleasantly full.",
  stuffed: "A huge day of tokens. Byte is stuffed and very round.",
};

/* usage = the claude-usage answer (or null), sessions = the claude-sessions answer (or null), now = Date.
   -> { mood, size 0..3, sleepy, today, typical, line } */
function petState(usage, sessions, now) {
  const days = usage && usage.ok && Array.isArray(usage.days) ? usage.days : null;
  const today = days && days.length ? days[days.length - 1].tokens || 0 : 0;
  const past = days ? days.slice(0, -1).map((d) => d.tokens || 0).filter((t) => t > 0) : [];
  const typical = past.length ? past.reduce((a, b) => a + b, 0) / past.length : 0;
  const ratio = typical ? today / typical : today ? 1 : 0;
  const mood = !days ? "unknown" : !today ? "hungry" : ratio < 0.5 ? "peckish" : ratio < 1.5 ? "happy" : ratio < 3 ? "full" : "stuffed";
  const size = !days ? 1 : ratio < 0.25 ? 0 : ratio < 1 ? 1 : ratio < 2 ? 2 : 3;
  const list = (sessions && sessions.ok && sessions.sessions) || [];
  const busy = list.some((s) => s.status === "working" || s.status === "needs_you");
  const lastAt = list.reduce((m, s) => Math.max(m, s.last_active || 0), 0);
  const hour = now.getHours(), night = hour >= 22 || hour < 7;
  const sleepy = busy ? false : sessions && sessions.ok ? (now.getTime() / 1000 - lastAt > PET_AWAKE_FOR || night) : night;
  const line = sleepy ? (mood === "hungry" ? "Byte fell asleep hungry. Zzz." : "Nothing going on, so Byte is napping. Zzz.") : PET_MOODS[mood];
  return { mood, size, sleepy, today, typical: Math.round(typical), line };
}

/* 16x16 koala. E ear, e inner ear, B fur, N nose, W belly; eyes, mouth and cheeks are painted on top by mood. */
const PET_SPRITE = [
  "................", ".EE..........EE.", "EeeE........EeeE", "EeeEBBBBBBBBEeeE", ".EEBBBBBBBBBBEE.", "..BBBBBBBBBBBB..",
  "..BBBBBBBBBBBB..", "..BBBBBNNBBBBB..", "..BBBBBNNBBBBB..", "..BBBBBBBBBBBB..", "...BBBBBBBBBB...", "..BBBWWWWWWBBB..",
  "..BBWWWWWWWWBB..", "..BBWWWWWWWWBB..", "...BBB....BBB...", "................"];
const PET_BELLY = { thin: "..BBBBWWWWBBBB..", round: ".BBWWWWWWWWWWBB." };

/* -> the sprite as rows of palette letters for this state (pure, so the shape per mood can be tested). */
function petPixels(st) {
  const rows = PET_SPRITE.map((r) => r.split(""));
  const belly = st.mood === "hungry" || st.mood === "unknown" ? PET_BELLY.thin : st.mood === "full" || st.mood === "stuffed" ? PET_BELLY.round : null;
  if (belly) for (const y of [11, 12, 13]) rows[y] = belly.split("");
  const set = (pts, c) => pts.forEach(([x, y]) => (rows[y][x] = c));
  if (st.sleepy) set([[4, 6], [5, 6], [10, 6], [11, 6]], "L");
  else set([[5, 6], [10, 6]], "K");
  const mouth = st.sleepy ? [[7, 10], [8, 10]]
    : st.mood === "hungry" || st.mood === "unknown" ? [[6, 10], [7, 9], [8, 9], [9, 10]]
    : st.mood === "peckish" ? [[7, 10], [8, 10]]
    : st.mood === "stuffed" ? [[7, 9], [8, 9], [7, 10], [8, 10]]
    : [[6, 9], [7, 10], [8, 10], [9, 9]];
  set(mouth, st.mood === "stuffed" && !st.sleepy ? "P" : "K");
  if (["happy", "full", "stuffed"].includes(st.mood)) set([[3, 8], [12, 8]], "c");
  return rows.map((r) => r.join(""));
}

if (typeof module !== "undefined" && module.exports) module.exports = { petState, petPixels, PET_SPRITE, PET_MOODS, PET_AWAKE_FOR };
else {
  const COLORS = { E: "#7d879a", e: "#f4a7b9", B: "#a9b3c4", N: "#2b2f3a", W: "#eef1f6", K: "#151922", L: "#4b5263", P: "#e1557a", c: "#f7a1b5" };
  const draw = (canvas, st) => {
    const g = canvas.getContext("2d");
    g.clearRect(0, 0, 16, 16);
    petPixels(st).forEach((row, y) => row.split("").forEach((c, x) => { if (COLORS[c]) { g.fillStyle = COLORS[c]; g.fillRect(x, y, 1, 1); } }));
  };
  const sprite = () => h("canvas", { width: 16, height: 16, ariaHidden: "true" });
  let usage = null, lastToday = null, state = petState(null, null, new Date());

  const box = h("button", { type: "button", className: "tokenpet", ariaLabel: "Byte the token koala", onclick: () => openTokenPet() });
  const small = sprite(); box.append(small, h("span", { className: "zz", textContent: "z" }));
  document.getElementById("stage").append(box);

  const paint = () => {
    state = petState(usage, window.ccsLatest || null, new Date());
    draw(small, state);
    box.className = `tokenpet size${state.size} ${state.mood}${state.sleepy ? " sleepy" : ""}`;
    box.title = state.line;
    if (sheetName === "tokenpet" && openTokenPet.paint) openTokenPet.paint();
  };
  const feed = async () => {
    if (document.hidden) return;
    try { usage = await api("/api/pc/claude-usage"); } catch (e) { usage = null; }
    const now = usage && usage.ok && usage.days.length ? usage.days[usage.days.length - 1].tokens : null;
    paint();
    if (now != null && lastToday != null && now > lastToday) { box.classList.add("munch"); setTimeout(() => box.classList.remove("munch"), 1400); }
    if (now != null) lastToday = now;
  };
  setTimeout(feed, 8000); setInterval(feed, PET_USAGE_EVERY); setInterval(paint, 30000); paint();

  const tokens = (n) => n >= 1e9 ? `${(n / 1e9).toFixed(2)}B` : n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${Math.round(n / 1e3)}k` : String(n || 0);
  window.openTokenPet = function openTokenPet() {
    openSheet("tokenpet", "Byte, the token koala", (body, tools) => {
      tools.append(btn("Claude usage", "sm ghost", () => openClaudeUsage()));
      const big = sprite(), words = h("div", { className: "tokenpet-words" });
      const stage = h("div", { className: "tokenpet-big" }, big, h("span", { className: "zz", textContent: "z" }));
      openTokenPet.paint = () => {
        draw(big, state);
        stage.className = `tokenpet-big size${state.size} ${state.mood}${state.sleepy ? " sleepy" : ""}`;
        fill(words, h("h2", { textContent: state.line }),
          h("div", { className: "ccu-stats" },
            h("div", { className: "ccu-stat" }, h("span", { className: "lab", textContent: "EATEN TODAY" }), h("b", { textContent: tokens(state.today) }), h("span", { className: "muted", textContent: "Claude Code tokens" })),
            h("div", { className: "ccu-stat" }, h("span", { className: "lab", textContent: "A TYPICAL DAY" }), h("b", { textContent: state.typical ? tokens(state.typical) : "-" }), h("span", { className: "muted", textContent: "last two weeks, days with use" }))),
          h("p", { className: "muted small", textContent: "Byte eats the tokens Claude Code uses on the PC (the same numbers as Claude usage). A big day makes Byte rounder; a quiet one leaves Byte peckish. When no session has been busy for 20 minutes, or it's night, Byte naps." }));
      };
      fill(body, h("div", { className: "tokenpet-home" }, stage, words));
      openTokenPet.paint();
    });
  };
  APPS.push(["tokenpet", "Byte", "The token koala, fed by Claude Code use", "#94a3b8",
    '<circle cx="6" cy="7" r="3"/><circle cx="18" cy="7" r="3"/><circle cx="12" cy="13" r="7"/><path d="M11 13h2v2h-2z"/>', () => openTokenPet()]);
}
