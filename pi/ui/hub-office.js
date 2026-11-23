/* Pi Hub - Kind Koalas HQ: the nonprofit office on the PC, on the touchscreen.
   HQ (what needs you, outreach, team, impact), Today, Team, Grants and Volunteers. Coco, Inbox and Tasks stay in hub-realms.js.
   Everything goes through /api/office/..., which allows only a fixed list of office routes. Nothing here sends anything by itself. */

const off = (path, body) => api("/api/office/" + path, body);
const hq = { need: 0 };
const officeBadge = () => hq.need || 0;
const officeTabs = () => [["hq", "HQ", officeBadge()], ["coco", "Coco"], ["today", "Today"], ["team", "Team"], ["outreach", "Outreach"], ["work", "Work"], ["grants", "Grants"], ["people", "People"], ["health", "Health"], ["full", "Full"], ["inbox", "Inbox", status.inbox_new || 0], ["tasks", "Tasks"]];
const nice = (n) => { const t = String(n || "").replace(/^Agent\s+/, ""); return t === t.toUpperCase() && t.length > 3 ? t.toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase()) : t; };
const initials = (name) => String(name || "?").split(/\s+/).map((w) => w[0]).join("").slice(0, 2).toUpperCase();
const agentFace = (a, size = 46) => h("span", { className: "aface", style: `--ac:${(a && a.color) || "#f5b13a"};width:${size}px;height:${size}px;font-size:${Math.round(size * .38)}px`, textContent: initials(nice(a && a.name)) });
const agentsById = {};
async function loadAgents() { if (!Object.keys(agentsById).length) for (const a of await off("agents")) agentsById[a.id] = { ...a, name: nice(a.name) }; return agentsById; }
const ago2 = (iso) => iso ? ago(Date.parse(iso) / 1000) : "";

function officeSetup(e) {
  const owner = e.message === "NOT_OWNER", none = e.message === "NO_TOKEN";
  if (!owner && !none) return pcOff(e);
  return h("div", { className: "card accent setup" }, h("h2", { textContent: owner ? "Coco can chat, but HQ needs the office key" : "Connect the office" }),
    h("div", { className: "muted", textContent: owner ? "The key saved on this Pi only opens the Coco chat. HQ shows your approvals, grants and volunteers, so it needs the office's main key." : "HQ talks to the Kind Koalas office on your PC. It needs the office's main key once." }),
    h("ol", { className: "steps" }, h("li", { textContent: "On the PC, open the file detceti\\kindkoala\\data\\office_token in Notepad and copy the one line in it." }),
      h("li", { textContent: "Here, open Connect, find Kind Koalas office (Coco) under Basics, paste it as the office token and save." }),
      h("li", { textContent: "Come back to HQ." })),
    h("div", { className: "row" }, btn("Open Connect", "main", async () => { location.href = "/connectors"; }), btn("Try again", "", async () => render())));
}

/* a progress ring */
function ring(label, done, goal, color, sub) {
  const pct = goal ? Math.min(1, done / goal) : 0, R = 44, C = 2 * Math.PI * R;
  return h("div", { className: "oring" }, h("div", { className: "rsvg", innerHTML: `<svg viewBox="0 0 110 110"><circle cx="55" cy="55" r="${R}" class="bg"/><circle cx="55" cy="55" r="${R}" class="fg" style="stroke:${color};stroke-dasharray:${C};stroke-dashoffset:${C * (1 - pct)}"/></svg>` },
    h("b", { textContent: Math.round(pct * 100) + "%" })), h("div", { className: "rl" }, h("div", { className: "big" }, String(done), h("small", { textContent: "/" + goal })), h("span", { className: "k", textContent: label }), sub ? h("span", { className: "sub", textContent: sub }) : null));
}

const ICON = { Events: '<rect x="4" y="5" width="16" height="15" rx="3"/><path d="M4 10h16M9 3v4M15 3v4"/>', Volunteers: '<circle cx="9" cy="9" r="3"/><circle cx="17" cy="10" r="2.5"/><path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6M15 20c0-2 1-4 3-4s3 1.5 3 4"/>',
  Hours: '<circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/>', Supplies: '<path d="M4 8l8-4 8 4v8l-8 4-8-4zM4 8l8 4 8-4M12 12v8"/>' };
const impactTiles = (impact) => h("div", { className: "nums tiles" }, [["Events", impact.summary.events], ["Volunteers", impact.summary.volunteers], ["Hours", impact.summary.hours], ["Supplies", impact.summary.supplies]].map(([k, v]) =>
  h("div", {}, h("span", { className: "ic", innerHTML: `<svg viewBox="0 0 24 24">${ICON[k]}</svg>` }), h("span", { className: "k", textContent: k }), h("b", { textContent: Number(v).toLocaleString() }))));

