/* Pi Hub - Tonight and Focus mode.
   Tonight: your evening as timed blocks, built by rules from what's really due (late work first, a break after each
   stretch, stops at your bedtime). Start any block, or set a reminder at the start of each.
   Focus mode: one thing, full screen, with a ring that runs down. Pause, add five minutes, finish early, or hide it
   (the timer stays on the pill). When it ends: mark the work done, take a five minute break, or go to the next block.
   A finished session is logged, which is where its XP comes from. Server side: pi/daily.py. Loaded after hub-deck.js. */
const focus = { on: null, el: null, tick: 0 };          // on: { title, project, mins, queue, state: run | paused | done | break, left }

function openByName(name, r) {
  if (name === "week") return openWeek();
  if (name === "tonight") return openTonight();
  if (name === "focus") return openFocus((r && r.focus) || { title: "Focus", mins: 25 });
  return openMorning();
}

/* =====================================================  TONIGHT  ===================================================== */
function openTonight() {
  openSheet("tonight", "Tonight", async (body) => {
    const paint = (t) => {
      const keep = new Set(t.blocks.map((_, i) => i));
      const rows = t.blocks.map((b, i) => { const box = h("input", { type: "checkbox", checked: true, ariaLabel: "Keep " + b.title }); box.onchange = () => (box.checked ? keep.add(i) : keep.delete(i));
        return h("div", { className: "tonightrow" + (b.late ? " late" : "") }, box, h("div", { className: "tonighttime" }, h("b", { textContent: b.time }), h("span", { textContent: b.mins + " min" })),
          h("div", { className: "grow" }, h("b", { textContent: b.title }), h("div", { className: "muted small", textContent: [b.project, b.late ? "late, was due " + b.due : b.due ? "due " + b.due : ""].filter(Boolean).join(" · ") })),
          btn("Start", i === 0 ? "main sm" : "sm", () => { closeSheet(); openFocus({ title: b.title, project: b.project, mins: b.mins, queue: t.blocks.slice(i + 1).map((x) => ({ title: x.title, project: x.project, mins: x.mins })) }); })); });
      const bed = h("input", { className: "field", type: "time", value: t.bedtime, min: "17:00", max: "23:59", style: "width:150px", ariaLabel: "Stop planning at" });
      bed.onchange = async () => { try { paint(await api("/api/assistant/bedtime", { time: bed.value })); } catch (e) { toast(e.message, "bad"); bed.value = t.bedtime; } };
      const accept = btn("Set a reminder for each block", "", async () => { const blocks = t.blocks.filter((_, i) => keep.has(i)); if (!blocks.length) return toast("Tick at least one block", "bad");
        const r = await api("/api/assistant/tonight/accept", { blocks }); chime(); toast(r.said, "good", 6000); if (typeof readReminders === "function") readReminders(); });
      const head = t.blocks.length ? `${t.minutes} minutes of work, done by ${t.done_by}` : "Nothing is due in the next three days";
      fill(body, cols("1fr 380px",
        col(scroll(h("div", { className: "col nfcleft" }, h("div", { className: "dailyhello" }, h("h1", { textContent: t.day === "tonight" ? "Tonight" : "Tomorrow after school" }), h("span", { textContent: head })),
          t.day === "tomorrow" ? h("div", { className: "muted", textContent: "It's too close to bedtime to start now, so this is tomorrow from 4 pm." }) : null,
          t.blocks.length ? h("div", { className: "card col" }, rows) : empty("A free evening", "Nothing is late and nothing is due in the next three days."),
          t.spill.length ? h("div", { className: "card col accent" }, lab("Won't fit before bedtime"), t.spill.map((s) => dailyLine(s.title, `${s.project ? s.project + " · " : ""}${s.mins} min left over`, "late"))) : null))),
        col(h("div", { className: "card col" }, lab("How this was made"), h("div", { className: "muted", textContent: "Late work first, then whatever is due soonest. A guess of 30 to 50 minutes each by the kind of work, at most 45 minutes before a 10 minute break. No brain is used." }),
            t.usually ? h("div", { className: "muted", textContent: `It starts at ${t.usually} because that's when you usually start.` }) : null,
            Object.keys(t.learned || {}).length ? h("div", { className: "muted", textContent: "Learned from you: " + Object.entries(t.learned).map(([k, m]) => `a typical ${k} takes you ${m} minutes`).join(", ") + "." }) : null),
          h("div", { className: "card col" }, lab("Stop planning at"), h("div", { className: "row nowrap" }, bed, h("span", { className: "muted", textContent: t.blocks.length && t.free ? `${t.free} min free after the last block` : "" }))),
          t.blocks.length ? h("div", { className: "row" }, btn("Start the first block", "main", () => rows[0].querySelector(".btn").click()), accept) : null)));
    };
    paint(await api("/api/assistant/tonight"));
  });
}

