/* Pi Hub - World map. A cartoon sea with an island for each realm. Every class, project, repo and thing the hub found
   is its own piece of land with a little building on it, and the island grows a new piece each time you add one.
   Pieces keep their spot: a new one always joins at the edge (the order is remembered on this screen).
   Buildings grow with the files inside: tent, cottage, two houses, then a tower.
   While the map is open it checks for new things every 12 seconds and builds them in front of you.
   Drag to move, pinch or scroll to zoom. A realm you haven't opened is under cloud.
   Nothing is invented: a piece exists because something real does. Loads after hub-x.js. */

const MAP = { w: 800, h: 600, seenKey: "mapSeen", orderKey: "mapOrder", every: 12000, reach: 128,
  realms: { school: { c: "#ff8a5b", x: 205, y: 168 }, research: { c: "#33c7a0", x: 595, y: 168 },
    office: { c: "#ffbe3d", x: 205, y: 438 }, coding: { c: "#9b7bff", x: 595, y: 438 } } };
const SVGNS = "http://www.w3.org/2000/svg";
const sv = (tag, attrs, ...kids) => { const e = document.createElementNS(SVGNS, tag); for (const k in attrs || {}) { if (k === "text") e.textContent = attrs[k]; else if (k.startsWith("on")) e[k] = attrs[k]; else e.setAttribute(k, attrs[k]); } e.append(...kids.flat().filter(Boolean)); return e; };
const mapSeen = () => { try { return new Set(JSON.parse(store.get(MAP.seenKey, "[]"))); } catch (e) { return new Set(); } };
const townSize = (n) => n >= 30 ? ["City", 3] : n >= 10 ? ["Town", 2] : n >= 3 ? ["Village", 1] : ["Camp", 0];
const shortName = (s, n = 16) => s.length > n ? s.slice(0, n - 1) + "…" : s;
const hashOf = (s) => { let x = 2166136261; for (const ch of String(s)) { x ^= ch.charCodeAt(0); x = Math.imul(x, 16777619); } return (x >>> 0) / 4294967296; };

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

/* Where each piece sits: in the order it first appeared, so a new one always joins at the edge and nothing moves. */
function mapOrder(towns) {
  let saved = {};
  try { saved = JSON.parse(store.get(MAP.orderKey, "{}")) || {}; } catch (e) {}
  const out = {};
  for (const k of Object.keys(MAP.realms)) {
    const ids = new Set((towns[k] || []).map((t) => t.id)), keep = (saved[k] || []).filter((id) => ids.has(id));
    const add = (towns[k] || []).filter((t) => !keep.includes(t.id)).sort((a, b) => (a.founded || 9e12) - (b.founded || 9e12) || a.name.localeCompare(b.name)).map((t) => t.id);
    out[k] = keep.concat(add);
  }
  store.set(MAP.orderKey, JSON.stringify(out));
  return out;
}

/* Hex spots around the island's middle: the first piece in the middle, then ring after ring. */
function hexSpots(n) {
  const dirs = [[1, 0], [1, -1], [0, -1], [-1, 0], [-1, 1], [0, 1]], out = [[0, 0]];
  for (let k = 1; out.length < n; k++) {
    let q = -k, r = k;                                     // start on ring k
    for (let side = 0; side < 6 && out.length < n; side++) for (let j = 0; j < k && out.length < n; j++) { out.push([q, r]); q += dirs[side][0]; r += dirs[side][1]; }
  }
  return out;
}
const ringsFor = (n) => { let r = 0; while (1 + 3 * r * (r + 1) < n) r++; return r; };

