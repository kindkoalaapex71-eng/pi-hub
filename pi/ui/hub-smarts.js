/* Pi Hub - Coco learns. Server side: pi/smarts.py (with welcome.py, nowdoing.py, dreams.py, ideatourney.py).
   The "Coco learns" app has four tabs:
     Interrupting  what Coco has learned about when help is welcome, per kind, with Always show / Never interrupt / Reset
     Now doing     the PC activity sensor: on/off, pause, block list, today's time by project and app (titles never shown here)
     Lessons       lessons from the night's replay tests: approve, edit or reject; forget approved ones later
     Ideas         an idea board's tournament, its spread of ideas, empty cells, near-copies and "what would make this fail"
   Also: a small "Watching your PC" pill with a Pause button whenever the sensor is on, the offer to open a project's
   tabs when you start on it, and extra cards on the morning page (idea of the day, a lighter-day suggestion, what was
   held back). Uses hub.js helpers. Loaded after hub-relay-safe.js. */
"use strict";

const smarts = { now: null, tab: "welcome", project: "", offerShown: 0 };
const smartsPct = (x) => `${Math.round(x)}%`;

/* ---------- the watching pill and the tabs offer ---------- */
function smartsPill() {
  let pill = document.getElementById("smartsPill");
  if (!pill) {
    pill = h("div", { id: "smartsPill" });
    Object.assign(pill.style, { position: "fixed", left: "12px", bottom: "12px", zIndex: 40, display: "none", gap: "8px", alignItems: "center",
      padding: "6px 10px", borderRadius: "999px", background: "rgba(20,24,32,.88)", color: "#e5e7eb", fontSize: "13px", boxShadow: "0 2px 10px rgba(0,0,0,.3)" });
    document.body.append(pill);
  }
  return pill;
}
function smartsPaint() {
  const pill = smartsPill(), pc = smarts.now && smarts.now.pc;
  if (!pc || !pc.on) { pill.style.display = "none"; return; }
  const paused = !pc.watching;
  fill(pill, h("span", { textContent: paused ? "⏸ Not watching your PC (paused)" : "● Watching your PC", style: paused ? "" : "color:#4ade80" }),
    btn(paused ? "Resume" : "Pause 1 h", "sm ghost", async () => { smarts.now = await api("/api/smarts/now/pause", { minutes: paused ? 0 : 60 }); smartsPaint(); }),
    btn("Settings", "sm ghost", () => openSmarts("now")));
  pill.style.display = "flex";
  const offer = (smarts.now.offers || [])[0];
  if (offer && offer.id !== smarts.offerShown) { smarts.offerShown = offer.id; smartsOffer(offer); }
}
function smartsOffer(o) {
  const box = h("div", { className: "card col" });
  Object.assign(box.style, { position: "fixed", left: "12px", bottom: "56px", zIndex: 41, maxWidth: "320px" });
  const answer = async (a) => { box.remove(); try { const r = await api("/api/smarts/now/offer", { id: o.id, answer: a }); if (r.said) toast(r.said, "good"); } catch (e) { fail(e); } };
  fill(box, h("b", { textContent: `Working on ${o.project}?` }), h("span", { className: "muted small", textContent: "Coco can open its tabs in one Chrome group. Nothing opens unless you tap." }),
    h("div", { className: "row" }, btn("Open my tabs", "main sm", () => answer("open")), btn("Not now", "sm", () => answer("no"))));
  document.body.append(box);
  setTimeout(() => { if (box.isConnected) box.remove(); }, 5 * 60 * 1000);       // unanswered: it just goes away
}
async function smartsPoll() { try { smarts.now = await api("/api/smarts/now"); smartsPaint(); } catch (e) { /* PC or Pi busy: try again next minute */ } }
setTimeout(smartsPoll, 3000); setInterval(smartsPoll, 60000);

/* ---------- the app ---------- */
function openSmarts(tab) {
  if (tab) smarts.tab = tab;
  openSheet("smarts", "Coco learns", async (body, tools) => {
    const tabs = [["welcome", "Interrupting"], ["now", "Now doing"], ["lessons", "Lessons"], ["ideas", "Ideas"]];
    fill(tools, tabs.map(([k, t]) => btn(t, smarts.tab === k ? "sm main" : "sm", () => openSmarts(k))));
    const pane = { welcome: smartsWelcome, now: smartsNow, lessons: smartsLessons, ideas: smartsIdeas }[smarts.tab];
    await pane(body);
  });
}