/* =====================================================  FOCUS MODE  ===================================================== */
const focusSave = () => { try { store.set("focusOn", JSON.stringify(focus.on)); } catch (e) {} };
function openFocus(what) {
  focus.on = { title: String(what.title || "Focus"), project: what.project || "", mins: Math.max(1, Math.min(Number(what.mins) || 25, 180)), queue: what.queue || [], state: "run", left: 0 };
  startTimer(focus.on.mins, "focus"); focusSave(); showFocus();
}
function showFocus() {
  if (!focus.on) return;
  if (!focus.el) { focus.el = h("div", { id: "focus", role: "dialog", ariaLabel: "Focus mode" }); document.body.append(focus.el); }
  focus.el.hidden = false; paintFocus();
  clearInterval(focus.tick); focus.tick = setInterval(paintFocus, 500);
}
function hideFocus() { if (focus.el) focus.el.hidden = true; clearInterval(focus.tick); }
function endFocus() { focus.on = null; focusSave(); hideFocus(); }
function focusLeft() { return focus.on.state === "paused" ? focus.on.left : asst.timer ? Math.max(0, (asst.timer.end - Date.now()) / 1000) : 0; }

function paintFocus() {
  const f = focus.on; if (!f || !focus.el || focus.el.hidden) return;
  if ((f.state === "run" || f.state === "break") && !asst.timer) { f.state = f.state === "break" ? "afterbreak" : "done"; focusSave(); }      // the timer ran out (or was stopped from the pill)
  const key = f.state + "|" + f.title + "|" + f.queue.length;
  if (focus.el.dataset.key !== key) { focus.el.dataset.key = key; buildFocus(); }
  const total = (f.state === "break" ? 5 : f.mins) * 60, left = focusLeft(), ring = focus.el.querySelector(".focusring .run"), clock = focus.el.querySelector(".focusclock");
  if (clock && (f.state === "run" || f.state === "paused" || f.state === "break")) { clock.textContent = `${Math.floor(left / 60)}:${String(Math.floor(left % 60)).padStart(2, "0")}`; if (ring) ring.style.strokeDashoffset = String(Math.round(1000 * (1 - Math.max(0, Math.min(1, left / total))))); }
}

