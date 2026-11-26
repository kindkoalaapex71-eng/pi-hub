/* Pi Hub - patterns. The hub notices what you usually do and when, and has it ready just before you'd do it yourself.
   A suggestion shows on the pill ("Usually: open Calculus") and as a card when you tap it; a lookup such as what's
   due comes with its answer already there. Nothing runs by itself: opening, timers and macros are one tap.
   Each card has Not now (quiet for today) and Stop (for good). The Patterns app shows everything it has noticed and
   why, what it has learned about you (focus length, when you start, how long work takes), an off switch, and
   Forget everything. All of it is counting on the Pi; the log never leaves it. Server side: pi/patterns.py.
   Loaded after hub-focus.js. */
const pat = { now: { on: true, suggestions: [], chips: null, focus: 25 }, timer: 0 };

async function readPatterns() {
  let d; try { d = await api("/api/patterns/now"); } catch (e) { return; }
  pat.now = d; island.chips = d.chips;
  const s = d.suggestions[0];
  islandShow("habit", s ? { first: 0.5, kind: "ask", text: isleShort(s.text.replace(/^You usually /, "Usually: ").replace(/ (about now|next)\.$/, ""), 40), sub: "Tap to see it", run: () => openAssistantPill(false, false) } : null);
  island.assistant.rev = (island.assistant.rev || 0) + 1; paintIsland();          // the pill's panel shows the cards, so redraw it
}
function patternsSoon(ms) { clearTimeout(pat.timer); pat.timer = setTimeout(readPatterns, ms || 500); }

/* the cards at the top of the pill's panel */
function paintNow(box) {
  if (!box) return;
  fill(box, (pat.now.suggestions || []).map((s) => {
    const say = async (answer) => { try { await api("/api/patterns/feedback", { id: s.id, answer }); } catch (e) {} toast(answer === "never" ? "Okay, I won't suggest that again." : "Okay, not today.", "good"); readPatterns(); };
    const run = () => { if (s.act.app) { const a = APPS.find((x) => x[1] === s.act.app); closeAssistantPill(); if (a) a[5](); else toast("That app isn't here any more", "bad"); } else if (s.act.go) { closeAssistantPill(); go(...s.act.go); patternsSoon(6500); } else assistantPillAsk(s.act.cmd); };
    return h("div", { className: "island-now" }, h("b", { textContent: s.text }), h("small", { textContent: s.why }),
      s.answer ? h("div", { className: "island-answer", textContent: s.answer }) : null,
      h("div", { className: "island-chips" }, h("button", { type: "button", className: "island-chip main", textContent: s.answer ? "Show it in full" : s.label, onclick: run }),
        h("button", { type: "button", className: "island-chip", textContent: "Not now", onclick: () => say("later") }), h("button", { type: "button", className: "island-chip", textContent: "Stop suggesting this", onclick: () => say("never") })));
  }));
}

/* tell the hub which class, project or realm you opened (once you've stayed there a few seconds) */
let patRouteTimer = 0;
function patternsRoute() {
  clearTimeout(patRouteTimer);
  const r = (route || []).slice(0, 2), realm = r[0];
  if (!["school", "research", "office", "coding"].includes(realm)) return;
  const key = (realm === "school" || realm === "research") && r[1] ? `${realm}/${r[1]}` : realm;
  patRouteTimer = setTimeout(async () => { const now = (route || []).slice(0, 2); if (now[0] !== realm || (r[1] || "") !== (now[1] || "")) return; try { await api("/api/patterns/seen", { kind: "open", key }); } catch (e) {} readPatterns(); }, 5000);
}
window.addEventListener("hashchange", () => setTimeout(patternsRoute, 200));
setTimeout(patternsRoute, 1500); setTimeout(readPatterns, 2200); setInterval(readPatterns, 60000);
const baseAsstKeepPat = asstKeep;
asstKeep = function () { baseAsstKeepPat(); patternsSoon(700); };          // after anything you ask, see what usually comes next