const ICON2 = { "In the office": ICON.Volunteers, Working: '<path d="M13 3 5 14h6l-1 7 8-11h-6z"/>', Waiting: ICON.Hours, "Confirmed hours": ICON.Hours, Volunteers: ICON.Volunteers, "To confirm": '<circle cx="12" cy="12" r="9"/><path d="M8 12.5l3 3 5-6"/>' };
const tiles = (rows) => h("div", { className: "nums tiles" }, rows.map(([k, v]) => h("div", {}, ICON2[k] ? h("span", { className: "ic", innerHTML: `<svg viewBox="0 0 24 24">${ICON2[k]}</svg>` }) : null, h("span", { className: "k", textContent: k }), h("b", { textContent: typeof v === "number" ? v.toLocaleString() : String(v) }))));
const shimmer = (n, hgt) => Array.from({ length: n }, () => h("div", { className: "skel", style: `height:${hgt}px;flex:none` }));
const headRow = (title, chip) => h("div", { className: "row nowrap needhead" }, h("h1", { className: "sm grow", textContent: title }), chip);

/* one question from the team, answered with a tap */
function questionCard(q, reload) {
  const a = agentsById[q.agent] || { name: q.agent || "The team" };
  return h("div", { className: "card qcard" + (q.risk === "high" ? " warn" : "") },
    h("div", { className: "row nowrap" }, agentFace(a, 38), h("div", { className: "grow" }, h("b", { textContent: a.name }), h("div", { className: "muted small", textContent: `asked ${q.age_hours >= 24 ? Math.round(q.age_hours / 24) + " d" : Math.max(1, Math.round(q.age_hours)) + " h"} ago` })), q.risk ? tag(q.risk + " risk", q.risk === "high" ? "bad" : "") : null),
    h("div", { className: "qtext", textContent: q.title }), q.reason ? h("div", { className: "muted small", textContent: "Why it suggests that: " + q.reason } ) : null,
    h("div", { className: "opts" + ((q.options || []).some((o) => o.length > 60) ? " long" : "") }, (q.options || []).map((o) => { const b = btn(o, "opt" + (o === q.recommended ? " rec" : ""), async () => {
      await off("team/answer", { id: q.id, answer: o }); chime(); toast("Answered. The team picks it back up.", "good"); reload(); }); if (o === q.recommended) b.prepend(h("span", { className: "sugg", textContent: "Suggested" })); return b; })));
}

/* one action waiting for your OK: nothing goes out until you tap Approve */
function approvalCard(x, reload) {
  const c = x.content || {}, a = agentsById[c.agent] || { name: c.agent || x.requested_by };
  return h("div", { className: "card qcard warn" }, h("div", { className: "row nowrap" }, agentFace(a, 38), h("div", { className: "grow" }, h("b", { textContent: c.title || c.label || x.action }), h("div", { className: "muted small", textContent: `${a.name} wants to ${c.side_effect || x.action}` })), tag((x.risk || "check") + "", "bad")),
    c.description ? h("div", { className: "qtext small", textContent: c.description }) : null, c.warning ? h("div", { className: "warnline", textContent: c.warning }) : null,
    (x.recipients || []).length ? h("div", { className: "muted small", textContent: `Goes to ${x.recipients.length} recipient${x.recipients.length > 1 ? "s" : ""}` }) : null,
    h("div", { className: "row" }, btn("Approve", "main", async () => { await off(`approvals/${x.id}/decide`, { decision: "approved" }); toast("Approved", "good"); reload(); }),
      btn("Not this one", "", async () => { await off(`approvals/${x.id}/decide`, { decision: "rejected" }); toast("Turned down. Nothing was sent.", "good"); reload(); })));
}

/* ---------- more of the office: Outreach, Work and Health. All three only read. ---------- */
const isoAgo = (iso) => iso ? ago(Date.parse(iso) / 1000) : "";
const bar = (label, n, total, color) => h("div", { className: "obar" }, h("span", { textContent: label }), h("div", { className: "track" }, h("i", { style: `width:${total ? Math.max(2, Math.round(n / total * 100)) : 0}%;background:${color}` })), h("b", { textContent: String(n) }));
function openOfficeText(title, meta, text) { openSheet("officetext", title, (body) => fill(body, meta ? h("div", { className: "muted small", textContent: meta }) : null, h("div", { className: "card pre foundtext", textContent: text || "Nothing written here." }), text ? h("div", { className: "row" }, btn("Reading mode", "sm", async () => openReader([{ title, text }], 0))) : null)); }

