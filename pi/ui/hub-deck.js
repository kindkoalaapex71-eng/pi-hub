/* Pi Hub - the command deck's extras.
   Boot screen: an energy core you can tap while the hub checks its connections (Pi, memory, PC hub, brain).
   Macros: big one-tap buttons that run several steps. Progress: XP, level and streak, worked out from things you
   really did. The pill gets your avatar with your level, and a second bubble for the focus timer while the
   assistant is busy. Also: swipe a waiting message right to send or left to cancel, a fuel gauge for an online
   brain, a ripple when a tag is tapped or your phone sends something, and Controls behind the clock.
   Server side: pi/deck.py and pi/hardware.py. Loaded after hub-daily.js. */
const deckUi = { progress: null, edit: null, hw: null };

/* =====================================================  BOOT SCREEN  ===================================================== */
(function bootScreen() {
  let seen = false; try { seen = !!sessionStorage.getItem("pihubBooted"); sessionStorage.setItem("pihubBooted", "1"); } catch (e) {}
  if (seen || store.get("bootOff", "0") === "1") return;
  const NODES = [["pi", "Pi core"], ["mem", "Memory"], ["pc", "PC hub"], ["brain", "Brain"]], state = {}, t0 = Date.now();
  let charge = 0, over = false;
  const nodeEls = NODES.map(([k, name]) => h("div", { className: "bootnode", id: "boot-" + k }, h("i"), h("b", { textContent: name }), h("span", { textContent: "connecting" })));
  const bar = h("i"), pct = h("span", { className: "bootpct", textContent: "0%" });
  const core = h("button", { type: "button", className: "bootcore", ariaLabel: "Tap to boost the core" }, h("span", { className: "bootring" }), h("span", { className: "bootring two" }), h("b", { textContent: "PI" }));
  const el = h("div", { id: "boot", role: "status", ariaLabel: "Pi Hub is starting" }, h("div", { className: "bootbox" }, h("div", { className: "bootk", textContent: "Pi Hub" }), core,
    h("div", { className: "boothint", textContent: "Tap the core to boost it" }), h("div", { className: "bootbar" }, bar), pct, h("div", { className: "bootnodes" }, nodeEls),
    h("button", { type: "button", className: "bootskip", textContent: "Skip", onclick: () => finish() })));
  document.body.append(el);
  const paint = () => { const done = NODES.filter(([k]) => state[k]).length, p = Math.min(100, Math.round(done / NODES.length * 82 + Math.min(18, charge))); bar.style.width = p + "%"; pct.textContent = p + "%"; };
  const set = (k, ok, words) => { state[k] = ok ? "ok" : "off"; const n = $("boot-" + k); if (!n) return; n.classList.add(ok ? "ok" : "off"); n.lastChild.textContent = words; paint(); if (NODES.every(([x]) => state[x])) setTimeout(finish, Math.max(350, 1500 - (Date.now() - t0))); };
  function finish() { if (over) return; over = true; bar.style.width = "100%"; pct.textContent = "100%"; el.classList.add("out"); setTimeout(() => el.remove(), 480); }
  core.onclick = () => { charge += 6; core.classList.remove("hit"); void core.offsetWidth; core.classList.add("hit"); paint(); };
  set("pi", true, "online");
  api("/api/assistant/home").then((d) => { set("mem", true, "ready"); set("brain", true, d.brain.name); }).catch(() => { set("mem", false, "not answering"); set("brain", false, "unknown"); });
  api("/api/status").then((s) => set("pc", !!s.hub, s.hub ? "connected" : "off")).catch(() => set("pc", false, "off"));
  setTimeout(() => { NODES.forEach(([k]) => { if (!state[k]) set(k, false, "still checking"); }); finish(); }, 3400);     // never holds you up: slow checks finish behind it
})();

/* =====================================================  SHARED  ===================================================== */
async function readProgress() { try { deckUi.progress = await api("/api/progress"); paintIsland(); } catch (e) {} return deckUi.progress; }
setTimeout(readProgress, 1800); setInterval(readProgress, 90000);
function ripple(kind) { const r = h("div", { className: "edgeripple " + (kind || "") }); document.body.append(r); setTimeout(() => r.remove(), 1300); }