/* =====================================================  THE PATTERNS APP  ===================================================== */
function openPatterns() {
  openSheet("patterns", "Patterns", async (body) => {
    const paint = (d) => {
      const sw = btn(d.on ? "Learning is on" : "Learning is off", d.on ? "main" : "", async () => { paint(await api("/api/patterns/on", { on: !d.on })); readPatterns(); });
      const forget = btn("Forget everything", "sm", async (b) => { if (!b.dataset.sure) { b.dataset.sure = 1; b.textContent = "Tap again to forget it all"; return; } paint(await api("/api/patterns/forget", {})); toast("Forgotten. It starts from nothing.", "good"); readPatterns(); });
      const L = d.learned, est = Object.entries(L.estimates || {});
      const learned = [dailyLine("Your usual focus length", L.focus_known ? `${L.focus} minutes` : "not known yet (25 until then)"), dailyLine("When you usually start work", L.start || "not known yet"),
        est.length ? est.map(([k, m]) => dailyLine(`A typical ${k}`, `${m} minutes`)) : dailyLine("How long work takes you", "not known yet")];
      const list = d.patterns.length ? d.patterns.map((p) => h("div", { className: "card flat" + (p.stopped ? " patoff" : "") }, h("div", { className: "row nowrap" }, h("span", { className: "grow" }, h("b", { textContent: p.text }), h("div", { className: "muted small", textContent: p.why })),
          p.stopped ? tag("Stopped", "warn") : null, btn(p.stopped ? "Suggest it again" : "Stop suggesting", "sm", async () => { paint(await api("/api/patterns/feedback", { id: p.id, answer: p.stopped ? "ok" : "never" })); readPatterns(); }))))
        : [empty(d.on ? "Nothing noticed yet" : "Learning is off", d.on ? `It needs the same thing on ${d.rules.days} different days, around the same time, before it calls it a pattern. Just use the hub; this fills in by itself.` : "Nothing is being logged and nothing is suggested. What it already knew is kept until you tap Forget everything.")];
      fill(body, cols("430px 1fr",
        col(scroll(h("div", { className: "col nfcleft" },
          h("div", { className: "card col" }, lab("What this is"), h("div", { textContent: "The hub keeps a small log of what you do and when, and offers things just before you'd do them yourself. A lookup comes with its answer ready. Nothing else happens without a tap." }),
            h("div", { className: "row" }, sw)),
          h("div", { className: "card col" }, lab("What it has learned about you"), learned,
            h("span", { className: "muted small", textContent: "These feed Tonight's plan and the length of a focus session. Each needs three examples first." })),
          h("div", { className: "card col" }, lab("What it keeps"), h("div", { className: "muted", textContent: d.events ? `${d.events} thing${d.events === 1 ? "" : "s"} logged over ${d.days} day${d.days === 1 ? "" : "s"}, since ${d.since}.` : "Nothing is logged yet." }),
            h("div", { className: "muted small", textContent: `Only which class or project you opened, which commands and macros you ran, and focus sessions, with the time. Never what you typed or what a note says. It stays on this Pi, is never sent to a brain, and is dropped after ${d.rules.keep} days.` }),
            h("div", { className: "row" }, forget))))),
        col(scroll(h("div", { className: "col nfcleft" }, h("div", { className: "dailyhello" }, h("h1", { textContent: "What it has noticed" }), h("span", { textContent: d.patterns.length ? `${d.patterns.length} pattern${d.patterns.length === 1 ? "" : "s"}` : "" })), list)))));
    };
    paint(await api("/api/patterns"));
  });
}
APPS.push(["patterns", "Patterns", "What the hub has noticed about how you work", "#2dd4bf", '<path d="M3 17c3 0 3-10 6-10s3 10 6 10 3-10 6-10"/>', () => openPatterns()]);
document.addEventListener("DOMContentLoaded", () => { try { const g = APP_GROUPS.find((x) => x.name === "Projects") || APP_GROUPS[0]; if (!g.ids.includes("patterns")) g.ids.push("patterns"); } catch (e) {} });