async function officeOutreach(show, live) {
  const left = scroll(), right = h("div", { className: "col hqside", style: "gap:12px" });
  show(cols("1fr 400px", col(left), col(scroll(right))));
  fill(left, shimmer(5, 62)); fill(right, shimmer(2, 150));
  const [o, sent, held] = await Promise.all([off("outreach"), off("outreach/sent").catch(() => ({ emails: [] })), off("today/held-emails").catch(() => ({ items: [] }))]); if (!live()) return;
  const s = o.stats, by = s.by_status || {}, total = s.contacts || 0, replies = sent.emails.filter((e) => String(e.status).toLowerCase() === "replied").sort((a, b) => String(b.reply_at || "").localeCompare(String(a.reply_at || ""))), recent = [...sent.emails].sort((a, b) => String(b.at).localeCompare(String(a.at))).slice(0, 25);
  const mail = (e, showReply) => h("button", { type: "button", className: "line t3line", onclick: () => openOfficeText(e.org || e.email, [e.town, e.email, e.status, isoAgo(e.at)].filter(Boolean).join(" · "), (showReply ? `They wrote back${e.reply ? ` (the office filed it as: ${e.reply})` : ""}. Read their words in the full office or in Gmail.\n\n———\nWHAT WAS SENT\n` : "") + `${e.subject}\n\n${e.body || ""}`) },
    h("div", { className: "t" }, h("b", { textContent: e.org || e.email }), h("span", { textContent: [e.subject, isoAgo(showReply ? e.reply_at : e.at)].filter(Boolean).join(" · ") })), tag(showReply ? "Replied" : /bounc/i.test(e.status) ? "Bounced" : "Sent", showReply ? "ok" : /bounc/i.test(e.status) ? "bad" : ""));
  fill(left, headRow("Replies", h("span", { className: "countchip" + (replies.length ? "" : " calm"), textContent: `${replies.length} repl${replies.length === 1 ? "y" : "ies"}` })),
    replies.length ? replies.slice(0, 20).map((e) => mail(e, true)) : empty("No replies yet", "When a clinic or partner writes back, it shows here."),
    headRow("Just sent", h("span", { className: "countchip calm", textContent: `${s.sent_today} today` })), recent.map((e) => mail(e, false)));
  fill(right, h("div", { className: "card" }, lab("Last 7 days"), tiles([["Sent", s.sent_7d], ["Replies", s.replies_7d], ["Bounced", s.bounces_7d], ["Contacts", total]])),
    h("div", { className: "card" }, lab("Where every contact stands"), bar("Sent", by.Sent || 0, total, "#2f55b8"), bar("Replied", by.Replied || 0, total, "#1a7a46"), bar("Bounced", by.Bounced || 0, total, "#c2372b"), bar("Not contacted", by["Not Contacted"] || 0, total, "#8a93a8"), bar("Drafted", by.Drafted || 0, total, "#b8860b")),
    held.items.length ? h("div", { className: "card warn" }, lab("Held back"), h("div", { textContent: `${held.items.length} email${held.items.length > 1 ? "s are" : " is"} waiting for you before anything is sent.` }), h("div", { className: "row" }, btn("Review them in the full office", "sm", async () => go("office", "full")))) : null,
    h("div", { className: "card quiet" }, lab("Sending"), h("div", { className: "muted small", textContent: `${o.gmail_connected ? "Gmail is connected" : "Gmail is not connected"}. Up to ${o.config.daily_limit} a day. Nothing can be sent or released from this screen.` })));
}

async function officeWork(show, live) {
  const left = scroll(), right = scroll();
  show(cols("1fr 1fr", col(left), col(right)));
  fill(left, shimmer(4, 70)); fill(right, shimmer(5, 62));
  const [todo, outbox] = await Promise.all([off("todo"), off("outbox")]); if (!live()) return;
  const jobs = [...todo.items].sort((a, b) => String(b.created_at).localeCompare(String(a.created_at))), open = jobs.filter((j) => j.state !== "done").length;
  const things = outbox.filter((x) => x.type === "deliverable" || x.type === "artifact"), going = outbox.filter((x) => x.type === "outgoing");
  fill(left, headRow("Jobs you gave Coco", h("span", { className: "countchip" + (open ? "" : " calm"), textContent: open ? `${open} in progress` : "all done" })),
    jobs.length ? jobs.map((j) => h("div", { className: "line" + (j.state === "done" ? " done2" : "") }, h("div", { className: "t" }, h("b", { textContent: j.text }), h("span", { textContent: [j.who ? "with " + nice(j.who) : null, `${(j.tasks || []).length} task${(j.tasks || []).length === 1 ? "" : "s"}`, isoAgo(j.created_at)].filter(Boolean).join(" · ") })), tag(j.state === "done" ? "Done" : j.state, j.state === "done" ? "ok" : "acc")))
      : empty("No jobs yet", "Give the team a job from the HQ tab."));
  const KIND = { log: "Log", report: "Report", briefing: "Briefing", email: "Email", interview_brief: "Interview brief" };
  const row = (x) => h("button", { type: "button", className: "line t3line", onclick: async () => { try { const a = await off("artifacts/" + x.id); openOfficeText(a.title || x.title, [nice((agentsById[a.agent_id] || {}).name || a.agent_id), a.kind, isoAgo(a.created_at)].filter(Boolean).join(" · "), a.content); } catch (e) { fail(e); } } },
    agentFace(agentsById[x.agent] || { name: x.agent }, 30), h("div", { className: "t" }, h("b", { textContent: x.title }), h("span", { textContent: [(agentsById[x.agent] || {}).name || x.agent, isoAgo(x.at)].filter(Boolean).join(" · ") })), tag(KIND[x.kind] || x.kind, x.type === "outgoing" ? "acc" : ""));
  fill(right, going.length ? [headRow("Waiting to go out", h("span", { className: "countchip", textContent: `${going.length} proposed` })), going.map(row)] : null,
    headRow("What the team made", h("span", { className: "countchip calm", textContent: String(things.length) })), things.length ? things.slice(0, 40).map(row) : empty("Nothing yet", "Reports, briefings and logs from the agents land here."));
}

