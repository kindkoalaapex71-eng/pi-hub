/* Pi Hub - Devices and Pages.
   Devices: add a gadget you built (an ESP32 button, a pen, a sensor). It gets its own key and starter code, and can
   only press, send a note, or send pen strokes. Pages: endless handwritten pages saved on this Pi, with history.
   Any stylus works; once a real pen is seen, your hand scrolls the page and never draws.
   Loaded after hub-extras.js. */

/* =====================================================  DEVICES  ===================================================== */
function openDevices() {
  openSheet("devices", "Devices", async (body) => {
    const paint = (d) => {
      const name = h("input", { className: "field grow", placeholder: "Name it, e.g. Pocket button", autocomplete: "off" }), kind = h("select", { className: "field" }, Object.entries(d.kinds).map(([k, v]) => new Option(v, k)));
      const add = btn("Add it", "main", async () => { if (!name.value.trim()) return toast("Give it a name first", "bad"); paint(await api("/api/devices", { name: name.value.trim(), kind: kind.value })); });
      const fresh = d.new ? h("div", { className: "card accent" }, h("h2", { textContent: "Its key and starter code" }),
        h("div", { textContent: "This is the only time the key is shown. The code below already has it and this Pi's address in it. Copy it onto the device (MicroPython on an ESP32)." }),
        h("textarea", { className: "field code", readOnly: true, value: d.new.code, onfocus: (e) => e.target.select() }),
        h("div", { className: "muted small", textContent: "The code follows MicroPython's published way of doing this. It hasn't been run on a real board from here, so expect to adjust the pin for your board." })) : null;
      const door = d.door ? h("div", { className: "card" }, h("div", { className: "row nowrap" }, h("span", { className: "grow" }, h("b", { textContent: "Device door is open" }), h("div", { className: "muted small", textContent: `Devices on your Wi-Fi reach the hub at ${d.address}. Only devices with a key get in, and only to send a press, a note or pen strokes.` })),
          btn("Close it", "sm", async () => paint(await api("/api/devices/door", { on: false })))))
        : h("div", { className: "card accent" }, h("h2", { textContent: "The device door is closed" }), h("div", { textContent: "Devices need their own way in, separate from the rest of the hub. Opening it lets gadgets on your Wi-Fi send a button press, a note or pen strokes, and nothing else. Each one needs its own key." }),
          h("div", { className: "row" }, btn("Open the device door", "main", async () => paint(await api("/api/devices/door", { on: true })))));
      const list = d.devices.length ? d.devices.map((v) => { const say = h("input", { className: "field grow", placeholder: "A message for it to pick up", autocomplete: "off" });
          return h("div", { className: "card flat" }, h("div", { className: "row nowrap" }, h("h2", { className: "grow", textContent: v.name }), tag(v.kind_name), tag(v.last_seen ? "Seen " + ago(v.last_seen) : "Never seen", v.last_seen && v.last_seen > Date.now() / 1000 - 600 ? "ok" : "")),
            v.last_event ? h("div", { className: "muted", textContent: v.last_event + (v.waiting ? ` · ${v.waiting} message${v.waiting > 1 ? "s" : ""} waiting for it` : "") }) : null,
            h("div", { className: "row nowrap" }, say, btn("Queue it", "sm", async () => { if (!say.value.trim()) return toast("Type the message first", "bad"); paint(await api(`/api/devices/${v.id}/say`, { text: say.value.trim() })); toast("It picks this up next time it checks in", "good"); }),
              btn("Remove", "sm", async (b) => { if (b.dataset.sure) paint(await api(`/api/devices/${v.id}/delete`, {})); else { b.dataset.sure = 1; b.textContent = "Tap again"; } }))); })
        : [empty("No devices yet", d.door ? "Add one on the left. It gets a key and code to copy onto it." : "Open the device door first, then add one.")];
      const events = d.events.length ? h("div", { className: "card" }, lab("Just now"), d.events.map((e) => h("div", { className: "row nowrap" }, tag({ button: "Press", note: "Note", strokes: "Pen" }[e.type] || e.type, "acc"), h("span", { className: "grow", textContent: `${e.name}${e.text ? ": " + e.text : ""}` }), h("small", { className: "muted", textContent: ago(e.at) }))),
        h("div", { className: "row" }, btn("Got it", "sm", async () => { paint(await api("/api/devices/seen", {})); readDevices(); }))) : null;
      fill(body, cols("430px 1fr", col(door, d.door ? h("div", { className: "card col" }, lab("Add a device"), h("div", { className: "row nowrap" }, name, kind), add) : null, events), col(scroll(fresh, list))));
    };
    paint(await api("/api/devices"));
  }, { full: true });
}

/* a button press or a note from a device shows on the island */
async function readDevices() {
  let d; try { d = await api("/api/devices"); } catch (e) { return; }
  const e = (d.events || [])[0];
  islandShow("device", e ? { kind: "live", text: e.type === "button" ? `${e.name} was pressed` : e.type === "note" ? `${e.name} sent a note` : `${e.name} is writing`, sub: e.text || "Tap to see it", run: () => (e.type === "strokes" ? openInk() : e.type === "note" ? (api("/api/devices/seen", {}).then(readDevices), go("office", "inbox")) : openDevices()) } : null);
}
readDevices(); setInterval(readDevices, 8000);

