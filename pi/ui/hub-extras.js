/* Pi Hub - extras: four apps in the Apps drawer.
   AI usage: every AI the hub can use and what it has used. Repo library: a growing Word doc of GitHub repos.
   Goals: a research goal broken into questions your AI team answers one at a time (you press Run on each).
   Competitions: real programs matched to your projects by the words in your notes.
   Loaded after hub-work.js. */

/* =====================================================  AI USAGE  ===================================================== */
function openUsage() {
  openSheet("usage", "AI usage", async (body) => {
    fill(body, h("div", { className: "skel" }), h("div", { className: "skel" }));
    const [d, spend] = await Promise.all([api("/api/ai-usage"), api("/api/office/spend-watch").catch(() => null)]);
    const card = (b) => { const out = b.limit_at, note = h("input", { className: "field", placeholder: "Your plan and when it resets, e.g. Pro, resets every 5 hours", value: d.plans[b.id] || "", autocomplete: "off" });
      note.onchange = () => api("/api/ai-usage/plan", { id: b.id, note: note.value }).then(() => toast("Saved", "good"));
      return h("div", { className: "card" + (out ? " accent" : "") }, h("div", { className: "row nowrap" }, h("h2", { className: "grow", textContent: b.name }), tag(out ? "Out for now" : b.last_problem ? "Had a problem" : "Ready", out ? "bad" : b.last_problem ? "acc" : "ok")),
        h("div", { className: "nums tiles" }, [["Today", b.today], ["Last 7 days", b.week], ["Last used", b.last ? ago(b.last) : "not yet"]].map(([k, v]) => h("div", {}, h("span", { className: "k", textContent: k }), h("b", { textContent: String(v) })))),
        out ? h("div", { textContent: b.limit_says }) : b.last_problem ? h("div", { className: "muted", textContent: b.last_problem }) : null, note); };
    const money = spend && typeof spend === "object" ? Object.entries(spend).filter(([, v]) => typeof v === "number" || typeof v === "string").slice(0, 6) : [];
    fill(body, h("div", { className: "muted", textContent: "Subscriptions don't tell the hub how much is left, so this counts what the hub itself asked each one, and flags one the moment it says it's out. Type your plan under each so it's all in one place." }),
      d.pc ? (d.brains.length ? h("div", { className: "grid two" }, d.brains.map(card)) : empty("No AI apps found on the PC", "Install and sign in to Claude, ChatGPT (codex) or Gemini on the PC and they show here."))
        : empty("Your PC is off", "The subscription AIs run on the PC, so their numbers show when it's on."),
      h("div", { className: "grid two" },
        h("div", { className: "card" }, lab("Chat tabs the hub can relay to"), d.chats.length ? h("div", { className: "row" }, d.chats.map((c) => tag(c))) : h("div", { className: "muted", textContent: "None are registered right now. Open one in Chrome and register it from the extension." })),
        h("div", { className: "card" }, lab("On this Pi"), h("div", { textContent: `${d.jobs_today} background job${d.jobs_today === 1 ? "" : "s"} in the last day (briefs, notebooks).` }), h("div", { className: "muted small", textContent: "The Pi's own model is free and has no limit." })),
        money.length ? h("div", { className: "card" }, lab("Kind Koalas office AI"), money.map(([k, v]) => h("div", { className: "row nowrap" }, h("span", { className: "grow muted", textContent: k.replace(/_/g, " ") }), h("b", { textContent: typeof v === "number" && /usd|cost|spend|budget/i.test(k) ? "$" + v.toFixed(2) : String(v) })))) : null));
  }, { full: true });
}