function buildFocus() {
  const f = focus.on, next = f.queue[0];
  const ring = (cls) => { const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"); s.setAttribute("viewBox", "0 0 360 360"); s.setAttribute("class", "focusring " + (cls || ""));
    s.innerHTML = '<circle cx="180" cy="180" r="159" class="track"/><circle cx="180" cy="180" r="159" pathLength="1000" class="run"/>'; return s; };
  const big = (label, cls, fn) => btn(label, cls, fn);
  const markDone = async (b) => {          // hand it in if it's a deadline, tick it if it's a to-do; anything else is just done
    const clean = f.title.replace(/\s*\(part \d+ of \d+\)$/, "");
    try { let r = await api("/api/assistant", { text: "finished: " + clean });
      if ((r.proposals || []).length) { await api("/api/assistant/do", { id: r.proposals[0].id }); toast(`Marked done: ${clean}`, "good", 5000); }
      else { r = await api("/api/assistant", { text: "done: " + clean }); toast(/^Ticked/.test(r.reply) ? r.reply : "Nice work. That one isn't on your lists, so there's nothing to tick.", "good", 6000); }
    } catch (e) { toast(e.message, "bad"); }
    if (typeof readProgress === "function") readProgress(); b.disabled = true; b.textContent = "Marked";
  };
  const goNext = () => { const n = f.queue[0]; openFocus({ ...n, queue: f.queue.slice(1) }); };
  let middle, buttons;
  if (f.state === "run" || f.state === "paused") {
    middle = h("div", { className: "focusmid" }, ring(f.state === "paused" ? "paused" : ""), h("div", { className: "focusclock", textContent: "" }), h("div", { className: "focussub", textContent: f.state === "paused" ? "Paused" : `${f.mins} minute session` }));
    buttons = [f.state === "run" ? big("Pause", "", () => { f.left = focusLeft(); f.state = "paused"; stopTimer(true); focusSave(); paintFocus(); }) : big("Resume", "main", () => { f.state = "run"; startTimer(Math.max(1 / 60, f.left / 60), "focus"); asst.timer.mins = f.mins; asstSave("asstTimer", asst.timer); focusSave(); paintFocus(); }),
      big("+5 min", "", () => { if (f.state === "paused") f.left += 300; else if (asst.timer) { asst.timer.end += 300000; asstSave("asstTimer", asst.timer); } f.mins += 5; focusSave(); paintFocus(); }),
      big("Finish early", "", async () => { const spent = Math.round((f.mins * 60 - focusLeft()) / 60); stopTimer(true); if (spent >= 5) await api("/api/focus", { mins: spent, title: f.title }).catch(() => null); f.state = "done"; focusSave(); paintFocus(); if (typeof readProgress === "function") readProgress(); }),
      big("Hide", "", () => hideFocus())];
  } else if (f.state === "break") {
    middle = h("div", { className: "focusmid" }, ring("rest"), h("div", { className: "focusclock", textContent: "" }), h("div", { className: "focussub", textContent: "Break. Stand up, look far away." }));
    buttons = [next ? big("Skip to: " + next.title, "main", () => { stopTimer(true); goNext(); }) : null, big("End", "", () => { stopTimer(true); endFocus(); })];
  } else {
    middle = h("div", { className: "focusmid done" }, h("div", { className: "focusdone", textContent: f.state === "afterbreak" ? "Break's over" : "Session done" }), h("div", { className: "focussub", textContent: f.state === "afterbreak" ? (next ? "Ready for the next one?" : "That was the last block.") : "Nicely done." }));
    buttons = [f.state === "done" ? big("Mark it done", "main", markDone) : null, f.state === "done" ? big("5 minute break", "", () => { f.state = "break"; startTimer(5, "break"); focusSave(); paintFocus(); }) : null,
      next ? big("Next: " + next.title, f.state === "afterbreak" ? "main" : "", goNext) : null, big("Close", "", () => endFocus())];
  }
  fill(focus.el, h("div", { className: "focusbox" }, h("div", { className: "focusk", textContent: f.project || "Focus" }), h("h1", { textContent: f.state === "break" ? "Take five" : f.title }), middle,
    h("div", { className: "focusbtns" }, buttons), next && f.state !== "break" ? h("div", { className: "focusnext", textContent: `Then: ${next.title}${f.queue.length > 1 ? `, and ${f.queue.length - 1} more` : ""}` }) : null));
}

/* come back to a session after a reload, and bring Focus mode back from the pill's timer */
try { const saved = JSON.parse(store.get("focusOn", "null")); if (saved && saved.title && (saved.state === "paused" || (asst.timer && asst.timer.end > Date.now()))) { focus.on = saved; } else if (saved) store.set("focusOn", "null"); } catch (e) {}
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && focus.el && !focus.el.hidden) { e.stopPropagation(); hideFocus(); } }, true);
const baseStopTimerFocus = stopTimer;
stopTimer = function (quiet) { baseStopTimerFocus(quiet); if (focus.on && focus.el && !focus.el.hidden) paintFocus(); };

APPS.push(["tonight", "Tonight", "Your evening in timed blocks, from what's due", "#818cf8", '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>', () => openTonight()],
  ["focusmode", "Focus mode", "One thing, full screen, with a ring that runs down", "#22d3ee", '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/>', () => (focus.on ? showFocus() : openFocus({ title: "Focus", mins: (typeof pat !== "undefined" && pat.now.focus) || 25 }))]);
document.addEventListener("DOMContentLoaded", () => { try { const g = APP_GROUPS.find((x) => x.name === "Projects") || APP_GROUPS[0]; for (const id of ["tonight", "focusmode"]) if (!g.ids.includes(id)) g.ids.push(id); } catch (e) {} });