async function officeHealth(show, live) {
  const left = scroll(), right = h("div", { className: "col hqside", style: "gap:12px" });
  show(cols("1fr 400px", col(left), col(scroll(right))));
  fill(left, shimmer(4, 70)); fill(right, shimmer(3, 120));
  const [iss, pulse, jan, spend, today, asks, cal, pause, safe] = await Promise.all([off("issues"), off("pulse"), off("janitor").catch(() => null), off("spend-watch").catch(() => null), off("today").catch(() => ({})), off("asks").catch(() => ({ asks: [] })), off("calendar/entries").catch(() => ({ entries: [] })), off("pause"), off("safe-mode").catch(() => ({}))]);
  if (!live()) return;
  const open = iss.issues.filter((x) => x.status === "open"), waiting = asks.asks.filter((a) => a.state === "waiting_for_hari"), failed = pulse.failed || [], running = pulse.running || [];
  fill(left, waiting.length ? [headRow("The team is asking you for", h("span", { className: "countchip", textContent: String(waiting.length) })), waiting.map((a) => h("div", { className: "line" }, agentFace(agentsById[a.agent] || { name: a.name }, 30), h("div", { className: "t" }, h("b", { textContent: a.what }), h("span", { textContent: [nice(a.name), a.kind === "tool" ? "wants a tool" + (a.app ? ": " + a.app : "") : "needs information", a.why].filter(Boolean).join(" · ") })), tag("Answer on the PC", "acc")))] : null,
    headRow("Open issues", h("span", { className: "countchip" + (open.length ? "" : " calm"), textContent: open.length ? `${open.length} open` : "none" })),
    open.length ? open.map((x) => h("button", { type: "button", className: "line t3line", onclick: () => openOfficeText(x.title, [x.agent, `seen ${x.count} time${x.count === 1 ? "" : "s"}`, "last " + isoAgo(x.last_seen)].filter(Boolean).join(" · "), x.sample) }, h("div", { className: "days" }, String(x.count), h("small", { textContent: "TIMES" })), h("div", { className: "t" }, h("b", { textContent: x.title }), h("span", { textContent: [nice(x.agent), x.source, "last " + isoAgo(x.last_seen)].filter(Boolean).join(" · ") })), x.reopened ? tag("Came back", "bad") : null))
      : empty("No open issues", "The watchdog hasn't found anything wrong."),
    failed.length ? [headRow("Didn't finish", h("span", { className: "countchip", textContent: String(failed.length) })), failed.map((f) => h("div", { className: "line late" }, h("div", { className: "t" }, h("b", { textContent: f.title }), h("span", { textContent: [nice(f.who), f.reason].filter(Boolean).join(" · ") }))))] : null);
  const cost = spend ? spend.spend : null;
  fill(right, h("div", { className: "card" }, lab("Right now"), h("div", { className: "row" }, pause.paused ? tag("Paused", "bad") : tag("Running", "ok"), safe.on ? tag("Safe mode on", "bad") : tag("Safe mode off"), tag(`${running.length} working`), jan ? tag(`Janitor ${jan.status}`, jan.status === "connected" ? "ok" : "bad") : null)),
    h("div", { className: "card" }, lab("AI use"), tiles([["Calls today", (today.ai || {}).calls_today || 0], ["Spent today", "$" + (cost ? Number(cost.today.usd || 0).toFixed(2) : "0.00")], ["This week", "$" + (cost ? Number(cost.week.usd || 0).toFixed(2) : "0.00")]]),
      spend && spend.flags && spend.flags.length ? h("div", { className: "warnline", textContent: spend.flags.map((f) => f.message || f).join(" · ") }) : null),
    h("div", { className: "card" }, lab("Calendar"), cal.entries.length ? cal.entries.slice(0, 6).map((e) => h("div", { className: "line" }, h("div", { className: "t" }, h("b", { textContent: e.title }), h("span", { textContent: [e.starts_on, e.starts_at, e.status].filter(Boolean).join(" · ") })))) : h("div", { className: "muted", textContent: "Nothing on the office calendar." })));
}

