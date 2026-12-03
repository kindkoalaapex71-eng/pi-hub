/* Pi Hub - Spare allowance (pi/sparequota.py). Just before a subscription resets, the hub spends a few of its asks on
   jobs you queued, and on a study guide for a test this week that has none. Apps > Spare allowance.
   Plans don't say how much is left, so you set when each one resets and how many asks it may spend. Uses hub.js helpers. */
"use strict";

(() => {
  const spareWin = (k) => k === "five_hour" ? "5 h" : k === "seven_day" ? "week" : /^window_\d+$/.test(k) ? (+k.slice(7) >= 1440 ? `${+k.slice(7) / 1440} days` : `${+k.slice(7) / 60} h`) : k;
  const when = (ts) => (ts ? new Date(ts * 1000).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" }) : "");

  function openSpare() {
    openSheet("spare", "Spare allowance", async (body) => {
      const paint = (v) => {
        if (sheetName !== "spare") return;
        const send = (path, data) => async () => { try { paint(await api(path, data)); } catch (e) { toast(e.message, "bad"); } };
        const brainRow = (b) => {
          const resets = h("input", { className: "field", value: b.resets, placeholder: "05:00", maxLength: 5, ariaLabel: b.name + " resets at", style: "width:90px" });
          const asks = h("select", { className: "field", ariaLabel: b.name + " asks a night", style: "width:80px" }, Array.from({ length: 10 }, (_, i) => h("option", { value: String(i + 1), textContent: String(i + 1) })));
          asks.value = String(b.asks);
          const on = h("input", { type: "checkbox", checked: b.on, ariaLabel: "Use spare " + b.name });
          const save = () => send("/api/spare/set", { engine: b.engine, on: on.checked, resets: resets.value, asks: asks.value })();
          on.onchange = save; resets.onchange = save; asks.onchange = save;
          return h("div", { className: "row nowrap", style: "gap:12px;min-height:48px;border-top:1px solid var(--line, rgba(255,255,255,.08));padding:6px 0;flex-wrap:wrap" },
            h("label", { className: "row", style: "gap:8px;min-width:120px" }, on, h("b", { textContent: b.name })),
            h("label", { className: "row", style: "gap:6px" }, h("span", { className: "muted small", textContent: "Resets at" }), resets),
            h("label", { className: "row", style: "gap:6px" }, h("span", { className: "muted small", textContent: "Asks a night" }), asks),
            b.state === "Ready" ? (b.hold ? tag(b.hold, "warn") : b.on && b.starts ? h("span", { className: "muted small", textContent: "Next: " + when(b.starts) }) : null) : tag(b.why || b.state, "warn"),
            b.plan ? h("span", { className: "muted small", title: b.engine === "cli:codex" ? "From Codex's own session logs on the PC" : "From Claude Code's status line on the PC",
              textContent: Object.entries(b.plan).map(([k, w]) => `${spareWin(k)}: ${Math.round(w.used)}% used, resets ${when(w.resets_at)}`).join(" · ") + (b.source === "plan" ? " (real reset time)" : "") }) : null,
            btn("Run now", "sm", send("/api/spare/run", { engine: b.engine })));
        };
        const ask = h("input", { className: "field", placeholder: "Turn my chem notes into a one page review", maxLength: 600, ariaLabel: "Job" });
        const where = h("input", { className: "field", placeholder: "Class or project", maxLength: 80, ariaLabel: "Class or project", style: "max-width:200px" });
        const add = btn("Add", "", async () => { try { paint(await api("/api/spare/jobs", { project: where.value, ask: ask.value })); } catch (e) { toast(e.message, "bad"); } });
        const jobRow = (j) => h("div", { className: "row nowrap", style: "justify-content:space-between;gap:12px;min-height:44px;border-top:1px solid var(--line, rgba(255,255,255,.08));padding:6px 0" },
          h("span", { style: "min-width:0;overflow-wrap:anywhere;flex:1", textContent: j.ask }),
          h("span", { className: "muted small", textContent: j.project + (j.state === "waiting" ? "" : " · " + (j.state === "done" ? "done by " + j.made_by : j.said)) }),
          j.state === "waiting" ? btn("Remove", "sm", send(`/api/spare/jobs/${j.id}/delete`, {})) : tag(j.state === "done" ? "Done" : "Skipped", j.state === "done" ? "good" : "warn"));
        fill(body, h("div", { className: "col", style: "gap:14px;max-width:900px" },
          h("span", { className: "muted", textContent: `A plan's allowance comes back at a set time, and what wasn't used is gone. In the last ${v.lead_minutes} minutes before a reset, the hub spends up to the asks you allow on the night list. The plans don't say how much is left, so it can't tell if you used it all today: it stops the moment a plan says it's at its limit. Office things are never sent.` }),
          h("div", { className: "card col", style: "gap:4px" }, h("b", { textContent: "Plans on the PC" }), v.brains.map(brainRow)),
          h("div", { className: "card col", style: "gap:8px" }, h("b", { textContent: "Night list" }),
            h("div", { className: "row nowrap", style: "gap:8px" }, ask, where, add),
            v.guides.length ? h("span", { className: "muted small", textContent: "Also waiting: a study guide for " + v.guides.map((g) => `${g.topic} (${g.project})`).join(", ") }) : null,
            v.jobs.length ? v.jobs.map(jobRow) : h("span", { className: "muted", textContent: "Nothing queued. Add a job and it runs on spare asks tonight." })),
          v.runs.length ? h("div", { className: "card col", style: "gap:6px" }, h("b", { textContent: "Last runs" }),
            v.runs.map((r) => h("span", { className: "small", textContent: `${when(r.at)} · ${r.name}: ${r.did.length ? r.did.join(", ") : "nothing done"}${r.missed.length ? " · skipped: " + r.missed.join("; ") : ""}` }))) : null));
        if (v.ran) toast(v.ran.did.length ? "Done: " + v.ran.did.length + (v.ran.did.length === 1 ? " job" : " jobs") : (v.ran.missed[0] || "Nothing was waiting"), v.ran.did.length ? "" : "bad");
      };
      paint(await api("/api/spare"));
    });
  }

  window.openSpare = openSpare;
  APPS.push(["spare", "Spare allowance", "Use what's left of a subscription before it resets, on jobs you queued", "#a78bfa",
    '<path d="M12 3a9 9 0 1 0 9 9"/><path d="M12 7v5l3 2M17 3h4v4"/>', () => openSpare()]);
})();