/* A little cartoon building. Its look comes from the realm, its size from how many files live there. */
function building(realm, lvl, color, s) {
  const k = s / 30, g = sv("g", { class: "bld", transform: `scale(${k.toFixed(3)})` }), ink = "#33405a";
  const house = (x, w, hgt, roof) => {
    const top = -hgt;
    const parts = [sv("rect", { x: x - w / 2, y: top, width: w, height: hgt, rx: 2.5, fill: "#fff8ec", stroke: ink, "stroke-width": 2.2 })];
    if (roof === "dome") parts.push(sv("path", { d: `M${x - w / 2 - 2} ${top} A ${w / 2 + 2} ${w / 2 + 2} 0 0 1 ${x + w / 2 + 2} ${top} Z`, fill: color, stroke: ink, "stroke-width": 2.2, "stroke-linejoin": "round" }));
    else if (roof === "flat") parts.push(sv("rect", { x: x - w / 2 - 2, y: top - 5, width: w + 4, height: 6, rx: 2, fill: color, stroke: ink, "stroke-width": 2.2 }),
      sv("circle", { cx: x, cy: top - 12, r: 4.2, fill: "#fff8ec", stroke: ink, "stroke-width": 2 }), sv("circle", { cx: x, cy: top - 12, r: 1.4, fill: ink }));
    else parts.push(sv("path", { d: `M${x - w / 2 - 3} ${top + 1} L${x} ${top - w * .62} L${x + w / 2 + 3} ${top + 1} Z`, fill: color, stroke: ink, "stroke-width": 2.2, "stroke-linejoin": "round" }));
    if (roof === "chimney") parts.unshift(sv("rect", { x: x + w * .18, y: top - w * .55, width: 4.5, height: 9, fill: "#c8705a", stroke: ink, "stroke-width": 2 }));
    parts.push(sv("rect", { x: x - 2.6, y: -8.5, width: 5.2, height: 8.5, rx: 2.2, fill: ink }));
    if (hgt > 16) parts.push(sv("rect", { x: x - w / 2 + 3, y: top + 4, width: 4.5, height: 4.5, rx: 1, fill: "#8fd3ff", stroke: ink, "stroke-width": 1.4 }), sv("rect", { x: x + w / 2 - 7.5, y: top + 4, width: 4.5, height: 4.5, rx: 1, fill: "#8fd3ff", stroke: ink, "stroke-width": 1.4 }));
    return parts;
  };
  const roof = { school: "tri", research: "dome", coding: "flat", office: "chimney" }[realm] || "tri";
  if (lvl === 0) g.append(sv("path", { d: "M-13 0 L0 -21 L13 0 Z", fill: color, stroke: ink, "stroke-width": 2.2, "stroke-linejoin": "round" }), sv("path", { d: "M-3.5 0 L0 -9 L3.5 0 Z", fill: ink }),
    sv("line", { x1: 0, y1: -21, x2: 0, y2: -29, stroke: ink, "stroke-width": 2 }), sv("path", { d: "M0 -29 L8 -26.5 L0 -24 Z", fill: "#fff", stroke: ink, "stroke-width": 1.5, "stroke-linejoin": "round" }));
  else if (lvl === 1) g.append(...house(0, 20, 15, roof));
  else if (lvl === 2) g.append(...house(-8, 17, 13, roof), ...house(8, 20, 19, roof));
  else g.append(...house(-11, 16, 13, roof), sv("rect", { x: 1, y: -38, width: 16, height: 38, rx: 3, fill: "#fff8ec", stroke: ink, "stroke-width": 2.2 }),
    sv("path", { d: "M-1 -37 L9 -50 L19 -37 Z", fill: color, stroke: ink, "stroke-width": 2.2, "stroke-linejoin": "round" }), sv("line", { x1: 9, y1: -50, x2: 9, y2: -60, stroke: ink, "stroke-width": 2 }),
    sv("path", { d: "M9 -60 L19 -57 L9 -54 Z", fill: color, stroke: ink, "stroke-width": 1.6, "stroke-linejoin": "round" }),
    ...[-30, -21, -12].map((y) => sv("rect", { x: 6.5, y, width: 5, height: 5, rx: 1, fill: "#8fd3ff", stroke: ink, "stroke-width": 1.4 })), sv("rect", { x: 6.4, y: -8.5, width: 5.2, height: 8.5, rx: 2.2, fill: ink }));
  return g;
}
const tree = (x, y, s) => sv("g", { class: "tree", transform: `translate(${x.toFixed(1)},${y.toFixed(1)}) scale(${(s / 30).toFixed(3)})` },
  sv("rect", { x: -1.6, y: -6, width: 3.2, height: 7, rx: 1, fill: "#9a6a44", stroke: "#33405a", "stroke-width": 1.4 }), sv("circle", { cy: -10, r: 6.5, fill: "#4fb56a", stroke: "#33405a", "stroke-width": 1.8 }));

