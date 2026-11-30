// Run with: node tests/screen_test.js   (the pure rules in hub-screencare.js, hub-timebars.js and hub-sticky.js, no browser needed)
const assert = require("assert");
const SC = require("../pi/ui/hub-screencare.js");
const TB = require("../pi/ui/hub-timebars.js");
const ST = require("../pi/ui/hub-sticky.js");
let n = 0; const ok = (name, fn) => { fn(); n++; };
const at = (y, m, d, hh = 0, mm = 0) => new Date(y, m - 1, d, hh, mm);
const MIN = 60e3;

// ---------- screen care ----------
ok("night window crosses midnight", () => {
  assert.ok(SC.scInWindow(at(2026, 11, 29, 23, 0), "22:00", "06:00"));
  assert.ok(SC.scInWindow(at(2026, 11, 29, 5, 59), "22:00", "06:00"));
  assert.ok(!SC.scInWindow(at(2026, 11, 29, 6, 0), "22:00", "06:00"));
  assert.ok(!SC.scInWindow(at(2026, 11, 29, 21, 59), "22:00", "06:00"));
});
ok("same-day window and nonsense", () => {
  assert.ok(SC.scInWindow(at(2026, 11, 29, 13, 0), "12:30", "14:00"));
  assert.ok(!SC.scInWindow(at(2026, 11, 29, 14, 0), "12:30", "14:00"));
  assert.ok(!SC.scInWindow(at(2026, 11, 29, 13, 0), "13:00", "13:00"));
  assert.ok(!SC.scInWindow(at(2026, 11, 29, 13, 0), "noon", "14:00"));
});
ok("defaults: idle at 3 min, dim at 10, no dim before", () => {
  const day = at(2026, 11, 29, 15, 0);
  let d = SC.scDecide({}, day, 5 * MIN);
  assert.strictEqual(d.idleAfter, 3 * MIN); assert.strictEqual(d.night, false); assert.strictEqual(d.dim, false);
  d = SC.scDecide({}, day, 10 * MIN); assert.strictEqual(d.dim, true); assert.strictEqual(d.level, 0.4);
});
ok("dim 0 means never; night is its own dark screen and comes up after 1 minute", () => {
  assert.strictEqual(SC.scDecide({ dim_after: 0 }, at(2026, 11, 29, 15), 999 * MIN).dim, false);
  const d = SC.scDecide({}, at(2026, 11, 29, 23), 30 * MIN);
  assert.strictEqual(d.night, true); assert.strictEqual(d.idleAfter, MIN); assert.strictEqual(d.dim, false);
  assert.strictEqual(SC.scDecide({ night_on: false }, at(2026, 11, 29, 23), 0).night, false);
});
ok("pixel shift stays within 2px, moves one step at a time, and can be turned off", () => {
  for (let i = 0; i < 40; i++) {
    const [x, y] = SC.scShift(i), [x2, y2] = SC.scShift(i + 1);
    assert.ok(Math.abs(x) <= 2 && Math.abs(y) <= 2);
    assert.ok(Math.abs(x - x2) <= 2 && Math.abs(y - y2) <= 2);
  }
  assert.deepStrictEqual(SC.scShift(5, false), [0, 0]);
  assert.strictEqual(new Set(SC.SC_SHIFT.map(String)).size, SC.SC_SHIFT.length);
});

