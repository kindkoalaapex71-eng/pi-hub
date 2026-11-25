/* Pi Hub - the morning page, the weekly review, photo to notes, and the phone page's helper.
   Morning: one page with today's calendar, what's due, reminders, habits and the one thing to start with. It shows
   by itself the first time the screen is used each day (a switch on the page turns that off).
   Weekly review: the last seven days, and a plan for the next seven that you accept in one tap (it only sets reminders).
   Photo to notes: point the camera at a worksheet or the board; the assistant's brain reads it into a class.
   Morning and the review are plain rules, no brain. Server side: pi/daily.py. Loaded after hub-nfc.js. */
const dailyLine = (title, sub, cls) => h("div", { className: "asstline" + (cls ? " " + cls : "") }, h("b", { textContent: title }), sub ? h("span", { textContent: sub }) : null);
const dailyCard = (label, rows, emptyText) => h("div", { className: "card col dailycard" }, lab(label), rows.length ? rows : h("span", { className: "muted", textContent: emptyText }));

/* =====================================================  MORNING  ===================================================== */
function openMorning() {
  store.set("morningDay", new Date().toDateString());
  openSheet("morning", "Today", async (body) => {
    const paint = async () => {
      const m = await api("/api/assistant/morning"); if (sheetName !== "morning") return;
      const auto = store.get("morningAuto", "1") === "1";
      const start = h("div", { className: "card col accent dailyfirst" }, lab("Start with"), h("div", { className: "dailybig", textContent: m.first.text }),
        h("div", { className: "row" }, (m.first.go || []).map((g) => btn(g.label, "main", () => { closeSheet(); go(...g.route); })),
          btn(`Start a ${(typeof pat !== "undefined" && pat.now.focus) || 25} minute focus`, m.first.go && m.first.go.length ? "" : "main", () => { const on = (m.late[0] || m.today[0] || m.tomorrow[0] || {}); closeSheet(); openFocus({ title: on.title || "Focus", project: on.project || "", mins: (typeof pat !== "undefined" && pat.now.focus) || 25 }); }),
          btn("Plan tonight", "", () => openTonight()),
          m.sunday ? btn("Weekly review", "", () => openWeek()) : null));
      const due = [...m.late.map((x) => dailyLine(x.title, `${x.project ? x.project + " · " : ""}late, was due ${x.when}`, "late")), ...m.today.map((x) => dailyLine(x.title, `${x.project ? x.project + " · " : ""}due ${x.when}`)),
        ...m.tomorrow.map((x) => dailyLine(x.title, `${x.project ? x.project + " · " : ""}due ${x.when}`))];
      const habits = m.habits.map((x) => h("div", { className: "row nowrap" }, h("span", { className: "grow" }, h("b", { textContent: x.title }), h("div", { className: "muted small", textContent: x.streak ? `${x.streak} day${x.streak === 1 ? "" : "s"} in a row` : "No streak yet" })),
        x.done ? tag("Done today", "ok") : btn("Tick", "sm", async () => { const r = await api("/api/assistant", { text: "done: " + x.title }); toast(r.reply, "good"); paint(); })));
      const more = [...m.changed.map((t) => dailyLine("Grade changed", t)), m.cards ? dailyLine(`${m.cards} flashcard${m.cards === 1 ? "" : "s"} to review`, "") : null].filter(Boolean);
      fill(body, cols("1fr 1fr",
        col(scroll(h("div", { className: "col nfcleft" }, h("div", { className: "dailyhello" }, h("h1", { textContent: m.hello }), h("span", { textContent: m.date })), start,
          dailyCard("On your calendar", m.events.map((e) => dailyLine(e.title, e.at)), "Nothing on the calendar today."),
          h("label", { className: "row nowrap dailyauto" }, Object.assign(h("input", { type: "checkbox", checked: auto }), { onchange: (e) => store.set("morningAuto", e.target.checked ? "1" : "0") }), h("span", { textContent: "Show this page by itself each morning" }))))),
        col(scroll(h("div", { className: "col nfcleft" }, dailyCard("Due", due, "Nothing is due today or tomorrow."),
          dailyCard("Reminders", m.reminders.map((r) => dailyLine(r.text, r.now ? "now" : r.when)), "No reminders for today."),
          m.habits.length ? h("div", { className: "card col dailycard" }, lab("Habits"), habits) : null,
          more.length ? dailyCard("Also", more, "") : null)))));
    };
    await paint();
  });
}
/* the first time the screen is used each day, the morning page comes up by itself */
function morningCheck() {
  if (store.get("morningAuto", "1") !== "1" || document.hidden) return;
  const now = new Date();
  if (now.getHours() < 5 || store.get("morningDay", "") === now.toDateString()) return;
  if (sheetName || (typeof island !== "undefined" && island.open) || $("reader").classList.contains("on") || document.activeElement.matches("input, textarea, select")) return;
  openMorning();
}
setTimeout(morningCheck, 2600); setInterval(morningCheck, 60000);
document.addEventListener("visibilitychange", () => setTimeout(morningCheck, 800));

