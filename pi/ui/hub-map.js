/* Pi Hub - World map. One illustrated island with a biome for each realm (art-island.webp, an original picture).
   Every class, project, repo and thing the hub found is a named place on it, and that place's files live there.
   Drag to move, pinch or scroll to zoom. A place you haven't seen yet shows as NEW; a realm you haven't opened is under cloud.
   Nothing is invented: a place exists because something real does. Loads after hub-x.js. */

const MAP = { w: 800, h: 600, seenKey: "mapSeen",
  realms: { school: { c: "#ff9a62", x: 190, y: 152, rx: 96, ry: 62 }, research: { c: "#4ff0b4", x: 520, y: 150, rx: 112, ry: 66 },
    office: { c: "#ffc94d", x: 188, y: 414, rx: 108, ry: 72 }, coding: { c: "#c9a8ff", x: 548, y: 428, rx: 116, ry: 72 } } };
const SVGNS = "http://www.w3.org/2000/svg";
const sv = (tag, attrs, ...kids) => { const e = document.createElementNS(SVGNS, tag); for (const k in attrs || {}) { if (k === "text") e.textContent = attrs[k]; else if (k.startsWith("on")) e[k] = attrs[k]; else e.setAttribute(k, attrs[k]); } e.append(...kids.flat().filter(Boolean)); return e; };
const mapSeen = () => { try { return new Set(JSON.parse(store.get(MAP.seenKey, "[]"))); } catch (e) { return new Set(); } };
const townSize = (n) => n >= 30 ? ["City", 3] : n >= 10 ? ["Town", 2] : n >= 3 ? ["Village", 1] : ["Camp", 0];
const shortName = (s, n = 15) => s.length > n ? s.slice(0, n - 1) + "…" : s;

/* The places of Coding and Office come from the PC and the office; School and Research come from this Pi. */
async function mapTowns() {
  const [mine, repos, office] = await Promise.all([
    api("/api/map").then((d) => d.realms).catch(() => ({ school: [], research: [] })),
    api("/api/code/repos").then((d) => d.repos || []).catch(() => null),
    Promise.all([off("grants"), off("agents"), off("today"), off("hours")]).catch(() => null)]);
  const out = { school: mine.school || [], research: mine.research || [], coding: [], office: [] }, away = {};
  if (repos) out.coding = repos.map((r) => ({ id: "coding:" + r.name, name: r.name, realm: "coding", kind: "repo", go: ["coding", r.name], count: r.changed || 0, founded: null, sub: r.last || "", lazy: "repo" }));
  else away.coding = "Your PC is off, so its places are hidden.";
  if (office) { const [g, a, t, hrs] = office;
    out.office = [
      { id: "office:Grants", name: "Grants", realm: "office", kind: "found by the team", go: ["office", "grants"], count: g.grants.length, files: g.grants.map((x) => ({ type: x.status || "Grant", title: x.name, go: ["office", "grants"] })) },
      { id: "office:Team", name: "Team", realm: "office", kind: "your agents", go: ["office", "team"], count: a.length, files: a.map((x) => ({ type: x.role || "Agent", title: String(x.name || "").replace(/^Agent\s+/, ""), go: ["office", "team"] })) },
      { id: "office:Today", name: "Today", realm: "office", kind: "the office's list", go: ["office", "today"], count: t.items.filter((x) => !x.done).length, files: t.items.filter((x) => !x.done).map((x) => ({ type: x.kind, title: x.title, go: ["office", "today"] })) },
      { id: "office:Volunteers", name: "Volunteers", realm: "office", kind: "people and hours", go: ["office", "people"], count: hrs.members.length, files: hrs.members.map((x) => ({ type: x.group || "Volunteer", title: x.name, go: ["office", "people"] })) },
    ].filter((x) => x.count);
  } else away.office = "The office isn't connected, so most of its places are hidden.";
  out.office.push(...(mine.office || []));                 // the office's memory lives on this Pi, so it shows even when the office is off
  return { towns: out, away };
}