/* =====================================================  REPO LIBRARY  ===================================================== */
function openRepoLibrary() {
  openSheet("repolib", "Repo library", async (body, tools) => {
    const box = h("input", { className: "field grow", placeholder: "Paste a GitHub link, or type owner/name", autocomplete: "off" }), list = h("div", { className: "col" });
    const show = (d) => fill(list, d.repos.length ? d.repos.map((r) => { const why = h("input", { className: "field", placeholder: "What would you use it for?", value: r.why, autocomplete: "off" });
        why.onchange = () => api(`/api/repos/${r.id}/note`, { why: why.value }).then(() => toast("Saved to the doc", "good"));
        return h("div", { className: "card flat" }, h("div", { className: "row nowrap" }, h("h2", { className: "grow", textContent: r.full_name }), r.language ? tag(r.language) : null, r.stars ? tag(r.stars.toLocaleString() + " stars", "acc") : null),
          r.about ? h("div", { textContent: r.about }) : h("div", { className: "muted", textContent: "No description yet. It fills in when the PC is on." }), why,
          r.ideas ? h("div", { className: "card pre ideas", textContent: r.ideas }) : null,
          h("div", { className: "row" }, btn(r.ideas ? "New ideas" : "Ideas to try", "sm", async () => { toast("Asking your AI. This takes a minute.", ""); show(await api(`/api/repos/${r.id}/ideas`, {})); }),
            btn("Remove", "sm", async (b) => { if (b.dataset.sure) show(await api(`/api/repos/${r.id}/delete`, {})); else { b.dataset.sure = 1; b.textContent = "Tap again to remove"; } }), h("span", { className: "muted addr", textContent: r.url }))); })
      : empty("No repos yet", "Paste a GitHub link above. Each one goes into a Word doc the hub keeps for you."));
    const add = btn("Add to my doc", "main", async () => { if (!box.value.trim()) return toast("Paste a repo first", "bad"); const d = await api("/api/repos", { repo: box.value.trim() }); box.value = ""; toast("Added", "good"); show(d); });
    box.onkeydown = (e) => { if (e.key === "Enter") add.click(); };
    tools.append(h("a", { className: "btn sm", href: "/api/repos/doc", textContent: "Get the Word doc", download: "Repo library.docx" }));
    const d = await api("/api/repos");
    fill(body, h("div", { className: "row nowrap" }, box, add), h("div", { className: "muted small", textContent: "The doc is also kept on this Pi at " + d.doc + ". Ideas come from your AI reading the repo's own description: treat them as suggestions." }), scroll(list));
    show(d);
  }, { full: true });
}

/* =====================================================  GOALS  ===================================================== */
function openGoals(project) {
  openSheet("goals", "Goals", async (body) => {
    const projects = (await api("/api/project-cards?kind=research")).projects.map((p) => p.name);
    if (!projects.length) return fill(body, empty("No research projects yet", "Start a project in Research, then give it a goal here."));
    const pick = h("select", { className: "field" }, projects.map((p) => new Option(p, p))); if (project && projects.includes(project)) pick.value = project;
    const goal = h("input", { className: "field", placeholder: "The goal, e.g. Decide whether dose conditioning is worth keeping", autocomplete: "off" });
    const steps = h("textarea", { className: "field", placeholder: "The questions to answer, one per line, in order. Or press Plan it for me.", style: "min-height:150px" });
    const list = h("div", { className: "col" });
    const stateTag = { done: ["Answered", "ok"], running: ["Team is working", "acc"], waiting: ["Needs your OK", "acc"], failed: ["Hit a problem", "bad"], started: ["Started", ""], todo: ["Not started", ""] };
    const run = (g, s) => { draft.project = g.project; draft.question = s.q; draft.picked = false; closeSheet(); go("research", g.project, "ask"); };
    const show = (rows) => fill(list, rows.length ? rows.map((g) => h("div", { className: "card" }, h("div", { className: "row nowrap" }, h("h2", { className: "grow", textContent: g.goal }), tag(g.project, "acc"), g.done ? tag("Done", "ok") : null),
        g.steps.map((s, i) => h("div", { className: "goalstep" + (i === g.next ? " next" : "") }, h("b", { textContent: String(i + 1) }), h("span", { className: "grow", textContent: s.q }), tag(...stateTag[s.state]),
          s.flow ? btn("Open", "sm", async () => { closeSheet(); go("research", g.project, "ask", s.flow); }) : i === g.next ? btn("Run this step", "main sm", async () => run(g, s)) : null)),
        g.steps.length ? null : h("div", { className: "muted", textContent: "No steps yet." }),
        h("div", { className: "row" }, btn(g.done ? "Close it" : "Drop this goal", "sm", async (b) => { if (b.dataset.sure || g.done) { await api(`/api/goals/${g.id}/done`, {}); load(); } else { b.dataset.sure = 1; b.textContent = "Tap again"; } }))))
      : empty("No goals yet", "Write a goal on the left. Each step becomes a question for your AI team; you press Run on each one, so nothing goes out by itself."));
    const load = async () => show((await api("/api/goals")).goals);
    const plan = btn("Plan it for me", "", async () => { if (!goal.value.trim()) return toast("Write the goal first", "bad"); toast("Asking your AI to plan it. This takes a minute.", "");
      steps.value = (await api("/api/goals/plan", { project: pick.value, goal: goal.value })).steps.map((s) => s.q).join("\n"); toast("Here's a plan. Edit it, then save.", "good"); });
    const save = btn("Save the goal", "main", async () => { await api("/api/goals", { project: pick.value, goal: goal.value, steps: steps.value.split("\n").map((q) => ({ q })) }); goal.value = steps.value = ""; toast("Saved", "good"); load(); });
    fill(body, cols("420px 1fr", col(h("div", { className: "card col" }, lab("A new goal"), pick, goal, steps, h("div", { className: "row" }, plan, save))), col(scroll(list))));
    load();
  }, { full: true });
}

