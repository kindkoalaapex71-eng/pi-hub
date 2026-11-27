/* Pi Hub - NFC shortcuts. Stick a tag on something, and tapping it on the hub's reader does a thing: opens a class,
   opens an app, runs one of the assistant's instant commands, or clocks you in and out. This app is where the list
   of "this tag does this" is edited. Until a reader is wired up, Try does exactly what a tap would do.
   A tag only ever runs instant commands, never the brain, and never unlocks or sends anything.
   Server side: pi/nfc.py, and the reader program pi/nfc_reader.py. Loaded after hub-assistant.js. */
const nfcUi = { last: -1, edit: null };
const NFC_IDEAS = [   // starting points: tapping one fills in the form, nothing is saved until you press Save
  ["Class binder", "open", "", "A sticker inside a binder cover opens that class."],
  ["Desk coaster", "command", "timer 25", "Put your drink down on it and a 25 minute focus timer starts."],
  ["Water bottle", "command", "done: water", "Tap the bottle on the hub to tick the habit (needs a habit with water in its name)."],
  ["Panic tag", "command", "next", "Stuck or overwhelmed: tap it and the hub names the one thing to do first."],
  ["Flashcard coin", "command", "quiz me on ", "A token that starts a quiz. Finish the command with a class name."],
  ["Morning tag", "command", "today", "By your charger: tap for today's calendar, deadlines and reminders."],
  ["Workbench", "clock", "", "Tap in when you start, tap out when you stop, and the hours add up. Name what you're clocking."],
  ["Decision coin", "command", "flip a coin", "Heads or tails, settled by the hub."],
  ["Sketchpad", "app", "ink", "A tag on your stylus case opens Pages, ready to write."],
  ["PC card", "wake", "PC", "A card that wakes your PC from across the room."],
  ["Macro token", "command", "run ", "Runs one of your macros. Finish the command with the macro's name."],
];

function openNfc() {
  openSheet("nfc", "NFC shortcuts", async (body) => {
    const paint = (d) => {
      const e = nfcUi.edit || {};
      const name = h("input", { className: "field grow", placeholder: "Name it, like Calculus binder", ariaLabel: "Name of the shortcut", autocomplete: "off", value: e.name || "" });
      const uid = h("input", { className: "field grow", placeholder: d.state.unknown ? "Tag id" : "Tag id (leave blank and link it later)", autocomplete: "off", value: e.uid || "" });
      const kind = h("select", { className: "field", ariaLabel: "What the tag does" }, Object.entries(d.kinds).map(([k, v]) => new Option(v, k)));
      kind.value = e.kind || "open";
      const argBox = h("div", { className: "row nowrap" });
      let arg = null;
      const paintArg = (keep) => {
        const k = kind.value;
        if (k === "open") arg = h("select", { className: "field grow", ariaLabel: "What it opens" }, [["home", "Home"], ["school", "School"], ["research", "Research"], ["office", "Office"], ["coding", "Projects"]].map(([v, t]) => new Option(t, v)), d.places.map((p) => new Option(p, p)));
        else if (k === "app") arg = h("select", { className: "field grow", ariaLabel: "Which app" }, APPS.map((a) => new Option(a[1], a[0])));
        else if (k === "command") { arg = h("input", { className: "field grow", placeholder: "A command, like timer 25 or done: water", autocomplete: "off" }); arg.setAttribute("list", "nfcCmds"); }
        else if (k === "wake") { arg = h("input", { type: "hidden", value: "PC" }); fill(argBox, arg, h("span", { className: "muted", textContent: "Sends the wake signal to your PC. It uses the PC's network card address from Connect." })); return; }
        else arg = h("input", { className: "field grow", placeholder: "What you're clocking, like Science Olympiad", autocomplete: "off" });
        if (keep) arg.value = keep;
        fill(argBox, arg);
      };
      kind.onchange = () => paintArg(""); paintArg(e.arg || "");
      const save = btn(e.id ? "Save changes" : "Save shortcut", "main", async () => {
        if (!name.value.trim()) return toast("Give it a name first", "bad");
        const next = await api("/api/nfc", { id: e.id, name: name.value.trim(), uid: uid.value.trim(), kind: kind.value, arg: arg.value });
        nfcUi.edit = null; toast("Saved", "good"); paint(next);
      });
      const useUnknown = d.state.unknown ? btn("Use the tag you just tapped", "sm", () => { uid.value = d.state.unknown; }) : null;
      const reader = h("div", { className: "card" + (d.state.reader ? "" : " accent") }, h("h2", { textContent: d.state.reader ? "Reader connected" : d.state.reader_ever ? "Reader not answering" : "No reader yet" }),
        h("div", { className: "muted", textContent: d.state.reader ? "Tap a tag on it and the hub reacts." : d.state.reader_ever ? "The reader program on the Pi has gone quiet. Until it's back, Try does what a tap would do." : "The reader code is a placeholder until you have one. Set your shortcuts up now and use Try to see what each tap will do; link the real tags when the reader arrives." }),
        d.state.unknown ? h("div", { className: "row" }, tag("New tag tapped: " + d.state.unknown, "acc")) : null);
      const form = h("div", { className: "card col" }, lab(e.id ? "Change this shortcut" : "Add a shortcut"), name, h("div", { className: "row nowrap" }, kind), argBox, h("div", { className: "row nowrap" }, uid, useUnknown),
        h("div", { className: "row" }, save, e.id || e.name ? btn("Cancel", "sm", () => { nfcUi.edit = null; paint(d); }) : null),
        h("datalist", { id: "nfcCmds" }, d.commands.map((c) => new Option(c, c))));
      const ideas = h("div", { className: "card col" }, lab("Ideas"), NFC_IDEAS.map(([n, k, a, why]) => h("button", { type: "button", className: "hit", onclick: () => { nfcUi.edit = { name: n, kind: k, arg: a }; paint(d); } }, h("span", { className: "t" }, h("b", { textContent: n }), h("span", { textContent: why })))));
      const list = d.tags.length ? d.tags.map((t) => h("div", { className: "card flat" }, h("div", { className: "row nowrap" }, h("h2", { className: "grow", textContent: t.name }),
          t.uid ? tag(t.uid) : tag("No tag linked", "warn"), t.kind === "clock" ? tag(t.running ? "Running " + t.running : "Total " + t.total, t.running ? "ok" : "") : null),
        h("div", { className: "muted", textContent: t.does + (t.taps ? ` · tapped ${t.taps} time${t.taps === 1 ? "" : "s"}` : "") + (t.kind === "clock" && t.running ? ` · total ${t.total}` : "") }),
        h("div", { className: "row" }, btn("Try", "main sm", async () => { const r = await api(`/api/nfc/${t.id}/try`, {}); nfcUi.last = Math.max(nfcUi.last, 0); await readNfc(); if (sheetName === "nfc") paint(await api("/api/nfc")); return r; }),
          btn("Change", "sm", () => { nfcUi.edit = { ...t }; paint(d); }),
          !t.uid && d.state.unknown ? btn("Link the tag you just tapped", "sm", async () => paint(await api(`/api/nfc/${t.id}/link`, { uid: d.state.unknown }))) : null,
          btn("Remove", "sm", async (b) => { if (b.dataset.sure) paint(await api(`/api/nfc/${t.id}/delete`, {})); else { b.dataset.sure = 1; b.textContent = "Tap again"; } }))))
        : [empty("No shortcuts yet", "Add one on the left, or tap an idea to start from it.")];
      fill(body, cols("430px 1fr", col(scroll(h("div", { className: "col nfcleft" }, reader, form, ideas))), col(scroll(h("div", { className: "col nfcleft" }, list)))));
    };
    paint(await api("/api/nfc"));
  });
}

