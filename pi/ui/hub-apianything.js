/* Pi Hub - Any site (pi/apianything.py, hub/apianything_pc.py). Reads a website through api-anything on the PC.
   Apps > Any site. Tick the site ops you want, try one, save it as a card that refreshes by itself.
   Everything a site sends is put on screen as text (textContent), never as HTML. Uses hub.js helpers. */
"use strict";

(() => {
  const S = { view: "", sites: null, filter: "", onlyTicked: false, open: {}, pick: null, last: null, cards: null };
  const hhmm = (ts) => {
    if (!ts) return "";
    const d = new Date(ts * 1000), today = new Date().toDateString() === d.toDateString();
    return today ? d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
      : d.toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" });
  };
  /* api-anything not running is its own thing: the PC may be on and fine. */
  const off = (e, retry) => /api-anything/i.test(e.message)
    ? empty("api-anything isn't running on the PC", e.message, big(btn("Try again", "main", retry)))
    : pcOff(e);
  const big = (b) => { b.style.minHeight = "44px"; return b; };
  const line = "border-top:1px solid var(--line, rgba(255,255,255,.08));padding:6px 0";
  const EVERY = [[15, "every 15 min"], [30, "every 30 min"], [60, "every hour"], [120, "every 2 hours"], [360, "every 6 hours"], [1440, "once a day"]];
  const everySelect = (value, label) => {
    const s = h("select", { className: "field", ariaLabel: label, style: "width:170px" },
      EVERY.map(([v, t]) => h("option", { value: String(v), textContent: t })));
    if (!EVERY.some(([v]) => v === value)) s.append(h("option", { value: String(value), textContent: `every ${value} min` }));
    s.value = String(value || 30);
    return s;
  };

  /* ---------- a site's answer as rows of name / value, never raw JSON ---------- */
  const scalar = (v) => v === null || v === undefined ? "" : typeof v === "boolean" ? (v ? "yes" : "no") : String(v);
  const isPlain = (v) => v === null || typeof v !== "object";
  function valueEl(v, depth) {
    if (isPlain(v)) return h("span", { style: "overflow-wrap:anywhere", textContent: scalar(v) });
    if (Array.isArray(v)) {
      if (v.every(isPlain)) return h("span", { style: "overflow-wrap:anywhere", textContent: v.map(scalar).join(", ") });
      if (depth >= 2) return h("span", { className: "muted small", textContent: `${v.length} more items` });
      return h("div", { className: "col", style: "gap:6px" }, v.slice(0, 10).map((x) => kv(x, depth + 1)),
        v.length > 10 ? h("span", { className: "muted small", textContent: `and ${v.length - 10} more` }) : null);
    }
    if (depth >= 2) return h("span", { className: "muted small", textContent: Object.keys(v).join(", ") });
    return kv(v, depth + 1);
  }
  function kv(obj, depth = 0) {
    if (isPlain(obj) || Array.isArray(obj)) return valueEl(obj, depth);
    const keys = Object.keys(obj);
    return h("div", { style: "display:grid;grid-template-columns:minmax(110px,max-content) 1fr;gap:4px 14px;align-items:start" },
      keys.length ? keys.map((k) => [h("span", { className: "muted small", style: "overflow-wrap:anywhere", textContent: k }), valueEl(obj[k], depth)])
        : h("span", { className: "muted small", textContent: "(empty)" }));
  }
  function table(data, max = 25) {
    if (data === null || data === undefined) return h("span", { className: "muted", textContent: "Nothing came back." });
    if (Array.isArray(data)) {
      if (!data.length) return h("span", { className: "muted", textContent: "No results." });
      return h("div", { className: "col", style: "gap:0" },
        data.slice(0, max).map((item, i) => h("div", { style: (i ? line : "padding:6px 0") }, kv(item))),
        data.length > max ? h("span", { className: "muted small", textContent: `and ${data.length - max} more` }) : null);
    }
    return kv(data);
  }

  /* ---------- what a result needs, and the self-repair notice ---------- */
  const CLASS = { ok: ["Fresh", "ok"], auth: ["Sign in needed", "warn"], blocked: ["Blocked", "warn"], stale: ["Paused", "warn"],
    drift: ["Reader broke", "bad"], rate: ["Slow down", "warn"], input: ["Check inputs", "warn"], refused: ["Refused", "bad"],
    duplicate: ["Refused", "bad"], pending: ["Still working", "warn"], down: ["PC not answering", "bad"], error: ["Failed", "bad"], new: ["Not run yet", ""] };
  const statusTag = (cls) => { const [t, k] = CLASS[cls] || CLASS.error; return tag(t, k); };
  function repaired(site, op, healed, after, keep) {
    if (!healed) return null;
    const undo = big(btn("Undo", "sm", async () => {
      const out = await api("/api/aa/revert", { site, op });
      toast(out.message || "Undone", "good");
      after();
    }));
    return h("div", { className: "card tint", style: "gap:6px;padding:10px 14px" },
      h("div", { className: "row nowrap", style: "justify-content:space-between;gap:10px" },
        h("b", { textContent: `${site} reader repaired itself` }),
        h("div", { className: "row nowrap", style: "gap:8px" }, keep ? big(btn("Keep it", "sm", keep)) : null, undo)),
      h("span", { className: "muted small", textContent: "The site changed and api-anything fixed how it reads it. If the answers look wrong now, Undo puts the old reader back." }),
      (healed.changes || []).length ? h("span", { className: "small", style: "overflow-wrap:anywhere", textContent: "What changed: " + healed.changes.join("; ") }) : null);
  }

  /* ---------- Sites: what's on the PC, with tick boxes ---------- */
  function sitesView(body, repaint) {
    if (!S.sites) {
      api("/api/aa/sites").then((v) => { S.sites = v.sites; repaint(); }).catch((e) => fill(body, off(e, () => { S.sites = null; S.cards = null; openAnySite(); })));
      return h("span", { className: "muted", textContent: "Asking the PC which sites it can read..." });
    }
    const filter = h("input", { className: "field", placeholder: "Find a site: library, wikipedia, weather", value: S.filter, ariaLabel: "Find a site", style: "max-width:420px" });
    const list = h("div", { className: "col", style: "gap:0" });
    const ticked = h("input", { type: "checkbox", checked: S.onlyTicked, style: "width:26px;height:26px" });
    const paintList = () => {
      const q = S.filter.trim().toLowerCase();
      const shown = S.sites.filter((s) => (!S.onlyTicked || s.ops.some((o) => o.allowed)) &&
        (!q || s.name.toLowerCase().includes(q) || s.description.toLowerCase().includes(q)));
      fill(list, shown.length ? shown.slice(0, 40).map(siteRow) : h("span", { className: "muted", textContent: S.onlyTicked ? "Nothing ticked yet." : "No site matches that." }),
        shown.length > 40 ? h("span", { className: "muted small", style: "padding:8px 0", textContent: `${shown.length - 40} more: type to narrow it down.` }) : null);
    };
    const siteRow = (s) => {
      const on = s.ops.filter((o) => o.allowed).length;
      const head = h("button", { type: "button", className: "row nowrap", style: "width:100%;min-height:56px;gap:12px;background:none;border:0;color:inherit;font:inherit;text-align:left;cursor:pointer;padding:6px 0",
        ariaExpanded: String(!!S.open[s.name]), onclick: () => { S.open[s.name] = !S.open[s.name]; paintList(); } },
        h("b", { style: "min-width:150px", textContent: s.name }),
        h("span", { className: "muted small", style: "flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap", textContent: s.description }),
        on ? tag(`${on} ticked`, "acc") : null, h("span", { className: "muted small", textContent: `${s.ops.length} ops` }));
      return h("div", { style: line }, head, S.open[s.name] ? h("div", { className: "col", style: "gap:0;padding:0 0 8px 14px" }, s.ops.map((o) => opRow(s, o))) : null);
    };
    const opRow = (s, o) => {
      const box = h("input", { type: "checkbox", checked: o.allowed, disabled: o.write, style: "width:26px;height:26px" });
      box.onchange = async () => {
        box.disabled = true;
        try { await api("/api/aa/allow", { site: s.name, op: o.name, on: box.checked }); o.allowed = box.checked; paintList(); }
        catch (e) { box.checked = !box.checked; fail(e); } finally { box.disabled = o.write; }
      };
      return h("div", { className: "row nowrap", style: "gap:12px;min-height:52px;" + line },
        h("label", { className: "row nowrap", style: "gap:10px;min-height:44px;min-width:230px;cursor:pointer" }, box, h("span", { textContent: o.name })),
        h("span", { className: "muted small", style: "flex:1;min-width:0;overflow-wrap:anywhere", textContent: o.write ? "Changes things on the site, so it can't be used here." : o.summary }),
        o.allowed ? big(btn("Try", "sm", () => { S.pick = { site: s.name, op: o }; S.last = null; S.view = "try"; repaint(); })) : null);
    };
    filter.oninput = () => { S.filter = filter.value; paintList(); };
    ticked.onchange = () => { S.onlyTicked = ticked.checked; paintList(); };
    paintList();
    return h("div", { className: "col", style: "gap:10px" },
      h("span", { className: "muted", textContent: "Tick only what you want the Pi to read. Anything that would change something on a site (post, buy, delete) can't be ticked." }),
      h("div", { className: "row", style: "gap:12px" }, filter,
        h("label", { className: "row nowrap", style: "gap:8px;min-height:44px;cursor:pointer" }, ticked, h("span", { textContent: "Ticked only" })),
        big(btn("Reload list", "sm", async () => { S.sites = (await api("/api/aa/sites?fresh=1")).sites; repaint(); }))),
      list);
  }

  /* ---------- Try: run one ticked op, see the answer, save it ---------- */
  function tryView(body, repaint) {
    const allowed = (S.sites || []).flatMap((s) => s.ops.filter((o) => o.allowed).map((o) => ({ site: s.name, op: o })));
    if (!S.sites) { S.view = "sites"; return sitesView(body, repaint); }
    if (!allowed.length) return empty("Nothing ticked yet", "Tick an op under Sites, then try it here.", big(btn("Go to Sites", "main", () => { S.view = "sites"; repaint(); })));
    if (!S.pick || !allowed.some((a) => a.site === S.pick.site && a.op.name === S.pick.op.name)) S.pick = allowed[0];
    const pick = h("select", { className: "field", ariaLabel: "Site and op", style: "max-width:420px" },
      allowed.map((a, i) => h("option", { value: String(i), textContent: `${a.site} · ${a.op.name}` })));
    pick.value = String(allowed.findIndex((a) => a.site === S.pick.site && a.op.name === S.pick.op.name));
    pick.onchange = () => { S.pick = allowed[Number(pick.value)]; S.last = null; repaint(); };
    const { site, op } = S.pick;
    const inputs = {};
    const argRows = op.args.map((a) => {
      const el = a.choices && a.choices.length
        ? h("select", { className: "field", ariaLabel: a.name }, h("option", { value: "", textContent: "" }), a.choices.map((c) => h("option", { value: c, textContent: c })))
        : h("input", { className: "field", placeholder: a.example ? "e.g. " + a.example : "", maxLength: 500, ariaLabel: a.name });
      if (S.lastArgs && S.lastArgs.site === site && S.lastArgs.op === op.name && S.lastArgs.args[a.name] !== undefined) el.value = String(S.lastArgs.args[a.name]);
      inputs[a.name] = [el, a];
      return h("label", { className: "col", style: "gap:4px" },
        h("span", { className: "small" }, h("b", { textContent: a.name }), a.required ? " (needed)" : "", a.description ? h("span", { className: "muted", textContent: " · " + a.description }) : null), el);
    });
    const fields = h("input", { className: "field", placeholder: "Optional: only these fields, e.g. title, author", maxLength: 400, ariaLabel: "Fields" });
    const out = h("div", { className: "col", style: "gap:8px" });
    const readArgs = () => {
      const args = {};
      for (const [name, [el, a]] of Object.entries(inputs)) {
        const v = el.value.trim();
        if (!v) continue;
        args[name] = (a.type === "integer" || a.type === "number") && v !== "" && !isNaN(Number(v)) ? Number(v) : a.type === "boolean" ? v === "true" || v === "yes" : v;
      }
      return args;
    };
    const paintResult = () => {
      const r = S.last;
      if (!r) return fill(out);
      const name = h("input", { className: "field", value: S.lastArgs ? `${site} ${Object.values(S.lastArgs.args).join(" ")}`.slice(0, 60) : "", maxLength: 60, ariaLabel: "Card name", placeholder: "Card name, e.g. bus 42 arrival" });
      const every = everySelect(30, "How often it refreshes");
      fill(out,
        h("div", { className: "row", style: "gap:10px" }, statusTag(r.class), h("span", { className: "muted small", textContent: (r.ok ? "as of " : "tried at ") + hhmm(r.at) + (r.tier ? ` · tier ${r.tier}` : "") + (r.ms ? ` · ${Math.round(r.ms)} ms` : "") })),
        r.needs ? h("span", { style: "color:var(--warn)", textContent: r.needs }) : null,
        repaired(site, op.name, r.healed, () => { S.last.healed = null; paintResult(); }),
        r.ok ? h("div", { className: "card", style: "max-height:330px;overflow:auto" }, table(r.data), r.truncated ? h("span", { className: "muted small", textContent: "Cut short: there was more than fits." }) : null) : null,
        h("div", { className: "card col", style: "gap:8px" }, h("b", { textContent: "Save as a card" }),
          h("div", { className: "row nowrap", style: "gap:8px" }, name, every,
            big(btn("Save", "main", async () => {
              const v = await api("/api/aa/saved", { name: name.value, site, op: op.name, args: S.lastArgs.args, fields: S.lastArgs.fields, every: Number(every.value) });
              S.cards = v.cards; toast("Saved. It refreshes " + every.selectedOptions[0].textContent + ".", "good"); S.view = "cards"; repaint();
            })))));
    };
    const run = big(btn("Run", "main", async () => {
      const args = readArgs(), missing = op.args.filter((a) => a.required && args[a.name] === undefined).map((a) => a.name);
      if (missing.length) return toast("Fill in " + missing.join(", "), "bad");
      const f = fields.value.split(",").map((x) => x.trim()).filter(Boolean);
      fill(out, h("span", { className: "muted", textContent: "Asking " + site + " through the PC..." }));
      try { S.last = await api("/api/aa/call", { site, op: op.name, args, fields: f }); S.lastArgs = { site, op: op.name, args, fields: f }; }
      catch (e) { S.last = null; fill(out, h("span", { style: "color:var(--bad)", textContent: e.message })); return; }
      paintResult();
    }));
    paintResult();
    return h("div", { className: "col", style: "gap:10px" },
      h("div", { className: "row", style: "gap:10px" }, pick, h("span", { className: "muted small", style: "flex:1;min-width:0", textContent: op.summary })),
      argRows.length ? h("div", { style: "display:grid;grid-template-columns:1fr 1fr;gap:10px" }, argRows) : h("span", { className: "muted small", textContent: "This one needs no inputs." }),
      h("div", { className: "row nowrap", style: "gap:10px" }, fields, run), out);
  }

  /* ---------- Cards: saved calls, each with its as-of time ---------- */
  function cardsView(body, repaint) {
    if (!S.cards) {
      api("/api/aa/saved").then((v) => { S.cards = v.cards; repaint(); }).catch((e) => fill(body, off(e, () => { S.sites = null; S.cards = null; openAnySite(); })));
      return h("span", { className: "muted", textContent: "Loading cards..." });
    }
    if (!S.cards.length) return empty("No cards yet", "Try a site op, then Save as a card. It refreshes by itself.", big(btn("Try something", "main", () => { S.view = S.sites ? "try" : "sites"; repaint(); })));
    const setCards = (v) => { S.cards = v.cards; repaint(); };
    const one = (c) => {
      const every = everySelect(c.every, c.name + " refreshes");
      every.onchange = async () => { try { setCards(await api(`/api/aa/saved/${c.id}/set`, { every: Number(every.value) })); } catch (e) { fail(e); } };
      const args = Object.entries(c.args || {}).map(([k, v]) => `${k}: ${v}`).join(" · ");
      const old = c.as_of && !c.fresh;
      return h("div", { className: "card col", style: "gap:8px" },
        h("div", { className: "row nowrap", style: "justify-content:space-between;gap:10px" },
          h("div", { className: "col", style: "gap:2px;min-width:0" }, h("b", { style: "overflow-wrap:anywhere", textContent: c.name }),
            h("span", { className: "muted small", style: "overflow-wrap:anywhere", textContent: `${c.site} · ${c.op}${args ? " · " + args : ""}` })),
          h("div", { className: "row nowrap", style: "gap:8px" }, statusTag(c.status),
            h("span", { className: "small", style: old ? "color:var(--warn)" : "", textContent: c.as_of ? "as of " + hhmm(c.as_of) : "no answer yet" }))),
        c.needs && c.status !== "ok" ? h("span", { style: "color:var(--warn)", textContent: c.needs + (c.as_of ? ` (showing the answer from ${hhmm(c.as_of)})` : "") }) : null,
        repaired(c.site, c.op, c.healed, async () => setCards(await api("/api/aa/saved")),
          async () => setCards(await api(`/api/aa/saved/${c.id}/set`, { keep_repair: true }))),
        c.as_of ? h("div", { style: "max-height:260px;overflow:auto" }, table(c.data, 12), c.truncated ? h("span", { className: "muted small", textContent: "Cut short: there was more than fits." }) : null) : null,
        h("div", { className: "row", style: "gap:8px" },
          big(btn("Refresh now", "sm", async () => { const v = await api(`/api/aa/saved/${c.id}/run`, {}); S.cards = S.cards.map((x) => (x.id === c.id ? v.card : x)); repaint(); })),
          every,
          h("span", { className: "muted small", textContent: c.checked ? "last tried " + hhmm(c.checked) : "" }),
          h("span", { style: "flex:1" }),
          big(btn("Delete", "sm", async () => { if (await holdOk(`Delete the card "${c.name}"?`)) setCards(await api(`/api/aa/saved/${c.id}/delete`, {})); }))));
    };
    return h("div", { style: "display:grid;grid-template-columns:repeat(auto-fill,minmax(440px,1fr));gap:12px;align-items:start" }, S.cards.map(one));
  }

  function openAnySite() {
    S.sites = null; S.cards = null; S.last = null;
    openSheet("aa", "Any site", async (body) => {
      const repaint = () => {
        if (sheetName !== "aa") return;
        const views = { cards: cardsView, try: tryView, sites: sitesView };
        const tabs = seg([["cards", "Cards"], ["try", "Try"], ["sites", "Sites"]], S.view, (v) => { S.view = v; repaint(); });
        for (const b of tabs.children) { b.style.minHeight = "44px"; b.style.minWidth = "88px"; }
        fill(body, h("div", { className: "col", style: "gap:14px;max-width:1180px" },
          h("div", { className: "row", style: "justify-content:space-between;gap:12px" }, tabs, status),
          views[S.view](body, repaint)));
      };
      const status = h("span", { className: "muted small", textContent: "" });
      api("/api/aa/saved").then((v) => { S.cards = v.cards; if (!S.view) { S.view = v.cards.length ? "cards" : "sites"; } repaint(); })
        .catch((e) => fill(body, off(e, () => { S.sites = null; S.cards = null; openAnySite(); })));
      api("/api/aa/sites").then((v) => { S.sites = v.sites; status.textContent = `${v.sites.length} sites on the PC`; if (S.view !== "cards") repaint(); })
        .catch((e) => { status.textContent = e.message; status.style.color = "var(--warn)"; });
      fill(body, h("span", { className: "muted", textContent: "Loading..." }));
    });
  }

  window.openAnySite = openAnySite;
  APPS.push(["anysite", "Any site", "Read a website through api-anything on the PC, and keep cards of what you check", "#38bdf8",
    '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>', () => openAnySite()]);
})();