function openMap() {
  openSheet("map", "World map", async (body, tools) => {
    const stage = h("div", { className: "mapstage" }), panel = h("div", { className: "mappanel" });
    $("sheetBody").style.padding = "4px 20px 16px";
    fill(body, h("div", { className: "mapwrap" }, stage, panel));
    fill(stage, h("div", { className: "skel", style: "height:100%" })); fill(panel, h("div", { className: "skel", style: "height:120px" }), h("div", { className: "skel", style: "height:220px" }));
    let { towns, away } = await mapTowns(); if (sheetName !== "map") return;
    const worlds = typeof worldsDiscovered === "function" ? worldsDiscovered() : new Set(Object.keys(REALMS)), seen = mapSeen(), first = !store.get(MAP.seenKey, "");
    let all = Object.values(towns).flat(), fresh = first ? [] : all.filter((t) => !seen.has(t.id)), current = null, moved = false;

    const svg = sv("svg", { viewBox: `0 0 ${MAP.w} ${MAP.h}`, class: "isleover", role: "img", "aria-label": "Map of your worlds" });
    const sea = sv("g", { class: "sea" }), lands = sv("g");
    [[70, 300], [400, 60], [400, 540], [730, 300], [330, 300], [470, 300], [120, 570], [690, 40], [40, 40], [760, 570], [400, 300]].forEach(([x, y], i) =>
      sea.append(sv("path", { class: "wave", d: `M${x - 14} ${y} q7 -6 14 0 t14 0`, style: `--d:${(i % 4) * .7}s` })));
    [[110, 60, 1], [690, 560, .8], [400, 22, .7]].forEach(([x, y, s]) => sea.append(sv("g", { class: "cloudlet", transform: `translate(${x},${y}) scale(${s})` },
      sv("ellipse", { cx: 0, cy: 0, rx: 26, ry: 10 }), sv("ellipse", { cx: -12, cy: -6, rx: 12, ry: 10 }), sv("ellipse", { cx: 8, cy: -9, rx: 14, ry: 12 }))));
    svg.append(sea, lands);

    const pick = (t) => { current = t; svg.querySelectorAll(".place").forEach((e) => e.classList.toggle("on", e.dataset.id === t.id)); showTown(t); };

    function draw(newOnes) {
      lands.replaceChildren();
      const order = mapOrder(towns), byId = new Map(all.map((t) => [t.id, t]));
      for (const k of Object.keys(REALMS)) {
        const r = MAP.realms[k], list = (order[k] || []).map((id) => byId.get(id)).filter(Boolean), found = worlds.has(k), land = sv("g", { class: "land" });
        if (!found) {                                                                          // not opened yet: under cloud
          const cloud = sv("g", { class: "cloud" });
          [[0, 0, 1], [-.55, -.25, .72], [.55, -.2, .74], [-.45, .4, .66], [.5, .42, .68], [0, -.5, .6]].forEach(([dx, dy, s]) => cloud.append(sv("ellipse", { cx: r.x + dx * 110, cy: r.y + dy * 80, rx: 80 * s, ry: 56 * s })));
          land.append(cloud, sv("text", { x: r.x, y: r.y + 6, "text-anchor": "middle", class: "fogq", text: "?" }), sv("text", { x: r.x, y: r.y + 30, "text-anchor": "middle", class: "fogt", text: `Open ${REALMS[k]} to find this island` }));
          lands.append(land); continue;
        }
        const n = Math.max(1, list.length), rings = ringsFor(n), s = Math.min(34, MAP.reach / (rings * 1.73 + 1)), spots = hexSpots(n);
        const at = spots.map(([q, rr]) => [r.x + s * (1.732 * q + .866 * rr), r.y + s * 1.5 * rr * .82]);
        const beach = sv("g", { class: "beach" }), grass = sv("g", { class: "grass" }), things = [];
        at.forEach(([x, y], i) => {
          const t = list[i], isNew = t && newOnes.has(t.id), cls = isNew ? "piece new" : "piece", st = `--i:${i}`;
          beach.append(sv("ellipse", { cx: x, cy: y + s * .18, rx: s * 1.14, ry: s * 1.02, class: cls, style: st }));
          grass.append(sv("ellipse", { cx: x, cy: y, rx: s * 1.0, ry: s * .86, class: cls, style: st }));
          if (!t) return;
          const lvl = townSize(t.count)[1], g = sv("g", { class: "place" + (isNew ? " new" : "") + (list.length > 7 ? " minor" : ""), transform: `translate(${x.toFixed(1)},${(y + s * .32).toFixed(1)})`, tabindex: 0, role: "button", "aria-label": `${t.name}, ${t.count} files`, style: st });
          const inn = sv("g", { class: "pin-in" });
          inn.append(sv("ellipse", { rx: s * .95, ry: s * .8, cy: -s * .35, class: "hit" }), sv("ellipse", { rx: s * .62, ry: s * .26, class: "ping" }), building(k, lvl, r.c, s));
          if (hashOf(t.id) > .45) inn.append(tree((hashOf(t.id + "x") > .5 ? 1 : -1) * s * .62, -s * .02, s * .8));
          inn.append(sv("text", { y: s * .55 + 6, "text-anchor": "middle", class: "pname", "font-size": Math.max(8.5, Math.min(11, s * .36)), text: shortName(t.name) }));
          if (isNew) inn.append(sv("g", { transform: `translate(${s * .45},${-s * 1.15})`, class: "newflag" }, sv("rect", { x: -2, y: -9, width: 30, height: 14, rx: 7 }), sv("text", { x: 13, y: 1.5, "text-anchor": "middle", text: "NEW" })));
          g.append(inn); g.dataset.id = t.id;
          if (current && current.id === t.id) g.classList.add("on");
          g.onclick = () => { if (!moved) pick(t); }; g.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(t); } };
          things.push([y, g]);
        });
        land.append(beach, grass, ...things.sort((a, b) => a[0] - b[0]).map(([, g]) => g));
        const top = Math.min(...at.map(([, y]) => y)) - s * 1.05;
        land.append(sv("text", { x: r.x, y: top - 14, "text-anchor": "middle", class: "rname", fill: r.c, text: REALMS[k] }));
        if (!list.length) land.append(sv("text", { x: r.x, y: r.y + s * 1.55, "text-anchor": "middle", class: "fogt dark", text: away[k] ? "Out of reach right now" : "Add something to build here" }),
          sv("g", { transform: `translate(${r.x},${r.y + 4})` }, sv("rect", { x: -1.5, y: -18, width: 3, height: 18, fill: "#9a6a44" }), sv("rect", { x: -11, y: -24, width: 22, height: 11, rx: 3, fill: "#fff8ec", stroke: "#33405a", "stroke-width": 1.8 }), sv("text", { y: -15.5, "text-anchor": "middle", class: "signq", text: "?" })));
        lands.append(land);
      }
      if (typeof lastRealm === "string" && MAP.realms[lastRealm] && worlds.has(lastRealm)) { const r = MAP.realms[lastRealm];              // where you were last
        lands.append(sv("g", { class: "you", transform: `translate(${r.x - 150},${r.y - 92})` }, sv("circle", { r: 12, class: "pulse" }), sv("circle", { r: 7, class: "dot" }), sv("text", { y: 22, "text-anchor": "middle", text: "You" }))); }
    }
    draw(new Set(fresh.map((t) => t.id)));

    /* drag to move, pinch or scroll to zoom */
    const world = h("div", { className: "mapworld" }, h("div", { className: "mapisle" }, svg)), view = { s: 1, x: 0, y: 0 }, ptrs = new Map();
    const clamp = () => { const b = stage.getBoundingClientRect(), mx = (view.s - 1) * b.width / 2, my = (view.s - 1) * b.height / 2; view.x = Math.max(-mx, Math.min(mx, view.x)); view.y = Math.max(-my, Math.min(my, view.y)); world.style.transform = `translate(${view.x}px, ${view.y}px) scale(${view.s})`; svg.style.setProperty("--k", (1 / Math.pow(view.s, .62)).toFixed(3)); stage.classList.toggle("zoomed", view.s > 1.02); };
    const zoom = (k, cx, cy) => { const b = stage.getBoundingClientRect(), ox = (cx ?? b.left + b.width / 2) - b.left - b.width / 2, oy = (cy ?? b.top + b.height / 2) - b.top - b.height / 2, s = Math.max(1, Math.min(3.2, view.s * k)), q = s / view.s; view.x = ox - (ox - view.x) * q; view.y = oy - (oy - view.y) * q; view.s = s; clamp(); };
    stage.onwheel = (e) => { e.preventDefault(); zoom(e.deltaY < 0 ? 1.18 : 1 / 1.18, e.clientX, e.clientY); };
    stage.onpointerdown = (e) => { ptrs.set(e.pointerId, [e.clientX, e.clientY]); moved = false; };
    stage.onpointermove = (e) => { const was = ptrs.get(e.pointerId); if (!was) return; const pts = [...ptrs.values()];
      if (ptrs.size === 2) { const other = [...ptrs.entries()].find(([id]) => id !== e.pointerId)[1], d0 = Math.hypot(was[0] - other[0], was[1] - other[1]), d1 = Math.hypot(e.clientX - other[0], e.clientY - other[1]); if (d0 > 0) zoom(d1 / d0, (e.clientX + other[0]) / 2, (e.clientY + other[1]) / 2); moved = true; }
      else if (pts.length === 1) { const dx = e.clientX - was[0], dy = e.clientY - was[1]; if (moved || Math.hypot(dx, dy) > 6) { moved = true; const sc = stage.getBoundingClientRect().width / stage.offsetWidth; view.x += dx / sc; view.y += dy / sc; clamp(); } else return; }
      ptrs.set(e.pointerId, [e.clientX, e.clientY]); };
    stage.onpointerup = stage.onpointercancel = stage.onpointerleave = (e) => { ptrs.delete(e.pointerId); setTimeout(() => { if (!ptrs.size) moved = false; }, 0); };
    const flyTo = (t) => { const r = MAP.realms[t.realm]; view.s = 1.9; const iw = Math.min(stage.offsetWidth, stage.offsetHeight * 4 / 3), ih = iw * 3 / 4; view.x = -(r.x / MAP.w - .5) * iw * view.s; view.y = -(r.y / MAP.h - .5) * ih * view.s; clamp(); };
    fill(stage, world, h("div", { className: "mapzoom" }, h("button", { type: "button", textContent: "+", ariaLabel: "Zoom in", onclick: () => zoom(1.4) }), h("button", { type: "button", textContent: "−", ariaLabel: "Zoom out", onclick: () => zoom(1 / 1.4) }), h("button", { type: "button", className: "wide", textContent: "Whole map", onclick: () => { view.s = 1; view.x = view.y = 0; clamp(); } })));

    const overview = () => { const total = all.reduce((a, t) => a + t.count, 0);
      fill(panel, h("div", { className: "card" }, lab("Your islands"), h("div", { className: "nums tiles" }, [["Places", all.length], ["Files", total], ["Islands", `${[...worlds].filter((k) => REALMS[k]).length}/4`], ["New", fresh.length]].map(([k, v]) => h("div", {}, h("span", { className: "k", textContent: k }), h("b", { textContent: String(v) }))))),
        fresh.length ? h("div", { className: "card accent" }, lab("Just built"), fresh.slice(0, 6).map((t) => h("button", { type: "button", className: "fileline", onclick: () => { flyTo(t); pick(t); } }, h("span", { className: "ftype", textContent: REALMS[t.realm] }), h("b", { textContent: t.name })))) : null,
        h("div", { className: "card" }, lab("Go to an island"), h("div", { className: "row" }, Object.keys(REALMS).map((k) => h("button", { type: "button", className: "tag pickq", style: `border-color:${MAP.realms[k].c}`, textContent: REALMS[k], onclick: () => flyTo({ realm: k }) })))),
        Object.values(away).map((m) => h("div", { className: "muted small", textContent: m })),
        h("div", { className: "muted small", textContent: all.length ? "Every class and project is its own piece of land. Add one and the island grows. Tap a building to see what's inside." : "Nothing here yet. Add a class or start a project and its piece of land appears here." })); };
    const readNote = async (f) => { try { const n = await api("/api/notes/" + f.note), body = String(n.text || ""); openReader([{ title: f.title, text: body.startsWith(f.title) ? body.slice(f.title.length).trim() : body }], 0); } catch (e) { toast(plain(e), "bad"); } };
    async function showTown(t) {
      const [size] = townSize(t.count), r = MAP.realms[t.realm], list = h("div", { className: "filelist" });
      fill(panel, h("div", { className: "card townhead", style: `--tc:${r.c}` }, h("span", { className: "k", textContent: `${REALMS[t.realm]} · ${size}` }), h("h2", { textContent: t.name }),
          h("div", { className: "muted small", textContent: [t.kind === "found" ? "found on your school pages" : t.kind, t.founded ? "built " + new Date(t.founded * 1000).toLocaleDateString([], { month: "short", day: "numeric", year: "numeric" }) : null, t.sub].filter(Boolean).join(" · ") }),
          h("div", { className: "muted small", textContent: size === "City" ? "A tower: 30 or more files." : `Grows into a ${{ Camp: "cottage at 3", Village: "pair of houses at 10", Town: "tower at 30" }[size]} files.` }),
          h("div", { className: "row" }, btn("Go there", "main sm", async () => { closeSheet(); go(...t.go); }), btn("Back", "sm", async () => { current = null; svg.querySelectorAll(".place").forEach((e) => e.classList.remove("on")); overview(); }))),
        h("div", { className: "row nowrap needhead" }, h("h1", { className: "sm grow", textContent: "Inside" }), h("span", { className: "countchip calm", textContent: String(t.count) })), list);
      let files = t.files;
      if (!files && t.lazy === "repo") { fill(list, h("div", { className: "skel" }), h("div", { className: "skel" }));
        try { const d = await api(`/api/code/repos/${encodeURIComponent(t.name)}/changes`); files = [...(d.files || []).map((f) => ({ type: "Changed", title: f.path || f.file || String(f), go: ["coding", t.name, "changes"] })), ...(d.commits || []).map((c) => ({ type: "Commit", title: c.subject, go: ["coding", t.name, "changes"], when: c.when }))]; }
        catch (e) { files = []; }
        if (current !== t) return; }
      fill(list, (files || []).length ? files.map((f) => h("button", { type: "button", className: "fileline", onclick: () => f.note ? readNote(f) : (closeSheet(), go(...f.go)) }, h("span", { className: "ftype", textContent: f.type }), h("b", { textContent: f.title }), f.when ? h("small", { textContent: ago(f.when) }) : null))
        : h("div", { className: "muted", textContent: "Nothing inside yet." }), t.count > (files || []).length && (files || []).length ? h("div", { className: "muted small", textContent: `and ${t.count - files.length} more inside` }) : null);
    }
    const chip = () => fill(tools, h("span", { className: "countchip" + (fresh.length ? "" : " calm"), textContent: fresh.length ? `${fresh.length} new` : `${all.length} places` }));
    overview(); chip();
    if (fresh.length) { toast(fresh.length === 1 ? `Built on your map: ${fresh[0].name}` : `${fresh.length} new pieces built on your map`, "good", 4000); if (typeof party === "function") party(); if (typeof chime === "function") chime(); }
    store.set(MAP.seenKey, JSON.stringify(all.map((t) => t.id)));
    mapDot();

    /* Live: while the map is open, anything you add shows up as a new piece, and growing places get bigger buildings. */
    const sig = (list) => list.map((t) => t.id + "=" + t.count).sort().join("|");
    let last = sig(all);
    const timer = setInterval(async () => {
      if (sheetName !== "map") return clearInterval(timer);
      let got;
      try { got = await mapTowns(); } catch (e) { return; }
      if (sheetName !== "map") return clearInterval(timer);
      const next = Object.values(got.towns).flat(), now = sig(next);
      if (now === last) return;
      const had = new Set(all.map((t) => t.id)), born = next.filter((t) => !had.has(t.id));
      last = now; towns = got.towns; away = got.away; all = next; fresh = [...born, ...fresh.filter((t) => next.some((x) => x.id === t.id))];
      if (current) current = next.find((t) => t.id === current.id) || null;
      draw(new Set(born.map((t) => t.id)));
      if (current) showTown(current); else overview();
      chip();
      if (born.length) { toast(born.length === 1 ? `Built on your map: ${born[0].name}` : `${born.length} new pieces built on your map`, "good", 4000); if (typeof chime === "function") chime(); }
      store.set(MAP.seenKey, JSON.stringify(all.map((t) => t.id)));
    }, MAP.every);
  }, { full: true });
}

/* A Map button in the top bar, with a dot when there's a place you haven't seen. */
const mapBtn = h("button", { type: "button", id: "mapBtn", title: "World map", onclick: () => openMap() }, h("span", { innerHTML: '<svg viewBox="0 0 24 24"><path d="M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2zM9 4v14M15 6v14"/></svg>' }), "Map", h("i"));
$("lPc").before(mapBtn);
async function mapDot() {
  try { const seen = mapSeen(), d = (await api("/api/map")).realms; mapBtn.classList.toggle("new", !!store.get(MAP.seenKey, "") && Object.values(d).flat().some((t) => !seen.has(t.id))); } catch (e) {}
}
setTimeout(mapDot, 4000); setInterval(mapDot, 30000);
if (typeof APPS !== "undefined") APPS.unshift(["map", "World map", "Every class, project and repo is a piece of land", "#2ee6a0", '<path d="M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2zM9 4v14M15 6v14"/>', () => openMap()]);
