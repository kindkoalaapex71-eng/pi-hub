/* Pi Hub - getting work out the door: turn in a Canvas assignment from here (now, or at a time you set), and the
   pen-only rule for the drawing pad. Nothing is ever submitted unless you press Submit twice or schedule it yourself.
   Loaded after hub-next.js. */

/* =====================================================  TURN IT IN  ===================================================== */
const turnInDraft = (id, v) => { const all = store.get("turnInDrafts", {}); if (v === undefined) return all[id] || { kind: "text", body: "" }; if (v === null) delete all[id]; else all[id] = v; store.set("turnInDrafts", all); };
const whenWords = (t) => new Date(t * 1000).toLocaleString([], { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
const localStamp = (d) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);

function openTurnIn(id) {
  openSheet("turnin", "Turn it in", async (body) => {
    fill(body, h("div", { className: "skel" }), h("div", { className: "skel" }));
    const info = await api(`/api/school/submit/${id}`);
    $("sheetTitle").textContent = "Turn in: " + info.title;
    const draft = turnInDraft(id);
    let kind = info.can.includes(draft.kind) ? draft.kind : info.can[0];
    const text = h("textarea", { className: "field turntext", placeholder: "Type or paste your answer here. It's sent exactly as you wrote it.", value: draft.kind === "text" ? draft.body : "" });
    const link = h("input", { className: "field", placeholder: "Paste the link to your work, e.g. your Google Doc (https://…)", inputMode: "url", autocomplete: "off", value: draft.kind === "url" ? draft.body : "" });
    const work = () => (kind === "url" ? link.value : text.value).trim();
    const keep = () => turnInDraft(id, { kind, body: work() });
    text.oninput = link.oninput = keep;
    const left = h("div", { className: "col" }), right = h("div", { className: "col" });
    const twice = (label, sureLabel, cls, fn) => { const b = btn(label, cls, async () => { if (!work()) return toast("There's nothing to turn in yet", "bad");
      if (!b.dataset.sure) { b.dataset.sure = 1; b.textContent = sureLabel; b.classList.add("sure"); setTimeout(() => { delete b.dataset.sure; b.textContent = label; b.classList.remove("sure"); }, 6000); return; }
      await fn(); }); return b; };
    const history = (rows) => rows.length ? h("div", { className: "card" }, lab("This assignment so far"), rows.map((r) => h("div", { className: "turnline" },
      tag({ scheduled: "Scheduled", sent: "Sent", failed: "Not sent", cancelled: "Cancelled", sending: "Sending" }[r.status] || r.status, r.status === "sent" ? "ok" : r.status === "failed" ? "bad" : r.status === "scheduled" ? "acc" : ""),
      h("span", { className: "grow" }, h("b", { textContent: r.status === "scheduled" ? "Goes " + whenWords(r.when_at) : r.sent_at ? whenWords(r.sent_at) : whenWords(r.created) }), h("small", { textContent: r.result || r.preview })),
      r.status === "scheduled" ? btn("Cancel it", "sm", async () => { await api(`/api/school/submits/${r.id}/cancel`, {}); toast("Cancelled. Nothing will be sent.", "good"); readTurnIns(); openTurnIn(id); }) : null))) : null;
    const paint = () => {
      if (!info.can.length) return fill(body, h("div", { className: "card accent" }, h("h2", { textContent: "This one can't be turned in from here" }), h("div", { textContent: info.why })), history(info.history));
      const soon = new Date(Date.now() + 3600000); soon.setMinutes(0, 0, 0);
      const at = h("input", { className: "field", type: "datetime-local", value: localStamp(info.due && info.due * 1000 - 3600000 > Date.now() + 120000 ? new Date(info.due * 1000 - 3600000) : soon), min: localStamp(new Date(Date.now() + 120000)) });
      const send = async (when) => { keep(); const r = await api("/api/school/submit", { item: id, kind, body: work(), when, sure: true });
        if (r.scheduled || r.sent) turnInDraft(id, null);
        toast(r.said, r.scheduled || r.sent ? "good" : "bad", 7000); if (r.sent && typeof party === "function") party();
        readTurnIns(); openTurnIn(id); };
      fill(left, info.can.length > 1 ? seg([["text", "Typed answer"], ["url", "A link to my work"]], kind, (k) => { kind = k; keep(); paint(); }) : null, kind === "url" ? link : text,
        h("div", { className: "muted small", textContent: kind === "url" ? "Make sure your teacher can open the link (share it with them or with anyone at school)." : "Plain text. Blank lines become paragraphs." }));
      fill(right, h("div", { className: "card" }, h("div", { className: "row" }, info.course ? tag(info.course, "acc") : null, info.due ? tag("Due " + whenWords(info.due)) : null, info.already ? tag(`Already turned in${info.attempt > 1 ? " " + info.attempt + " times" : ""}`, "ok") : null),
          info.already ? h("div", { className: "muted", textContent: "Sending again makes a new attempt in Canvas." }) : null,
          twice("Submit now", "Tap again to submit to Canvas", "main", () => send(null))),
        h("div", { className: "card" }, lab("Or send it later"), at, twice("Schedule it", "Tap again to schedule", "", () => { const t = new Date(at.value).getTime() / 1000; if (!isFinite(t)) return toast("Pick the day and time first", "bad"); return send(t); }),
          h("div", { className: "muted small", textContent: "It goes at that time if your PC and Chrome are on. You can cancel it any time before." })),
        history(info.history));
      fill(body, cols("1fr 400px", left, scroll(right)));
    };
    paint();
  }, { full: true });
}

/* the assignment sheet gets a Turn it in button */
const openFoundBefore = openFound;
openFound = function (id) {
  openFoundBefore(id);
  api(`/api/school/items/${id}`).then((it) => { if (sheetName !== "found" || it.kind !== "assignment") return;
    $("sheetTools").append(btn(it.done ? "Turn in again" : "Turn it in", "main sm", async () => openTurnIn(id))); }).catch(() => null);
};

/* scheduled ones ride on the island; one that failed says so */
async function readTurnIns() {
  let rows; try { rows = (await api("/api/school/submits")).list; } catch (e) { return; }
  const next = rows.filter((r) => r.status === "scheduled").sort((a, b) => a.when_at - b.when_at)[0];
  islandShow("turnin", next ? { kind: "calm", text: `Turning in ${next.title.slice(0, 22)} ${whenWords(next.when_at)}`, sub: next.result || "Scheduled by you. Tap to change or cancel.", run: () => openTurnIn(next.item_id) } : null);
  const seen = store.get("turnInSeen", 0), bad = rows.find((r) => r.status === "failed" && r.id > seen && r.created > Date.now() / 1000 - 2 * 86400);
  islandShow("turnfail", bad ? { kind: "bad", text: `${bad.title.slice(0, 26)} was not turned in`, sub: bad.result, run: () => { store.set("turnInSeen", bad.id); islandShow("turnfail"); openTurnIn(bad.item_id); } } : null);
}
readTurnIns(); setInterval(readTurnIns, 30000);

/* =====================================================  PEN ONLY  ===================================================== */
/* Once a real pen has touched a drawing surface, fingers and palms stop drawing on it (they still press buttons). */
let penSeen = store.get("penSeen", false);
for (const type of ["pointerdown", "pointermove"]) document.addEventListener(type, (e) => {
  if (!(e.target instanceof HTMLCanvasElement) || sheetName !== "board") return;       // only the Whiteboard: games still take fingers
  if (e.pointerType === "pen" && !penSeen) { penSeen = true; store.set("penSeen", true); toast("Pen found. Your hand won't draw from now on.", "good"); }
  if (penSeen && e.pointerType === "touch") { e.stopImmediatePropagation(); e.preventDefault(); }
}, true);