// ---------- time bars ----------
const bars = (now, school) => Object.fromEntries(TB.timeBars(now, school).map((b) => [b.key, b]));
ok("day, week, month, year", () => {
  const b = bars(at(2026, 12, 2, 12, 0));                 // a Wednesday, noon
  assert.strictEqual(Math.round(b.day.pct), 50);
  assert.strictEqual(b.day.words, "12 h 0 min left");
  assert.strictEqual(Math.round(b.week.pct * 10) / 10, Math.round((2.5 / 7) * 1000) / 10);    // Monday start
  assert.strictEqual(Math.round(b.month.pct * 100) / 100, Math.round((1.5 / 31) * 10000) / 100);
  assert.ok(b.year.pct > 91 && b.year.pct < 92);
  assert.strictEqual(b.month.words, "30 days left");
});
ok("Sunday is the end of the week, Monday the start", () => {
  assert.ok(bars(at(2026, 11, 29, 23, 0)).week.pct > 99);
  assert.ok(bars(at(2026, 11, 30, 1, 0)).week.pct < 1);
});
ok("school year: unset, before, during, after", () => {
  assert.strictEqual(bars(at(2026, 11, 29)).school.pct, null);
  assert.strictEqual(bars(at(2026, 11, 29)).school.words, "Set your school year");
  const s = { school_start: "2026-08-25", school_end: "2027-06-10" };
  assert.deepStrictEqual([bars(at(2026, 8, 20), s).school.pct, bars(at(2026, 8, 20), s).school.words], [0, "Starts in 5 days"]);
  const mid = bars(at(2026, 11, 29), s).school;
  assert.ok(mid.pct > 33 && mid.pct < 34, mid.pct);
  assert.strictEqual(bars(at(2027, 6, 10, 23, 0), s).school.words, "1 h 0 min left");     // the last day counts in full
  assert.strictEqual(bars(at(2027, 6, 11), s).school.words, "School year done");
  assert.strictEqual(bars(at(2026, 11, 29), { school_start: "2027-01-01", school_end: "2026-01-01" }).school.pct, null);
});
ok("left words", () => {
  assert.strictEqual(TB.tbLeft(30 * MIN), "30 min left");
  assert.strictEqual(TB.tbLeft(86400e3 * 1.2), "2 days left");
  assert.strictEqual(TB.tbLeft(86400e3), "1 day left");
});

// ---------- sticky slots ----------
const keys = (p) => p.render.map((r) => (r.state === "free" ? "_" : r.state === "leaving" ? r.key + "~" : r.key)).join(" ");
ok("chips keep their slot when the list reorders", () => {
  const st = {};
  assert.strictEqual(keys(ST.stickySlots(st, ["a", "b", "c"], 0)), "a b c");
  assert.strictEqual(keys(ST.stickySlots(st, ["c", "a", "b"], 1000)), "a b c");
});
ok("a resolved chip lingers 5 seconds, then frees its slot; a newcomer takes the lowest free slot", () => {
  const st = {};
  ST.stickySlots(st, ["a", "b", "c"], 0);
  let p = ST.stickySlots(st, ["a", "c"], 1000);
  assert.strictEqual(keys(p), "a b~ c"); assert.strictEqual(p.next, 6000);
  assert.strictEqual(keys(ST.stickySlots(st, ["a", "c"], 5999)), "a b~ c");
  p = ST.stickySlots(st, ["a", "c"], 6000);
  assert.strictEqual(keys(p), "a _ c"); assert.strictEqual(p.next, 0);
  assert.strictEqual(keys(ST.stickySlots(st, ["d", "a", "c"], 7000)), "a d c");
  assert.strictEqual(keys(ST.stickySlots(st, ["a", "c", "d", "e"], 8000)), "a d c e");
});
ok("a newcomer doesn't take a lingering chip's slot, and a chip that comes back keeps its slot", () => {
  const st = {};
  ST.stickySlots(st, ["a", "b"], 0);
  assert.strictEqual(keys(ST.stickySlots(st, ["b", "x"], 100)), "a~ b x");
  assert.strictEqual(keys(ST.stickySlots(st, ["a", "b", "x"], 200)), "a b x");
});
ok("empty slots at the end go away", () => {
  const st = {};
  ST.stickySlots(st, ["a", "b"], 0); ST.stickySlots(st, ["a"], 0);
  assert.strictEqual(keys(ST.stickySlots(st, ["a"], 6000)), "a");
  ST.stickySlots(st, [], 7000);
  assert.strictEqual(keys(ST.stickySlots(st, [], 13000)), "");
});

console.log(`screen_test: ${n} passed`);
