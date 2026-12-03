// Run with: node tests/claude_ui_test.js   (the pure rules in pi/ui/hub-ccsessions.js and pi/ui/hub-tokenpet.js, no browser)
const assert = require("assert");
const S = require("../pi/ui/hub-ccsessions.js");
const P = require("../pi/ui/hub-tokenpet.js");
let n = 0; const ok = (name, fn) => { try { fn(); n++; } catch (e) { console.error("FAIL", name); throw e; } };

const ses = (status, extra) => ({ project: "tars", status, sure: true, why: "done", tool: null, last_active: 0, ...extra });
const board = (...list) => ({ ok: true, sessions: list });

// sessions board
ok("nothing needs you: no badge", () => assert.strictEqual(S.ccsSummary(board(ses("idle"), ses("working"))).text, ""));
ok("one sure: named", () => assert.strictEqual(S.ccsSummary(board(ses("needs_you", { why: "question" }))).text, "tars needs you"));
ok("several sure: counted", () => { const s = S.ccsSummary(board(ses("needs_you"), ses("needs_you", { project: "bot" }), ses("working")));
  assert.deepStrictEqual([s.needs, s.sure, s.working, s.text], [2, 2, 1, "2 Claude sessions need you"]); });
ok("only guesses: says may", () => assert.strictEqual(S.ccsSummary(board(ses("needs_you", { sure: false }))).text, "tars may need you"));
ok("a sure one wins over guesses", () => assert.strictEqual(S.ccsSummary(board(ses("needs_you", { sure: false, project: "x" }), ses("needs_you"))).text, "tars needs you"));
ok("hub down or error: quiet", () => { assert.strictEqual(S.ccsSummary(null).text, ""); assert.strictEqual(S.ccsSummary({ ok: false, error: "x" }).needs, 0); });
ok("labels", () => {
  assert.deepStrictEqual(S.ccsLabel(ses("needs_you", { why: "permission", tool: "Bash" })), ["Needs you", "bad", "Waiting for your OK to use Bash"]);
  assert.strictEqual(S.ccsLabel(ses("needs_you", { why: "permission", tool: "Bash", sure: false }))[0], "Needs you?");
  assert.strictEqual(S.ccsLabel(ses("needs_you", { why: "question" }))[2], "Asking you a question");
  assert.strictEqual(S.ccsLabel(ses("working", { why: "tool", tool: "Edit" }))[2], "Running Edit");
  assert.strictEqual(S.ccsLabel(ses("idle", { why: "stopped" }))[0], "Idle");
});

// chimes
ok("first answer, or after the hub was down: no chime", () => {
  assert.deepStrictEqual(S.ccsChanges(null, board(ses("needs_you", { id: 1 }))), { asks: [], done: [] });
  assert.deepStrictEqual(S.ccsChanges({ ok: false }, board(ses("needs_you", { id: 1 }))), { asks: [], done: [] });
});
ok("a session starting to need you chimes once", () => {
  const a = board(ses("working", { id: 1 })), b = board(ses("needs_you", { id: 1 }));
  assert.deepStrictEqual(S.ccsChanges(a, b).asks, ["tars"]);
  assert.deepStrictEqual(S.ccsChanges(b, b).asks, []);                              // still waiting: no repeat
  assert.deepStrictEqual(S.ccsChanges(board(), b).asks, ["tars"]);                  // a new session already asking
  assert.deepStrictEqual(S.ccsChanges(a, board(ses("needs_you", { id: 1, sure: false }))).asks, []);   // guesses stay quiet
});
ok("a finished turn chimes; a stopped one doesn't", () => {
  const a = board(ses("working", { id: 1 }));
  assert.deepStrictEqual(S.ccsChanges(a, board(ses("idle", { id: 1, why: "done" }))).done, ["tars"]);
  assert.deepStrictEqual(S.ccsChanges(a, board(ses("idle", { id: 1, why: "stopped" }))).done, []);
  assert.deepStrictEqual(S.ccsChanges(board(ses("idle", { id: 1 })), board(ses("idle", { id: 1 }))).done, []);
});
ok("quiet at night", () => { assert.ok(S.ccsQuiet(new Date(2026, 0, 1, 23))); assert.ok(S.ccsQuiet(new Date(2026, 0, 1, 6))); assert.ok(!S.ccsQuiet(new Date(2026, 0, 1, 12))); });

