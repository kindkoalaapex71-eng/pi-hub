/* Pi Hub - marked-up photos (pi/photomarks.py). A photo note gets a "Mark up" button. The photo opens with its boxes on
   top. Type what to point at and the brain that sees photos draws boxes round it, or drag on the photo to draw one.
   Tap a box to remove it. Boxes are fractions of the photo, so they fit any size. Uses hub.js helpers. */
"use strict";

(() => {
  const COLORS = ["#f59e0b", "#22d3ee", "#f472b6", "#a3e635", "#818cf8", "#fb7185"];

  function openMarks(noteId, title) {
    openSheet("marks", title || "Photo", async (body) => {
      const [info, blob] = await Promise.all([
        api(`/api/photo/${noteId}/marks`),
        fetch(BASE + `/api/photo/${noteId}`, { headers: authHeaders() }).then((r) => { if (!r.ok) throw new Error("The photo couldn't be loaded"); return r.blob(); }),
      ]);
      let marks = info.marks || [], drawing = null;
      const url = URL.createObjectURL(blob);
      const img = h("img", { src: url, alt: title || "Photo", draggable: false, style: "display:block;max-width:100%;max-height:calc(100vh - 230px);user-select:none;-webkit-user-drag:none" });
      const layer = h("div", { style: "position:absolute;inset:0" });
      const stage = h("div", { style: "position:relative;display:inline-block;touch-action:none;cursor:crosshair;border-radius:10px;overflow:hidden" }, img, layer);
      const pct = (v) => (v * 100).toFixed(2) + "%";
      const save = async () => { try { marks = (await api(`/api/photo/${noteId}/marks`, { marks })).marks; } catch (e) { toast(e.message, "bad"); } paint(); };
      const paint = () => {
        fill(layer, marks.map((m, i) => {
          const color = COLORS[i % COLORS.length];
          const box = h("div", { title: (m.label || "Box") + " · tap to remove", style: `position:absolute;left:${pct(m.x)};top:${pct(m.y)};width:${pct(m.w)};height:${pct(m.h)};border:3px solid ${color};border-radius:6px;box-shadow:0 0 0 1px rgba(0,0,0,.5)` },
            m.label ? h("span", { textContent: m.label, style: `position:absolute;left:-3px;bottom:100%;background:${color};color:#111;font-size:13px;font-weight:600;padding:1px 6px;border-radius:4px 4px 0 0;white-space:nowrap;max-width:240px;overflow:hidden;text-overflow:ellipsis` }) : null);
          box.onpointerdown = (e) => e.stopPropagation();
          box.onclick = (e) => { e.stopPropagation(); marks = marks.filter((x) => x !== m); save(); };
          return box;
        }), drawing ? h("div", { style: `position:absolute;left:${pct(drawing.x)};top:${pct(drawing.y)};width:${pct(drawing.w)};height:${pct(drawing.h)};border:3px dashed #fff` }) : null);
        clear.hidden = !marks.length;
      };
      const at = (e) => { const r = img.getBoundingClientRect(); return { x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) }; };
      let start = null;
      stage.onpointerdown = (e) => { start = at(e); drawing = { ...start, w: 0, h: 0 }; stage.setPointerCapture(e.pointerId); };
      stage.onpointermove = (e) => { if (!start) return; const p = at(e); drawing = { x: Math.min(start.x, p.x), y: Math.min(start.y, p.y), w: Math.abs(p.x - start.x), h: Math.abs(p.y - start.y) }; paint(); };
      stage.onpointerup = () => {
        if (!start) return;
        const d = drawing; start = null; drawing = null;
        if (d && d.w > 0.02 && d.h > 0.02) { marks = [...marks, { ...d, label: label.value.trim() }]; label.value = ""; save(); } else paint();
      };
      const what = h("input", { className: "field grow", placeholder: "Point at... (question 3, the resistor, the mitochondria)", maxLength: 200, ariaLabel: "Point at" });
      const find = btn("Point", "main", async () => {
        if (!what.value.trim()) return toast("Say what to point at", "bad");
        try { const out = await api(`/api/photo/${noteId}/point`, { what: what.value }); marks = out.marks; toast(out.said, out.found ? "" : "bad"); what.value = ""; paint(); }
        catch (e) { toast(e.message, "bad"); }
      });
      what.onkeydown = (e) => { if (e.key === "Enter") find.click(); };
      const label = h("input", { className: "field", placeholder: "Name for the next box you draw", maxLength: 60, ariaLabel: "Box name", style: "max-width:280px" });
      const clear = btn("Remove all boxes", "sm", async () => { marks = []; await save(); });
      fill(body, h("div", { className: "col", style: "gap:10px;align-items:flex-start" },
        info.can_point ? h("div", { className: "row nowrap", style: "width:100%;gap:8px" }, what, find)
          : h("span", { className: "muted", textContent: "I can't look at this photo: " + info.why + "." }),
        h("div", { className: "row", style: "gap:8px" }, label, h("span", { className: "muted small", textContent: "Drag on the photo to draw a box. Tap a box to remove it." }), clear),
        stage));
      paint();
      const gone = new MutationObserver(() => { if (!stage.isConnected) { URL.revokeObjectURL(url); gone.disconnect(); } });
      gone.observe(document.body, { childList: true, subtree: true });
    }, { full: true });
  }

  /* a Mark up button on every photo note that has its picture attached */
  const plainCard = noteCard;
  noteCard = (n) => {
    const card = plainCard(n);
    if (n && n.id && /!\[\[[^\]\n]+\.(png|jpe?g|webp)\]\]/i.test(String(n.text || ""))) {
      const row = card.querySelector(".row");
      const b = btn("Mark up", "sm", () => openMarks(n.id, noteTitle(n)));
      b.addEventListener("click", (e) => e.stopPropagation());
      b.style.marginLeft = "auto";
      (row || card).append(b);
    }
    return card;
  };
  window.openMarks = openMarks;
})();