/* =====================================================  WEEKLY REVIEW  ===================================================== */
function openWeek() {
  openSheet("week", "Weekly review", async (body) => {
    const paint = (w) => {
      const keep = new Set(w.plan.map((_, i) => i));
      const planRows = w.plan.map((p, i) => { const box = h("input", { type: "checkbox", checked: true, ariaLabel: "Keep " + p.text }); box.onchange = () => (box.checked ? keep.add(i) : keep.delete(i));
        return h("label", { className: "row nowrap dailyplan" }, box, h("span", { className: "grow" }, h("b", { textContent: p.text }), h("div", { className: "muted small", textContent: (p.kind === "study" ? "Reminders on " : "A reminder ") + p.when })), tag(p.kind === "study" ? "Study" : "Late", p.kind === "study" ? "acc" : "warn")); });
      const accept = btn("Accept the plan", "main", async () => { const items = w.plan.filter((_, i) => keep.has(i)); if (!items.length) return toast("Tick at least one line", "bad");
        const r = await api("/api/assistant/week/accept", { items }); chime(); toast(r.said, "good", 6000); if (typeof readReminders === "function") readReminders(); paint(r.week); });
      const did = [...w.finished.map((t) => dailyLine(t, "handed in")), ...w.tasks.map((t) => dailyLine(t, "to-do done"))];
      fill(body, cols("1fr 1fr",
        col(scroll(h("div", { className: "col nfcleft" }, h("div", { className: "dailyhello" }, h("h1", { textContent: "The last seven days" }), h("span", { textContent: w.range })),
          dailyCard("Finished", did, "Nothing was marked finished this week."),
          dailyCard("Slipped", w.slipped.map((s) => dailyLine(s.title, `${s.project ? s.project + " · " : ""}was due ${s.when}`, "late")), "Nothing is late."),
          w.hours.length ? dailyCard("Hours clocked", w.hours.map((x) => dailyLine(x.what, x.time)), "") : null,
          w.habits.length ? dailyCard("Habits", w.habits.map((x) => dailyLine(x.title, `${x.days} of 7 days${x.streak ? ` · ${x.streak} in a row` : ""}`)), "") : null,
          w.notes.length ? dailyCard("New notes", w.notes.map((n) => dailyLine(n.project, `${n.n} new`)), "") : null))),
        col(scroll(h("div", { className: "col nfcleft" }, h("div", { className: "dailyhello" }, h("h1", { textContent: "The next seven" }), h("span", { textContent: `${w.ahead.length} thing${w.ahead.length === 1 ? "" : "s"} due` })),
          dailyCard("Coming up", w.ahead.map((a) => dailyLine(a.title, `${a.project ? a.project + " · " : ""}due ${a.when}`)), "Nothing is due in the next seven days."),
          h("div", { className: "card col accent dailycard" }, lab("A plan for the week"), w.plan.length ? [h("span", { className: "muted", textContent: "Untick anything you don't want. Accepting only sets reminders, and you can remove them later." }), planRows, h("div", { className: "row" }, accept)]
            : h("span", { className: "muted", textContent: "Nothing to plan: no tests or projects are due this week that aren't planned already, and nothing is late." })))))));
    };
    paint(await api("/api/assistant/week"));
  });
}

