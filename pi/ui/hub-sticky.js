/* Pi Hub - sticky slots for Home's "needs you" row. Idea from agents-deck's attention grid (no code copied).
   A chip keeps the slot it first got, so nothing jumps under your finger when something else changes.
   A new one takes the lowest free slot. One that's been dealt with stays 5 seconds (faded, not tappable), then
   leaves and frees its slot. A freed slot in the middle stays as a gap until a newcomer fills it.
   Your own "Arrange home" order still decides where things start: the slots are reset when you save a layout.
   stickySlots is pure (tests/screen_test.js runs it in node); stickyPlace does the DOM part. */
"use strict";

const STICKY_LINGER = 5000;

/* st = { slots: [key|null], leaving: {key: until} }, changed in place. keys = what needs you now, in its natural order.
   -> { render: [{ key, state: "live" | "leaving" | "free" }], next: when to look again (ms) or 0 } */
function stickySlots(st, keys, now, linger = STICKY_LINGER) {
  st.slots = st.slots || []; st.leaving = st.leaving || {};
  const live = new Set(keys);
  st.slots.forEach((k, i) => {
    if (k == null) return;
    if (live.has(k)) { delete st.leaving[k]; return; }
    if (!(k in st.leaving)) st.leaving[k] = now + linger;
    if (st.leaving[k] <= now) { st.slots[i] = null; delete st.leaving[k]; }
  });
  for (const k of keys) {
    if (st.slots.includes(k)) continue;
    const free = st.slots.indexOf(null);
    if (free < 0) st.slots.push(k); else st.slots[free] = k;
  }
  while (st.slots.length && st.slots[st.slots.length - 1] == null) st.slots.pop();
  const render = st.slots.map((k) => (k == null ? { key: null, state: "free" } : { key: k, state: live.has(k) ? "live" : "leaving" }));
  const waits = Object.values(st.leaving);
  return { render, next: waits.length ? Math.min(...waits) : 0 };
}

if (typeof module !== "undefined" && module.exports) module.exports = { stickySlots, STICKY_LINGER };
else {
  const mem = {};
  const keyOf = (el) => el.dataset.stick || el.dataset.homeOrder;
  /* Put items (fresh elements) into box in their sticky slots. -> how many things are on screen (0 = show your empty state).
     empty() is called if a lingering chip leaves and nothing is left. */
  window.stickyPlace = function stickyPlace(name, box, items, empty) {
    const st = mem[name] || (mem[name] = { slots: [], leaving: {}, els: new Map() });
    const byKey = new Map(items.map((el) => [keyOf(el), el]));
    const plan = stickySlots(st, [...byKey.keys()], Date.now());
    const kids = plan.render.map((r) => {
      if (r.state === "live") return byKey.get(r.key);
      const old = r.state === "leaving" && st.els.get(r.key);
      if (old) { old.classList.add("leaving"); old.inert = true; old.setAttribute("aria-hidden", "true"); delete old.dataset.homeOrder; return old; }
      return h("span", { className: "chip2 slot-free", ariaHidden: "true" });
    });
    for (const [k, el] of byKey) st.els.set(k, el);
    for (const k of [...st.els.keys()]) if (!st.slots.includes(k)) st.els.delete(k);
    box.classList.add("slots-kept");
    clearTimeout(st.timer);
    if (plan.next) st.timer = setTimeout(() => {
      if (!box.isConnected) return;
      const still = [...box.children].filter((x) => keyOf(x) && !x.classList.contains("leaving"));
      if (!stickyPlace(name, box, still, empty) && empty) empty();
    }, Math.max(50, plan.next - Date.now() + 30));
    if (kids.length) fill(box, kids);
    return kids.length;
  };
  window.stickyReset = (name) => { if (mem[name]) { clearTimeout(mem[name].timer); delete mem[name]; } };
}