// Byte the token koala
const noon = new Date(2026, 10, 30, 12, 0), late = new Date(2026, 10, 30, 23, 30), t = noon.getTime() / 1000;
const usage = (today, past) => ({ ok: true, days: [...past.map((x) => ({ tokens: x })), { tokens: today }] });
const past = [0, 1000, 1000, 1000, 0];                                  // typical day = 1000 (unused days don't count)
const awake = board(ses("idle", { last_active: t - 60 }));
const st = (u, s, d) => P.petState(u, s, d || noon);
ok("no data: unknown, medium, not asleep at noon", () => { const x = st(null, null); assert.deepStrictEqual([x.mood, x.size, x.sleepy], ["unknown", 1, false]); });
ok("moods follow today vs a typical day", () => {
  assert.strictEqual(st(usage(0, past), awake).mood, "hungry");
  assert.strictEqual(st(usage(300, past), awake).mood, "peckish");
  assert.strictEqual(st(usage(1000, past), awake).mood, "happy");
  assert.strictEqual(st(usage(2000, past), awake).mood, "full");
  assert.strictEqual(st(usage(5000, past), awake).mood, "stuffed");
  assert.strictEqual(st(usage(50, [0, 0, 0]), awake).mood, "happy");     // first day ever: any snack is a good one
});
ok("size grows with the day's use", () => assert.deepStrictEqual([100, 600, 1500, 4000].map((x) => st(usage(x, past), awake).size), [0, 1, 2, 3]));
ok("typical and today are reported", () => { const x = st(usage(1500, past), awake); assert.deepStrictEqual([x.today, x.typical], [1500, 1000]); });
ok("sleepy after 20 quiet minutes", () => {
  assert.strictEqual(st(usage(1000, past), board(ses("idle", { last_active: t - 19 * 60 }))).sleepy, false);
  assert.strictEqual(st(usage(1000, past), board(ses("idle", { last_active: t - 21 * 60 }))).sleepy, true);
  assert.strictEqual(st(usage(1000, past), board()).sleepy, true);
});
ok("a busy session keeps it awake, even at night", () => {
  assert.strictEqual(st(usage(1000, past), board(ses("working", { last_active: t - 3600 })), late).sleepy, false);
  assert.strictEqual(st(usage(1000, past), board(ses("needs_you")), late).sleepy, false);
  assert.strictEqual(st(usage(1000, past), awake, late).sleepy, true);  // recent but idle, and it's bedtime
  assert.strictEqual(st(usage(1000, past), null, late).sleepy, true);   // no board: night alone decides
});
ok("sleepy line", () => assert.match(st(usage(0, past), board()).line, /asleep hungry/));
ok("sprite is 16x16 and changes with mood", () => {
  for (const mood of ["unknown", "hungry", "peckish", "happy", "full", "stuffed"]) for (const sleepy of [false, true]) {
    const px = P.petPixels({ mood, sleepy });
    assert.strictEqual(px.length, 16); px.forEach((r) => assert.strictEqual(r.length, 16, `${mood} ${sleepy}`));
  }
  const happy = P.petPixels({ mood: "happy" }), stuffed = P.petPixels({ mood: "stuffed" }), hungry = P.petPixels({ mood: "hungry" });
  assert.ok(stuffed[12].split("W").length > happy[12].split("W").length);   // rounder belly
  assert.ok(hungry[12].split("W").length < happy[12].split("W").length);    // thinner belly
  assert.ok(happy[8].includes("c") && !hungry[8].includes("c"));           // rosy cheeks when fed
  const asleep = P.petPixels({ mood: "happy", sleepy: true });
  assert.ok(asleep[6].includes("LL") && !asleep[6].includes("K"));          // eyes shut
  P.PET_SPRITE.forEach((r) => assert.strictEqual(r.length, 16));
});

console.log(`claude_ui_test: ${n} passed`);
