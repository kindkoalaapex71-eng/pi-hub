// Run with: node tests/threads_test.js   (checks the pure rules in pi/ui/hub-threads.js, no browser needed)
const assert = require("assert");
const T = require("../pi/ui/hub-threads.js");
const names = ["English", "AP Bio", "Bio", "General"];
const now = 1e12, min = 60000;
const log = (thread) => (thread ? [{ me: "x", them: "y", thread }] : []);
const pick = (text, where, l, touch) => T.choose(text, where, l || [], touch || null, names, now);
let n = 0; const ok = (name, fn) => { fn(); n++; };

ok("class name in the question wins", () => assert.strictEqual(pick("help with my English essay", { project: "", screen: "Home" }), "English"));
ok("longest name wins", () => assert.strictEqual(pick("ap bio test tomorrow", {}), "AP Bio"));
ok("name needs whole word", () => assert.strictEqual(pick("what is a biography", {}), "General"));
ok("screen project when nothing named", () => assert.strictEqual(pick("what is a metaphor", { project: "English" }), "English"));
ok("mention beats screen", () => assert.strictEqual(pick("compare with AP Bio", { project: "English" }), "AP Bio"));
ok("office keywords go to Office", () => assert.strictEqual(pick("draft a grant email", {}), "Office"));
ok("office keywords beat a class name", () => assert.strictEqual(pick("grant for the English club", { project: "English" }), "Office"));
ok("office screen goes to Office", () => assert.strictEqual(pick("what is next", { screen: "Office > agents" }), "Office"));
ok("recent continues last thread", () => assert.strictEqual(pick("tell me about volcanoes in detail please", {}, log("Geology"), { thread: "Geology", at: now - 5 * min }), "Geology"));
ok("stale long question starts General", () => assert.strictEqual(pick("tell me about volcanoes in detail please", {}, log("Geology"), { thread: "Geology", at: now - 30 * min }), "General"));
ok("follow-up words continue", () => assert.strictEqual(pick("why does that happen to the rock", {}, log("Geology")), "Geology"));
ok("very short continues", () => assert.strictEqual(pick("more", {}, log("Geology")), "Geology"));
ok("never continue an Office thread from a school question", () => assert.strictEqual(pick("why is the sky blue", {}, log("Office"), { thread: "Office", at: now }), "General"));
ok("old saved messages count as General", () => { assert.strictEqual(T.thr({ me: "a" }), "General"); assert.strictEqual(pick("and then", {}, [{ me: "a", them: "b" }]), "General"); });
ok("per-thread cap keeps newest, keeps order", () => {
  const big = [];
  for (let i = 0; i < 10; i++) big.push({ me: "e" + i, thread: "English" });
  big.splice(3, 0, { me: "g", thread: "General" });
  const c = T.capPerThread(big, T.PER_THREAD);
  assert.strictEqual(c.filter((m) => m.thread === "English").length, T.PER_THREAD);
  assert.strictEqual(c[0].me, "e0"); assert.ok(c.some((m) => m.me === "g"));
});
ok("summary is most recent first with counts", () => assert.deepStrictEqual(T.summary([{ thread: "A" }, { thread: "B" }, { thread: "A" }, {}]), [{ name: "A", count: 2 }, { name: "B", count: 1 }, { name: "General", count: 1 }]));
ok("history comes only from the thread", () => {
  const l = [{ me: "1", thread: "A" }, { me: "2", thread: "B" }, { me: "3" }];
  assert.deepStrictEqual(T.history(l, { thread: "A" }).map((m) => m.me), ["1"]);
  assert.deepStrictEqual(T.history(l, {}).map((m) => m.me), ["3"]);
  assert.strictEqual(T.history(l, undefined), l);
});
console.log(n + " checks passed");