async function smartsWelcome(body) {
  const d = await api("/api/smarts/welcome");
  const set = async (kind, payload) => { await api("/api/smarts/welcome/set", { kind, ...payload }); openSmarts("welcome"); };
  const rows = d.kinds.map((k) => h("div", { className: "card flat col" },
    h("div", { className: "row nowrap" }, h("b", { className: "grow", textContent: k.words }), tag(k.behaviour, k.now === "yes" ? "ok" : "warn")),
    h("div", { className: "muted small", textContent: `Helped about ${smartsPct(k.helped)} of the time · ${k.samples} answer${k.samples === 1 ? "" : "s"} (${k.counts.acted} acted, ${k.counts.opened} opened, ${k.counts.dismissed} dismissed, ${k.counts.ignored} ignored)${k.best_time ? ` · best in the ${k.best_time}` : ""}` }),
    h("div", { className: "muted small", textContent: k.why }),
    h("div", { className: "row" }, btn("Always show", k.mode === "always" ? "sm main" : "sm", () => set(k.kind, { mode: "always" })),
      btn("Never interrupt", k.mode === "never" ? "sm main" : "sm", () => set(k.kind, { mode: "never" })),
      k.mode !== "auto" ? btn("Let Coco decide", "sm", () => set(k.kind, { mode: "auto" })) : null,
      btn("Reset", "sm ghost", async () => { if (await holdOk("Forget what Coco learned about these?")) set(k.kind, { reset: true }); }))));
  fill(body, h("div", { className: "col" },
    h("div", { className: "muted", textContent: `Coco counts what happens to each thing it shows you: acted on, opened, dismissed or ignored. Two or three answers don't decide anything; older answers count less (half after ${d.rules.half_life_days} days). Things that rarely help at a time of day wait for the daily digest instead of interrupting. Urgent things (a failed turn-in, something due within 24 hours) always show.` }),
    rows.length ? rows : empty("Nothing learned yet", "As you answer Lookout alerts, pattern offers and questions, this fills in."),
    d.held.length ? h("div", { className: "card col" }, lab("Held back so they didn't interrupt you"), d.held.map((x) => h("div", { className: "asstline" }, h("b", { textContent: x.title || x.kind }), h("span", { textContent: x.reason })))) : null));
}

async function smartsNow(body) {
  const d = await api("/api/smarts/now"); smarts.now = d; smartsPaint();
  const pc = d.pc;
  const call = async (path, payload) => { smarts.now = await api(path, payload); smartsPaint(); openSmarts("now"); };
  const block = h("input", { type: "text", value: (pc.block || []).join(", "), placeholder: "words to never record, e.g. diary, therapy", style: "width:100%" });
  const mins = (xs) => xs.length ? xs.map((x) => h("div", { className: "asstline" }, h("b", { textContent: x.name }), h("span", { textContent: `${x.minutes} min` }))) : h("span", { className: "muted", textContent: "Nothing yet today." });
  fill(body, h("div", { className: "col" },
    h("div", { className: "card col" },
      h("div", { className: "row nowrap" }, h("b", { className: "grow", textContent: "Activity sensor on your PC" }),
        tag(!pc.known ? "PC not reachable" : !pc.on ? "Off" : pc.watching ? "Watching" : "Paused", pc.watching ? "ok" : "")),
      h("div", { className: "muted small", textContent: "Every 15 seconds it notes which app is in front and its window title, and whether you're idle. Titles stay on your PC and this Pi, are never sent to an online AI or written to a log, and are deleted after 14 days. Notepad, password managers, banking pages, private windows and your block list are stored as the app name only." }),
      h("div", { className: "row" }, pc.on ? btn("Turn off", "sm", () => call("/api/smarts/now/switch", { on: false })) : btn("Turn on", "sm main", () => call("/api/smarts/now/switch", { on: true })),
        pc.on && pc.watching ? btn("Pause 1 hour", "sm", () => call("/api/smarts/now/pause", { minutes: 60 })) : null,
        pc.on && !pc.watching ? btn("Resume", "sm main", () => call("/api/smarts/now/pause", { minutes: 0 })) : null,
        btn("Delete everything recorded", "sm ghost", async () => { if (await holdOk("Delete all recorded activity on the PC and the Pi?")) call("/api/smarts/now/forget", {}); })),
      lab("Never record titles containing"), block, btn("Save block list", "sm", () => call("/api/smarts/now/block", { words: block.value.split(",").map((s) => s.trim()).filter(Boolean) }))),
    d.streak ? h("div", { className: "card col accent" }, h("b", { textContent: `On ${d.streak.project} for ${d.streak.minutes} minutes` })) : null,
    d.idle_minutes != null ? h("div", { className: "muted small", textContent: `PC idle for ${d.idle_minutes} min` }) : null,
    h("div", { className: "card col" }, lab("Today by project"), mins(d.today.projects)),
    h("div", { className: "card col" }, lab("Today by app"), mins(d.today.apps))));
}