/* A named place: a pin and a bold label, bigger the more files live there. */
function drawPlace(t, x, y, color, isNew, flip) {
  const [, lvl] = townSize(t.count), size = 11.5 + lvl * 1.6, ly = flip ? -15 - lvl : 22 + lvl * 1.5;
  const g = sv("g", { class: "place" + (isNew ? " new" : ""), transform: `translate(${x.toFixed(1)},${y.toFixed(1)})`, tabindex: 0, role: "button", "aria-label": `${t.name}, ${t.count} files` });
  const inn = sv("g", { class: "pin-in" }); g.append(inn);
  inn.append(sv("circle", { r: 24, class: "hit" }), sv("circle", { r: 13, class: "ping" }),
    sv("path", { d: "M0 -11 L8 0 L0 11 L-8 0 Z", class: "pin", fill: color, transform: `scale(${1 + lvl * .14})` }), sv("circle", { r: 2.6 + lvl * .4, fill: "#fff" }),
    sv("text", { y: ly, "text-anchor": "middle", class: "pname", "font-size": size, text: shortName(t.name).toUpperCase() }),
    sv("text", { y: ly + (flip ? -size + 1 : 11), "text-anchor": "middle", class: "pcount", text: `${t.count} FILE${t.count === 1 ? "" : "S"}` }));
  if (isNew) inn.append(sv("g", { transform: `translate(11,${-19})`, class: "newflag" }, sv("rect", { x: 0, y: -8, width: 30, height: 14, rx: 3, transform: "skewX(-10)" }), sv("text", { x: 14, y: 2.5, "text-anchor": "middle", text: "NEW" })));
  return g;
}