/* the pill: your avatar with your level when it's idle, and a second bubble for the timer while the assistant is busy */
const isleSide = h("button", { type: "button", id: "islandSide", hidden: true, ariaLabel: "Focus timer", onclick: () => { if (typeof stopTimer === "function" && isleSide.dataset.sure) stopTimer(); else { isleSide.dataset.sure = "1"; toast("Tap again to stop the timer", "good"); setTimeout(() => delete isleSide.dataset.sure, 3000); } } });
isleWrap.prepend(isleSide);
const basePaintIsland = paintIsland;
paintIsland = function () {
  basePaintIsland();
  const p = deckUi.progress, phase = isleEl.dataset.phase;
  if (phase === "idle") { const dot = isleEl.querySelector(".idot"); if (dot) dot.replaceWith(h("span", { className: "iavatar", ariaHidden: "true" }, h("img", { src: "art-buddy.webp", alt: "" }), p ? h("b", { textContent: String(p.level) }) : null)); }
  const t = typeof asst !== "undefined" && asst.timer && asst.timer.end > Date.now() ? (asst.timer.end - Date.now()) / 1000 : 0;
  const split = t > 0 && (phase === "working" || phase === "done");          // the pill is busy with the assistant: the timer gets its own bubble
  isleSide.hidden = !split;
  if (split) fill(isleSide, h("i", { className: "idot live" }), h("span", { textContent: `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}` }));
};
setTimeout(paintIsland, 0);

/* =====================================================  MACROS  ===================================================== */
const MACRO_IDEAS = [["Homework start", "next\ntimer 25"], ["Morning check", "today\nhabits"], ["Wind down", "tasks\nreminders\ndue tomorrow"], ["Study sprint", "cards\ntimer 15"], ["Plan my night", "due\nask: Given what's due, what order should I do things in tonight?"]];
function runMacro(name) { closeSheet(); openAssistant("run " + name); }
function openMacros() {
  openSheet("macros", "Macros", async (body) => {
    const paint = (d) => {
      const e = deckUi.edit || {};
      const name = h("input", { className: "field", placeholder: "Name it, like Homework start", autocomplete: "off", value: e.name || "" });
      const steps = h("textarea", { className: "field", rows: 6, placeholder: "One step per line, for example:\nnext\ntimer 25\nask: what should I revise tonight?", value: (e.steps || []).join ? (e.steps || []).join("\n") : e.steps || "" }); steps.value = Array.isArray(e.steps) ? e.steps.join("\n") : e.steps || "";
      const save = btn(e.id ? "Save changes" : "Save macro", "main", async () => { if (!name.value.trim()) return toast("Give it a name first", "bad"); const next = await api("/api/macros", { id: e.id, name: name.value.trim(), steps: steps.value }); deckUi.edit = null; toast("Saved", "good"); paint(next); });
      const form = h("div", { className: "card col" }, lab(e.id ? "Change this macro" : "New macro"), name, steps,
        h("div", { className: "muted small", textContent: `Up to ${d.max_steps} steps. Each is an instant command (type / in the assistant to see them all), plus at most one line starting with ask: for the brain.` }),
        h("div", { className: "row" }, save, e.id || e.name ? btn("Cancel", "sm", () => { deckUi.edit = null; paint(d); }) : null));
      const ideas = h("div", { className: "card col" }, lab("Ideas"), h("div", { className: "row" }, MACRO_IDEAS.map(([n, s]) => btn(n, "sm", () => { deckUi.edit = { name: n, steps: s }; paint(d); }))));
      const tiles = d.macros.length ? h("div", { className: "macrogrid" }, d.macros.map((m) => h("div", { className: "macrotile" },
        h("button", { type: "button", className: "macrogo", onclick: () => runMacro(m.name) }, h("b", { textContent: m.name }), h("span", { textContent: m.steps.map((s) => s.replace(/^ask\s*:\s*/i, "ask the brain: ")).join("  ›  ") }), h("small", { textContent: m.runs ? `Run ${m.runs} time${m.runs === 1 ? "" : "s"}` : "Not run yet" })),
        h("div", { className: "row" }, btn("Change", "sm", () => { deckUi.edit = { ...m }; paint(d); }), btn("Remove", "sm", async (b) => { if (b.dataset.sure) paint(await api(`/api/macros/${m.id}/delete`, {})); else { b.dataset.sure = 1; b.textContent = "Tap again"; } })))))
        : empty("No macros yet", "A macro is one big button that runs several steps. Make one on the left, or start from an idea. You can also put one on an NFC tag with the command: run and its name.");
      fill(body, cols("430px 1fr", col(scroll(h("div", { className: "col nfcleft" }, form, ideas))), col(scroll(h("div", { className: "col nfcleft" }, tiles)))));
    };
    paint(await api("/api/macros"));
  });
}

