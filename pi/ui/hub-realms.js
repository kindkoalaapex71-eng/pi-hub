/* Pi Hub - the four realms. Each one follows the same pattern: big cards to pick from, then a short row of pages.
 *   School    classes    ->  Due · Notes · Study · Ask
 *   Research  projects   ->  Ask · Team · Notebook · Memory
 *   Office    (no picker) -> Coco · Today · Inbox · Tasks
 *   Coding    repos      ->  Agent · Changes · Run      (My PC sits on the Coding home)
 * Uses the helpers in hub.js.
 */
"use strict";

const here = () => { const mine = renderId; return () => mine === renderId; };       // "am I still the screen that's showing?"
const cols = (template, ...kids) => h("div", { className: "cols", style: `grid-template-columns:${template}` }, kids);
const col = (...kids) => h("div", { className: "col" }, kids);
const scroll = (...kids) => h("div", { className: "scroll" }, kids);
async function newProject(kind, realm, word) {
  const name = (prompt(`Name the new ${word}`) || "").trim(); if (!name) return;
  await api("/api/projects", { name, kind }); toast(`${name} added`, "good"); go(realm, name);
}
const pickCard = (title, onclick, ...kids) => h("button", { type: "button", className: "card pick", onclick }, h("h2", { textContent: title }), kids);
const newCard = (word, onclick) => h("button", { type: "button", className: "card pick new", onclick }, h("i", { textContent: "+" }), `New ${word}`);