const officeBefore = VIEWS.office;
VIEWS.office = async (r, show) => {
  const page = r[1] || "hq", live = here();
  if (page === "full") return fullOffice(show, live);
  if (!["hq", "today", "team", "grants", "people", "outreach", "work", "health"].includes(page)) return officeBefore(r, show);
  setTabs("Kind Koalas HQ", officeTabs(), page, ["office"]);
  try { await loadAgents(); } catch (e) { if (live()) show(officeSetup(e)); return; }
  if (!live()) return;

  if (page === "outreach" || page === "work" || page === "health") {
    try { await { outreach: officeOutreach, work: officeWork, health: officeHealth }[page](show, live); } catch (e) { if (live()) show(officeSetup(e)); }
    return;
  }

  if (page === "hq") {
    const need = scroll(), side = h("div", { className: "col hqside", style: "gap:12px" }), state = h("div", { className: "row tight hqstate" });
    const job = h("input", { className: "field grow", placeholder: "Give the team a job, e.g. find 5 dentists in Cary who do free cleanings", maxLength: 300, autocomplete: "off" });
    const give = btn("Give it to Coco", "main", async () => { const t = job.value.trim(); if (!t) return toast("Type the job first", "bad"); const res = await off("todo", { text: t }); job.value = ""; toast(`Filed${res && res.who ? " for " + res.who : ""}. Coco will report back.`, "good", 6000); });
    job.onkeydown = (e) => { if (e.key === "Enter") give.click(); };
    const count = h("span", { className: "countchip" });
    show(cols("1fr 400px", col(h("div", { className: "jobbar" }, job, give), h("div", { className: "row nowrap needhead" }, h("h1", { className: "sm grow", textContent: "Needs you" }), count), need), col(state, scroll(side))));
    const skel = (n, hgt) => Array.from({ length: n }, () => h("div", { className: "skel", style: `height:${hgt}px;flex:none` }));
    fill(need, skel(2, 170)); fill(side, skel(3, 140));                              // shimmer while the office answers
    const load = async () => {
      const [inbox, apr, prog, impact, ops, pause, safe] = await Promise.all([off("inbox"), off("approvals?status=pending").catch(() => []), off("outreach/progress"), off("impact").catch(() => null), off("ops").catch(() => ({})), off("pause"), off("safe-mode").catch(() => ({}))]);
      if (!live()) return;
      const pend = (apr || []).filter((x) => x.status === "pending");
      hq.need = inbox.cards.length + pend.length;
      count.textContent = hq.need ? `${hq.need} waiting` : "all clear"; count.classList.toggle("calm", !hq.need);
      setTabs("Kind Koalas HQ", officeTabs(), "hq", ["office"]);
      fill(state, pause.paused ? tag("Paused", "bad") : tag("Running", "ok"), safe.on ? tag("Safe mode", "bad") : null,
        btn(pause.paused ? "Resume the office" : "Pause the office", "sm" + (pause.paused ? " main" : ""), async (b) => {
          if (!pause.paused && !b.dataset.sure) { b.dataset.sure = "1"; b.textContent = "Tap again to pause everything"; return; }
          await off("pause", { on: !pause.paused, reason: pause.paused ? "" : "Paused from the Pi" }); toast(pause.paused ? "The office is running again" : "Paused. No agent starts new work.", "good"); load(); }));
      fill(need, pend.map((x) => approvalCard(x, load)), inbox.cards.filter((c) => c.kind === "question").map((q) => questionCard(q, load)),
        hq.need ? null : empty("Nothing needs you", "No questions from the team and nothing waiting for your OK."));
      const o = prog.outreach, c = prog.clinic, pace = prog.pace || {};
      const working = ops.working ? h("div", { className: "row nowrap" }, agentFace(agentsById[ops.working] || { name: ops.working }, 34), h("div", { className: "grow" }, h("b", { textContent: (agentsById[ops.working] || {}).name || ops.working }), h("div", { className: "muted small", textContent: ops.title || "working" }))) : h("div", { className: "muted", textContent: "Nobody is mid-task right now." });
      fill(side, h("div", { className: "card" }, lab("Outreach" + (pace.days_left == null ? "" : pace.days_left < 1 ? " · deadline today" : ` · ${Math.round(pace.days_left)} days left`)),
          h("div", { className: "rings" }, ring("Emails out", o.sent, o.goal, "#f5b13a", pace.outreach && pace.outreach.behind ? "Behind pace" : "On pace"), ring("Clinics", c.sent, c.goal, "#2ee6a0", pace.clinic && pace.clinic.behind ? "Behind pace" : "On pace")),
          prog.paused ? h("div", { className: "warnline", textContent: "Outreach is paused." }) : null),
        h("div", { className: "card" }, lab("Working now"), h("div", { className: "well" }, working)),
        impact ? h("div", { className: "card" }, lab(`Impact ${impact.year}`), impactTiles(impact)) : null);
    };
    try { await load(); } catch (e) { if (live()) show(officeSetup(e)); }
    return every(30000, () => load().catch(() => {}));
  }

  if (page === "today") {
    const list = scroll(), side = h("div", { className: "col", style: "gap:12px" });
    show(cols("1fr 330px", col(list), col(scroll(side))));
    fill(list, shimmer(5, 62)); fill(side, shimmer(2, 130));
    const KIND = { reply: "Reply", task: "Task", quality: "Check", question: "Question", watchdog: "Watchdog", proposal: "Proposal", news: "News", event: "Event", reentry: "Back to it", handoff: "Handoff", offline: "Offline", verify: "Verify", held: "Held mail" };
    const load = async () => {
      const t = await off("today"); if (!live()) return;
      const open = t.items.filter((x) => !x.done).sort((a, b) => (b.late - a.late) || ((b.urgency || 0) - (a.urgency || 0))), done = t.items.filter((x) => x.done).slice(0, 6);
      const line = (x) => h("div", { className: "line" + (x.late ? " late" : "") + (x.done ? " done" : "") },
        h("div", { className: "t" }, h("b", { textContent: x.title }), h("span", { textContent: [KIND[x.kind] || x.kind, x.why, x.day].filter(Boolean).join(" · ") })),
        h("button", { type: "button", className: "check" + (x.done ? " on" : ""), title: x.done ? "Not done after all" : "Done", textContent: x.done ? "✓" : "", onclick: async () => { try { await off("today/done", { key: x.key, done: !x.done }); if (!x.done) chime(); load(); } catch (e) { fail(e); } } }));
      const lateN = open.filter((x) => x.late).length;
      fill(list, headRow(t.greeting || "Today", h("span", { className: "countchip" + (open.length ? "" : " calm"), textContent: open.length ? `${open.length} left${lateN ? ` · ${lateN} late` : ""}` : "all done" })), open.length ? open.map(line) : empty("All done", "Nothing left on the office's list for today."), done.length ? lab("Done") : null, done.map(line));
      const team = t.team || {};
      fill(side, h("div", { className: "card" }, lab("The team"), tiles([["In the office", team.total || 0], ["Working", (team.working || []).length], ["Waiting", (team.waiting || []).length]])),
        t.spotlight ? h("div", { className: "card spot" }, lab("Spotlight"), h("div", { className: "row nowrap" }, agentFace(agentsById[t.spotlight.id] || t.spotlight, 46), h("div", {}, h("b", { textContent: t.spotlight.name }), h("div", { className: "muted small", textContent: t.spotlight.title }))), t.spotlight.catchphrase ? h("div", { className: "quote", textContent: `“${t.spotlight.catchphrase}”` }) : null) : null,
        t.latest_briefing ? h("div", { className: "card" }, lab("Latest briefing"), h("div", { className: "muted small pre", textContent: String(t.latest_briefing).slice(0, 600) }), btn("Read it all", "sm", async () => openReader([{ title: "Latest briefing", text: String(t.latest_briefing) }], 0))) : null,
        t.watchdog && t.watchdog.open ? h("div", { className: "card warn" }, lab("Watchdog"), h("div", { textContent: `${t.watchdog.open} open issue${t.watchdog.open > 1 ? "s" : ""}` })) : null);
    };
    try { await load(); } catch (e) { if (live()) show(officeSetup(e)); }
    return;
  }

  if (page === "team") {
    const grid = h("div", { className: "agrid" }), feed = scroll();
    const busyChip = h("span", { className: "countchip calm", textContent: "…" });
    show(cols("1fr 360px", col(scroll(grid)), col(headRow("What just happened", busyChip), feed)));
    fill(grid, shimmer(8, 128)); fill(feed, shimmer(4, 58));
    const [ops, act, pulse] = await Promise.all([off("ops").catch(() => ({})), off("activity").catch(() => ({ events: [] })), off("pulse").catch(() => ({ running: [], failed: [] }))]); if (!live()) return;
    const busy = new Set([ops.working, ...(pulse.running || []).map((x) => x.who)].filter(Boolean));
    busyChip.textContent = busy.size ? `${busy.size} working` : "all free"; busyChip.classList.toggle("calm", !busy.size);
    fill(grid, Object.values(agentsById).map((a, i) => h("button", { type: "button", className: "agent" + (busy.has(a.id) ? " busy" : ""), style: `--ac:${a.color || "#f5b13a"};--i:${i}`, onclick: () => openAgent(a, busy.has(a.id)) },
      agentFace(a, 52), h("b", { textContent: a.name }), h("span", { textContent: a.role }), busy.has(a.id) ? h("i", { textContent: "Working" }) : null)));
    fill(feed, act.events.length ? act.events.map((e) => h("div", { className: "line" }, agentFace(agentsById[e.agent_id] || { name: e.actor }, 30), h("div", { className: "t" }, h("b", { textContent: e.task_title || e.type.replace(/[._]/g, " ") }), h("span", { textContent: [(agentsById[e.agent_id] || {}).name || e.actor, e.type.replace(/[._]/g, " "), ago2(e.ts)].filter(Boolean).join(" · ") }))))
      : empty("Quiet", "Nothing has happened in the office lately."));
    return;
  }

  if (page === "grants") {
    const list = scroll(), filt = { v: store.get("grantFilter", "open") };
    const grantChip = h("span", { className: "countchip calm" });
    show(h("div", { className: "row" }, seg([["open", "Still open"], ["interested", "Interested"], ["applied", "Applied"], ["all", "All"]], filt.v, (v) => { filt.v = v; store.set("grantFilter", v); paint(); }), h("span", { className: "grow" }), grantChip), list);
    fill(list, h("div", { className: "grid two" }, shimmer(4, 190)));
    let all = [], statuses = [];
    const paint = () => {
      const now = Date.now() / 1000, rows = all.filter((g) => filt.v === "all" || (filt.v === "open" ? g.status !== "not a fit" && g.status !== "applied" : g.status === filt.v))
        .sort((a, b) => (Date.parse(a.deadline_date || "2999") || 9e15) - (Date.parse(b.deadline_date || "2999") || 9e15));
      const soon = rows.filter((g) => { const dd = (Date.parse(g.deadline_date || "") / 1000 - now) / 86400; return dd >= 0 && dd <= 14; }).length;
      grantChip.textContent = `${rows.length} grant${rows.length === 1 ? "" : "s"}${soon ? ` · ${soon} due in 2 weeks` : ""}`; grantChip.classList.toggle("calm", !soon);
      fill(list, rows.length ? h("div", { className: "grid two" }, rows.map((g) => { const dl = Date.parse(g.deadline_date || "") / 1000, days = dl ? Math.ceil((dl - now) / 86400) : null;
        return h("div", { className: "card grant" + (days != null && days < 0 ? " done" : "") }, h("div", { className: "row nowrap" }, h("h2", { className: "grow", textContent: g.name })), g.amount ? h("div", { className: "amount", textContent: g.amount }) : null,
          h("div", { className: "muted small", textContent: [g.funder, g.deadline ? "Deadline " + g.deadline : null].filter(Boolean).join(" · ") }),
          days != null ? h("div", { className: "due " + (days < 0 ? "gone" : days <= 14 ? "soon" : ""), textContent: days < 0 ? "Deadline passed" : days === 0 ? "Due today" : `${days} days left` }) : null,
          g.fit ? h("div", { className: "small", textContent: "Fit: " + g.fit }) : null, g.eligibility ? h("div", { className: "muted small clamp", textContent: g.eligibility }) : null,
          h("div", { className: "row tight" }, statuses.map((s) => h("button", { type: "button", className: "tag pickq" + (g.status === s ? " on" : ""), textContent: s[0].toUpperCase() + s.slice(1),
            onclick: async () => { try { await off("grants/status", { id: g.id, status: s }); g.status = s; paint(); toast("Saved", "good"); } catch (e) { fail(e); } } })))); }))
        : empty("No grants here", "The research agents add grants they find to this list."));
    };
    try { const d = await off("grants"); if (!live()) return; all = d.grants; statuses = d.statuses; paint(); } catch (e) { if (live()) show(officeSetup(e)); }
    return;
  }

  /* Volunteers */
  const left = scroll(), right = h("div", { className: "col", style: "gap:12px" });
  show(cols("1fr 380px", col(left), col(scroll(right))));
  const load = async () => {
    const [hrs, impact] = await Promise.all([off("hours"), off("impact").catch(() => null)]); if (!live()) return;
    const names = Object.fromEntries(hrs.members.map((m) => [m.id, m.name])), waiting = hrs.entries.filter((e) => !e.advisor_confirmed);
    fill(left, headRow("Hours to confirm", h("span", { className: "countchip" + (waiting.length ? "" : " calm"), textContent: waiting.length ? `${waiting.length} waiting` : "all confirmed" })), waiting.length ? waiting.slice(0, 40).map((e) => h("div", { className: "line" },
        h("div", { className: "days" }, String(e.hours), h("small", { textContent: "HOURS" })), h("div", { className: "t" }, h("b", { textContent: names[e.member] || e.member }), h("span", { textContent: [e.activity, e.date].filter(Boolean).join(" · ") })),
        btn("Confirm", "sm main", async () => { await off("hours/confirm", { id: e.id, confirmed: true }); chime(); load(); })))
      : empty("Nothing to confirm", hrs.members.length ? "Every logged hour is confirmed." : "No volunteers are on the list yet. Add them in the office on the PC."),
      hrs.members.length ? h("h1", { className: "sm", textContent: "Volunteers" }) : null,
      hrs.members.map((m) => h("div", { className: "line" }, h("div", { className: "days" }, String(m.confirmed_12mo), h("small", { textContent: "HRS / YR" })),
        h("div", { className: "t" }, h("b", { textContent: m.name }), h("span", { textContent: [m.group, m.pvsa_tier ? m.pvsa_tier[0].toUpperCase() + m.pvsa_tier.slice(1) + " award" : null, m.to_next_tier ? `${m.to_next_tier} h to the next award` : null].filter(Boolean).join(" · ") })), m.unconfirmed ? tag(`${m.unconfirmed} h unconfirmed`, "acc") : null)));
    fill(right, h("div", { className: "card" }, lab("This year"), tiles([["Confirmed hours", hrs.total_confirmed_year], ["Volunteers", hrs.members.length], ["To confirm", waiting.length]])),
      impact ? h("div", { className: "card" }, lab(`Impact ${impact.year}`), impactTiles(impact),
        impact.summary.needs_review ? h("div", { className: "warnline", textContent: `${impact.summary.needs_review} event${impact.summary.needs_review > 1 ? "s" : ""} need review on the PC` }) : null) : null,
      h("div", { className: "card quiet" }, lab("Volunteer Service Award"), h("div", { className: "muted small", textContent: hrs.pvsa_note || "" })));
  };
  try { await load(); } catch (e) { if (live()) show(officeSetup(e)); }
};

