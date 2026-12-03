/* Claude usage (tokens and cost per day, from the PC's own logs through ccusage) and Night jobs (how the last run went). */
"use strict";

APPS.push(
  ["claudeusage", "Claude usage", "Claude Code tokens and cost, last two weeks", "#f97316", '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>', () => openClaudeUsage()],
  ["nightjobs", "Night jobs", "Heavy local jobs that run while you sleep", "#a78bfa", '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/><path d="M15 3v3M13.5 4.5h3"/>', () => openNightJobs()]
);

const ccuTokens = (n) => n >= 1e9 ? `${(n / 1e9).toFixed(2)}B` : n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${Math.round(n / 1e3)}k` : String(n || 0);
const ccuCost = (n) => `$${(n || 0).toFixed(2)}`;
const ccuClock = (ts) => new Date(ts * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
const ccuDay = (ts) => new Date(ts * 1000).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" });

/* A warning chip from 80% used (the same steps as agents-deck: near from 80, nearly out from 95). */
const ccuLevel = (w, what = "") => !w || w.used < 80 ? null : tag(w.used >= 95 ? `${what}nearly out` : `${what}near the limit`, w.used >= 95 ? "bad" : "warn");

/* Codex's allowance, read on the PC from Codex's own session logs (numbers only). A window is "old" when its newest
   event is older than the window, or its reset has passed; then the % is from an old window and isn't trusted. */
const ccuWinName = (k) => k === "five_hour" ? "5 hours" : k === "seven_day" ? "week" : /^window_\d+$/.test(k) ? (+k.slice(7) >= 1440 ? `${+k.slice(7) / 1440} days` : `${+k.slice(7) / 60} hours`) : k;
function ccuCodex(c) {
  if (!c) return null;
  const wins = Object.entries(c.windows || {}).sort((a, b) => a[1].minutes - b[1].minutes);
  return h("div", { className: "ccu-stats" },
    h("div", { className: "ccu-stat" }, h("span", { className: "lab", textContent: "CODEX ALLOWANCE" }),
      c.ok && wins.length ? h("b", { textContent: wins.map(([k, w]) => `${ccuWinName(k)} ${Math.round(w.used)}%`).join(" · ") }) : h("b", { textContent: "-" }),
      ...(c.ok ? wins.map(([k, w]) => w.stale ? tag(`${ccuWinName(k)}: old`, "") : ccuLevel(w, ccuWinName(k) + " ")) : []),
      h("span", { className: "muted", textContent: c.ok ? wins.map(([k, w]) => `${ccuWinName(k)} resets ${ccuDay(w.resets_at)}${w.stale ? " (old reading)" : ""}`).join(" · ") + ` · last seen ${ago(c.at)}` : c.error || "No Codex data" })));
}

/* The real plan allowance (from the status line snapshot) and the "runs out at" forecast, both from the hub. */
function ccuAllowance(d) {
  const w = (d.limits && d.limits.windows) || {}, f = d.forecast || {};
  const five = w.five_hour, week = w.seven_day;
  let out = "", note = "";
  if (f.active && f.runs_out) {
    out = f.used >= 100 ? "At the 5-hour limit now" : f.lasts ? `Lasts until the reset at ${ccuClock(f.resets_at)}` : `Runs out about ${ccuClock(f.runs_out)}`;
    note = f.basis === "plan" ? `${f.pct_per_hour}% of the 5 hours an hour at this rate` : "Rough guess against your busiest recent 5-hour block; the status line gives the real figure";
  } else if (f.active) {
    out = "Can't tell yet"; note = "Needs the status line snapshot, or a few more days of history";
  } else if (d.forecast) {
    out = "Not in use"; note = "No Claude Code use in the current 5 hours";
  }
  return h("div", { className: "ccu-stats" },
    h("div", { className: "ccu-stat" }, h("span", { className: "lab", textContent: "5-HOUR ALLOWANCE" }),
      h("b", { textContent: five ? `${Math.round(five.used)}% used` : "-" }), ccuLevel(five), ccuLevel(week, "week "),
      h("span", { className: "muted", textContent: five ? `Resets ${ccuClock(five.resets_at)}` + (week ? ` · week ${Math.round(week.used)}% (resets ${ccuDay(week.resets_at)})` : "") : d.limits && d.limits.ok ? "No current window (it has reset)" : "Status line not set up yet (see README)" })),
    h("div", { className: "ccu-stat" }, h("span", { className: "lab", textContent: "BURN RATE NOW" }),
      h("b", { textContent: f.active ? `${ccuCost(f.cost_per_hour)}/h` : "-" }),
      h("span", { className: "muted", textContent: f.active ? `${ccuTokens(f.tokens_per_minute)} tokens a minute, at API prices` : "Nothing running" })),
    h("div", { className: "ccu-stat" }, h("span", { className: "lab", textContent: "RUNS OUT" }),
      h("b", { textContent: out || "-" }), h("span", { className: "muted", textContent: note })));
}

function openClaudeUsage() {
  openSheet("claudeusage", "Claude usage", async (body, tools) => {
    tools.append(allApps());
    const view = h("div", { className: "ccu-app" });
    const load = async (fresh) => {
      fill(view, empty("Reading Claude Code's logs on the PC", "The first read can take a minute."));
      let d;
      try { d = await api("/api/pc/claude-usage" + (fresh ? "?fresh=1" : "")); } catch (e) { if (sheetName === "claudeusage") fill(view, empty("Usage isn't available", e.message)); return; }
      if (sheetName !== "claudeusage") return;
      if (!d.ok) return fill(view, empty("Usage isn't available", d.error, btn("Try again", "main", () => load(true))));
      const top = Math.max(...d.days.map((x) => x.cost), 0.01);
      const today = d.days[d.days.length - 1] || {};
      fill(view,
        h("div", { className: "ccu-stats" },
          h("div", { className: "ccu-stat" }, h("span", { className: "lab", textContent: "THIS WEEK" + (d.week ? ` (FROM ${d.week.start})` : "") }), h("b", { textContent: d.week ? ccuCost(d.week.cost) : "$0.00" }), h("span", { className: "muted", textContent: d.week ? `${ccuTokens(d.week.tokens)} tokens` : "Nothing yet this week" })),
          h("div", { className: "ccu-stat" }, h("span", { className: "lab", textContent: "TODAY" }), h("b", { textContent: ccuCost(today.cost) }), h("span", { className: "muted", textContent: `${ccuTokens(today.tokens)} tokens` })),
          h("div", { className: "ccu-stat" }, h("span", { className: "lab", textContent: `LAST ${d.days.length} DAYS` }), h("b", { textContent: ccuCost(d.totals.cost) }), h("span", { className: "muted", textContent: `${ccuTokens(d.totals.tokens)} tokens · ${ccuTokens(d.totals.output)} written` }))),
        ccuAllowance(d),
        ccuCodex(d.codex_limits),
        h("div", { className: "ccu-days", role: "list", ariaLabel: "Cost per day" }, d.days.slice().reverse().map((x) => h("div", { className: "ccu-day", role: "listitem", title: `${x.date}: ${ccuTokens(x.tokens)} tokens (in ${ccuTokens(x.input)}, out ${ccuTokens(x.output)}, cache read ${ccuTokens(x.cache_read)}, cache write ${ccuTokens(x.cache_write)})` },
          h("span", { textContent: new Date(x.date + "T12:00").toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" }) }),
          h("div", { className: "ccu-bar" }, h("i", { style: `width:${Math.round((x.cost / top) * 100)}%` })),
          h("span", { textContent: x.tokens ? ccuCost(x.cost) : "-" })))),
        d.models.length ? h("div", { className: "vault-tags" }, d.models.slice(0, 8).map((m) => tag(`${m.model} ${ccuCost(m.cost)}`))) : null,
        h("div", { className: "row" }, h("span", { className: "muted grow small", textContent: `Cost is what the same tokens would cost at API prices (ccusage's own price list); a plan doesn't bill this. Checked ${ago(d.checked)}.` }), btn("Refresh", "sm ghost", () => load(true))));
    };
    fill(body, view);
    await load(false);
  }, { full: true });
}

function openNightJobs() {
  openSheet("nightjobs", "Night jobs", async (body, tools) => {
    tools.append(allApps());
    const view = h("div", { className: "night-app" });
    const label = { passed: ["Passed", "good"], failed: ["Failed", "bad"], timed_out: ["Took too long", "bad"], skipped: ["Skipped", ""], error: ["Didn't start", "bad"], held: ["Held: PC busy or allowance low", "warn"] };
    const load = async () => {
      let d;
      try { d = await api("/api/pc/night-jobs"); } catch (e) { if (sheetName === "nightjobs") fill(view, empty("Night jobs aren't available", e.message)); return; }
      if (sheetName !== "nightjobs") return;
      const last = d.last;
      fill(view,
        h("div", { className: "vault-hero" }, h("span", { className: "lab", textContent: "USE IT BEFORE IT RESETS" }),
          h("h2", { textContent: last ? (last.ok ? "Last night's jobs all passed." : "Last run needs a look.") : "No night run yet." }),
          h("p", { className: "muted", textContent: d.running ? "Running now on the PC." : last ? `Last run ${when(last.started)}, took ${Math.round((last.finished - last.started) / 60)} min.` : "Turn on the weekly run with the schtasks line in the Pi Hub README, or run hub\\nightjobs.py run on the PC." })),
        d.error ? empty("The jobs list has a problem", d.error) : null,
        (last ? last.jobs : []).map((j) => { const [text, cls] = label[j.status] || [j.status, ""];
          return h("article", { className: "night-job" }, h("div", { className: "row" }, h("b", { className: "grow", textContent: j.name }), tag(text, cls), h("span", { className: "muted small", textContent: `${Math.round(j.seconds || 0)} s` + (j.waited ? `, waited ${Math.round(j.waited / 60)} min` : "") })),
            h("details", {}, h("summary", { className: "muted small", textContent: "Output" }), h("pre", { textContent: j.output || "" }))); }),
        h("div", { className: "night-job" }, h("span", { className: "lab", textContent: "THE LIST (hub/nightjobs.json ON THE PC)" }),
          d.jobs.map((j) => h("div", { className: "row" }, h("span", { className: "grow", textContent: `${j.name}: ${j.command}` }), j.problem ? tag("Can't run", "bad") : tag(j.enabled ? "On" : "Off", j.enabled ? "good" : "")))),
        h("div", { className: "row" }, h("span", { className: "muted grow small", textContent: "Local jobs only: they never send email, post, or push git." + (d.holds ? ` Each waits while the PC's CPU is over ${d.holds.cpu_busy}% (up to ${Math.round(d.holds.cpu_max_wait / 60)} min) or Claude's 5-hour allowance is at ${d.holds.allowance_hold}% or more; nothing is stopped.` : "") }), btn("Refresh", "sm ghost", load)));
    };
    fill(body, view);
    await load();
  }, { full: true });
}