async function smartsLessons(body) {
  const d = await api("/api/smarts/lessons");
  const decide = async (id, what, text) => { await api("/api/smarts/lessons/decide", { id, what, text }); openSmarts("lessons"); };
  const ev = (l) => h("div", { className: "muted small", textContent: "From: " + l.evidence.slice(0, 4).map((e) => e.said ? `"${e.said}" (${e.when})` : e.what).join("; ") });
  const tests = (l) => l.tests.length ? h("div", { className: "muted small", textContent: l.tests.map((t) => `${t.result}: "${t.request}"${t.why ? ` (${t.why})` : ""}`).join(" · ") }) : null;
  const group = (title, st, extra) => {
    const xs = d.lessons.filter((l) => st.includes(l.status));
    return xs.length ? h("div", { className: "card col" }, lab(title), xs.map((l) => h("div", { className: "card flat col" }, h("b", { textContent: l.text }),
      l.flag ? h("div", { className: "row" }, tag("Check this", "warn"), h("span", { className: "small", textContent: l.flag })) : null,
      h("div", { className: "muted small", textContent: l.note || "Not tested yet." }), ev(l), tests(l), extra(l)))) : null;
  };
  const proposed = (l) => {
    const t = h("input", { type: "text", value: l.text, style: "width:100%" });
    return h("div", { className: "col" }, t, h("div", { className: "row" }, btn("Approve", "sm main", () => decide(l.id, "approve", t.value)), btn("Reject", "sm", () => decide(l.id, "reject"))));
  };
  const last = d.last ? `Last dream: ${new Date(d.last.ts * 1000).toLocaleString()} · ${d.last.calls || 0} brain calls · ${d.last.promoted} promoted${d.last.stopped ? ` · ${d.last.stopped}` : ""}` : "No dream yet. It runs once a night between 1 and 5 am.";
  fill(body, h("div", { className: "col" },
    h("div", { className: "muted", textContent: `At night Coco looks at your chats for lessons (like "keep answers short" when you keep asking for shorter). Each one is tested: past requests are answered with and without it, and a different AI picks blind which is closer to what you accepted. Only clear winners are proposed, and only lessons you approve are used. At most ${d.budget} AI calls a night.` }),
    h("div", { className: "row" }, h("span", { className: "muted small grow", textContent: last }), btn("Dream now", "sm", async (b) => { b.textContent = "Dreaming…"; const r = await api("/api/smarts/lessons/dream", {}); toast(`${r.report.promoted} lesson${r.report.promoted === 1 ? "" : "s"} proposed`, "good"); openSmarts("lessons"); })),
    group("Proposed (a replay proved these)", ["proposed"], proposed),
    group("In use", ["approved"], (l) => btn("Forget", "sm ghost", () => decide(l.id, "forget"))),
    group("Not proven yet", ["candidate", "not_proven"], (l) => btn("Drop it", "sm ghost", () => decide(l.id, "reject"))) ||
      (d.lessons.length ? null : empty("No lessons yet", "They come from your chats with the assistant."))));
}

async function smartsIdeas(body) {
  const ps = (await api("/api/projects")).projects;
  if (!smarts.project || !ps.includes(smarts.project)) smarts.project = ps[0] || "General";
  const pick = h("select", {}, ps.map((p) => h("option", { value: p, textContent: p, selected: p === smarts.project })));
  pick.onchange = () => { smarts.project = pick.value; openSmarts("ideas"); };
  const d = await api(`/api/smarts/ideas?project=${esc(smarts.project)}`);
  const devil = (i) => btn("What would make it fail?", "sm ghost", async (b) => {
    const r = await api("/api/smarts/ideas/devil", { id: i.id });
    b.replaceWith(h("div", { className: "col small" }, r.fails.map((f) => h("div", {}, h("b", { textContent: f.how }), h("span", { textContent: " Fix: " + f.fix })))));
  });
  fill(body, h("div", { className: "col" },
    h("div", { className: "row" }, pick, btn("Run 3 debates", "sm main", async (b) => { b.textContent = "Debating…"; const r = await api("/api/smarts/ideas/tourney", { project: smarts.project, matches: 3 }); toast(`${r.matches.length} debate${r.matches.length === 1 ? "" : "s"} judged`, "good"); openSmarts("ideas"); })),
    h("div", { className: "muted small", textContent: "Ideas debate in pairs and an AI judges each match with a reason; ratings (Elo) are worked out here. The board keeps the best idea of each kind, so you see a spread, not ten versions of one idea." }),
    d.archive.cells.length ? h("div", { className: "card col" }, lab(`Best of each kind (${d.archive.filled} kinds, ${d.archive.ideas} ideas)`),
      d.archive.cells.map((x) => h("div", { className: "card flat col" }, h("div", { className: "row nowrap" }, h("b", { className: "grow", textContent: x.best.title }), tag(`rating ${x.best.elo}`, "acc")),
        h("div", { className: "muted small", textContent: `${x.cell.field} · ${x.cell.method} · helps ${x.cell.helps} · ${x.best.effort}${x.others ? ` · ${x.others} more like it` : ""}` }), devil(x.best))))
      : empty("No ideas on this board yet", "Add some on the idea board first."),
    d.archive.empty.length ? h("div", { className: "card col" }, lab("Gaps worth an idea"), d.archive.empty.map((e) => h("div", { className: "small", textContent: e }))) : null,
    d.dups.length ? h("div", { className: "card col" }, lab("Near-copies"), d.dups.map((x) => h("div", { className: "row nowrap" }, h("span", { className: "grow small", textContent: `"${x.title}" is ${Math.round(x.similarity * 100)}% the same as "${x.of_title}"` }),
      btn("Merge", "sm", async () => { await api("/api/smarts/ideas/merge", { keep: x.of, drop: x.idea }); openSmarts("ideas"); })))) : null,
    d.matches.length ? h("div", { className: "card col" }, lab("Recent debates"), d.matches.map((m) => h("div", { className: "muted small", textContent: m.reason || "Tie" }))) : null));
}

