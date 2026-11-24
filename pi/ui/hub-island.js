/* Pi Hub - the island: a pill in the top bar that shows whatever is live right now (the research team working,
   an answer waiting, study material being made, the next deadline, a crowded week, new inbox items). It grows for a
   moment when something new happens. Tap it to go to that thing; when several things are live it opens a short list.
   Also here: the grade calculator on the School page. Everything is read from what's already saved on this Pi.
   Loaded after hub-x.js. */
const island = { items: [], last: "", open: false, extra: new Map(), weeks: [], weeksAt: 0 };
const isleEl = h("button", { type: "button", id: "island", hidden: true, ariaLabel: "What's live" });
const islePanel = h("div", { id: "islandPanel", hidden: true });
$("top").append(isleEl, islePanel);

/* other parts of the hub can put something on the island: islandShow("timer", { text: "Focus 12:40", go: ["school"] }), islandShow("timer") to clear */
function islandShow(key, item) { if (item) island.extra.set(key, { key, kind: "live", ...item }); else island.extra.delete(key); paintIsland(); }

const dueIn = (t) => { const hrs = (t - Date.now() / 1000) / 3600; return hrs < 0 ? "late" : hrs < 1 ? "in under an hour" : hrs < 24 ? `in ${Math.round(hrs)} h` : `in ${Math.round(hrs / 24)} day${Math.round(hrs / 24) === 1 ? "" : "s"}`; };
const isleShort = (s, n = 34) => { s = String(s || "").trim(); return s.length > n ? s.slice(0, n - 1).trimEnd() + "…" : s; };

/* weeks in the next 14 days with three or more things due */
function crowdedWeeks(deadlines) {
  const now = Date.now(), by = new Map();
  for (const d of deadlines) { const t = d.due * 1000; if (d.done || t < now || t > now + 14 * 864e5) continue;
    const day = new Date(t); day.setHours(0, 0, 0, 0); day.setDate(day.getDate() - ((day.getDay() + 6) % 7));      // that week's Monday
    by.set(day.getTime(), (by.get(day.getTime()) || 0) + 1); }
  return [...by].filter(([, n]) => n >= 3).sort((a, b) => a[0] - b[0]).map(([start, count]) => ({ start, count }));
}

async function readIsland() {
  let now; try { now = await api("/api/now"); } catch (e) { return; }
  if (Date.now() - island.weeksAt > 5 * 60000) { island.weeksAt = Date.now(); try { island.weeks = crowdedWeeks((await api("/api/deadlines")).deadlines || []); } catch (e) { /* keep the last answer */ } }
  const out = [];
  for (const f of now.flows || []) {
    const where = ["research", f.project, "ask", f.id];
    if (f.status === "review") out.push({ key: "f" + f.id + "r", kind: "ask", text: "Waiting for your OK", sub: isleShort(f.question, 60), go: where });
    else if (f.status === "running") out.push({ key: "f" + f.id, kind: "live", text: "Team is working", sub: isleShort(f.question, 60), go: where });
    else out.push({ key: "f" + f.id + "d", kind: f.status === "failed" ? "bad" : "good", text: f.status === "failed" ? "A question hit a problem" : "Answer ready", sub: isleShort(f.question, 60), go: where });
  }
  if (now.study_working) out.push({ key: "study" + now.study_working, kind: "live", text: "Making study material", sub: `${now.study_working} in progress`, go: ["school"] });
  const d = (now.deadlines || [])[0];
  if (d) out.push({ key: "d" + d.id, kind: d.due < Date.now() / 1000 + 86400 ? "ask" : "calm", text: `${isleShort(d.title, 26)} ${dueIn(d.due)}`, sub: d.project, go: ["school", d.project, "due"] });
  for (const w of island.weeks) out.push({ key: "w" + w.start + w.count, kind: "ask", text: `${w.count} things due the week of ${new Date(w.start).toLocaleDateString([], { month: "short", day: "numeric" })}`, sub: "A crowded week. Start one early.", go: ["school"] });
  if ((now.school_due || {}).count && !d) out.push({ key: "sd" + now.school_due.count, kind: "calm", text: `${now.school_due.count} due soon on your school pages`, sub: isleShort(now.school_due.next, 60), go: ["school", "School pages"] });
  if (now.inbox) out.push({ key: "in" + now.inbox, kind: "calm", text: `${now.inbox} new in your inbox`, sub: "", go: ["office", "inbox"] });
  island.items = out;
  paintIsland();
}

