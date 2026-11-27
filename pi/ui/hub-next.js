/* Pi Hub - what next: the hub asks you things by itself. A new question drops down from the island with its answer
   buttons; the island keeps it until you answer. The "What next" sheet lists every open question and every feature
   from your spec with where it stands. Also here: your activities list, and School's sections (High school,
   Wake Tech, Science Olympiad team, Learning and college). The questions come from pi/nextup.py: plain rules over
   what is saved on this Pi, no AI. Loaded after hub-island.js. */
const nextUp = { asks: [], features: [], sections: {}, names: [], seen: new Set(store.get("nextSeen", [])), popKey: "", popTimer: 0 };
const nextPop = h("div", { id: "nextPop", hidden: true });
$("top").append(nextPop);

async function readNext(quiet) {
  let d; try { d = await api("/api/next"); } catch (e) { return; }
  Object.assign(nextUp, { asks: d.asks || [], features: d.features || [], sections: d.sections || {}, names: d.section_names || [] });
  const top = nextUp.asks[0];
  islandShow("ask", top ? { kind: "ask", text: top.q.length > 44 ? top.q.slice(0, 43).trimEnd() + "…" : top.q, sub: nextUp.asks.length > 1 ? `and ${nextUp.asks.length - 1} more question${nextUp.asks.length > 2 ? "s" : ""}` : top.why, run: () => openNext() } : null);
  if (top && !quiet && !nextUp.seen.has(top.key) && !sheetName && !document.activeElement.matches("input, textarea, select")) popAsk(top);     // a new question: ask it out loud, once
}

function hidePop() { nextPop.hidden = true; clearTimeout(nextUp.popTimer); nextUp.popKey = ""; }
function popAsk(a) {
  nextUp.seen.add(a.key); store.set("nextSeen", [...nextUp.seen].slice(-200));
  nextUp.popKey = a.key; nextPop.hidden = false;
  fill(nextPop, askCard(a, hidePop));
  clearTimeout(nextUp.popTimer); nextUp.popTimer = setTimeout(hidePop, 14000);
  nextPop.onpointerdown = () => clearTimeout(nextUp.popTimer);                 // you touched it: it stays until you answer or tap away
}
document.addEventListener("pointerdown", (e) => { if (!nextPop.hidden && !e.target.closest("#nextPop")) hidePop(); });

/* one question with its answer buttons */
function askCard(a, after) {
  const card = h("div", { className: "card askcard" }), row = h("div", { className: "row" });
  const done = async (said) => { if (said) toast(said, "good", 6000); if (after) after(); await readNext(true); if (sheetName === "next") openNext(); };
  const send = (answer, value) => api("/api/next/answer", { key: a.key, answer, value }).then((r) => done(r.said));
  const buttons = () => fill(row, a.options.map((o) => btn(o.label, o.main ? "main sm" : "sm", async () => {
    const act = o.act || {};
    if (act.go) { if (after) after(); closeSheet(); return go(...act.go); }
    if (act.ask) { if (after) after(); closeSheet(); draft.project = act.ask[0]; draft.question = act.ask[1]; draft.picked = false; return go("research", act.ask[0], "ask"); }
    if (act.open) { if (after) after(); return act.open === "grade" ? (api("/api/school/grades/seen", {}).catch(() => null), openGrade(act.cls)) : act.open === "activities" ? openActivities() : act.open === "sections" ? openSections() : openLogins(); }
    if (act.post) { const r = await api(act.post, act.body || {}); await send("done"); return toast(act.said || (r && r.said) || "Done", "good"); }
    if (act.input) { const box = h("input", { className: "field grow", placeholder: act.input, autocomplete: "off" });
      const save = btn("Save", "main sm", async () => { if (!box.value.trim()) return toast("Type it first", "bad"); await send("text", box.value.trim()); });
      box.onkeydown = (e) => { if (e.key === "Enter") save.click(); };
      fill(row, box, save, btn("Back", "sm", async () => buttons())); row.classList.add("nowrap"); return box.focus(); }
    return send(act.answer, act.value);
  })));
  buttons();
  fill(card, h("span", { className: "k", textContent: { school: "School", research: "Research", office: "Office", coding: "Projects", home: "Pi Hub" }[a.realm] || "Pi Hub" }), h("h2", { textContent: a.q }), a.why ? h("div", { className: "muted", textContent: a.why }) : null, row);
  return card;
}