/* =====================================================  COMPETITIONS  ===================================================== */
function openCompetitions() {
  openSheet("comps", "Competitions", async (body) => {
    const list = h("div", { className: "col" });
    const show = (rows) => { const mine = rows.filter((c) => c.tracked), rest = rows.filter((c) => !c.tracked);
      const card = (c) => h("div", { className: "card" + (c.tracked ? " accent" : "") }, h("div", { className: "row nowrap" }, h("h2", { className: "grow", textContent: c.name }), c.tracked ? tag("Tracking", "ok") : null),
        h("div", { className: "muted", textContent: c.who }), h("div", { textContent: c.wants }),
        c.fits.length ? h("div", { className: "row" }, h("span", { className: "muted", textContent: "Could fit:" }), c.fits.map((f) => h("button", { type: "button", className: "tag pickq", title: "Your notes mention " + f.because, textContent: f.project, onclick: () => { closeSheet(); go("research", f.project); } })))
          : h("div", { className: "muted small", textContent: "None of your projects' notes point at this one yet." }),
        h("div", { className: "row" }, btn(c.tracked ? "Stop tracking" : "Track it", c.tracked ? "sm" : "main sm", async () => show((await api("/api/competitions/track", { key: c.key, on: !c.tracked, project: (c.fits[0] || {}).project || "" })).competitions)),
          h("span", { className: "muted addr", textContent: c.url })));
      fill(list, h("div", { className: "muted", textContent: "No dates are shown because they change every year. Check the official page, then add the real deadline to the project in School or Research." }), mine.map(card), rest.map(card)); };
    fill(body, scroll(list));
    show((await api("/api/competitions")).competitions);
  }, { full: true });
}

APPS.push(["usage", "AI usage", "Every AI you use and what the hub has asked of it", "#22d3ee", '<path d="M4 19V9m5 10V5m5 14v-7m5 7V8"/>', () => openUsage()],
  ["repolib", "Repo library", "A growing Word doc of GitHub repos and what to build with them", "#a3e635", '<path d="M6 4h10l3 3v13H6zM9 9h6M9 13h6M9 17h4"/>', () => openRepoLibrary()],
  ["goals", "Goals", "A research goal, broken into questions your AI team answers", "#f472b6", '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/><path d="M12 4V2m8 10h2"/>', () => openGoals()],
  ["comps", "Competitions", "Programs your research could enter, matched to your projects", "#fbbf24", '<path d="M8 4h8v5a4 4 0 0 1-8 0zM6 5H4v2a3 3 0 0 0 3 3m11-5h2v2a3 3 0 0 1-3 3M12 13v4m-3 3h6"/>', () => openCompetitions()]);

/* put them in the Apps drawer's groups (that file loads after this one) */
document.addEventListener("DOMContentLoaded", () => { try { const g = APP_GROUPS.find((x) => x.name === "Projects") || APP_GROUPS[0]; for (const id of ["goals", "comps", "repolib", "usage"]) if (!g.ids.includes(id)) g.ids.push(id); } catch (e) { /* no groups: the drawer lists every app anyway */ } });