function paintIsland() {
  const all = [...island.extra.values()].sort((a, b) => (b.first || 0) - (a.first || 0)).concat(island.items), top = all[0];     // first: a reminder or a running timer goes in front
  isleEl.hidden = !top;
  if (!top) { islePanel.hidden = true; island.open = false; island.last = ""; return; }
  fill(isleEl, h("i", { className: "idot " + top.kind }), h("span", { className: "itext", textContent: top.text }), all.length > 1 ? h("span", { className: "imore", textContent: "+" + (all.length - 1) }) : null);
  if (top.key !== island.last) { island.last = top.key; isleEl.classList.remove("grow"); void isleEl.offsetWidth; isleEl.classList.add("grow"); }      // something new: grow for a moment
  isleEl.onclick = () => { if (all.length === 1) { island.open = false; islePanel.hidden = true; return (top.run ? top.run() : go(...top.go)); } island.open = !island.open; islePanel.hidden = !island.open; };
  fill(islePanel, all.map((it) => h("button", { type: "button", className: "irow", onclick: () => { island.open = false; islePanel.hidden = true; it.run ? it.run() : go(...it.go); } },
    h("i", { className: "idot " + it.kind }), h("span", {}, h("b", { textContent: it.text }), it.sub ? h("small", { textContent: it.sub }) : null))));
}
document.addEventListener("pointerdown", (e) => { if (island.open && !e.target.closest("#island, #islandPanel")) { island.open = false; islePanel.hidden = true; } });
readIsland(); setInterval(readIsland, 12000);
window.addEventListener("hashchange", () => setTimeout(readIsland, 600));

/* =====================================================  GRADE CALCULATOR  ===================================================== */
/* What you need on the next thing to reach the grade you want. Two ways to ask, because teachers grade two ways. */
function gradeNeeded(mode, v) {
  if (mode === "weight") {                  // your grade so far, and how much of the final grade the next thing is
    const w = v.weight / 100;
    if (!(w > 0 && w <= 1)) return null;
    return { need: (v.target - v.now * (1 - w)) / w, best: v.now * (1 - w) + 100 * w, worst: v.now * (1 - w) };
  }
  const total = v.possible + v.next;       // points: earned so far out of possible so far, and the points the next thing is worth
  if (!(v.next > 0) || !(total > 0)) return null;
  const pts = v.target / 100 * total - v.earned;
  return { need: pts / v.next * 100, points: pts, best: (v.earned + v.next) / total * 100, worst: v.earned / total * 100 };
}