function openNext(tab) {
  hidePop();
  openSheet("next", "What next", async (body) => {
    await readNext(true);
    let page = tab || "asks";
    const box = h("div", { className: "col nextbox" });
    const paint = () => {
      if (page === "asks") return fill(box, nextUp.asks.length ? nextUp.asks.map((a) => askCard(a)) : empty("No questions right now", "When the hub needs something from you, or sees something worth doing, it asks here and on the island."));
      const groups = new Map(); for (const f of nextUp.features) (groups.get(f.section) || groups.set(f.section, []).get(f.section)).push(f);
      const words = { works: ["Works now", "ok"], needs: ["Needs you", "acc"], later: ["Not built yet", ""] };
      const n = (s) => nextUp.features.filter((f) => f.state === s).length;
      fill(box, h("div", { className: "muted", textContent: `${n("works")} work now, ${n("needs")} are waiting on you, ${n("later")} aren't built yet.` }),
        [...groups].map(([name, list]) => h("div", { className: "card" }, lab(name), list.map((f) => h("div", { className: "featline" }, tag(...words[f.state]), h("span", {}, h("b", { textContent: f.name }), f.note ? h("small", { textContent: f.note }) : null))))));
    };
    fill(body, seg([["asks", `Questions (${nextUp.asks.length})`], ["all", "Everything in your spec"]], page, (p) => { page = p; paint(); }), box);
    paint();
  }, { full: true });
}

/* =====================================================  ACTIVITIES  ===================================================== */
function openActivities() {
  openSheet("activities", "Activities", async (body) => {
    const list = h("div", { className: "col" }), form = h("div", { className: "card col" });
    const f = {}; const inp = (k, ph, type) => (f[k] = h(type === "area" ? "textarea" : "input", { className: "field", placeholder: ph, autocomplete: "off", ...(type === "num" ? { inputMode: "decimal" } : {}) }));
    let editing = null;
    const edit = (a) => { editing = a ? a.id : null; for (const k of Object.keys(f)) f[k].value = a ? (a[k] || "") : ""; saveB.textContent = a ? "Save changes" : "Add it"; f.name.focus(); };
    const saveB = btn("Add it", "main", async () => { const d = await api("/api/activities", { id: editing, ...Object.fromEntries(Object.entries(f).map(([k, el]) => [k, el.value])) }); toast("Saved", "good"); edit(null); show(d.activities); readNext(true); });
    const show = (rows) => { const total = rows.reduce((n, a) => n + a.total_hours, 0);
      fill(list, rows.length ? [h("div", { className: "muted", textContent: `${rows.length} activit${rows.length === 1 ? "y" : "ies"}, about ${total} hours in all.` }), rows.map((a) => h("div", { className: "card flat" },
          h("div", { className: "row nowrap" }, h("h2", { className: "grow", textContent: a.name }), a.total_hours ? tag(`${a.total_hours} h`, "acc") : null),
          h("div", { className: "muted", textContent: [a.role, a.org, [a.started, a.ended || (a.started ? "now" : "")].filter(Boolean).join(" to "), a.hours_week ? `${a.hours_week} h a week, ${a.weeks_year} weeks a year` : ""].filter(Boolean).join(" · ") }),
          a.stats ? h("div", { textContent: a.stats }) : null, a.framing ? h("div", { className: "muted", textContent: `In 150 characters (${a.framing.length}): ${a.framing}` }) : null, a.proof ? h("div", { className: "muted small", textContent: "Proof: " + a.proof }) : null,
          h("div", { className: "row" }, btn("Edit", "sm", async () => edit(a)), btn("Remove", "sm", async (b) => { if (b.dataset.sure) { show((await api(`/api/activities/${a.id}/delete`, {})).activities); readNext(true); } else { b.dataset.sure = 1; b.textContent = "Tap again to remove"; } }))))]
        : empty("No activities yet", "Add each club, team, project or job with its hours and numbers. Applications ask for exactly this.")); };
    fill(form, lab("Add an activity"), inp("name", "What is it? e.g. Kind Koalas Apex"), h("div", { className: "row nowrap" }, inp("role", "Your role"), inp("org", "Where or with whom")),
      h("div", { className: "row nowrap" }, inp("started", "Started (year)"), inp("ended", "Ended (blank = still going)")), h("div", { className: "row nowrap" }, inp("hours_week", "Hours a week", "num"), inp("weeks_year", "Weeks a year", "num")),
      inp("stats", "The numbers: people reached, money raised, placements, things built", "area"), inp("framing", "How you'd say it in 150 characters", "area"), inp("proof", "Proof: links, certificates, who can confirm it", "area"), saveB);
    fill(body, cols("430px 1fr", col(form), col(scroll(list))));
    show((await api("/api/activities")).activities);
  }, { full: true });
}