/* =====================================================  PHOTO TO NOTES  ===================================================== */
function openPhotoNote() {
  let stream = null;
  const stop = () => { if (stream) stream.getTracks().forEach((t) => t.stop()); stream = null; };
  openSheet("photonote", "Photo to notes", async (body) => {
    const [names, home] = await Promise.all([api("/api/projects").then((d) => d.projects || []).catch(() => []), api("/api/assistant/home").catch(() => null)]);
    const here = typeof asstWhere === "function" ? asstWhere().project : "";
    const cls = h("select", { className: "field grow", ariaLabel: "Which class" }, ["General", ...names.filter((n) => n !== "General")].map((n) => new Option(n, n)));
    cls.value = here && names.includes(here) ? here : names.includes(store.get("photoIn", "")) ? store.get("photoIn", "") : cls.value; cls.onchange = () => store.set("photoIn", cls.value);
    const video = h("video", { className: "camview", autoplay: true, playsInline: true, muted: true }), shot = h("canvas", { hidden: true }), out = h("div", { className: "col" });
    const send = async (blob) => {
      fill(out, h("div", { className: "card" }, h("b", { textContent: "Reading the photo…" }), h("div", { className: "muted", textContent: "This can take a while with a slow brain. The photo is saved either way." })));
      try {
        const r = await api("/api/assistant/photo?project=" + esc(cls.value), blob, true); if (sheetName !== "photonote") return;
        chime();
        fill(out, h("div", { className: "card col" + (r.read ? "" : " accent") }, lab(r.read ? `Saved in ${r.project}` : `Photo saved in ${r.project}, but not read`),
          h("div", { className: r.read ? "asstanswer" : "muted", textContent: r.read ? r.text : `Why: ${r.why}.` }),
          h("div", { className: "row" }, btn("Open " + r.project, "sm", () => { stop(); closeSheet(); names.includes(r.project) ? go("school", r.project, "notes") : go("school"); }), r.read ? null : btn("Pick a brain", "sm", () => { stop(); openBrain(); }))));
      } catch (e) { fill(out, h("div", { className: "warnline", textContent: e.message })); }
    };
    const pick = filePicker("Choose a photo instead", "", "image/*", (f) => send(f), true);
    const snap = btn("Take photo", "main", async () => { shot.width = video.videoWidth; shot.height = video.videoHeight; shot.getContext("2d").drawImage(video, 0, 0); send(await new Promise((ok) => shot.toBlob(ok, "image/jpeg", .9))); });
    const b = home && home.brain, warn = !b ? "" : b.own ? "The small brain on the Pi can't read photos unless photo reading is turned on. The photo is still saved; pick a brain that can read it under Brain." : b.local ? `Read by ${b.name}, on your own computer.` : `Read by ${b.name}. The photo goes to that company, so keep other people's faces and private papers out of it.`;
    let cam = null;
    try { stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment", width: { ideal: 1600 } }, audio: false }); video.srcObject = stream; cam = h("div", { className: "col" }, video, h("div", { className: "row" }, snap, pick)); }
    catch (e) { cam = empty("No camera on this screen", "Plug a camera into the Pi, or pick a photo you already have.", pick); }
    if (sheetName !== "photonote") return stop();
    const watch = setInterval(() => { if (sheetName !== "photonote") { stop(); clearInterval(watch); } }, 500);
    fill(body, cols("1fr 1fr", col(h("div", { className: "row nowrap" }, h("span", { textContent: "Save in" }), cls), cam, shot), col(scroll(h("div", { className: "col nfcleft" }, warn ? h("div", { className: "muted", textContent: warn }) : null, out)))));
  });
}

/* =====================================================  PHONE  ===================================================== */
function openPhone() {
  openSheet("phone", "Phone page", async (body) => {
    const d = await api("/api/phone");
    fill(body, h("div", { className: "col", style: "max-width:760px" },
      h("div", { className: "card col" }, lab("What it is"), h("div", { textContent: "A small page for your phone: add a note, a to-do or a reminder, ask one thing, and see what's due. It talks to this same hub." })),
      h("div", { className: "card col" }, lab("At home, on the same Wi-Fi"), h("div", { className: "dailybig", textContent: d.wifi }),
        h("div", { className: "muted", textContent: d.remote_on ? "Type that into your phone's browser. The first time, it needs the hub's token: open the hub on your phone the way you usually do, then go to /phone." : "Remote access is off on this Pi, so only this screen can use the hub. Turning it on means setting pi_token in config.json on the Pi; after that the phone page works with that token." })),
      h("div", { className: "card col" }, lab("Away from home"), h("div", { className: "muted", textContent: "Use the same Tailscale address you use for the hub, with /phone on the end." })),
      h("div", { className: "row" }, btn("Open it here to try it", "main", () => window.open("/phone", "_blank")))));
  });
}

APPS.push(["morning", "Today", "Today at a glance, and the one thing to start with", "#fbbf24", '<circle cx="12" cy="12" r="4"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M5.6 18.4 7 17M17 7l1.4-1.4"/>', () => openMorning()],
  ["weekreview", "Weekly review", "The last seven days, and a plan for the next seven", "#a78bfa", '<rect x="4" y="5" width="16" height="15" rx="3"/><path d="M4 10h16M8 14l2.5 2.5L16 12"/>', () => openWeek()],
  ["photonote", "Photo to notes", "Point the camera at a worksheet or the board", "#34d399", '<path d="M4 8h3l2-3h6l2 3h3v11H4z"/><path d="M9 13h6M9 16h4"/>', () => openPhotoNote()],
  ["phone", "Phone page", "Add notes, to-dos and reminders from your phone", "#60a5fa", '<rect x="7" y="2.5" width="10" height="19" rx="2.5"/><path d="M11 18h2"/>', () => openPhone()]);
document.addEventListener("DOMContentLoaded", () => { try { const g = APP_GROUPS.find((x) => x.name === "Projects") || APP_GROUPS[0]; for (const id of ["morning", "weekreview", "photonote", "phone"]) if (!g.ids.includes(id)) g.ids.push(id); } catch (e) {} });