function openGrade(cls) {
  openSheet("grade", "Grade calculator", async (body) => {
    const saved = store.get("gradeCalc", {}), key = cls || "_", mine = saved[key] || { mode: "weight" };
    const num = (ph, val) => h("input", { className: "field", inputMode: "decimal", placeholder: ph, value: val ?? "", autocomplete: "off" });
    const f = { now: num("e.g. 88.4", mine.now), weight: num("e.g. 20", mine.weight), earned: num("e.g. 412", mine.earned), possible: num("e.g. 470", mine.possible), next: num("e.g. 100", mine.next), target: num("e.g. 90", mine.target ?? 90) };
    const out = h("div", { className: "card accent gradeout" }), form = h("div", { className: "col" });
    let mode = mine.mode === "points" ? "points" : "weight";
    const line = (label, input, hint) => h("label", { className: "gline" }, h("span", {}, h("b", { textContent: label }), hint ? h("small", { textContent: hint }) : null), input);
    const work = () => {
      const v = Object.fromEntries(Object.entries(f).map(([k, el]) => [k, parseFloat(el.value)]));
      saved[key] = { mode, ...Object.fromEntries(Object.entries(f).map(([k, el]) => [k, el.value])) }; store.set("gradeCalc", saved);
      const need = mode === "weight" ? [v.now, v.weight, v.target] : [v.earned, v.possible, v.next, v.target];
      if (need.some((x) => !isFinite(x))) return fill(out, h("div", { className: "muted", textContent: "Fill in the boxes and the answer shows here." }));
      const r = gradeNeeded(mode, v);
      if (!r) return fill(out, h("div", { className: "muted", textContent: mode === "weight" ? "The weight has to be between 1 and 100." : "The next thing needs to be worth some points." }));
      const pct = (x) => (Math.round(x * 10) / 10) + "%";
      const head = r.need > 100 ? `Not reachable with this one alone` : r.need <= 0 ? `You're already there` : `You need ${pct(r.need)}`;
      const why = r.need > 100 ? `Even a perfect score gets you to ${pct(r.best)}. Ask about extra credit or a retake, or aim for ${pct(Math.floor(r.best))} now and make up the rest on the next one.`
        : r.need <= 0 ? `Even a zero leaves you at ${pct(r.worst)}, which is at or above ${pct(v.target)}.`
        : (mode === "points" ? `That's ${Math.ceil(r.points * 10) / 10} of ${v.next} points. ` : "") + `A perfect score would put you at ${pct(r.best)}; a zero at ${pct(r.worst)}.`;
      fill(out, lab(cls ? cls : "Result"), h("h1", { textContent: head }), h("div", { textContent: why }),
        r.need > 0 && r.need <= 100 ? h("div", { className: "muted small", textContent: r.need >= 93 ? "That's a high bar: start reviewing today, do the practice set twice, and ask the teacher what the test covers." : r.need >= 80 ? "Doable: review a little each day and do one full practice set before it." : "Comfortable: keep doing the homework and you're fine." }) : null);
    };
    const paint = () => { fill(form, seg([["weight", "It's a % of my grade"], ["points", "My class uses points"]], mode, (m) => { mode = m; paint(); }),
      mode === "weight" ? [line("My grade right now", f.now, "percent"), line("The next thing is worth", f.weight, "percent of the final grade")]
        : [line("Points I have", f.earned), line("Out of", f.possible, "points so far"), line("The next thing is worth", f.next, "points")],
      line("The grade I want", f.target, "percent")); work(); };
    api("/api/school/grades").then((d) => { const g = (d.grades || []).find((x) => cls && x.percent != null && (x.course.toLowerCase().includes(cls.toLowerCase()) || cls.toLowerCase().includes(x.course.toLowerCase())));
      if (g && !f.now.value) { f.now.value = g.percent; work(); toast(`Filled in your ${g.course} grade: ${g.words}`, "good"); } }).catch(() => null);      // read from your grade site, when it's connected
    Object.values(f).forEach((el) => (el.oninput = work));
    fill(body, cols("1fr 1fr", col(form), col(out, h("div", { className: "muted small", textContent: "This is plain arithmetic on the numbers you type. Once Infinite Campus is connected it can fill them in for you." }))));
    paint();
  });
}

/* a Grade calculator button on the School front page and on each class */
const schoolBeforeIsland = VIEWS.school;
VIEWS.school = async (r, show) => {
  const live = here(), cls = r[1] && r[1] !== "School pages" ? r[1] : "";
  const b = h("button", { type: "button", className: "btn sm gradebtn", textContent: "Grade calculator", onclick: () => openGrade(cls) });
  const place = () => { if (!live() || b.isConnected) return; if (r[1] === "School pages") return;
    if (cls) { const tabs = $("tabs"); if (tabs && tabs.children.length) tabs.append(b); return; }
    const head = [...$("view").querySelectorAll("h1")].find((x) => x.textContent.startsWith("Classes")); if (head) { head.classList.add("withbtn"); b.style.marginLeft = "auto"; head.append(b); } };
  const out = schoolBeforeIsland(r, show);
  [0, 300, 1200].forEach((ms) => setTimeout(place, ms));
  return out;
};
if (route[0] === "school") render();          // the app drew its first screen before this file loaded