/* =====================================================  SCHOOL SECTIONS  ===================================================== */
function openSections() {
  openSheet("sections", "Sort your classes", async (body) => {
    const [d, n] = await Promise.all([api("/api/project-cards?kind=school"), api("/api/next")]); nextUp.sections = n.sections || {}; nextUp.names = n.section_names || [];
    fill(body, h("div", { className: "muted", textContent: "Pick where each class belongs. School then shows them in groups." }),
      d.projects.length ? d.projects.map((p) => h("div", { className: "card flat sectline" }, h("b", { textContent: p.name }),
        seg(nextUp.names.map((s) => [s, s]), nextUp.sections[p.name] || "High school", async (s) => { nextUp.sections = (await api("/api/next/section", { cls: p.name, section: s })).sections; }))) : empty("No classes yet", "Add a class first."),
      h("div", { className: "row" }, btn("Done", "main", async () => { await api("/api/next/answer", { key: "sections", answer: "done" }).catch(() => null); closeSheet(); readNext(true); render(); })));
  }, { full: true });
}

/* inside a class: what it still needs from you, each with a box right here (no trip to the Connectors page) */
async function classNeeds(cls, live) {
  let needs; try { needs = (await api("/api/class-needs?project=" + esc(cls))).needs; } catch (e) { return; }
  const bar = h("div", { className: "card needbar" });
  let open = null;
  const paint = () => {
    const missing = needs.filter((n) => !n.have), slot = needs.find((n) => n.key === open);
    const chips = h("div", { className: "row" }, h("b", { textContent: missing.length ? `${cls} still needs:` : `${cls} has everything it asked for.` }),
      needs.map((n) => h("button", { type: "button", className: "tag pickq" + (n.have ? " have" : "") + (n.key === open ? " on" : ""), textContent: (n.have ? "✓ " : "+ ") + n.label, onclick: () => { open = open === n.key ? null : n.key; paint(); } })));
    if (!slot) return fill(bar, chips);
    const box = h(slot.kind === "link" ? "input" : "textarea", { className: "field grow", placeholder: slot.kind === "link" ? "Paste the link" : slot.kind === "either" ? "Paste the text, or a link to it" : "Type it here", autocomplete: "off", value: slot.kind === "link" ? slot.value : "" });
    const save = btn(slot.have ? "Replace it" : "Give it to " + cls, "main", async () => { if (!box.value.trim()) return toast("Type or paste it first", "bad");
      const d = await api("/api/class-needs", { project: cls, slot: slot.key, value: box.value.trim() }); needs = d.needs; open = (needs.find((n) => !n.have) || {}).key || null; toast(d.said, "good"); paint(); readNext(true); });
    if (slot.kind === "link") box.onkeydown = (e) => { if (e.key === "Enter") save.click(); };
    fill(bar, chips, h("div", { className: "muted", textContent: slot.why + (slot.have && slot.value ? " Saved now: " + slot.value.slice(0, 90) : "") }), h("div", { className: "row nowrap needrow" }, box, save));
    box.focus({ preventScroll: true });
  };
  const place = () => { if (!live() || bar.isConnected) return; const view = $("view"); if (!view.children.length) return; view.prepend(bar); open = null; paint(); };
  [0, 300, 1200].forEach((ms) => setTimeout(place, ms));
}

/* the School front page: section chips over the classes, plus Activities and What next */
const schoolBeforeNext = VIEWS.school;
VIEWS.school = async (r, show) => {
  const live = here();
  const out = schoolBeforeNext(r, show);
  if (r[1] === "School pages") return out;
  if (r[1]) { classNeeds(r[1], live); return out; }
  let pick = store.get("schoolSection", "All");
  const bar = h("div", { className: "row sectbar" });
  const apply = () => { for (const card of $("view").querySelectorAll(".card.pick:not(.new)")) { const name = card.querySelector("h2")?.textContent; if (!name || card.closest("#sheet")) continue;
      card.style.display = pick === "All" || (nextUp.sections[name] || "High school") === pick ? "" : "none"; } };
  const paint = () => { fill(bar, ["All", ...nextUp.names].map((s) => h("button", { type: "button", className: "tag pickq" + (s === pick ? " on" : ""), textContent: s, onclick: () => { pick = s; store.set("schoolSection", s); paint(); } })),
      h("span", { className: "grow" }), btn("Activities", "sm", async () => openActivities()), btn(nextUp.asks.length ? `What next (${nextUp.asks.length})` : "What next", "sm", async () => openNext())); apply(); };
  const place = () => { if (!live()) return; const head = [...$("view").querySelectorAll("h1")].find((x) => x.textContent.startsWith("Classes")); if (!head) return; if (!bar.isConnected) head.after(bar); paint(); };
  readNext(true).then(place);
  [300, 1200, 2500].forEach((ms) => setTimeout(place, ms));
  return out;
};

readNext(); setInterval(readNext, 60000);
window.addEventListener("hashchange", () => setTimeout(readNext, 900));
if (route[0] === "school") render();          // the app drew its first screen before this file loaded