function openMap() {
  openSheet("map", "World map", async (body, tools) => {
    const stage = h("div", { className: "mapstage" }), panel = h("div", { className: "mappanel" });
    $("sheetBody").style.padding = "4px 20px 16px";
    fill(body, h("div", { className: "mapwrap" }, stage, panel));
    fill(stage, h("div", { className: "skel", style: "height:100%" })); fill(panel, h("div", { className: "skel", style: "height:120px" }), h("div", { className: "skel", style: "height:220px" }));
    const { towns, away } = await mapTowns(); if (sheetName !== "map") return;
    const worlds = typeof worldsDiscovered === "function" ? worldsDiscovered() : new Set(Object.keys(REALMS)), seen = mapSeen(), first = !store.get(MAP.seenKey, "");
    const all = Object.values(towns).flat(), fresh = first ? [] : all.filter((t) => !seen.has(t.id));

    const svg = sv("svg", { viewBox: `0 0 ${MAP.w} ${MAP.h}`, class: "isleover", role: "img", "aria-label": "Map of your worlds" });
    svg.append(sv("defs", {}, sv("filter", { id: "cloudblur", x: "-30%", y: "-30%", width: "160%", height: "160%" }, sv("feGaussianBlur", { stdDeviation: 9 }))));
    const grid = sv("g", { class: "grid" });                                              // lettered squares, like a game map
    for (let i = 1; i < 8; i++) grid.append(sv("line", { x1: i * 100, y1: 0, x2: i * 100, y2: MAP.h }));
    for (let j = 1; j < 6; j++) grid.append(sv("line", { x1: 0, y1: j * 100, x2: MAP.w, y2: j * 100 }));
    for (let i = 0; i < 8; i++) grid.append(sv("text", { x: i * 100 + 50, y: 16, "text-anchor": "middle", text: "ABCDEFGH"[i] }));
    for (let j = 0; j < 6; j++) grid.append(sv("text", { x: 10, y: j * 100 + 55, "text-anchor": "middle", text: String(j + 1) }));
    svg.append(grid);

    let current = null, moved = false;
    const pick = (t) => { current = t; svg.querySelectorAll(".place").forEach((e) => e.classList.remove("on")); const el = svg.querySelector(`[data-id="${CSS.escape(t.id)}"]`); if (el) el.classList.add("on"); showTown(t); };
    for (const k of Object.keys(REALMS)) {
      const r = MAP.realms[k], list = towns[k] || [], found = worlds.has(k), shown = [...list].sort((a, b) => b.count - a.count).slice(0, 12), more = list.length - shown.length, land = sv("g", { class: "land" });
      if (!found) {                                                                          // not opened yet: under cloud
        const cloud = sv("g", { class: "cloud", filter: "url(#cloudblur)" });
        [[0, 0, 1], [-.55, -.25, .7], [.55, -.2, .72], [-.45, .4, .66], [.5, .42, .68], [0, -.55, .6], [0, .6, .6], [-.95, .05, .5], [.95, .1, .5]].forEach(([dx, dy, s]) => cloud.append(sv("ellipse", { cx: r.x + dx * r.rx, cy: r.y + dy * r.ry, rx: r.rx * s * .82, ry: r.ry * s * .9 })));
        land.append(cloud, sv("text", { x: r.x, y: r.y + 4, "text-anchor": "middle", class: "fogq", text: "???" }), sv("text", { x: r.x, y: r.y + 24, "text-anchor": "middle", class: "fogt", text: `OPEN ${REALMS[k].toUpperCase()} TO DISCOVER IT` }));
        svg.append(land); continue;
      }
      land.append(sv("text", { x: r.x, y: r.y - r.ry - 20, "text-anchor": "middle", class: "rname", fill: r.c, text: REALMS[k].toUpperCase() }));
      if (!list.length) land.append(sv("text", { x: r.x, y: r.y + 4, "text-anchor": "middle", class: "fogt", text: away[k] ? "OUT OF REACH RIGHT NOW" : "NOTHING HERE YET" }));
      const n = shown.length, inner = n > 8 ? 3 : n > 5 ? 2 : 0;
      shown.forEach((t, i) => {
        let x = r.x, y = r.y;
        if (n > 1) { const ring = i < inner ? inner : n - inner, j = i < inner ? i : i - inner, f = i < inner ? .34 : n > 8 ? 1.12 : n > 5 ? 1 : .72, a = (j / ring) * Math.PI * 2 + (i < inner ? 0 : n === 2 ? 0 : -Math.PI / 2 + (n > 5 ? .3 : 0)); x = r.x + Math.cos(a) * r.rx * f; y = r.y + (n > 5 ? 12 : 0) + Math.sin(a) * r.ry * (n > 8 ? f * .9 : f); }
        const g = drawPlace(t, x, y, r.c, fresh.includes(t), y < r.y - 8 && n > 3);
        g.dataset.id = t.id; g.style.setProperty("--i", i); if (i >= (n > 8 ? 4 : 5)) g.classList.add("minor");
        g.onclick = () => { if (!moved) pick(t); }; g.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(t); } };
        land.append(g);
      });
      if (more > 0) land.append(sv("text", { x: r.x, y: r.y + r.ry + 44, "text-anchor": "middle", class: "pcount", text: `+ ${more} MORE IN ${REALMS[k].toUpperCase()}` }));
      svg.append(land);
    }
    if (typeof lastRealm === "string" && MAP.realms[lastRealm] && worlds.has(lastRealm)) { const r = MAP.realms[lastRealm];              // where you were last
      svg.append(sv("g", { class: "you", transform: `translate(${r.x - r.rx - 6},${r.y - r.ry + 4})` }, sv("circle", { r: 12, class: "pulse" }), sv("path", { d: "M0 -9 L7 8 L0 4 L-7 8 Z" }), sv("text", { y: 22, "text-anchor": "middle", text: "YOU" }))); }

    /* drag to move, pinch or scroll to zoom */
    const world = h("div", { className: "mapworld" }, h("div", { className: "mapisle" }, h("img", { src: "art-island.webp", alt: "", draggable: false }), svg)), view = { s: 1, x: 0, y: 0 }, ptrs = new Map();
    const clamp = () => { const b = stage.getBoundingClientRect(), mx = (view.s - 1) * b.width / 2, my = (view.s - 1) * b.height / 2; view.x = Math.max(-mx, Math.min(mx, view.x)); view.y = Math.max(-my, Math.min(my, view.y)); world.style.transform = `translate(${view.x}px, ${view.y}px) scale(${view.s})`; svg.style.setProperty("--k", (1 / Math.pow(view.s, .62)).toFixed(3)); stage.classList.toggle("zoomed", view.s > 1.02); };
    const zoom = (k, cx, cy) => { const b = stage.getBoundingClientRect(), ox = (cx ?? b.left + b.width / 2) - b.left - b.width / 2, oy = (cy ?? b.top + b.height / 2) - b.top - b.height / 2, s = Math.max(1, Math.min(3.2, view.s * k)), q = s / view.s; view.x = ox - (ox - view.x) * q; view.y = oy - (oy - view.y) * q; view.s = s; clamp(); };
    stage.onwheel = (e) => { e.preventDefault(); zoom(e.deltaY < 0 ? 1.18 : 1 / 1.18, e.clientX, e.clientY); };
    stage.onpointerdown = (e) => { ptrs.set(e.pointerId, [e.clientX, e.clientY]); moved = false; };
    stage.onpointermove = (e) => { const was = ptrs.get(e.pointerId); if (!was) return; const pts = [...ptrs.values()];
      if (ptrs.size === 2) { const other = [...ptrs.entries()].find(([id]) => id !== e.pointerId)[1], d0 = Math.hypot(was[0] - other[0], was[1] - other[1]), d1 = Math.hypot(e.clientX - other[0], e.clientY - other[1]); if (d0 > 0) zoom(d1 / d0, (e.clientX + other[0]) / 2, (e.clientY + other[1]) / 2); moved = true; }
      else if (pts.length === 1) { const dx = e.clientX - was[0], dy = e.clientY - was[1]; if (moved || Math.hypot(dx, dy) > 6) { moved = true; const sc = stage.getBoundingClientRect().width / stage.offsetWidth; view.x += dx / sc; view.y += dy / sc; clamp(); } else return; }
      ptrs.set(e.pointerId, [e.clientX, e.clientY]); };
    stage.onpointerup = stage.onpointercancel = stage.onpointerleave = (e) => { ptrs.delete(e.pointerId); setTimeout(() => { if (!ptrs.size) moved = false; }, 0); };
    const flyTo = (t) => { const r = MAP.realms[t.realm], b = stage.getBoundingClientRect(), sc = b.width / stage.offsetWidth; view.s = 1.9; const iw = Math.min(stage.offsetWidth, stage.offsetHeight * 4 / 3), ih = iw * 3 / 4; view.x = -(r.x / MAP.w - .5) * iw * view.s; view.y = -(r.y / MAP.h - .5) * ih * view.s; clamp(); };
    fill(stage, world, h("div", { className: "mapzoom" }, h("button", { type: "button", textContent: "+", ariaLabel: "Zoom in", onclick: () => zoom(1.4) }), h("button", { type: "button", textContent: "−", ariaLabel: "Zoom out", onclick: () => zoom(1 / 1.4) }), h("button", { type: "button", className: "wide", textContent: "Whole island", onclick: () => { view.s = 1; view.x = view.y = 0; clamp(); } })),
      h("div", { className: "mapcompass", innerHTML: '<svg viewBox="0 0 40 40"><circle cx="20" cy="20" r="18"/><path d="M20 5 L25 20 L20 17 L15 20 Z" class="n"/><path d="M20 35 L15 20 L20 23 L25 20 Z"/><text x="20" y="4.5">N</text></svg>' }));

    const overview = () => { const total = all.reduce((a, t) => a + t.count, 0);
      fill(panel, h("div", { className: "card" }, lab("Your island"), h("div", { className: "nums tiles" }, [["Places", all.length], ["Files", total], ["Worlds", `${[...worlds].filter((k) => REALMS[k]).length}/4`], ["New", fresh.length]].map(([k, v]) => h("div", {}, h("span", { className: "k", textContent: k }), h("b", { textContent: String(v) }))))),
        fresh.length ? h("div", { className: "card accent" }, lab("Just discovered"), fresh.slice(0, 6).map((t) => h("button", { type: "button", className: "fileline", onclick: () => { flyTo(t); pick(t); } }, h("span", { className: "ftype", textContent: REALMS[t.realm] }), h("b", { textContent: t.name })))) : null,
        h("div", { className: "card" }, lab("Jump to a world"), h("div", { className: "row" }, Object.keys(REALMS).map((k) => h("button", { type: "button", className: "tag pickq", style: `border-color:${MAP.realms[k].c}`, textContent: REALMS[k], onclick: () => flyTo({ realm: k }) })))),
        Object.values(away).map((m) => h("div", { className: "muted small", textContent: m })),
        h("div", { className: "muted small", textContent: all.length ? "Tap a place to see the files that live there. Drag to move, pinch or scroll to zoom." : "Nothing here yet. Add a class or start a project and the first place appears." })); };
    const readNote = async (f) => { try { const n = await api("/api/notes/" + f.note), body = String(n.text || ""); openReader([{ title: f.title, text: body.startsWith(f.title) ? body.slice(f.title.length).trim() : body }], 0); } catch (e) { toast(plain(e), "bad"); } };
    async function showTown(t) {
      const [size] = townSize(t.count), r = MAP.realms[t.realm], list = h("div", { className: "filelist" });
      fill(panel, h("div", { className: "card townhead", style: `--tc:${r.c}` }, h("span", { className: "k", textContent: `${REALMS[t.realm]} · ${size}` }), h("h2", { textContent: t.name }),
          h("div", { className: "muted small", textContent: [t.kind === "found" ? "found on your school pages" : t.kind, t.founded ? "founded " + new Date(t.founded * 1000).toLocaleDateString([], { month: "short", day: "numeric", year: "numeric" }) : null, t.sub].filter(Boolean).join(" · ") }),
          h("div", { className: "row" }, btn("Go there", "main sm", async () => { closeSheet(); go(...t.go); }), btn("Back", "sm", async () => { current = null; svg.querySelectorAll(".place").forEach((e) => e.classList.remove("on")); overview(); }))),
        h("div", { className: "row nowrap needhead" }, h("h1", { className: "sm grow", textContent: "Files that live here" }), h("span", { className: "countchip calm", textContent: String(t.count) })), list);
      let files = t.files;
      if (!files && t.lazy === "repo") { fill(list, h("div", { className: "skel" }), h("div", { className: "skel" }));
        try { const d = await api(`/api/code/repos/${encodeURIComponent(t.name)}/changes`); files = [...(d.files || []).map((f) => ({ type: "Changed", title: f.path || f.file || String(f), go: ["coding", t.name, "changes"] })), ...(d.commits || []).map((c) => ({ type: "Commit", title: c.subject, go: ["coding", t.name, "changes"], when: c.when }))]; }
        catch (e) { files = []; }
        if (current !== t) return; }
      fill(list, (files || []).length ? files.map((f) => h("button", { type: "button", className: "fileline", onclick: () => f.note ? readNote(f) : (closeSheet(), go(...f.go)) }, h("span", { className: "ftype", textContent: f.type }), h("b", { textContent: f.title }), f.when ? h("small", { textContent: ago(f.when) }) : null))
        : h("div", { className: "muted", textContent: "Nothing lives here yet." }), t.count > (files || []).length && (files || []).length ? h("div", { className: "muted small", textContent: `and ${t.count - files.length} more inside` }) : null);
    }
    overview();
    fill(tools, h("span", { className: "countchip" + (fresh.length ? "" : " calm"), textContent: fresh.length ? `${fresh.length} new` : `${all.length} places` }));
    if (fresh.length) { toast(fresh.length === 1 ? `New place discovered: ${fresh[0].name}` : `${fresh.length} new places discovered`, "good", 4000); if (typeof party === "function") party(); if (typeof chime === "function") chime(); }
    store.set(MAP.seenKey, JSON.stringify(all.map((t) => t.id)));
    mapDot();
  }, { full: true });
}

/* A Map button in the top bar, with a dot when there's a place you haven't seen. */
const mapBtn = h("button", { type: "button", id: "mapBtn", title: "World map", onclick: () => openMap() }, h("span", { innerHTML: '<svg viewBox="0 0 24 24"><path d="M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2zM9 4v14M15 6v14"/></svg>' }), "Map", h("i"));
$("lPc").before(mapBtn);
async function mapDot() {
  try { const seen = mapSeen(), d = (await api("/api/map")).realms; mapBtn.classList.toggle("new", !!store.get(MAP.seenKey, "") && Object.values(d).flat().some((t) => !seen.has(t.id))); } catch (e) {}
}
setTimeout(mapDot, 4000); setInterval(mapDot, 120000);
if (typeof APPS !== "undefined") APPS.unshift(["map", "World map", "Every class, project and repo is a place", "#2ee6a0", '<path d="M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2zM9 4v14M15 6v14"/>', () => openMap()]);