/* The office's own page, everything in it, inside the hub. The office must list this screen in KK_FRAME_ANCESTORS. */
async function fullOffice(show, live) {
  setTabs("Kind Koalas HQ", officeTabs(), "full", ["office"]);
  let link;
  try { link = (await api("/api/office-link?go=" + (store.get("officeGo", "today")))).url; } catch (e) { if (live()) show(officeSetup(e)); return; }
  if (!live()) return;
  const frame = h("iframe", { className: "officeframe", src: link, title: "Kind Koalas office", allow: "clipboard-write" });
  const hint = h("div", { className: "muted small framehint", textContent: `Blank or refused? The office has to trust this screen: on the PC, KK_FRAME_ANCESTORS must include ${location.origin}, then restart the office.` });
  show(frame, hint);
}

function openAgent(a, busy) {
  openSheet("agent", a.name, (body) => {
    const ch = a.character || {};
    fill(body, h("div", { className: "row nowrap agenthead", style: `--ac:${a.color || "#f5b13a"}` }, agentFace(a, 84), h("div", { className: "grow" }, h("h2", { textContent: a.name }), h("div", { className: "muted", textContent: [a.role, ch.codename ? "codename " + ch.codename : null].filter(Boolean).join(" · ") }),
        h("div", { className: "row tight" }, busy ? tag("Working now", "acc") : tag("Free"), a.integration_status ? tag(a.integration_status, a.integration_status === "connected" ? "ok" : "") : null, a.reports_to ? tag("Reports to " + ((agentsById[a.reports_to] || {}).name || a.reports_to)) : null))),
      ch.catchphrase ? h("div", { className: "quote", textContent: `“${ch.catchphrase}”` }) : null,
      a.description ? h("div", { className: "card", textContent: a.description }) : null,
      ch.personality || ch.quirk ? h("div", { className: "card quiet" }, ch.personality ? h("div", {}, lab("Personality"), h("div", { className: "muted", textContent: ch.personality })) : null, ch.quirk ? h("div", {}, lab("Quirk"), h("div", { className: "muted", textContent: ch.quirk })) : null) : null,
      (a.quick_actions || []).length ? h("div", {}, lab("Ask them to"), h("div", { className: "row" }, a.quick_actions.map((q) => h("button", { type: "button", className: "tag pickq", textContent: q, onclick: () => { closeSheet(); go("office", "coco"); setTimeout(() => { const i = document.querySelector("#view input.field"); if (i) { i.value = `${a.name}: ${q}`; i.focus(); } }, 400); } })))) : null,
      (a.capabilities || []).length ? h("div", { className: "muted small", textContent: `${a.capabilities.length} skills · can reach ${(a.sources || []).join(", ") || "nothing outside"}` }) : null);
  });
}