/* =====================================================  PROGRESS  ===================================================== */
function openProgress() {
  openSheet("progress", "Progress", async (body) => {
    const p = await readProgress(); if (!p) return fill(body, empty("Can't read your progress right now", "Try again in a moment."));
    const top = Math.max(10, ...p.week.map((d) => d.xp));
    fill(body, cols("430px 1fr",
      col(Object.assign(scroll(h("div", { className: "col nfcleft" },
        h("div", { className: "card col accent xpcard" }, h("div", { className: "xplevel" }, h("span", { className: "iavatar big" }, h("img", { src: "art-buddy.webp", alt: "" })), h("div", {}, h("div", { className: "muted", textContent: "Level" }), h("h1", { textContent: String(p.level) }))),
          h("div", { className: "xpbar" }, h("i", { style: `width:${Math.round(p.into / p.need * 100)}%` })), h("div", { className: "muted", textContent: `${p.into} of ${p.need} XP to level ${p.level + 1} · ${p.xp} XP in all` })),
        h("div", { className: "card row nowrap xpstats" }, h("div", {}, h("h1", { textContent: String(p.streak) }), h("span", { className: "muted", textContent: `day${p.streak === 1 ? "" : "s"} in a row` })), h("div", {}, h("h1", { textContent: String(p.today) }), h("span", { className: "muted", textContent: "XP today" }))),
        h("div", { className: "card col" }, lab("How XP is earned"), p.earns.map(([what, xp]) => h("div", { className: "asstline" }, h("b", { textContent: `+${xp}` }), h("span", { textContent: what }))),
          h("span", { className: "muted small", textContent: "It's counted from what is really saved on the hub. Nothing can be tapped up." })))), { tabIndex: 0, ariaLabel: "Your level and how XP is earned" })),
      col(Object.assign(scroll(h("div", { className: "col nfcleft" },
        h("div", { className: "card col" }, lab("This week"), h("div", { className: "xpweek" }, p.week.map((d) => h("div", { className: "xpday" }, h("span", { className: "muted small", textContent: d.xp ? String(d.xp) : "" }), h("i", { style: `height:${Math.max(3, Math.round(d.xp / top * 96))}px`, className: d.xp ? "" : "none" }), h("b", { textContent: d.day }))))),
        h("div", { className: "card col" }, lab("Lately"), p.recent.length ? p.recent.map((r) => h("div", { className: "asstline" }, h("b", { textContent: `+${r.xp}` }), h("span", { textContent: r.text }))) : h("span", { className: "muted", textContent: "Nothing yet. Hand something in, tick a to-do or a habit, or finish a focus timer." })))), { tabIndex: 0, ariaLabel: "This week and what you did lately" }))));
  });
}