/* a tap happened (from the reader, or the Try button): every open screen shows it */
function nfcShow(e) {
  chime();
  if (e.kind === "unknown") { islandShow("nfc", { kind: "ask", text: "New NFC tag tapped", sub: "Tap to choose what it does", run: () => { islandShow("nfc", null); openNfc(); } }); return toast(e.say, "good", 7000); }
  if (e.bad) return toast(e.say, "bad", 8000);
  if (e.kind === "open" && e.go) { closeSheet(); go(...e.go); return toast(e.name + ": " + e.say, "good"); }
  if (e.kind === "app") { const app = APPS.find((a) => a[0] === e.app); if (!app) return toast(`${e.name}: that app isn't on the hub any more`, "bad"); closeSheet(); app[5](); return toast(e.name, "good"); }
  if (e.kind === "command" && e.result) {
    const r = e.result;
    if (r.timer && typeof startTimer === "function") startTimer(r.timer);
    if (/remind/i.test(e.command || "") && typeof readReminders === "function") readReminders();
    const big = r.quiz || (r.proposals || []).length || (r.sources || []).length || (r.go || []).length || String(r.reply || "").length > 110;
    if (big && typeof asst !== "undefined") { asst.log.unshift({ ...r, me: `${e.name} (tag)`, them: r.reply, waiting: false }); asstKeep(); return openAssistant(); }     // too much for a toast: show it in the assistant
    return toast(`${e.name}: ${r.reply}`, "good", 8000);
  }
  toast(`${e.name}: ${e.say}`, "good", 8000);
}
async function readNfc() {
  let d; try { d = await api("/api/nfc/events?after=" + nfcUi.last); } catch (e) { return; }
  const first = nfcUi.last < 0; nfcUi.last = d.last;
  if (!first) d.events.forEach(nfcShow);
}
setInterval(readNfc, 2500); readNfc();

APPS.push(["nfc", "NFC shortcuts", "Tap a tag on the hub and something happens", "#f59e0b", '<path d="M6 8a8 8 0 0 1 0 8M10 5a12 12 0 0 1 0 14M14 8a8 8 0 0 1 0 8"/><circle cx="18" cy="12" r="1.5"/>', () => openNfc()]);
document.addEventListener("DOMContentLoaded", () => { try { const g = APP_GROUPS.find((x) => x.name === "Projects") || APP_GROUPS[0]; if (!g.ids.includes("nfc")) g.ids.push("nfc"); } catch (e) {} });