/* ---------- the morning page's extra cards ---------- */
async function smartsMorning() {
  let m; try { m = await api("/api/smarts/morning"); } catch (e) { return; }
  if (sheetName !== "morning") return;
  const old = document.getElementById("smartsMorning"); if (old) old.remove();
  const cards = [];
  if (m.lighter) cards.push(h("div", { className: "card col" }, lab("Go easy today?"), h("b", { textContent: m.lighter.text }), h("span", { className: "muted small", textContent: m.lighter.evidence }),
    h("div", { className: "row" }, btn("Plan a lighter evening", "sm main", async () => { await api("/api/smarts/morning/lighter", { key: m.lighter.key, answer: "yes" }); if (typeof openTonight === "function") openTonight(); }),
      btn("I'm fine", "sm", async (b) => { await api("/api/smarts/morning/lighter", { key: m.lighter.key, answer: "no" }); b.closest(".card").remove(); }))));
  if (m.idea) cards.push(h("div", { className: "card col" }, lab("Idea of the day"), h("b", { textContent: m.idea.title }), h("span", { textContent: m.idea.text }),
    m.idea.risk ? h("span", { className: "muted small", textContent: "Could fail if: " + m.idea.risk }) : null,
    h("span", { className: "muted small", textContent: `from: ${m.idea.project_a} × ${m.idea.project_b} · judged ${m.idea.score}/15` }),
    h("div", { className: "row" }, btn("Keep", "sm main", async (b) => { await api("/api/smarts/ideas/day/answer", { day: m.idea.day, answer: "keep" }); toast(`Saved on the ${m.idea.project_a} idea board`, "good"); b.closest(".card").remove(); }),
      btn("Not for me", "sm", async (b) => { await api("/api/smarts/ideas/day/answer", { day: m.idea.day, answer: "no" }); b.closest(".card").remove(); }))));
  if (m.held.length) cards.push(h("div", { className: "card col" }, lab("Held back yesterday so they didn't interrupt you"), m.held.slice(0, 6).map((x) => h("div", { className: "asstline" }, h("b", { textContent: x.title || x.kind }), h("span", { textContent: x.reason })))));
  if (!cards.length) return;
  $("sheetBody").append(h("div", { id: "smartsMorning", className: "col" }, cards));
}
if (typeof openMorning === "function") {
  const baseOpenMorningSmarts = openMorning;
  openMorning = function () { baseOpenMorningSmarts(); setTimeout(smartsMorning, 700); };       // after the page has painted
}
/* a focus timer that starts tells Coco you're focusing, so it holds back what can wait */
if (typeof openFocus === "function") {
  const baseOpenFocusSmarts = openFocus;
  openFocus = function (what) { baseOpenFocusSmarts(what); api("/api/smarts/welcome/focus", { minutes: Number((what || {}).mins) || 25 }).catch(() => null); };
}

if (typeof APPS !== "undefined") APPS.push(["cocolearns", "Coco learns", "When to interrupt you, what you're on, lessons it proved, better ideas", "#a78bfa",
  '<path d="M12 3a6 6 0 0 0-6 6c0 2.2 1.2 3.8 2.5 5v3h7v-3c1.3-1.2 2.5-2.8 2.5-5a6 6 0 0 0-6-6z"/><path d="M9.5 21h5"/>', () => openSmarts()]);