/* =====================================================  SWIPE THE REVIEW QUEUE  ===================================================== */
/* A waiting message: drag it right to send, left to cancel. The buttons still work. */
const baseOpenReview = openReview;
openReview = function () {
  baseOpenReview();
  setTimeout(() => { if (sheetName !== "review") return;
    const cards = [...document.querySelectorAll("#sheetBody > .card.accent")]; if (!cards.length) return;
    if (!document.querySelector("#sheetBody > .swipehint")) cards[0].before(h("div", { className: "muted swipehint", textContent: "Swipe a card right to send it, left to cancel it." }));
    for (const card of cards) {
      let x0 = null, dx = 0;
      const buttons = [...card.querySelectorAll(".btn")], yes = buttons.find((b) => b.classList.contains("main")), no = buttons.find((b) => b.textContent === "Cancel");
      card.style.touchAction = "pan-y";
      card.addEventListener("pointerdown", (e) => { if (e.target.closest(".btn, .pre")) return; x0 = e.clientX; dx = 0; card.setPointerCapture(e.pointerId); card.style.transition = "none"; });
      card.addEventListener("pointermove", (e) => { if (x0 === null) return; dx = e.clientX - x0; card.style.transform = `translateX(${dx}px) rotate(${dx / 60}deg)`; card.dataset.swipe = dx > 110 ? "yes" : dx < -110 ? "no" : ""; });
      const end = () => { if (x0 === null) return; x0 = null; card.style.transition = "transform .25s, opacity .25s"; const go_ = card.dataset.swipe;
        if (go_ && (go_ === "yes" ? yes : no)) { card.style.transform = `translateX(${go_ === "yes" ? 900 : -900}px)`; card.style.opacity = "0"; setTimeout(() => (go_ === "yes" ? yes : no).click(), 180); }
        else { card.style.transform = ""; card.dataset.swipe = ""; } };
      card.addEventListener("pointerup", end); card.addEventListener("pointercancel", end);
    }
  }, 60);
};

/* =====================================================  FUEL GAUGE  ===================================================== */
/* In the Brain sheet: how much of today's limit an online brain has used. */
const baseOpenBrain = openBrain;
openBrain = function () {
  baseOpenBrain();
  let tries = 0; const t = setInterval(async () => {
    const first = document.querySelector("#sheetBody > .card"); if (++tries > 30 || sheetName !== "assistant") return clearInterval(t); if (!first) return;
    clearInterval(t);
    const d = await api("/api/assistant/home").catch(() => null); if (!d || document.querySelector("#sheetBody .fuel")) return;
    const used = d.today.tokens_in + d.today.tokens_out, cap = d.limit, left = cap ? Math.max(0, 1 - used / cap) : 1;
    first.before(h("div", { className: "card col fuel" }, lab("Fuel"), d.brain.local ? h("div", { className: "muted", textContent: `${d.brain.name} runs on your own things, so there's no limit and nothing to pay. ${Math.round(used / 1000)}k tokens used today.` })
      : [h("div", { className: "fuelbar" + (left < .2 ? " low" : "") }, h("i", { style: `width:${Math.round(left * 100)}%` })), h("div", { className: "muted", textContent: cap ? `${Math.round(left * 100)}% of today's ${Math.round(cap / 1000)}k tokens left for ${d.brain.name}. It refills at midnight.` : `No daily limit is set for ${d.brain.name}. ${Math.round(used / 1000)}k tokens used today.` })]));
  }, 100);
};

/* =====================================================  TAPS AND DROPS  ===================================================== */
const baseNfcShow = nfcShow;
nfcShow = function (e) {
  ripple(e.kind === "drop" ? "drop" : "");
  if (e.kind === "drop") { chime(); toast(e.say, "good", 7000); return islandShow("drop", { kind: "ask", text: "Something arrived from your phone", sub: "Tap to open your inbox", run: () => { islandShow("drop", null); go("office", "inbox"); } }); }
  if (e.kind === "wake") { chime(); return toast(`${e.name}: ${e.say}`, e.bad ? "bad" : "good", 7000); }
  baseNfcShow(e); readProgress();
};

/* the desk light follows the realm on the Pi's own screen, when one is wired up */
api("/api/hardware").then((hw) => { deckUi.hw = hw; if (!hw.light) return; const tell = () => api("/api/hardware/realm", { realm: document.body.dataset.realm || "home" }).catch(() => null); window.addEventListener("hashchange", () => setTimeout(tell, 300)); tell(); }).catch(() => null);