/* =====================================================  SCHOOL  ===================================================== */
function dueLine(d, reload, showClass) {
  const n = dueDays(d);
  return h("div", { className: "line" + (d.late ? " late" : "") + (d.done ? " done" : "") },
    h("div", { className: "days", style: d.late ? "color:var(--bad)" : n <= 1 ? "color:var(--acc)" : "" }, d.done ? "✓" : String(Math.abs(n)), h("small", { textContent: d.done ? "DONE" : d.late ? (n < 0 ? "DAYS LATE" : "LATE") : n === 0 ? "TODAY" : n === 1 ? "DAY" : "DAYS" })),
    h("div", { className: "t", style: showClass ? "cursor:pointer" : "", onclick: showClass ? () => go("school", d.project, "due") : null }, h("b", { textContent: d.title }),
      h("span", { textContent: [showClass ? d.project : null, d.kind, new Date(d.due * 1000).toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" })].filter(Boolean).join(" · ") })),
    h("button", { type: "button", className: "check" + (d.done ? " on" : ""), title: d.done ? "Not done after all" : "Mark it done", textContent: d.done ? "✓" : "", onclick: async () => { try { await api(`/api/deadlines/${d.id}/done`, {}); if (!d.done) chime(); reload(); } catch (e) { fail(e); } } }));
}
const timer = { end: Number(store.get("timerEnd", 0)), left: Number(store.get("timerLeft", 25 * 60)), len: Number(store.get("timerLen", 25 * 60)) };
function timerCard() {
  const ring = h("div", { className: "ring" }, h("span", {})), startB = h("button", { type: "button", className: "btn main grow" });
  const left = () => timer.end ? Math.max(0, Math.round((timer.end - Date.now()) / 1000)) : timer.left;
  const save = () => { store.set("timerEnd", timer.end); store.set("timerLeft", timer.left); store.set("timerLen", timer.len); };
  const paint = () => { const s = left(); ring.firstChild.textContent = `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`; ring.style.setProperty("--p", `${100 - (s / timer.len) * 100}%`); startB.textContent = timer.end ? "Pause" : s < timer.len ? "Resume" : "Start";
    if (timer.end && s === 0) { timer.end = 0; timer.left = timer.len; save(); chime(); toast("Focus session done. Take a break.", "good", 6000); paint(); } };
  startB.onclick = () => { if (timer.end) { timer.left = left(); timer.end = 0; } else timer.end = Date.now() + left() * 1000; save(); paint(); };
  const set = (min) => { timer.len = timer.left = min * 60; timer.end = 0; save(); paint(); };
  const id = setInterval(() => { if (!ring.isConnected) return clearInterval(id); paint(); }, 1000); paint();
  return h("div", { className: "card", style: "align-items:center" }, lab("Focus timer"), ring, seg([["25", "25 min"], ["50", "50 min"]], String(timer.len / 60), (v) => set(Number(v))), h("div", { className: "row", style: "width:100%" }, startB, btn("Reset", "", async () => set(timer.len / 60))));
}
VIEWS.school = async (r, show) => {
  const [, cls, page = "due"] = r, live = here();
  if (!cls) {
    const list = scroll(), grid = h("div", { className: "grid two" });
    show(cols("430px 1fr", col(h("h1", { textContent: "Coming up" }), list), col(h("h1", { textContent: "Classes" }), scroll(grid))));
    const load = async () => {
      const [d, c] = await Promise.all([api("/api/deadlines"), api("/api/project-cards?kind=school")]); if (!live()) return;
      fill(list, d.deadlines.length ? d.deadlines.map((x) => dueLine(x, load, true)) : empty("Nothing due", c.projects.length ? "Open a class and add what's due." : "Add your first class, then add what's due in it."));
      fill(grid, c.projects.map((p) => pickCard(p.name, () => go("school", p.name), h("div", { className: "last", textContent: p.next ? `Next: ${p.next.title}` : p.last_kind === "photo" ? "Last added: a photo" : (p.last || "No notes yet") }),
        h("div", { className: "row tight" }, p.next ? tag(dueWords(p.next), p.next.late ? "bad" : "acc") : tag("nothing due"), tag(`${p.notes} note${p.notes === 1 ? "" : "s"}`)))), newCard("class", () => newProject("school", "school", "class").catch(fail)));
    };
    return load();
  }
  setTabs(cls, [["due", "Due"], ["notes", "Notes"], ["study", "Study"], ["ask", "Ask"]], page, ["school", cls]);
  if (page === "due") {
    const list = scroll(), title = h("input", { className: "field", placeholder: "What's due? e.g. Lab report draft", maxLength: 120 }), date = h("input", { className: "field", type: "date" }), kind = h("select", { className: "field" });
    const tomorrow = new Date(Date.now() + 864e5); date.value = `${tomorrow.getFullYear()}-${String(tomorrow.getMonth() + 1).padStart(2, "0")}-${String(tomorrow.getDate()).padStart(2, "0")}`;
    const load = async () => { const d = await api(`/api/deadlines?project=${esc(cls)}&done=1`); if (!live()) return; fill(kind.options.length ? h("i") : kind, d.kinds.map((k) => new Option(k[0].toUpperCase() + k.slice(1), k)));
      const open = d.deadlines.filter((x) => !x.done), done = d.deadlines.filter((x) => x.done).slice(-5);
      fill(list, open.length ? open.map((x) => dueLine(x, load)) : empty("Nothing due in " + cls, "Add the next thing that's due on the left."), done.length ? lab("Done") : null, done.map((x) => dueLine(x, load))); };
    const add = btn("Add it", "main", async () => { if (!date.value) return toast("Pick the day it's due", "bad"); await api("/api/deadlines", { project: cls, title: title.value, kind: kind.value, due: new Date(date.value + "T23:59:00").getTime() / 1000 }); title.value = ""; toast("Added", "good"); load(); });
    title.onkeydown = (e) => { if (e.key === "Enter") add.click(); };
    show(cols("380px 1fr", col(h("div", { className: "card" }, lab("Add a deadline"), title, h("div", { className: "row nowrap" }, date, kind), add)), col(list)));
    return load();
  }
  if (page === "notes") {
    const list = scroll();
    const load = async () => { const n = (await api(`/api/notes?project=${esc(cls)}`)).notes || []; if (!live()) return; fill(list, n.length ? n.map(noteCard) : empty("No notes in " + cls, "Type a note, snap the board, or add a file. Study and Ask use everything saved here.")); };
    show(cols("430px 1fr", col(addSources(cls, load, "Type a note, paste a chapter, or paste a link")), col(list)));
    return load();
  }
  if (page === "study") {
    const box = scroll();
    show(cols("1fr 290px", col(box), col(timerCard(), h("div", { className: "card" }, lab("Stuck on something hard?"),
      h("div", { className: "muted", textContent: "LearnHarness finds where your understanding stops and teaches from there, one step at a time." }),
      btn("Learn it with LearnHarness", "main", () => openLearn("school", cls))))));
    return studyTool(box, cls, live);
  }
  const q = h("input", { className: "field grow", placeholder: `Ask anything about ${cls}`, autocomplete: "off" }), out = scroll();
  const ask = btn("Ask", "main", async () => { if (!q.value.trim()) return toast("Type your question first", "bad"); fill(out, h("div", { className: "card" }, h("div", { className: "row" }, h("span", { className: "dot live", style: "color:var(--acc)" }), "Looking through your notes…")));
    const a = await api("/api/ask", { text: q.value.trim(), project: cls, engine: "cli:claude" }); if (!live()) return;
    fill(out, h("div", { className: "card accent pop" }, lab(q.value.trim()), h("div", { className: "answer pre", textContent: a.answer }), h("div", { className: "row" }, btn("Explain simpler", "sm", async (b) => { const r = await api("/api/explain", { text: a.answer }); b.closest(".card").querySelector(".answer").textContent = r.text; b.remove(); }),
      btn("Reading mode", "sm", async () => openReader([{ title: q.value.trim(), text: out.querySelector(".answer").textContent }], 0)), (a.sources || []).length ? h("span", { className: "muted", textContent: `From ${a.sources.length} saved note${a.sources.length > 1 ? "s" : ""}` }) : null)));
  });
  q.onkeydown = (e) => { if (e.key === "Enter") ask.click(); };
  show(h("div", { className: "row nowrap" }, q, ask), out);
  fill(out, empty("Ask your notes", `Answers come from what's saved in ${cls}: your notes, photos and files.`)); q.focus();
};

/* =====================================================  RESEARCH  ===================================================== */
const draft = { project: "", question: "", kind: "", picked: false, first: null, custom: [], rules: {}, facts: "", personas: null, vote: false, audit: false, rounds: 1, minFlaws: 2, depth: 2, maxCalls: 12 };
const PERSONAS = ["a parent of a student", "a teacher", "a donor"];
const flowUi = { view: store.get("flowView", "story"), open: new Set(), simple: new Set(), seenDone: new Set() };
function previewSteps(kind, mates, first) {
  const lead = mates.find((m) => m.id === first) || mates[0], rest = mates.filter((m) => m !== lead), names = (a) => a.map((m) => m.name).join(", ") || "nobody yet";
  if (kind === "everyone") return [["Everyone answers", names(mates)], ...(draft.vote && mates.length > 1 ? [["Each ranks the others (names hidden)", names(mates)]] : [])];
  if (kind === "council") return [["Everyone answers", names(mates)], ["Each ranks the others (names hidden)", names(mates)], ["Chairman writes the final answer", lead.name]];
  if (kind === "deepbrief") return [["Picks 3-4 viewpoints", lead.name], ["Asks questions for each viewpoint", names(mates)], ...Array.from({ length: draft.depth }, (_, i) => [i ? `Follow-up round ${i + 1}` : "Research round 1", names(mates)]), ["Writes the outline", lead.name], ["Writes the sections", names(mates)], ["Puts the brief together", lead.name]];
  if (kind === "debate" && draft.rounds > 1) { const b = names(rest.slice(0, 1)); return [["Answers", lead.name], ...Array.from({ length: draft.rounds }, (_, i) => { const t = i ? ` (round ${i + 1})` : ""; return [[`Challenges it${t}`, b], [`Replies${t}`, lead.name]]; }).flat(), ["Verdict", b]]; }
  if (kind === "boss") return [["Writes the instructions", names([lead])], ["Does the work", names(rest.slice(0, 1))]];
  if (kind === "audit") return [["Answers", names([lead])], ["Check the answer", names(rest)]];
  if (kind === "chain") return [lead, ...rest].map((m, i) => [i ? "Improves it" : "Answers", m.name]);
  if (kind === "debate") { const b = names(rest.slice(0, 1)); return [["Answers", lead.name], ["Challenges it", b], ["Replies", lead.name], ["Verdict", b]]; }
  if (kind === "split") return [["Splits the work", lead.name], ["Each answers a part", names(rest)], ["Merges the parts", lead.name]];
  if (kind === "build") { const order = [lead, ...rest].slice(0, 4); return [...order.map((m, i) => [i ? `Turn ${i + 1}: improves it` : "Starts the draft", m.name]), ["Final pass", lead.name]]; }
  if (kind === "personas") { const order = [lead, ...rest]; return [...(draft.personas || PERSONAS).map((p, i) => [`As ${p}`, order[i % order.length].name]), ["Combined verdict", lead.name]]; }
  if (kind === "grant") { const d = draft.first ? lead : mates.find((m) => m.target === "cli:claude") || lead, r = mates.find((m) => m !== d) || d; return [["Drafts from the facts", d.name], ["Skeptical funder review", r.name], ["Fixes the flagged claims", d.name], ["Funder's verdict", r.name]]; }
  return draft.custom.map((s, i) => [`Step ${i + 1}`, names(mates.filter((m) => s.members.includes(m.id)))]);
}
const stepStrip = (steps) => h("div", { className: "steps" }, steps.flatMap(([label, who], i) => [i ? h("span", { className: "arrow", textContent: "→" }) : null, h("div", { className: "stp" }, h("span", { className: "lab", textContent: `${i + 1} · ${label}` }), h("b", { textContent: who }))]));
const FLOW_TAG = { review: ["Check and send", "acc"], running: ["Working", "acc"], done: ["Answered", "ok"], failed: ["Didn't finish", "bad"], stopped: ["Stopped", ""] };
const STATE_TAG = { working: ["Working", "acc"], needs_you: ["Needs you", "bad"], done: ["Done", "ok"], failed: ["Failed", "bad"], stopped: ["Stopped", ""], closed: ["Closed", ""] };
const flowTag = (f) => f.status === "review" ? FLOW_TAG.review : STATE_TAG[f.state] || FLOW_TAG[f.status] || [f.status, ""];

async function askCompose(project, show, live) {
  if (draft.project !== project) Object.assign(draft, { project, question: "", kind: "", picked: false, first: null, custom: [], facts: "", personas: null });
  const showClosed = flowUi.closed === project;
  const [d, presets] = await Promise.all([api(`/api/flows?project=${esc(project)}${showClosed ? "&closed=1" : ""}`), api(`/api/flow-presets?project=${esc(project)}`).catch(() => ({ presets: [] }))]); if (!live()) return;
  const mates = d.team.filter((m) => m.active !== 0);
  const closedBtn = btn(showClosed ? "Show open questions" : "Show closed ones", "sm ghost", async () => { flowUi.closed = showClosed ? "" : project; askCompose(project, show, live); });
  const past = scroll(d.flows.length ? d.flows.map((f) => h("button", { type: "button", className: "card pick flat", style: "min-height:0", onclick: () => go("research", project, "ask", f.id) }, h("div", { className: "row tight" }, tag(...flowTag(f)), tag(f.kind_name), f.ready_to_close ? tag("Ready to close", "ok") : null, h("span", { className: "muted", textContent: ago(f.updated) })), h("b", { textContent: f.question.slice(0, 110) }), f.state === "needs_you" && f.status !== "review" ? h("span", { className: "muted", textContent: f.state_why }) : null))
    : h("div", { className: "muted", textContent: showClosed ? "Nothing closed yet. Finished questions you close land here." : "Questions you ask show up here, with their answers." }), closedBtn);
  if (!d.team.length) return show(empty("Add your first teammate", "A teammate is one of your AI chats (Gemini, Claude, ChatGPT), or Claude Code / Codex on your PC, with a job. Questions go to your team.", btn("Open Team", "main", async () => go("research", project, "team"))));
  if (!mates.length) return show(empty("Everyone is switched off", "Switch at least one teammate on to ask a question.", btn("Open Team", "main", async () => go("research", project, "team"))));
  if (!draft.kind) draft.kind = mates.length > 1 ? "everyone" : "everyone";
  const q = h("textarea", { className: "field", placeholder: "What do you want to find out?", value: draft.question, style: "min-height:84px" });
  const why = h("div", { className: "muted" }), picker = h("div", { className: "flowpick" }), who = h("div", { className: "col", style: "gap:8px" });
  const rules = h("textarea", { className: "field", placeholder: "Rules for this flow (optional). e.g. Cite sources. Keep answers under 300 words.", style: "min-height:64px" });
  const extra = h("div", { className: "col", style: "gap:8px" });
  const facts = h("textarea", { className: "field", placeholder: "Paste the facts block: only verified facts (figures, dates, names, outcomes). Anything missing becomes a TODO; nothing is made up.", value: draft.facts, style: "min-height:110px", oninput: (e) => { draft.facts = e.target.value; } });
  const factFile = h("input", { type: "file", accept: ".md,.txt,text/plain,text/markdown", style: "display:none", onchange: async () => { const f = factFile.files[0]; if (!f) return; if (f.size > 48000) return fail(new Error("That file is too big for a facts block.")); facts.value = draft.facts = (await f.text()).trim(); toast(`Loaded ${f.name}`, "good"); } });
  const factPath = h("input", { className: "field", placeholder: "…or a .md / .txt path on the Pi" });
  const preset = (id) => (presets.presets || []).find((p) => p.id === id);
  const paintExtra = () => {
    const pr = preset(draft.kind), setup = pr && pr.missing.length ? h("div", { className: "row" }, h("span", { className: "muted grow", textContent: `Saved team for this: ${pr.missing.join(", ")} (subscription brains on the PC).` }),
      btn("Add them to the team", "sm", async () => { const r = await api("/api/flow-presets/setup", { project, preset: draft.kind }); toast(r.added.length ? `Added ${r.added.join(", ")}` : "Already on the team", "good"); askCompose(project, show, live); })) : null;
    if (draft.kind === "grant") return fill(extra, h("div", { className: "card flat tint" }, h("div", { className: "row" }, lab("Facts block (required)"), h("span", { className: "grow" }), h("span", { className: "muted", textContent: "Internal only: nothing is sent to a funder. At the end every claim is checked against these facts." })), facts,
      h("div", { className: "row" }, btn("Load from a file", "sm", async () => factFile.click()), factFile, factPath, btn("Load path", "sm", async () => { facts.value = draft.facts = (await api("/api/flow-facts", { path: factPath.value })).facts; toast("Facts loaded", "good"); })), setup));
    if (draft.kind === "personas") { const list = draft.personas || (draft.personas = [...PERSONAS]);
      return fill(extra, h("div", { className: "card flat tint" }, h("div", { className: "row" }, lab("Who reads it"), h("span", { className: "grow" }), h("span", { className: "muted", textContent: "One brain can play all of them." })),
        list.map((p, i) => h("div", { className: "row nowrap" }, h("input", { className: "field grow", value: p, maxLength: 120, placeholder: "e.g. a busy parent who reads on a phone", oninput: (e) => { list[i] = e.target.value; } }), list.length > 1 ? btn("Remove", "sm", async () => { list.splice(i, 1); paint(); }) : null)),
        h("div", { className: "row" }, list.length < 5 ? btn("Add a reader", "sm", async () => { list.push(""); paint(); }) : null, btn("Back to parent, teacher, donor", "sm ghost", async () => { draft.personas = [...PERSONAS]; paint(); })), auditRow(), draft.audit ? factsBox("Facts to check against (optional)") : null, setup)); }
    const k = draft.kind, m = mates.length, card = (...kids) => fill(extra, h("div", { className: "card flat tint" }, kids, setup));
    if (k === "everyone") return card(m > 1 ? h("div", { className: "row tight" }, tog(draft.vote ? "End with a vote: on" : "End with a vote: off", draft.vote, () => { draft.vote = !draft.vote; paint(); }), h("span", { className: "muted", textContent: "Each AI ranks the others' answers with the names hidden. You see who won, or \"no consensus\" if it's too close, plus the strongest dissent." })) : null, auditRow(), draft.audit ? factsBox("Facts to check against (optional)") : null);
    if (k === "council") return card(h("div", { className: "muted", textContent: "Everyone answers on their own. Then each AI ranks the others' answers, shown as Answer A, B, C in a different order for each one and cut to the same length, so nobody knows who wrote what and long answers don't win just for being long. The chairman (picked above) then sees who wrote what and writes the final answer." }), auditRow(), draft.audit ? factsBox("Facts to check against (optional)") : null);
    if (k === "debate") return card(nums("Rounds of challenge and reply:", [1, 2, 3], draft.rounds, (v) => { draft.rounds = v; }), nums("Flaws the challenger must name:", [1, 2, 3], draft.minFlaws, (v) => { draft.minFlaws = v; }),
      h("div", { className: "muted", textContent: "The challenger has to list real flaws or say \"no flaw found, because...\". If it just agrees, it's pushed back once. If they end up agreeing, it skips to the verdict early. You'll see what changed in the first answer." }), auditRow(), draft.audit ? factsBox("Facts to check against (optional)") : null);
    if (k === "deepbrief") { const est = Math.min(1 + m + m * draft.depth + 1 + Math.min(m, 4) + 1, draft.maxCalls);
      return card(nums("Research rounds:", [1, 2, 3], draft.depth, (v) => { draft.depth = v; }), nums("Most AI calls it may use:", [8, 12, 16, 20], draft.maxCalls, (v) => { draft.maxCalls = v; }),
        h("div", { className: "row tight" }, tag(`Up to ${est} AI calls`, "acc"), h("span", { className: "muted", textContent: `Hard limit ${draft.maxCalls}: rounds are skipped to fit, never gone over. Stop works any time, and you can add a note mid-run. The brief is saved to the notebook.` })),
        factsBox("Facts block (optional): tagged [F] in the brief"), auditRow()); }
    if (k === "grant") return;
    card(auditRow(), draft.audit ? factsBox("Facts to check against (optional)") : null);
  };
  const tog = (label, on, tap) => { const b = h("button", { type: "button", className: "btn sm", textContent: label, onclick: tap }); b.setAttribute("aria-pressed", String(!!on)); return b; };
  const nums = (label, vals, cur, set) => h("div", { className: "row tight" }, h("span", { className: "muted", textContent: label }), vals.map((v) => tog(String(v), v === cur, () => { set(v); paint(); })));
  const auditRow = () => h("div", { className: "row tight" }, tog(draft.audit ? "Check the claims at the end: on" : "Check the claims at the end: off", draft.audit, () => { draft.audit = !draft.audit; paint(); }),
    h("span", { className: "muted", textContent: "A brain lists each fact the final answer states and checks it against your facts block and the team's earlier replies. Anything not backed is flagged." }));
  const factsBox = (title) => h("div", { className: "col", style: "gap:6px" }, lab(title), facts,
    h("div", { className: "row" }, btn("Load from a file", "sm", async () => factFile.click()), factFile, factPath, btn("Load path", "sm", async () => { facts.value = draft.facts = (await api("/api/flow-facts", { path: factPath.value })).facts; toast("Facts loaded", "good"); })));
  let rec = "";
  const paint = () => {
    fill(picker, d.kinds.map((k) => { const b = h("button", { type: "button", className: "fp" + (k.id === rec ? " rec" : ""), onclick: () => { draft.rules[draft.kind] = rules.value; draft.kind = k.id; draft.picked = true; paint(); } }, h("b", { textContent: k.name }), h("span", { textContent: k.what }));
      b.setAttribute("aria-pressed", String(k.id === draft.kind)); b.disabled = mates.length < k.min; if (b.disabled) b.style.opacity = ".4"; return b; }));
    rules.value = draft.rules[draft.kind] !== undefined ? draft.rules[draft.kind] : (d.rules[draft.kind] || "");
    const lead = ["boss", "audit", "chain", "debate", "grant", "personas", "split", "build", "council", "deepbrief"].includes(draft.kind); paintExtra();
    const chips = (label, on, tap) => h("div", { className: "row tight" }, h("span", { className: "muted", textContent: label }), mates.map((m) => { const b = h("button", { type: "button", className: "btn sm", textContent: m.name, onclick: () => tap(m) }); b.setAttribute("aria-pressed", String(on(m))); return b; }));
    fill(who, lead ? chips(draft.kind === "council" ? "Who chairs:" : draft.kind === "deepbrief" ? "Who leads:" : "Who goes first:", (m) => m.id === (draft.first || mates[0].id), (m) => { draft.first = m.id; paint(); }) : null,
      draft.kind === "custom" ? [draft.custom.map((s, i) => h("div", { className: "card flat tint" }, h("div", { className: "row" }, lab(`Step ${i + 1}`), h("span", { className: "grow" }), btn("Remove", "sm", async () => { draft.custom.splice(i, 1); paint(); })),
        chips("Who:", (m) => s.members.includes(m.id), (m) => { s.members.includes(m.id) ? s.members.splice(s.members.indexOf(m.id), 1) : s.members.push(m.id); paint(); }),
        h("input", { className: "field", placeholder: i ? "What should they do with the answer before? e.g. Check it for mistakes" : "Extra instruction (optional)", value: s.instruction, oninput: (e) => { s.instruction = e.target.value; } }))),
        draft.custom.length < 6 ? btn(draft.custom.length ? "Add another step" : "Add the first step", "sm", async () => { draft.custom.push({ members: [mates[0].id], instruction: "" }); paint(); }) : null] : null,
      stepStrip(previewSteps(draft.kind, mates, draft.first)));
  };
  let t = null;
  const suggest = async () => { draft.question = q.value; if (q.value.trim().length < 8) return; try { const r = await api("/api/flows/recommend", { question: q.value, project }); if (!live()) return; rec = r.kind; why.textContent = `Suggested: ${r.name}. ${r.why}`; if (!draft.picked) draft.kind = r.kind; paint(); } catch (e) {} };
  q.oninput = () => { draft.question = q.value; clearTimeout(t); t = setTimeout(suggest, 600); };
  const check = btn("Check the first message", "main", async () => {
    draft.rules[draft.kind] = rules.value;
    const picks = { first: draft.first, vote: draft.vote, audit: draft.audit, rounds: draft.rounds, min_flaws: draft.minFlaws, depth: draft.depth, max_calls: draft.maxCalls };
    if (draft.kind === "personas") picks.personas = (draft.personas || PERSONAS).filter((x) => x.trim());
    if (draft.kind === "council") picks.chair = draft.first;
    const withFacts = ["grant", "deepbrief"].includes(draft.kind) || draft.audit;
    const r = await api("/api/flows", { project, question: q.value, kind: draft.kind, picks, steps: draft.custom, rules: rules.value, facts: withFacts ? facts.value : "" });
    draft.question = ""; draft.picked = false; go("research", project, "ask", r.flow.id);
  });
  show(cols("1fr 340px", col(scroll(h("div", { className: "card" }, lab("Your question"), q), h("div", { className: "card" }, h("div", { className: "row" }, lab("How should the team handle it?"), why), picker, who), extra, rules), h("div", { className: "row" }, check, h("span", { className: "muted", textContent: "Nothing is sent until you've seen it and tapped Go." }))),
    col(lab("Earlier questions"), past)));
  paint(); if (draft.question) suggest(); else q.focus();
}

function summaryBlock(f, team, reload) {
  const engines = [["cli:claude", "Claude"], ["local", "This Pi"], ...team.map((m) => [`member:${m.id}`, m.name])];
  const who = h("select", { className: "field" }, engines.map(([v, n]) => new Option(n, v))); who.value = engines.some(([v]) => v === f.summarizer) ? f.summarizer : "cli:claude";
  const again = (text) => h("div", { className: "row" }, h("span", { className: "muted", textContent: "Written by" }), who, btn(text, "sm", async () => { store.set("summarizer." + f.project, who.value); await api(`/api/flows/${f.id}/digest`, { engine: who.value }); toast("Writing the summary…", "good"); reload(); }));
  if (f.digest_state === "working") return h("div", { className: "card accent" }, h("div", { className: "row" }, h("span", { className: "dot live", style: "color:var(--acc)" }), h("b", { textContent: "Writing the plain-English summary…" })), h("div", { className: "muted", textContent: "The full answers are below if you want to start reading." }));
  if (!f.digest) return h("div", { className: "card" }, h("b", { textContent: f.digest_state === "failed" ? "The summary didn't work" : "No summary yet" }), f.digest_state === "failed" && f.error ? h("div", { className: "muted", textContent: f.error }) : null, again("Write the summary"));
  const g = f.digest, part = (cls, title, items, none) => h("div", { className: "card flat " + cls }, lab(title), items.length ? h("ul", {}, items.map((x) => h("li", { textContent: x }))) : h("div", { className: "muted", textContent: none }));
  const first = !flowUi.seenDone.has(f.id); flowUi.seenDone.add(f.id);
  return h("div", { className: "card accent" + (first ? " pop" : "") }, h("div", { className: "row" }, lab("In short"), h("span", { className: "grow" }), h("span", { className: "muted", textContent: f.digest_by ? `by ${f.digest_by}` : "" })),
    h("div", { className: "headline", textContent: g.summary }),
    h("div", { className: "sum" }, part("a", "They agree", g.agree, "Nothing clearly shared."), part("d", "They disagree", g.disagree, "No conflicts found."), part("u", "Still unknown", g.unknown, "Nothing flagged.")),
    g.terms.length ? h("div", { className: "row tight" }, h("span", { className: "muted", textContent: "Hard words:" }), g.terms.map((t) => h("button", { type: "button", className: "btn sm", textContent: t.word, onclick: () => toast(`${t.word}: ${t.meaning}`, "", 8000) }))) : null,
    again("Rewrite"));
}
function replyBody(rep, f, reload) {
  const simple = flowUi.simple.has(rep.id) && rep.simple, text = simple ? rep.simple : rep.text;
  return [withTerms(text, f.digest && f.digest.terms), h("div", { className: "row" },
    btn(simple ? "Show the original" : "Explain simpler", "sm", async (b) => { if (simple) flowUi.simple.delete(rep.id); else { if (!rep.simple) { b.textContent = "Rewriting…"; await api("/api/explain", { text: rep.text, reply: rep.id }); } flowUi.simple.add(rep.id); } reload(true); }),
    btn("Reading mode", "sm", async () => { const done = f.replies.filter((x) => x.status === "done"); openReader(done.map((x) => ({ title: `${x.name} · ${f.steps[x.step].label}`, text: flowUi.simple.has(x.id) && x.simple ? x.simple : x.text })), done.indexOf(rep), f.digest && f.digest.terms); }))];
}
function voteCard(f) {
  const v = f.vote; if (!v || v.waiting || !v.order.length) return null;
  return h("div", { className: "card flat tint" }, h("div", { className: "row" }, lab("How they ranked each other"), h("span", { className: "grow" }), tag(v.consensus ? `Winner: ${v.winner_name}` : "No consensus", v.consensus ? "ok" : "bad")),
    h("div", { className: "muted", textContent: v.why }),
    v.order.map((r, i) => h("div", { className: "row tight nowrap" }, h("b", { textContent: `${i + 1}. ${r.name}`, style: "min-width:120px" }),
      h("div", { className: "grow", style: "height:8px;border-radius:4px;background:var(--line);overflow:hidden" }, h("div", { style: `height:100%;width:${Math.round(r.score * 100)}%;background:var(--acc)` })),
      h("span", { className: "muted", textContent: `${r.points} points · approved by ${r.approvals}` }))),
    v.minority ? h("div", { className: "card flat" }, lab(v.minority.agrees ? "Minority report: nobody really disagreed" : "Minority report: the strongest dissent"),
      h("div", { textContent: `${v.minority.voter} put ${v.minority.top_name} first${v.minority.reason ? `: "${v.minority.reason}"` : "."}` })) : null,
    h("details", { className: "fold" }, h("summary", { textContent: "Each ranking, with its reasons" }), v.ballot_list.map((b) => h("div", { className: "card flat" }, h("b", { textContent: `${b.voter}: ${b.ranking.join(" > ") || "no usable ranking"}` }),
      Object.entries(b.reasons).map(([n, why]) => h("div", { className: "muted", textContent: `${n}: ${why}` }))))));
}
function debateCard(f) {
  if (f.kind !== "debate") return null;
  const checks = Object.entries(f.challenges || {}), wc = f.what_changed;
  if (!checks.length && !f.early_stop && !wc) return null;
  return h("div", { className: "card flat tint" }, lab("Keeping it honest"),
    checks.map(([i, c]) => h("div", { className: "row tight" }, tag(f.steps[i] ? f.steps[i].label : `Step ${+i + 1}`), tag(c.no_flaw ? "No flaw found" : c.rubber ? "Too agreeable" : `${c.flaws} flaws named`, c.rubber ? "bad" : "ok"),
      h("span", { className: "muted", textContent: c.no_flaw ? `Because: ${c.reason}` : c.why }), f.pushed && f.pushed[i] ? tag("Pushed back once", "acc") : null)),
    f.early_stop ? h("div", { className: "row tight" }, tag("Stopped early", "acc"), h("span", { className: "muted", textContent: f.early_stop })) : null,
    wc ? h("div", { className: "col", style: "gap:4px" }, lab(`What changed in ${(f.steps[0].names || [])[0] || "the first"}'s answer (${Math.round(wc.same * 100)}% the same)`),
      wc.added.length || wc.dropped.length ? [...wc.added.map((x) => h("div", { className: "row tight nowrap" }, tag("Added", "ok"), h("span", { textContent: x }))),
        ...wc.dropped.map((x) => h("div", { className: "row tight nowrap" }, tag("Dropped", "bad"), h("span", { textContent: x, style: "text-decoration:line-through;opacity:.75" })))]
        : h("div", { className: "muted", textContent: "No points added or dropped: it held its ground." })) : null);
}
function auditCard(f, reload) {
  const a = f.audit, run = async () => { await api(`/api/flows/${f.id}/audit`, {}); toast("Checking each claim against the sources…", "good"); reload(); };
  if (!a) return f.status === "done" ? h("div", { className: "row" }, btn("Check the claims", "sm", run), h("span", { className: "muted", textContent: "Lists each fact in the final answer and checks it against your facts block and the earlier replies." })) : null;
  if (a.state === "working") return h("div", { className: "card flat" }, h("div", { className: "row" }, h("span", { className: "dot live", style: "color:var(--acc)" }), h("b", { textContent: "Checking each claim against the sources…" })));
  if (a.state === "failed") return h("div", { className: "card flat" }, h("b", { textContent: "The claim check didn't work" }), h("div", { className: "muted", textContent: a.error || "" }), btn("Try again", "sm", run));
  const n = a.counts || {}, mark = { supported: ["✓ Backed", "ok"], unsupported: ["✗ Not backed", "bad"], contradicted: ["! Contradicted", "bad"] };
  return h("div", { className: "card flat tint" }, h("div", { className: "row" }, lab("Claim check"), h("span", { className: "grow" }), tag(`${n.supported || 0} backed`, "ok"),
      n.unsupported ? tag(`${n.unsupported} not backed`, "bad") : null, n.contradicted ? tag(`${n.contradicted} contradicted`, "bad") : null, a.by ? h("span", { className: "muted", textContent: `by ${a.by}` }) : null),
    h("div", { className: "muted", textContent: `Checked against: ${(a.sources || []).join(", ") || "nothing (there was no facts block or earlier reply)"}. Every quote is matched word for word; a claim without a real quote counts as not backed.` }),
    (a.claims || []).map((x) => h("div", { className: "row tight nowrap", style: x.verdict === "supported" ? "" : "background:color-mix(in srgb, var(--bad) 12%, transparent);border-radius:8px;padding:4px 6px" },
      tag(...mark[x.verdict]), h("div", { className: "grow" }, h("div", { textContent: x.claim }), x.quote ? h("div", { className: "muted", textContent: `"${x.quote}" (${x.source})` }) : null, x.note ? h("div", { className: "muted", textContent: x.note }) : null))),
    a.todos && a.todos.length ? h("div", { className: "row tight" }, h("span", { className: "muted", textContent: "TODOs you must fill in:" }), a.todos.map((t) => tag(t, "bad"))) : null,
    btn("Check again", "sm ghost", run));
}
function briefCard(f) {
  if (f.kind !== "deepbrief" || !f.brief) return null;
  const c = f.calls || {}, b = f.brief;
  return h("div", { className: "card " + (b.text ? "accent" : "flat tint") }, h("div", { className: "row" }, lab(b.text ? "The brief" : "Deep Brief"), h("span", { className: "grow" }),
      tag(`${c.used || 0} of ${c.max} AI calls`, (c.used || 0) >= c.max ? "bad" : "acc"), b.saved ? tag("Saved to the notebook", "ok") : null),
    b.perspectives.length ? h("div", { className: "row tight" }, h("span", { className: "muted", textContent: "Viewpoints:" }), b.perspectives.map((p) => tag(p.split(":")[0].slice(0, 60)))) : null,
    b.text ? h("div", { className: "pre", style: "user-select:text", textContent: b.text }) : h("div", { className: "muted", textContent: "The brief appears here when the team has written it. Tags like [S2] say which research note a fact came from; the list of sources is at the end." }));
}
async function askFlow(project, fid, show, live) {
  let last = "", team = [];
  try { team = (await api(`/api/flows?project=${esc(project)}`)).team; } catch (e) {}
  const load = async (force) => {
    let r; try { r = await api(`/api/flows/${fid}?seen=1`); } catch (e) { if (live()) show(empty("That question is gone", e.message, btn("Ask a new one", "main", async () => go("research", project, "ask")))); return; }
    if (!live()) return;
    const f = r.flow, sig = JSON.stringify([f.status, f.state, f.archived, f.step, f.digest_state, f.digest, f.replies.map((x) => [x.status, (x.text || "").length, !!x.simple, x.note]), f.vote, f.audit, f.calls, f.skipped, f.steers, f.early_stop, f.challenges, f.brief && f.brief.saved]);
    if (sig === last && !force) return; last = sig;
    f.summarizer = store.get("summarizer." + project, "cli:claude");
    const ended = !["review", "running"].includes(f.status);
    const more = ended ? [
      btn(f.kind === "debate" || f.kind === "grant" ? "Rematch, roles swapped" : "Run it again", "", async () => { const n = await api(`/api/flows/${fid}/rematch`, {}); go("research", project, "ask", n.flow.id); }),
      btn("Save to notebook", "", async () => { const n = await api(`/api/flows/${fid}/export`, {}); toast(n.said, "good"); }),
      f.archived ? btn("Reopen", "", async () => { await api(`/api/flows/${fid}/archive`, { on: false }); load(true); }) : btn(f.ready_to_close ? "Ready to close: close it" : "Close", f.ready_to_close ? "main" : "", async () => { await api(`/api/flows/${fid}/archive`, { on: true }); toast("Closed. Find it under Show closed ones.", "good"); go("research", project, "ask"); })] : [];
    const head = h("div", { className: "row nowrap" }, h("div", { className: "grow" }, h("div", { className: "row tight" }, tag(...flowTag(f)), tag(f.kind_name), f.state === "needs_you" && f.status === "running" ? h("span", { className: "muted", textContent: f.state_why }) : null), h("h2", { textContent: f.question, style: "display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;margin-top:6px" }), typeof wsBar === "function" ? wsBar("flow", fid, { done: ended }) : null),
      f.status === "running" ? btn("Ask me mid-run", "", async () => { const t = prompt("A note for the team. Every step from now on will follow it (e.g. Focus on high-school students)."); if (!t || !t.trim()) return; await api(`/api/flows/${fid}/steer`, { text: t }); toast("Added. The next step will follow it.", "good"); load(true); }) : null,
      f.status === "running" ? btn("Stop", "danger", async () => { await api(`/api/flows/${fid}/stop`, {}); load(true); }) : null,
      f.status === "done" ? btn("Reading mode", "", async () => { const done = f.replies.filter((x) => x.status === "done"); openReader([...(f.digest ? [{ title: "In short", text: [f.digest.summary, "", "They agree:", ...f.digest.agree.map((x) => "• " + x), "", "They disagree:", ...f.digest.disagree.map((x) => "• " + x), "", "Still unknown:", ...f.digest.unknown.map((x) => "• " + x)].join("\n") }] : []), ...done.map((x) => ({ title: `${x.name} · ${f.steps[x.step].label}`, text: x.text }))], 0, f.digest && f.digest.terms); }) : null,
      ...more, f.status !== "review" && f.status !== "running" ? btn("Ask another", f.ready_to_close ? "" : "main", async () => go("research", project, "ask")) : null,
      f.status !== "running" ? btn("Delete", "danger", async () => { if (await holdOk("Delete this question and its answers?")) { await api(`/api/flows/${fid}/delete`, {}); go("research", project, "ask"); } }) : null);
    if (f.status === "review") {
      return show(head, scroll(h("div", { className: "card accent" }, lab("This is exactly what goes out first"), r.preview.map((p) => h("div", { className: "card flat tint" }, h("b", { textContent: `To ${p.name}` }), h("div", { className: "pre", style: "user-select:text", textContent: p.text })))),
        h("div", { className: "card flat" }, lab("Then"), stepStrip(f.steps.map((s) => [s.label, s.names.join(", ")])), h("div", { className: "muted", textContent: f.steps.length > 1 ? "Each step gets the answer from the step before. It runs these steps once and stops." : "One step. It stops when everyone has answered." }),
        f.calls ? h("div", { className: "row tight" }, tag(`Up to ${f.calls.planned} AI calls`, "acc"), h("span", { className: "muted", textContent: `Hard limit ${f.calls.max}. Rounds are skipped to stay inside it.` })) : null,
        f.extras && f.extras.audit_on ? h("div", { className: "muted", textContent: "At the end, each claim in the final answer is checked against the sources." }) : null)),
        h("div", { className: "row" }, btn("Go", "main", async () => { await api(`/api/flows/${fid}/go`, {}); toast("Sent. I'll ping you when the answers are in.", "good"); load(true); }), btn("Change it", "", async () => { draft.question = f.question; draft.project = project; draft.kind = f.kind; draft.picked = true; await api(`/api/flows/${fid}/delete`, {}); go("research", project, "ask"); }), h("span", { className: "muted", textContent: "After Go it runs to the end. You can stop it any time." })));
    }
    const toggle = seg([["story", "Story"], ["columns", "Side by side"]], flowUi.view, (v) => { flowUi.view = v; store.set("flowView", v); load(true); });
    const state = (rep) => rep.status === "redo" ? h("details", { className: "fold card flat" }, h("summary", {}, h("div", { className: "row tight" }, tag("Pushed back", "acc"), h("span", { className: "muted", textContent: `${rep.name}: ${rep.note || "it agreed without naming real flaws"}` }))), h("div", { className: "pre", textContent: rep.text || "" }))
      : rep.status === "waiting" ? h("div", { className: "row" }, h("span", { className: "dot live", style: "color:var(--acc)" }), h("span", { textContent: `${rep.name} is writing…` })) : rep.status === "done" ? null
      : h("div", { className: "row tight" }, tag(...(STATE_TAG[rep.state] || ["Failed", "bad"])), h("span", { className: "muted", textContent: `${rep.name}: ${rep.error || rep.status}` }), rep.state === "needs_you" ? btn("Brain status", "sm", async () => go("research", project, "team")) : null);
    const standIn = (rep) => [rep.part ? h("div", { className: "row tight" }, tag(rep.part.split(":")[0], "ok"), h("span", { className: "muted", textContent: rep.part.split(":").slice(1).join(":").trim() })) : null,
      rep.note ? h("div", { className: "row tight" }, tag("Stand-in", "acc"), h("span", { className: "muted", textContent: rep.note })) : null];
    const lastNotes = f.kind === "build" ? [...f.replies].reverse().find((x) => x.team_notes) : null;
    const together = f.kind === "split" && f.plan ? h("div", { className: "card flat tint" }, lab("Who does which part"), f.plan.map((x) => h("div", { className: "row tight" }, tag(`Part ${x.n}`, "ok"), h("b", { textContent: x.name }), h("span", { className: "muted", textContent: x.part }))))
      : lastNotes ? h("div", { className: "card flat tint" }, h("div", { className: "row" }, lab("Notes for the team"), h("span", { className: "grow" }), h("span", { className: "muted", textContent: `latest, from ${lastNotes.name}` })), h("div", { className: "pre", textContent: lastNotes.team_notes }),
        lastNotes.changed ? h("div", { className: "muted", textContent: `What ${lastNotes.name} changed: ${lastNotes.changed.replace(/\s+/g, " ").slice(0, 300)}` }) : null) : null;
    let body;
    if (flowUi.view === "columns") body = h("div", { className: "colsview" }, f.replies.length ? f.replies.map((rep) => h("div", { className: "card" }, h("div", { className: "row tight" }, h("b", { textContent: rep.name }), tag(f.steps[rep.step].label)), h("div", { className: "body" }, rep.status === "done" ? [standIn(rep), replyBody(rep, f, load)] : state(rep)))) : h("div", { className: "muted", textContent: "Nothing was sent." }));
    else body = h("div", { className: "story" }, f.steps.map((s, i) => { const reps = f.replies.filter((x) => x.step === i), isNow = f.status === "running" && f.step === i, done = reps.length && reps.every((x) => x.status !== "waiting");
      return h("div", { className: "st" + (done ? " done" : isNow ? " now" : "") }, h("span", { className: "n", textContent: done ? "✓" : String(i + 1) }), h("div", { className: "b" }, h("b", { textContent: `${s.label}: ${s.names.join(", ")}` }),
        !reps.length ? h("span", { className: "muted", textContent: f.skipped && f.skipped[i] ? `Skipped: ${f.skipped[i]}` : f.status === "running" ? "Waiting for the step before." : "Not reached." }) : null,
        reps.map((rep) => { if (rep.status !== "done") return state(rep);
          const det = h("details", { className: "fold card flat" }, h("summary", {}, h("div", { className: "grow" }, h("b", { textContent: rep.name }), h("div", { className: "snip", textContent: " " + rep.text.replace(/\s+/g, " ").slice(0, 190) }), standIn(rep))), replyBody(rep, f, load));
          det.open = flowUi.open.has(rep.id); det.ontoggle = () => { det.open ? flowUi.open.add(rep.id) : flowUi.open.delete(rep.id); }; return det; }))); }));
    const sc = view.querySelector(".scroll"), top = sc ? sc.scrollTop : 0;
    show(head, flowUi.view === "columns" ? [f.status === "done" ? null : null, h("div", { className: "row" }, toggle, f.status === "failed" ? h("span", { className: "muted", textContent: f.error }) : null), body]
      : scroll(f.status === "done" ? summaryBlock(f, team, () => load(true)) : null,
        briefCard(f), voteCard(f), debateCard(f), auditCard(f, () => load(true)),
        f.steers && f.steers.length ? h("div", { className: "card flat" }, lab("Your notes mid-run"), f.steers.map((x) => h("div", { className: "muted", textContent: `After step ${x.at + 1}: ${x.text}` }))) : null,
        f.status === "failed" ? h("div", { className: "card" }, h("b", { textContent: "It didn't finish" }), h("div", { className: "muted", textContent: f.error || "" })) : null,
        together,
        f.status === "running" && f.state === "needs_you" ? h("div", { className: "card accent" }, h("b", { textContent: "This looks stuck" }), h("div", { className: "muted", textContent: f.state_why })) : null,
        h("div", { className: "row" }, toggle, f.status === "done" ? h("span", { className: "muted", textContent: "Tap an answer to open it." }) : null), body));
    const sc2 = view.querySelector(".scroll"); if (sc2 && force) sc2.scrollTop = top;
  };
  await load(); every(3000, () => load()); onState = () => load();
}

const teamUi = { sel: null };
const BRAINS = { "cli:claude": "Claude Code (your Claude plan)", "cli:codex": "Codex (your ChatGPT plan)", "cli:gemini": "Gemini CLI (your Google account)" };
const JOBS = { Researcher: "Research this thoroughly. Prefer primary sources, cite everything, and say how sure you are.", Auditor: "Audit for factual errors, weak methods and unsupported claims. List each problem with a fix.",
  "Fact-checker": "Check every claim. Mark each supported, unsupported or wrong, with a source.", Explainer: "Explain so a high school student can follow, keeping every key point.", Planner: "Break the task into clear numbered steps another AI can follow." };
async function teamBook(project, show, live) {
  const members = ((await api(`/api/team?project=${esc(project)}`)).members || []).filter((m) => m.kind === "tab" || m.kind === "brain"); if (!live()) return;
  const reload = () => teamBook(project, show, live);
  if (teamUi.sel !== "new" && !members.some((m) => m.id === teamUi.sel)) teamUi.sel = members.length ? members[0].id : "new";
  const m = members.find((x) => x.id === teamUi.sel) || {};
  const name = h("input", { className: "field", placeholder: "Name, e.g. Gemini", value: m.name || "", maxLength: 40 }), job = h("input", { className: "field", placeholder: "Its job in one line, e.g. finds papers", value: m.role || "", maxLength: 80 });
  const rules = h("textarea", { className: "field", placeholder: "Its rules: what it should always do. e.g. Cite every claim. Say how sure you are.", value: m.orders || "", style: "min-height:110px" });
  const options = [...new Set([...(m.target && !BRAINS[m.target] ? [m.target] : []), ...chatTabs])];
  const tab = h("select", { className: "field" }, h("optgroup", { label: "Your subscriptions on the PC (no tabs needed)" }, Object.entries(BRAINS).map(([v, t]) => new Option(t, v))),
    h("optgroup", { label: "Chat tabs in Chrome" }, options.length ? options.map((t) => new Option(short(t) + (chatTabs.includes(t) ? "" : " (not open right now)"), t)) : [new Option("No chats connected yet", "")]));
  if (m.target) tab.value = m.target; else if (!options.length) tab.value = "cli:claude";
  const sw = h("button", { type: "button", className: "switch", role: "switch", onclick: async () => { try { await api(`/api/team/${m.id}/toggle`, {}); reload(); } catch (e) { fail(e); } } }); sw.setAttribute("aria-checked", String(m.active !== 0));
  const page = h("div", { className: "page" }, h("div", { className: "row" }, h("h2", { className: "grow", textContent: m.id ? m.name : "New teammate" }), m.id ? [h("span", { className: "muted", textContent: m.active !== 0 ? "On: gets questions" : "Off: skipped" }), sw] : null),
    m.id ? null : h("div", { className: "row tight" }, h("span", { className: "muted", textContent: "Start from:" }), Object.entries(JOBS).map(([k, v]) => h("button", { type: "button", className: "btn sm", textContent: k, onclick: () => { job.value = k.toLowerCase(); rules.value = v; if (!name.value) name.focus(); } }))),
    h("div", { className: "grid two", style: "gap:10px" }, h("label", { className: "col", style: "gap:4px" }, lab("Name"), name), h("label", { className: "col", style: "gap:4px" }, lab("Which chat"), tab)),
    options.length ? null : h("div", { className: "row" }, h("span", { className: "muted grow", textContent: "No chat tabs yet. Pick a subscription above, or connect a Gemini, Claude or ChatGPT tab on the Connect page." }), h("button", { type: "button", className: "btn sm", textContent: "Open Connect", onclick: () => { location.href = "/connectors"; } })),
    h("label", { className: "col", style: "gap:4px" }, lab("Job"), job), h("label", { className: "col", style: "gap:4px" }, lab("Rules"), rules),
    h("div", { className: "row" }, btn(m.id ? "Save" : "Add to the team", "main", async () => { const r = await api("/api/team", { id: m.id, project, name: name.value, kind: BRAINS[tab.value] ? "brain" : "tab", target: tab.value, role: job.value, orders: rules.value }); teamUi.sel = r.id; toast("Saved", "good"); reload(); }),
      m.id ? btn("Remove", "danger", async () => { if (await holdOk(`Remove ${m.name} from this team?`)) { await api(`/api/team/${m.id}/delete`, {}); teamUi.sel = null; reload(); } }) : null));
  const spine = h("div", { className: "spine" }, members.map((x) => h("button", { type: "button", className: "pg" + (x.id === teamUi.sel ? " on" : "") + (x.active === 0 ? " off" : ""), onclick: () => { teamUi.sel = x.id; reload(); } }, creature(x.name, 34), h("span", { className: "t" }, h("b", { textContent: x.name }), h("span", { textContent: x.role || "no job yet" })))),
    h("button", { type: "button", className: "pg" + (teamUi.sel === "new" ? " on" : ""), onclick: () => { teamUi.sel = "new"; reload(); } }, h("span", { style: "width:34px;text-align:center;font-size:24px;color:var(--acc)", textContent: "+" }), h("span", { className: "t" }, h("b", { textContent: "Add a teammate" }))));
  page.append(brainHealthCard(project, reload)); show(h("div", { className: "book" }, spine, page));
}
function brainHealthCard(project, reload) {
  const card = h("div", { className: "card flat" }, lab("Subscription brains"), h("div", { className: "muted", textContent: "Checking…" }));
  api(`/api/flow-health?project=${esc(project)}`).then((d) => {
    const order = d.fallback.order, move = async (i, by) => { const o = [...order]; [o[i], o[i + by]] = [o[i + by], o[i]]; await api("/api/flow-health", { project, order: o, on: d.fallback.on }); reload(); };
    const sw = h("button", { type: "button", className: "switch", role: "switch", onclick: async () => { await api("/api/flow-health", { project, order, on: !d.fallback.on }); reload(); } }); sw.setAttribute("aria-checked", String(d.fallback.on));
    fill(card, h("div", { className: "row" }, lab("Subscription brains"), h("span", { className: "grow" }), h("span", { className: "muted", textContent: d.fallback.on ? "Stand-ins on" : "Stand-ins off" }), sw),
      d.brains.map((b) => h("div", { className: "row tight" }, tag(b.state === "ok" ? "Ready" : b.label, b.state === "ok" ? "ok" : "bad"), h("b", { textContent: b.name }), b.until_words ? h("span", { className: "muted", textContent: b.until_words }) : null, h("span", { className: "grow" }),
        b.state !== "ok" ? btn("It's fixed, try it", "sm", async () => { await api("/api/flow-health", { project, engine: b.engine, clear: true }); reload(); }) : null)),
      h("div", { className: "muted", textContent: "If a brain is at its limit or not signed in, its turn goes to the next one in this order. Chat tabs are never swapped." }),
      h("div", { className: "row tight" }, order.map((e, i) => h("span", { className: "row tight" }, i ? h("span", { className: "muted", textContent: "→" }) : null, i ? btn("◀", "sm ghost", async () => move(i, -1)) : null, h("b", { textContent: d.names[e] || e })))));
  }).catch((e) => fill(card, lab("Subscription brains"), h("div", { className: "muted", textContent: e.message })));
  return card;
}
VIEWS.research = async (r, show) => {
  const [, project, page = "ask", extra] = r, live = here();
  if (!project) {
    const c = await api("/api/project-cards?kind=research"); if (!live()) return;
    return show(h("h1", { textContent: "Projects" }), scroll(h("div", { className: "grid" }, c.projects.map((p) => pickCard(p.name, () => go("research", p.name), h("div", { className: "last", textContent: p.last || "Nothing yet. Open it and ask your first question." }),
      h("div", { className: "row tight" }, p.unread ? tag(`${p.unread} answer${p.unread > 1 ? "s" : ""} ready`, "ok") : null, p.waiting ? tag(`${p.waiting} repl${p.waiting > 1 ? "ies" : "y"} coming`, "acc") : null, tag(`${p.team} teammate${p.team === 1 ? "" : "s"}`), p.when ? h("span", { className: "muted", textContent: ago(p.when) }) : null))), newCard("project", () => newProject("research", "research", "research project").catch(fail)))));
  }
  setTabs(project, [["ask", "Ask"], ["team", "Team"], ["notebook", "Notebook"], ["memory", "Memory"]], page, ["research", project]);
  if (page === "ask") return extra ? askFlow(project, extra, show, live) : askCompose(project, show, live);
  if (page === "team") { onState = null; return teamBook(project, show, live); }
  if (page === "notebook") {
    const b = await api(`/api/brain?project=${esc(project)}`); if (!live()) return;
    return show(scroll((b.flags || []).map((f) => h("div", { className: "card accent" }, h("h3", { textContent: "The chats disagree" }), f.conflicts.map((c) => h("div", { textContent: `${c.point}: ${(c.sides || []).join(" · ")}` })), btn("I checked it", "sm", async () => { await api(`/api/flags/${f.id}/resolve`, {}); render(); }))),
      h("div", { className: "card" }, lab("Where it stands"), b.brief ? h("div", { className: "answer pre", textContent: b.brief }) : h("div", { className: "muted", textContent: "No write-up yet. It's written after answers land in this project." })),
      b.notebook ? h("div", { className: "card" }, lab("Notebook"), h("div", { className: "answer pre", textContent: b.notebook })) : null),
      h("div", { className: "row" }, btn("Update now", "main", async () => { await api("/api/brain/refresh", { project }); toast("Queued. It takes a minute or two.", "good"); }), b.brief ? btn("Reading mode", "", async () => openReader([{ title: "Where it stands", text: b.brief }, ...(b.notebook ? [{ title: "Notebook", text: b.notebook }] : [])], 0)) : null, h("span", { className: "muted", textContent: b.jobs_waiting ? `${b.jobs_waiting} waiting to be written` : "" })));
  }
  const list = scroll(); let filter = "all", notes = [];
  const paint = () => { const n = notes.filter((x) => filter === "all" || (filter === "reply" ? x.kind === "reply" : filter === "source" ? ["source", "photo", "link"].includes(x.kind) : x.kind === "note")); fill(list, n.length ? n.map(noteCard) : empty("Nothing here yet", "Add papers, links, photos and files on the left. Answers from your team are saved here too.")); };
  const load = async () => { notes = (await api(`/api/notes?project=${esc(project)}`)).notes || []; if (live()) paint(); };
  show(cols("430px 1fr", col(addSources(project, load, "Paste a paper, an article, or a link to a page")), col(seg([["all", "Everything"], ["reply", "Team answers"], ["source", "Sources"], ["note", "Notes"]], filter, (v) => { filter = v; paint(); }), list)));
  return load();
};

/* =====================================================  OFFICE  ===================================================== */
const coco = { log: (() => { try { return JSON.parse(store.get("coco", "[]")); } catch (e) { return []; } })(), busy: false };
VIEWS.office = async (r, show) => {
  const page = r[1] || "hq", live = here();
  setTabs("Kind Koalas HQ", officeTabs(), page, ["office"]);
  if (page === "coco") {
    const chat = h("div", { className: "chat" }), input = h("input", { className: "field grow", placeholder: "Message Coco", autocomplete: "off", enterKeyHint: "send" });
    const paint = () => { fill(chat, coco.log.length ? coco.log.map((m) => h("div", { className: "msg " + (m.me ? "me" : "them"), textContent: m.text })) : empty("Say hi to Coco", "Coco is your Kind Koalas chief of staff, on your PC. Ask what needs you, or have it plan your day."), coco.busy ? h("div", { className: "msg them" }, h("span", { className: "dot live", style: "display:inline-block;color:var(--acc);margin-right:8px" }), "Coco is thinking. This can take up to a minute…") : null); chat.scrollTop = 1e6; };
    const send = async (text) => { text = String(text || "").trim(); if (!text || coco.busy) return; coco.log.push({ me: true, text }); coco.busy = true; input.value = ""; paint();
      try { coco.log.push({ text: (await api("/api/coco", { text })).reply }); chime(); } catch (e) { coco.log.push({ text: e.message }); }
      coco.busy = false; coco.log = coco.log.slice(-40); store.set("coco", JSON.stringify(coco.log)); if (live()) paint(); };
    input.onkeydown = (e) => { if (e.key === "Enter") send(input.value); };
    const quick = ["What needs me today?", "Plan my morning", "What are the agents working on?"];
    show(cols("1fr 300px", col(chat, h("div", { className: "row nowrap" }, input, btn("Send", "main", async () => send(input.value)))),
      col(h("div", { className: "card win" }, h("div", { className: "row" }, creature("coco-office", 54, "#f5a524"), h("div", {}, h("h2", { textContent: "Coco" }), tag(status.office ? "In the office" : "Office is closed", status.office ? "ok" : "bad"))),
        h("div", { className: "muted", textContent: status.office ? "Messages go to Coco on your PC." : "Your PC or the office app is off, so Coco can't answer yet." }),
        status.office_url ? h("button", { type: "button", className: "btn sm", textContent: "Open the office", onclick: () => window.open(status.office_url, "_blank") }) : null),
        lab("Quick asks"), quick.map((t) => h("button", { type: "button", className: "btn", style: "justify-content:flex-start", textContent: t, onclick: () => send(t) })),
        coco.log.length ? btn("Clear the chat", "sm ghost", async () => { coco.log = []; store.set("coco", "[]"); paint(); }) : null)));
    return paint();
  }
  if (page === "today") {
    const [m, n] = await Promise.all([api(`/api/morning?since=${Number(store.get("seen", 0)) || Date.now() / 1000 - 86400}`), api("/api/now")]); if (!live()) return;
    const sys = status.system || {};
    return show(scroll(h("div", { className: "grid two" },
      h("div", { className: "card win" }, h("h2", { textContent: new Date().toLocaleDateString([], { weekday: "long", month: "long", day: "numeric" }) }), (m.events || []).length ? m.events.map((e) => h("div", { className: "row" }, tag(e.all_day ? "All day" : e.start.slice(11, 16), "acc"), h("span", { textContent: e.summary }))) : h("div", { className: "muted", textContent: "Nothing on the calendar. Connect a calendar on the Connect page to see events here." })),
      h("div", { className: "card win" }, h("h2", { textContent: "Doing now" }), n.tasks.length ? n.tasks.map((t) => h("div", { textContent: "• " + t.title })) : h("div", { className: "muted", textContent: "Nothing in Now. Pick up to three on the Tasks page." }), btn("Open Tasks", "sm", async () => go("office", "tasks"))),
      h("div", { className: "card win" }, h("h2", { textContent: "Due soon" }), n.deadlines.length ? n.deadlines.map((d) => h("div", { className: "row" }, tag(dueWords(d), d.late ? "bad" : "acc"), h("span", { textContent: `${d.title} · ${d.project}` }))) : h("div", { className: "muted", textContent: "No school deadlines in the next 3 days." })),
      h("div", { className: "card win" }, h("h2", { textContent: "Since you last looked" }), (m.projects || []).length ? m.projects.map((p) => h("div", {}, h("b", { textContent: p.project + ": " }), Object.entries(p.counts).map(([k, c]) => `${c} ${k}${c > 1 ? "s" : ""}`).join(", "))) : h("div", { className: "muted", textContent: "Nothing new." }),
        h("div", { className: "row" }, btn("Got it", "sm", async () => { store.set("seen", String(Date.now() / 1000)); render(); }), m.inbox ? btn(`Inbox (${m.inbox})`, "sm", async () => go("office", "inbox")) : null),
        sys.temp_c != null ? h("div", { className: "muted", textContent: `This Pi: ${Math.round(sys.temp_c)}°C · memory ${sys.ram_used_pct ?? "?"}% · ${sys.disk_free_gb ?? "?"} GB free` }) : null))));
  }
  if (page === "inbox") {
    const list = scroll(), text = h("input", { className: "field grow", placeholder: "Paste a link or jot something to sort later" });
    const view = { reading: false }, which = h("div", { className: "row" });
    const load = async () => { const [i, p] = await Promise.all([api("/api/inbox" + (view.reading ? "?reading=1" : "")), api("/api/projects")]); if (!live()) return; const mine = (p.projects || []).length ? p.projects : ["General"];
      fill(which, seg([["mine", "Yours"], ["reading", `Reading${i.reading ? " · " + i.reading : ""}`]], view.reading ? "reading" : "mine", (v) => { view.reading = v === "reading"; load(); }),
        view.reading ? h("span", { className: "muted", textContent: "New posts from your feeds. File the good ones; anything left goes away after two weeks." }) : null,
        view.reading && i.reading ? btn("Clear all", "sm ghost", async (b) => { if (!b.dataset.sure) { b.dataset.sure = "1"; b.textContent = `Tap again to clear ${i.reading}`; return; } const r = await api("/api/inbox/reading/clear", {}); toast(`Cleared ${r.cleared}`, "good"); load(); }) : null);
      fill(list, (i.items || []).length ? i.items.map((it) => { const sel = h("select", { className: "field" }, mine.map((x) => new Option(x, x))); sel.value = mine.includes(it.suggested) ? it.suggested : mine[0];
        return h("div", { className: "card flat" }, h("div", { className: "row" }, tag({ photo: "Photo", email: "Email", voice: "Voice note", link: "Link" }[it.kind] || "Note", "acc"), h("b", { className: "grow", textContent: it.title || "Untitled" })), h("div", { className: "muted pre", textContent: (it.text || (it.kind === "photo" ? "Photo saved. File it into a project." : "")).slice(0, 300) }),
          h("div", { className: "row" }, h("span", { className: "muted", textContent: "File into" }), sel, btn("File it", "main sm", async () => { await api(`/api/inbox/${it.id}/file`, { project: sel.value }); toast(`Filed in ${sel.value}`, "good"); load(); }), btn("Drop", "sm danger", async () => { await api(`/api/inbox/${it.id}/drop`, {}); load(); }))); })
        : view.reading ? empty("Nothing to read", "New posts from feeds you add on the Connect page show up here.") : empty("Inbox is empty", "Mail, photos and notes you send land here until you file them into a project.")); };
    show(h("div", { className: "row nowrap" }, text, btn("Add", "", async () => { if (!text.value.trim()) return; await api("/api/inbox/text", { text: text.value.trim(), kind: "text" }); text.value = ""; load(); }), filePicker("Photo", "", "image/*", async (f) => { await api("/api/inbox/photo", f, true); toast("Photo added", "good"); load(); }, true),
      btn("Check Gmail", "", async () => { const g = await api("/api/inbox/gmail", {}); toast(`${g.added} new`, "good"); load(); }), h("button", { type: "button", className: "btn", textContent: "Connect", onclick: () => { location.href = "/connectors"; } })), which, list);
    return load();
  }
  const title = h("input", { className: "field grow", placeholder: "Add a task", maxLength: 160 }), board = h("div", { className: "board" });
  const NAMES = { now: "Now", next: "Next", later: "Later" };
  const load = async () => { const b = (await api("/api/tasks")).board; if (!live()) return;
    fill(board, Object.keys(NAMES).map((c) => h("div", { className: "lane" }, h("div", { className: "row" }, h("h2", { className: "grow", textContent: NAMES[c] }), tag(String(b[c].length))),
      scroll(b[c].length ? b[c].map((t) => h("div", { className: "tk" }, h("b", { textContent: t.title }), h("div", { className: "row tight" }, Object.keys(NAMES).filter((x) => x !== c).map((x) => btn(NAMES[x], "sm", async () => { await api(`/api/tasks/${t.id}/move`, { col: x }); load(); })),
        h("span", { className: "grow" }), btn("Done", "sm main", async () => { await api(`/api/tasks/${t.id}/move`, { col: "done" }); chime(); toast("Done", "good"); load(); }), btn("Delete", "sm danger", async () => { await api(`/api/tasks/${t.id}/delete`, {}); load(); })))) : h("div", { className: "muted", style: "padding:8px", textContent: c === "now" ? "What you're doing today. Keep it to three." : c === "next" ? "What comes after." : "Parked for later." })))),
      ); };
  const add = btn("Add", "main", async () => { await api("/api/tasks", { title: title.value, col: "next" }); title.value = ""; load(); });
  title.onkeydown = (e) => { if (e.key === "Enter") add.click(); };
  show(h("div", { className: "row nowrap" }, title, add, h("span", { className: "muted", textContent: "New tasks start in Next." })), board);
  return load();
};

/* =====================================================  CODING  ===================================================== */
function runCard(r, reload) {
  return h("div", { className: "card flat" }, h("div", { className: "row" }, tag({ running: "Running", done: "Done", failed: "Failed", stopped: "Stopped" }[r.status] || r.status, r.status === "failed" ? "bad" : r.status === "done" ? "ok" : "acc"), h("b", { textContent: r.label }), h("span", { className: "muted grow", textContent: ago(r.started) }),
    r.status === "running" ? btn("Stop", "sm danger", async () => { await api(`/api/code/runs/${r.id}/stop`, {}); reload(); }) : null),
    r.task ? h("div", { className: "pre", textContent: r.task.slice(0, 400) }) : null, r.output ? h("div", { className: "out", textContent: r.output }) : r.status === "running" ? h("div", { className: "row" }, h("span", { className: "dot live", style: "color:var(--acc)" }), h("span", { className: "muted", textContent: "Working. The result shows here when it's done." })) : null);
}
VIEWS.coding = async (r, show) => {
  const [, repo, page = "agent"] = r, live = here();
  if (!repo) {
    const grid = h("div", { className: "grid two" }), pc = scroll();
    show(cols("1fr 400px", col(h("h1", { textContent: "Repos" }), scroll(grid)), col(h("h1", { textContent: "My PC" }), pc)));
    pcTool(pc, live);
    try { const d = await api("/api/code/repos"); if (!live()) return;
      fill(grid, d.repos.length ? d.repos.map((p) => pickCard(p.name, () => go("coding", p.name), h("div", { className: "last", textContent: p.last || "No commits yet" }), h("div", { className: "row tight" }, tag(p.branch, "acc"), p.changed ? tag(`${p.changed} changed`, "warn") : tag("clean", "ok"), p.running ? tag("agent running", "acc") : null, h("span", { className: "muted", textContent: ago(p.when) }))))
        : empty("No repos found", "List your code folders in hub/repos.json on your PC, e.g. {\"roots\": [\"C:/Users/you/code\"]}."));
    } catch (e) { if (live()) fill(grid.parentElement, pcOff(e)); }
    return;
  }
  setTabs(repo, [["agent", "Agent"], ["changes", "Changes"], ["run", "Run"]], page, ["coding", repo]);
  if (page === "changes") {
    const d = await api(`/api/code/repos/${esc(repo)}/changes`); if (!live()) return;
    return show(cols("400px 1fr", col(lab("Not committed yet"), scroll(d.uncommitted.length ? h("div", { className: "out", style: "max-height:none", textContent: d.uncommitted.join("\n") }) : empty("Everything is committed", "No changed files."))),
      col(lab("Recent commits"), scroll(d.commits.length ? h("div", { className: "card flat" }, d.commits.map((c) => h("div", { className: "commit" }, h("code", { textContent: c.hash }), h("b", { textContent: c.subject }), h("span", { textContent: `${c.author} · ${ago(c.when)}` })))) : empty("No commits yet", "")))));
  }
  const runs = scroll(), kind = page === "run" ? "command" : "agent";
  const load = async () => { let d; try { d = await api(`/api/code/runs?repo=${esc(repo)}`); } catch (e) { return; } if (!live()) return; const mine = d.runs.filter((x) => x.kind === kind);
    fill(runs, mine.length ? mine.map((x) => runCard(x, load)) : h("div", { className: "muted", textContent: kind === "agent" ? "Tasks you send show up here with what the agent did." : "Results show up here." })); };
  if (page === "run") {
    const d = await api(`/api/code/repos/${esc(repo)}/commands`); if (!live()) return;
    show(cols("400px 1fr", col(lab("Allowed commands"), scroll(d.commands.map((c) => h("div", { className: "card flat" }, h("div", { className: "row nowrap" }, h("div", { className: "grow" }, h("h3", { textContent: c.label }), h("code", { className: "muted", style: "font-family:var(--mono)", textContent: c.line })), btn("Run", "main sm", async () => { await api(`/api/code/repos/${esc(repo)}/run`, { command: c.label }); toast(`${c.label} is running`, "good"); load(); })))),
      h("div", { className: "muted", textContent: "Only commands listed in hub/repos.json on your PC can be run from here." }))), col(lab("Results"), runs)));
  } else {
    const d = await api(`/api/code/repos/${esc(repo)}/commands`); if (!live()) return;
    const task = h("textarea", { className: "field", placeholder: "Describe the task. e.g. Fix the failing test in tests/test_api.py and explain what was wrong.", style: "min-height:190px" });
    const agent = h("select", { className: "field" }, d.agents.length ? d.agents.map((a) => new Option(a.name, a.id)) : [new Option("No coding agent installed on the PC", "")]);
    show(cols("440px 1fr", col(h("div", { className: "card" }, lab("Task for the agent"), task, h("div", { className: "row nowrap" }, agent, btn("Send", "main grow", async () => { if (!task.value.trim()) return toast("Describe the task first", "bad"); if (!agent.value) return toast("Install Claude Code or Codex on the PC first", "bad");
        if (!await holdOk(`Send this task to ${agent.selectedOptions[0].text} in ${repo}?\n\nIt has full access to this repo: it can edit files, run commands, commit and push.`)) return;
        await api(`/api/code/repos/${esc(repo)}/agent`, { task: task.value, agent: agent.value }); task.value = ""; toast("Sent. I'll show the result here.", "good"); load(); })),
        h("div", { className: "muted", textContent: "Full access to this repo, started only by you from here. Every task is logged on the PC." }), typeof wsBar === "function" ? wsBar("repo", repo) : null)), col(lab("What the agent did"), runs)));
  }
  await load(); every(3000, load);
};

/* The app starts at the end of hub-x.js, the last script on the page. */
