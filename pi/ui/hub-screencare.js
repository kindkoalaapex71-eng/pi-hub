/* Pi Hub - screen care for an always-on screen. Idea from phonebox's burn-in care (no code copied).
   - Pixel shift: the whole stage moves by up to 2px, one step every 2 minutes, round a small loop.
   - Dim: after "dim after" idle minutes the idle clock gets darker (dim_level percent).
   - Night clock: between night_from and night_to the idle clock is a dim clock on black, and it wanders a little
     every 2 minutes so no pixel shows the same thing all night. At night the idle clock comes up after 1 minute.
   All of it extends the idle clock in hub.js (#idle, idleAt, IDLE_AFTER, nightNow); it doesn't make a second one.
   With "reduce motion" on, nothing slides: the moves still happen (that's what protects the screen) but as instant steps.
   A web page can't turn the backlight down, so dimming darkens the picture, not the backlight.
   Settings: Apps > Screen care (saved by pi/screencare.py). ?idle=SECONDS in the address still wins for the idle time.
   The rules are pure (tests/screen_test.js runs them in node). */
"use strict";

const SC_DEFAULTS = { idle_after: 3, dim_after: 10, dim_level: 40, shift_on: true, night_on: true, night_from: "22:00", night_to: "06:00" };
const SC_SHIFT = [[0, 0], [1, 0], [2, 1], [1, 2], [0, 1], [-1, 2], [-2, 1], [-1, 0], [-2, -1], [-1, -2], [0, -1], [1, -2], [2, -1]];
const SC_EVERY = 120e3;
function scMinutes(hhmm) { const m = /^(\d{1,2}):(\d{2})$/.exec(String(hhmm || "")); return m ? +m[1] * 60 + +m[2] : null; }
/* Is d inside from..to? The window may cross midnight (22:00 to 06:00). */
function scInWindow(d, from, to) {
  const a = scMinutes(from), b = scMinutes(to), m = d.getHours() * 60 + d.getMinutes();
  if (a == null || b == null || a === b) return false;
  return a < b ? m >= a && m < b : m >= a || m < b;
}
/* What the screen should do now. idleMs = time since the last touch. */
function scDecide(s, now, idleMs) {
  s = { ...SC_DEFAULTS, ...(s || {}) };
  const night = !!s.night_on && scInWindow(now, s.night_from, s.night_to);
  const idleAfter = (night ? Math.min(1, s.idle_after) : s.idle_after) * 60e3;
  return { night, idleAfter, dim: !night && s.dim_after > 0 && idleMs >= Math.max(idleAfter, s.dim_after * 60e3), level: s.dim_level / 100 };
}
const scShift = (n, on) => (on === false ? [0, 0] : SC_SHIFT[((n % SC_SHIFT.length) + SC_SHIFT.length) % SC_SHIFT.length]);

if (typeof module !== "undefined" && module.exports) module.exports = { SC_DEFAULTS, SC_SHIFT, scInWindow, scDecide, scShift, scMinutes };
else {
  let S = { ...SC_DEFAULTS }, step = 0, wanderAt = 0;
  const urlIdle = new URLSearchParams(location.search).has("idle");
  const load = async () => { try { S = { ...SC_DEFAULTS, ...(await api("/api/screen")).settings }; } catch (e) {} tick(); shift(); };
  nightNow = (d) => !!S.night_on && scInWindow(d, S.night_from, S.night_to);          // hub.js's idle clock asks this

  function shift() {
    const [x, y] = scShift(step, S.shift_on), stage = $("stage");
    if (stage) stage.style.translate = x || y ? `${x}px ${y}px` : "";
  }
  function tick() {
    const idle = $("idle"); if (!idle) return;
    const d = scDecide(S, new Date(), Date.now() - idleAt), on = idle.classList.contains("on");
    if (!urlIdle) IDLE_AFTER = d.idleAfter;
    idle.style.setProperty("--sc-dim", String(d.level));
    idle.classList.toggle("dim", on && d.dim);
    if (on && idle.classList.contains("night") && Date.now() - wanderAt >= SC_EVERY) {         // the night clock drifts round the screen
      wanderAt = Date.now();
      idle.style.setProperty("--sc-x", `${Math.round((Math.random() * 2 - 1) * 320)}px`);
      idle.style.setProperty("--sc-y", `${Math.round((Math.random() * 2 - 1) * 170)}px`);
    }
    if (!on) wanderAt = 0;
  }
  setInterval(tick, 5000);
  setInterval(() => { step++; shift(); }, SC_EVERY);
  setInterval(load, 600e3);
  load();

  window.openScreenCare = function openScreenCare() {
    openSheet("screencare", "Screen care", async (body) => {
      const num = (key, label, min, max) => { const i = h("input", { type: "number", className: "field", min, max, value: S[key], style: "width:90px", ariaLabel: label }); i.dataset.k = key; return h("label", { className: "row", style: "gap:8px" }, h("span", { className: "muted small", textContent: label }), i); };
      const time = (key, label) => { const i = h("input", { type: "time", className: "field", value: S[key], ariaLabel: label }); i.dataset.k = key; return h("label", { className: "row", style: "gap:8px" }, h("span", { className: "muted small", textContent: label }), i); };
      const box = (key, label) => { const i = h("input", { type: "checkbox", checked: !!S[key], ariaLabel: label }); i.dataset.k = key; return h("label", { className: "row", style: "gap:8px" }, i, h("b", { textContent: label })); };
      const form = h("div", { className: "col sc-form", style: "gap:12px" },
        box("shift_on", "Move the picture by up to 2px every 2 minutes"),
        num("idle_after", "Idle clock after (minutes)", 1, 120),
        h("div", { className: "row", style: "gap:14px;flex-wrap:wrap" }, num("dim_after", "Dim after (minutes, 0 = never)", 0, 240), num("dim_level", "Dimmed brightness (percent)", 10, 90)),
        box("night_on", "Black night clock between"),
        h("div", { className: "row", style: "gap:14px;flex-wrap:wrap" }, time("night_from", "From"), time("night_to", "Until")),
        h("p", { className: "muted small", textContent: "At night the idle clock comes up after 1 minute. Dimming darkens the picture; a web page can't turn the backlight down. " +
          (matchMedia("(prefers-reduced-motion: reduce)").matches ? "Reduce motion is on, so moves happen as instant steps." : "") }));
      const read = () => Object.fromEntries([...form.querySelectorAll("input[data-k]")].map((i) => [i.dataset.k, i.type === "checkbox" ? i.checked : i.value]));
      fill(body, form, h("div", { className: "row", style: "gap:10px" },
        btn("Save", "main", async () => { S = { ...SC_DEFAULTS, ...(await api("/api/screen/set", read())).settings }; tick(); shift(); toast("Saved", "good"); }),
        btn("Back to defaults", "", async () => { S = { ...SC_DEFAULTS, ...(await api("/api/screen/set", { reset: true })).settings }; tick(); shift(); openScreenCare(); })));
    });
  };
  if (typeof APPS !== "undefined") APPS.push(["screencare", "Screen care", "Burn-in care for the always-on screen: pixel shift, dimming and the night clock", "#64748b",
    '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>', () => openScreenCare()]);
}