/* =====================================================  CONTROLS (tap the clock)  ===================================================== */
function openControls() {
  openSheet("controls", "Controls", async (body) => {
    const [st, hw] = await Promise.all([api("/api/status").catch(() => ({})), api("/api/hardware").catch(() => ({}))]), sys = st.system || {};
    const flip = (label, key, on, off, note) => { const b = btn("", "sm", () => { store.set(key, store.get(key, on) === on ? off : on); set(); }); const set = () => (b.textContent = store.get(key, on) === on ? "On" : "Off"); set();
      return h("div", { className: "row nowrap" }, h("span", { className: "grow" }, h("b", { textContent: label }), note ? h("div", { className: "muted small", textContent: note }) : null), b); };
    const stat = (k, v) => (v === undefined || v === null || v === "" ? null : h("div", { className: "asstline" }, h("b", { textContent: k }), h("span", { textContent: String(v) })));
    const piRows = [stat("Temperature", sys.temp_c !== undefined ? sys.temp_c + " °C" : undefined), stat("Memory in use", sys.ram_used_pct !== undefined ? sys.ram_used_pct + "%" : undefined),
      sys.temp_c !== undefined ? stat("Disk free", sys.disk_free_gb !== undefined ? sys.disk_free_gb + " GB" : undefined) : null,
      sys.power_problem ? h("div", { className: "warnline", textContent: "The Pi's power supply is too weak." }) : null, sys.throttled ? h("div", { className: "warnline", textContent: "The Pi is slowing itself down to stay cool." }) : null];
    fill(body, cols("1fr 1fr",
      col(h("div", { className: "card col" }, lab("Your PC"), h("div", { className: "row nowrap" }, h("span", { className: "grow" }, h("b", { textContent: st.hub ? "The PC hub is connected" : "The PC hub isn't answering" }), h("div", { className: "muted small", textContent: "Wake sends a signal over your network. It works when the PC allows it (often wired only)." })),
        btn("Wake the PC", "main", async () => { try { toast((await api("/api/pc/wake", {})).message, "good", 7000); } catch (e) { toast(e.message, "bad", 8000); } }))),
        h("div", { className: "card col" }, lab("This screen"), flip("Sounds", "sound", "1", "0"), flip("Morning page by itself", "morningAuto", "1", "0", "Shows once a day, the first time the screen is used."), flip("Start-up screen", "bootOff", "0", "1", "The energy core while the hub connects."))),
      col(h("div", { className: "card col" }, lab("The Pi"), piRows.some(Boolean) ? piRows : h("span", { className: "muted", textContent: "These show on the Pi itself. This screen isn't the Pi." })),
        h("div", { className: "card col" }, lab("Wired to the pins"), stat("Buzz on a tap", hw.buzz ? "pin set" : "not set up"), stat("Desk light", hw.light ? "pins set" : "not set up"),
          h("span", { className: "muted small", textContent: "Placeholders until you wire them: set hw_buzz_pin and hw_led_pins in config.json on the Pi. Notes are at the top of pi/hardware.py." })))));
  });
}
$("clock").style.cursor = "pointer"; $("clock").setAttribute("role", "button"); $("clock").setAttribute("tabindex", "0"); $("clock").setAttribute("aria-label", "Open controls");
$("clock").onclick = () => (sheetName === "controls" ? closeSheet() : openControls());
$("clock").onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); $("clock").click(); } };

APPS.push(["macros", "Macros", "One big button, several steps", "#fb7185", '<path d="M13 2 4 14h7l-1 8 9-12h-7z"/>', () => openMacros()],
  ["progress", "Progress", "Your level, XP and streak", "#facc15", '<path d="M4 20V10M10 20V4M16 20v-8M22 20H2"/>', () => openProgress()],
  ["controls", "Controls", "Wake the PC, sounds, and what's wired to the Pi", "#94a3b8", '<path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/>', () => openControls()]);
document.addEventListener("DOMContentLoaded", () => { try { const g = APP_GROUPS.find((x) => x.name === "Projects") || APP_GROUPS[0]; for (const id of ["macros", "progress", "controls"]) if (!g.ids.includes(id)) g.ids.push(id); } catch (e) {} });