/* =====================================================  PAGES (ink)  ===================================================== */
const INK_W = 1100;
function openInk(openId) {
  openSheet("ink", "Pages", async (body, tools) => {
    const side = h("div", { className: "col inkside" }), wrap = h("div", { className: "inkwrap" }), cv = h("canvas", { className: "inkcanvas", width: INK_W, height: 1400 }), cx = cv.getContext("2d");
    wrap.append(cv);
    let doc = null, strokes = [], live = null, pan = null, color = "#1c2942", size = 3.5, erasing = false, dirty = false, timer = 0, undone = [], lastSync = 0;
    const draw = (s) => { const p = s.p; if (!p.length) return; cx.strokeStyle = cx.fillStyle = s.c; cx.lineCap = cx.lineJoin = "round";
      if (p.length === 1) { cx.beginPath(); cx.arc(p[0][0], p[0][1], s.s / 2, 0, 7); cx.fill(); return; }
      for (let i = 1; i < p.length; i++) { cx.lineWidth = s.s * (0.45 + 1.1 * (p[i][2] ?? 0.5)); cx.beginPath(); cx.moveTo(p[i - 1][0], p[i - 1][1]); cx.lineTo(p[i][0], p[i][1]); cx.stroke(); } };
    const redraw = () => { cx.fillStyle = "#fbfaf4"; cx.fillRect(0, 0, cv.width, cv.height); cx.strokeStyle = "#e4e0d2"; cx.lineWidth = 1; for (let y = 60; y < cv.height; y += 44) { cx.beginPath(); cx.moveTo(0, y); cx.lineTo(cv.width, y); cx.stroke(); } strokes.forEach(draw); };
    const grow = (y) => { if (y > cv.height - 500) { cv.height = Math.ceil((y + 1200) / 100) * 100; redraw(); } };       // endless: the page gets longer as you near the bottom
    const save = async () => { if (!doc || !dirty) return; dirty = false; const sent = strokes.length; try { await api(`/api/ink/${doc.id}`, { strokes }); lastSync = Date.now(); status.textContent = `Saved · ${sent} strokes`; } catch (e) { dirty = true; status.textContent = "Not saved yet. It will try again."; } };
    const touch = () => { dirty = true; status.textContent = "Saving…"; clearTimeout(timer); timer = setTimeout(save, 1200); };
    const at = (e) => { const r = cv.getBoundingClientRect(); return [Math.round((e.clientX - r.left) * (cv.width / r.width) * 10) / 10, Math.round((e.clientY - r.top) * (cv.height / r.height) * 10) / 10, e.pointerType === "pen" ? Math.round((e.pressure || 0.5) * 100) / 100 : 0.5]; };
    const rub = (pt) => { const before = strokes.length; strokes = strokes.filter((s) => !s.p.some((p) => Math.hypot(p[0] - pt[0], p[1] - pt[1]) < 14)); if (strokes.length !== before) { redraw(); touch(); } };
    const writes = (e) => e.pointerType !== "touch" || !penSeen;          // once a pen has been seen, a hand never draws: it scrolls
    cv.onpointerdown = (e) => { if (!doc) return; if (e.pointerType === "pen" && !penSeen) { penSeen = true; store.set("penSeen", true); cv.classList.add("penonly"); toast("Pen found. Your hand scrolls the page now and never draws.", "good"); }
      if (!writes(e)) { pan = { id: e.pointerId, y: e.clientY }; return; }               // a hand, after a pen was seen: it moves the page
      e.preventDefault(); cv.setPointerCapture(e.pointerId); const pt = at(e);
      if (erasing || e.buttons === 32) return (live = { erase: true }, rub(pt));
      live = { c: color, s: size, p: [pt] }; strokes.push(live); undone = []; draw(live); };
    cv.onpointermove = (e) => { if (pan && e.pointerId === pan.id) { wrap.scrollTop -= e.clientY - pan.y; pan.y = e.clientY; return; }
      if (!live || !writes(e)) return; for (const ev of (e.getCoalescedEvents ? e.getCoalescedEvents() : [e])) { const pt = at(ev);
        if (live.erase) { rub(pt); continue; } const last = live.p[live.p.length - 1]; if (Math.hypot(pt[0] - last[0], pt[1] - last[1]) < 1.2) continue; live.p.push(pt); draw({ c: live.c, s: live.s, p: [last, pt] }); grow(pt[1]); } };
    cv.onpointerup = cv.onpointercancel = (e) => { if (pan && e.pointerId === pan.id) { pan = null; return; } if (live && !live.erase) touch(); live = null; };
    if (penSeen) cv.classList.add("penonly");
    const status = h("span", { className: "muted small", textContent: "" });
    const swatch = (c) => h("button", { type: "button", className: "inkdot" + (c === color && !erasing ? " on" : ""), style: `background:${c}`, ariaLabel: "Ink colour", onclick: () => { color = c; erasing = false; paintTools(); } });
    const paintTools = () => fill(tools, ["#1c2942", "#c2410c", "#15803d", "#1d4ed8"].map(swatch),
      seg([["3.5", "Fine"], ["7", "Bold"]], String(size), (v) => { size = Number(v); erasing = false; paintTools(); }),
      h("button", { type: "button", className: "btn sm" + (erasing ? " main" : ""), textContent: "Eraser", onclick: () => { erasing = !erasing; paintTools(); } }),
      btn("Undo", "sm", async () => { const s = strokes.pop(); if (s) { undone.push(s); redraw(); touch(); } }), btn("Redo", "sm", async () => { const s = undone.pop(); if (s) { strokes.push(s); draw(s); touch(); } }),
      btn("History", "sm", async () => history()), btn("Up", "sm", async () => wrap.scrollBy({ top: -420, behavior: "smooth" })), btn("Down", "sm", async () => { grow(wrap.scrollTop + wrap.clientHeight + 420); wrap.scrollBy({ top: 420, behavior: "smooth" }); }), status);
    const open = async (id) => { await save(); doc = (await api(`/api/ink/${id}`)).page; strokes = doc.strokes; undone = []; cv.height = Math.max(1400, doc.height || 1400); redraw(); wrap.scrollTop = 0; lastSync = Date.now(); store.set("inkLast", id);
      status.textContent = `${strokes.length} strokes`; $("sheetTitle").textContent = doc.title; list(); };
    const history = async () => { if (!doc) return; await save(); const d = (await api(`/api/ink/${doc.id}`)).page;
      fill(side, btn("‹ Back to pages", "sm", async () => list()), lab("Older versions of this page"),
        d.versions.length ? d.versions.map((v) => h("button", { type: "button", className: "card pick", onclick: async () => { doc = (await api(`/api/ink/${doc.id}/restore`, { version: v.id })).page; strokes = doc.strokes; redraw(); toast("Brought back. The version you just had is kept too.", "good"); list(); } },
          h("b", { textContent: when(v.at) }), h("div", { className: "muted", textContent: `${v.strokes} strokes` }))) : h("div", { className: "muted", textContent: "No older versions yet. One is kept every few minutes while you write." })); };
    const list = async () => { const pages = (await api("/api/ink")).pages;
      fill(side, btn("New page", "main", async () => { const d = await api("/api/ink", {}); await open(d.page.id); }),
        pages.map((p) => h("button", { type: "button", className: "card pick" + (doc && p.id === doc.id ? " on" : ""), onclick: () => open(p.id) }, h("b", { textContent: p.title }), h("div", { className: "muted small", textContent: `${p.strokes} strokes · ${ago(p.updated)}` }))),
        doc ? h("div", { className: "row" }, btn("Rename", "sm", async () => { const box = h("input", { className: "field", value: doc.title }); const ok = btn("Save name", "main sm", async () => { doc = { ...doc, ...(await api(`/api/ink/${doc.id}`, { title: box.value })).page }; $("sheetTitle").textContent = doc.title; list(); }); side.append(box, ok); box.focus(); }),
          btn("Delete page", "sm", async (b) => { if (b.dataset.sure) { await api(`/api/ink/${doc.id}/delete`, {}); doc = null; strokes = []; redraw(); list(); } else { b.dataset.sure = 1; b.textContent = "Tap again to delete"; } })) : null); return pages; };
    fill(body, cols("250px 1fr", side, wrap)); body.style.padding = "10px"; paintTools(); redraw();
    const pages = await list();
    const first = openId || store.get("inkLast", 0);
    if (pages.find((p) => p.id === first)) await open(first); else if (pages.length) await open(pages[0].id); else status.textContent = "Tap New page to start.";
    const sync = setInterval(async () => { if (sheetName !== "ink") return clearInterval(sync);             // strokes from a pen device arrive here while you watch
      if (!doc || dirty || live || Date.now() - lastSync < 2500) return; try { const d = (await api(`/api/ink/${doc.id}`)).page; if (d.strokes.length !== strokes.length && !dirty && !live) { strokes = d.strokes; cv.height = Math.max(cv.height, d.height || 0); redraw(); status.textContent = `${strokes.length} strokes`; } lastSync = Date.now(); } catch (e) {} }, 3000);
  }, { full: true });
}

APPS.push(["devices", "Devices", "Your own gadgets: a pocket button, a pen, a sensor", "#34d399", '<rect x="7" y="3" width="10" height="18" rx="2"/><path d="M11 18h2M4 9v6M20 9v6"/>', () => openDevices()],
  ["ink", "Pages", "Endless handwritten pages with history. Pen only once a pen is seen", "#f59e0b", '<path d="M4 20l4-1 11-11-3-3L5 16zM14 7l3 3"/>', () => openInk()]);
document.addEventListener("DOMContentLoaded", () => { try { const g = APP_GROUPS.find((x) => x.name === "Projects") || APP_GROUPS[0]; for (const id of ["ink", "devices"]) if (!g.ids.includes(id)) g.ids.push(id); } catch (e) {} });
