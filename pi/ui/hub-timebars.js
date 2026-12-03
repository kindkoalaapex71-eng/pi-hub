/* Pi Hub - time bars. Idea from phonebox's progress widget (no code copied).
   How far through the day, the week (Monday to Sunday), the month, the year and the school year you are.
   A small strip on Home next to "Choose your world"; tap it for big bars and to set the school year.
   The school year dates are settings (pi/screencare.py, /api/screen). Until you set them the bar says so; it never guesses.
   timeBars is pure (tests/screen_test.js runs it in node). */
"use strict";

const TB_DAY = 864e5;
function tbDate(iso) { const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || "")); return m ? new Date(+m[1], +m[2] - 1, +m[3]) : null; }
function tbLeft(ms) {
  if (ms < 3600e3) return `${Math.max(0, Math.round(ms / 60e3))} min left`;
  if (ms < TB_DAY) { const hrs = Math.floor(ms / 3600e3); return `${hrs} h ${Math.round((ms - hrs * 3600e3) / 60e3)} min left`; }
  const d = Math.ceil(ms / TB_DAY); return `${d} day${d > 1 ? "s" : ""} left`;
}
/* -> [{ key, label, pct (0-100, or null when unknown), words }] */
function timeBars(now, school) {
  const y = now.getFullYear(), m = now.getMonth(), d = now.getDate();
  const span = (a, b) => ({ pct: Math.min(100, Math.max(0, (now - a) / (b - a) * 100)), words: tbLeft(b - now) });
  const monday = new Date(y, m, d - ((now.getDay() + 6) % 7));
  const out = [
    { key: "day", label: "Day", ...span(new Date(y, m, d), new Date(y, m, d + 1)) },
    { key: "week", label: "Week", ...span(monday, new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + 7)) },
    { key: "month", label: "Month", ...span(new Date(y, m, 1), new Date(y, m + 1, 1)) },
    { key: "year", label: "Year", ...span(new Date(y, 0, 1), new Date(y + 1, 0, 1)) },
  ];
  const a = tbDate(school && school.school_start), e = tbDate(school && school.school_end);
  const end = e && new Date(e.getFullYear(), e.getMonth(), e.getDate() + 1);           // the last day counts in full
  if (!a || !end || end <= a) out.push({ key: "school", label: "School", pct: null, words: "Set your school year" });
  else if (now < a) { const n = Math.ceil((a - now) / TB_DAY); out.push({ key: "school", label: "School", pct: 0, words: `Starts in ${n} day${n > 1 ? "s" : ""}` }); }
  else if (now >= end) out.push({ key: "school", label: "School", pct: 100, words: "School year done" });
  else out.push({ key: "school", label: "School", ...span(a, end) });
  return out;
}

if (typeof module !== "undefined" && module.exports) module.exports = { timeBars, tbDate, tbLeft };
else {
  let school = { school_start: "", school_end: "" }, loaded = 0;
  const load = async () => { if (Date.now() - loaded < 600e3) return; try { const s = (await api("/api/screen")).settings; school = s; loaded = Date.now(); } catch (e) {} };
  const pct = (b) => (b.pct == null ? "–" : `${Math.floor(b.pct)}%`);
  const bar = (b, big) => h("span", { className: "tb" + (b.pct == null ? " unset" : ""), title: `${b.label}: ${pct(b)}, ${b.words}` },
    h("small", { textContent: b.label }), h("i", { role: "progressbar", ariaLabel: b.label, ariaValueMin: "0", ariaValueMax: "100", ariaValueNow: b.pct == null ? "" : String(Math.floor(b.pct)) }, h("b", { style: `width:${b.pct || 0}%` })),
    h("em", { textContent: pct(b) }), big ? h("span", { className: "muted small", textContent: b.words }) : null);

  window.timeBarsTile = function timeBarsTile() {
    const el = h("button", { type: "button", className: "timebars", title: "Time bars: how far through the day, week, month, year and school year", onclick: () => openTimeBars() });
    const paint = () => fill(el, timeBars(new Date(), school).map((b) => bar(b, false)));
    const t = setInterval(() => (el.isConnected ? paint() : clearInterval(t)), 60e3); paint(); load().then(paint);
    return el;
  };

  window.openTimeBars = function openTimeBars() {
    openSheet("timebars", "Time bars", async (body) => {
      await load();
      const start = h("input", { type: "date", className: "field", value: school.school_start || "", ariaLabel: "First day of school" });
      const end = h("input", { type: "date", className: "field", value: school.school_end || "", ariaLabel: "Last day of school" });
      const list = h("div", { className: "timebars big" });
      const paint = () => fill(list, timeBars(new Date(), school).map((b) => bar(b, true)));
      const save = btn("Save", "main", async () => {
        school = (await api("/api/screen/set", { school_start: start.value, school_end: end.value })).settings; loaded = Date.now();
        paint(); toast("Saved", "good"); document.querySelectorAll("button.timebars").forEach((x) => fill(x, timeBars(new Date(), school).map((b) => bar(b, false))));
      });
      paint();
      fill(body, list, h("p", { className: "muted small", textContent: "Weeks run Monday to Sunday. The school bar counts calendar days, weekends and breaks included." }),
        h("div", { className: "row sc-form", style: "gap:10px;flex-wrap:wrap;align-items:center" },
          h("label", { className: "row", style: "gap:6px" }, h("span", { className: "muted small", textContent: "First day" }), start),
          h("label", { className: "row", style: "gap:6px" }, h("span", { className: "muted small", textContent: "Last day" }), end), save));
    });
  };

  /* Home may have drawn before this file loaded: put the strip in now if it's missing. */
  for (const row of document.querySelectorAll(".world-toolbar")) if (!row.querySelector(".timebars") && row.firstElementChild) row.firstElementChild.after(timeBarsTile());

  if (typeof APPS !== "undefined") APPS.push(["timebars", "Time bars", "How far through the day, week, month, year and school year you are", "#38bdf8",
    '<path d="M4 7h16M4 12h10M4 17h6"/>', () => openTimeBars()]);
}
