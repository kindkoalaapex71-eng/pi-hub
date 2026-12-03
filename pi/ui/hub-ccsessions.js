/* Pi Hub - Claude sessions board: Hari's live and recent Claude Code sessions on the PC, read only.
   Data: GET /api/pc/claude-sessions (Pi) -> hub GET /api/claude-sessions (hub/ccsessions_pc.py), which reads only the
   end of each transcript (or the optional hook files) and sends metadata: project folder name, branch, times, state.
   No prompt text or message content ever reaches the Pi. Answering prompts from here is a later, separate step.
   A small "needs you" badge sits in the bottom-left corner whenever a session waits on a permission prompt or a
   question; tap it to open the board. ccsSummary/ccsLabel are pure (tests/ccsessions_test.js runs them in node). */
"use strict";

const CCS_POLL = 20000;

/* -> { needs, sure, working, text } for the corner badge; text is "" when nothing needs you. */
function ccsSummary(d) {
  const list = (d && d.ok && d.sessions) || [];
  const needs = list.filter((s) => s.status === "needs_you"), sure = needs.filter((s) => s.sure);
  const working = list.filter((s) => s.status === "working").length;
  let text = "";
  if (sure.length) text = sure.length === 1 ? `${sure[0].project} needs you` : `${sure.length} Claude sessions need you`;
  else if (needs.length) text = needs.length === 1 ? `${needs[0].project} may need you` : `${needs.length} Claude sessions may need you`;
  return { needs: needs.length, sure: sure.length, working, text };
}

/* One session's state in plain words: [badge text, css class, detail]. Never anything from the chat itself. */
function ccsLabel(s) {
  if (s.status === "needs_you") {
    const what = s.why === "question" ? "Asking you a question" : s.why === "plan" ? "Wants you to approve a plan"
      : `Waiting for your OK${s.tool ? ` to use ${s.tool}` : ""}`;
    return s.sure ? ["Needs you", "bad", what] : ["Needs you?", "warn", `${what} (or a long ${s.tool || "tool"} run)`];
  }
  if (s.status === "working") return ["Working", "ok", s.why === "tool" ? `Running ${s.tool || "a tool"}` : "Thinking"];
  return ["Idle", "", s.why === "stopped" ? "Stopped mid-turn (closed or interrupted)" : s.why === "left" ? "Left waiting a long time" : s.why === "ended" ? "Session ended" : "Done, waiting for your next message"];
}

/* Chimes (the borrow list's "chime when a task finishes", plus agents-deck's attention idea; no code copied).
   prev/next = two answers in a row. -> { asks: projects that just started to surely need you,
   done: projects whose turn just finished }. Nothing on the first answer, and nothing for guesses ("needs you?"). */
function ccsChanges(prev, next) {
  const was = new Map(((prev && prev.ok && prev.sessions) || []).map((s) => [s.id, s]));
  const asks = [], done = [];
  if (!was.size && !(prev && prev.ok)) return { asks, done };
  for (const s of (next && next.ok && next.sessions) || []) {
    const p = was.get(s.id);
    if (s.status === "needs_you" && s.sure && !(p && p.status === "needs_you" && p.sure)) asks.push(s.project);
    else if (p && p.status === "working" && s.status === "idle" && s.why === "done") done.push(s.project);
  }
  return { asks, done };
}
const ccsQuiet = (d) => d.getHours() >= 22 || d.getHours() < 7;       /* the hub's bedtime: no sounds */

if (typeof module !== "undefined" && module.exports) module.exports = { ccsSummary, ccsLabel, ccsChanges, ccsQuiet, CCS_POLL };
else {
  APPS.push(["ccsessions", "Claude sessions", "Your Claude Code sessions on the PC, and which need you", "#f59e0b",
    '<rect x="3" y="4" width="18" height="14" rx="2"/><path d="M7 9l3 3-3 3M12 15h5"/>', () => openClaudeSessions()]);

  window.ccsLatest = null;                       /* the last answer, shared with the pet (hub-tokenpet.js) */
  const badge = h("button", { type: "button", className: "ccs-badge", ariaLive: "polite", onclick: () => openClaudeSessions() });
  document.getElementById("stage").append(badge);

  const poll = async () => {
    if (document.hidden) return;
    const prev = window.ccsLatest;
    try { window.ccsLatest = await api("/api/pc/claude-sessions"); } catch (e) { window.ccsLatest = null; }
    const ch = ccsChanges(prev, window.ccsLatest);
    if ((ch.asks.length || ch.done.length) && !ccsQuiet(new Date())) {
      chime(true);
      toast(ch.asks.length ? `Claude needs you in ${ch.asks.join(", ")}` : `Claude finished in ${ch.done.join(", ")}`, ch.asks.length ? "bad" : "good", 6000);
    }
    const sum = ccsSummary(window.ccsLatest);
    badge.classList.toggle("on", !!sum.text);
    badge.classList.toggle("maybe", !sum.sure);
    if (sum.text) fill(badge, h("i"), sum.text);
    if (sheetName === "ccsessions" && openClaudeSessions.paint) openClaudeSessions.paint(window.ccsLatest);
  };
  setTimeout(poll, 4000); setInterval(poll, CCS_POLL);

  window.openClaudeSessions = function openClaudeSessions() {
    openSheet("ccsessions", "Claude sessions", async (body, tools) => {
      tools.append(allApps());
      const view = h("div", { className: "ccs-app" });
      const paint = (d) => {
        if (sheetName !== "ccsessions") return;
        if (!d) return fill(view, empty("Sessions aren't available", "The Pi couldn't reach the hub on the PC."));
        if (!d.ok) return fill(view, empty("Sessions aren't available", d.error));
        const sum = ccsSummary(d), list = d.sessions || [];
        fill(view,
          h("div", { className: "ccu-stats" },
            h("div", { className: "ccu-stat" }, h("span", { className: "lab", textContent: "NEEDS YOU" }), h("b", { textContent: String(sum.needs) }), h("span", { className: "muted", textContent: sum.needs && !sum.sure ? "best guess from the logs" : "permission prompts and questions" })),
            h("div", { className: "ccu-stat" }, h("span", { className: "lab", textContent: "WORKING" }), h("b", { textContent: String(sum.working) }), h("span", { className: "muted", textContent: "in a turn right now" })),
            h("div", { className: "ccu-stat" }, h("span", { className: "lab", textContent: "LAST 24 HOURS" }), h("b", { textContent: String(list.length) }), h("span", { className: "muted", textContent: "sessions on the PC" }))),
          list.length ? h("div", { className: "ccs-list", role: "list" }, list.map((s) => {
            const [text, cls, detail] = ccsLabel(s);
            return h("article", { className: "ccs-row " + s.status + (s.live ? " live" : ""), role: "listitem" },
              h("i", { className: "ccs-dot" }),
              h("div", { className: "grow" }, h("b", { textContent: s.project }), h("span", { className: "muted small", textContent: `${s.branch && s.branch !== "HEAD" ? s.branch + " · " : ""}${detail}` })),
              h("span", { className: "muted small", textContent: ago(s.last_active) }), tag(text, cls));
          })) : empty("No Claude Code sessions in the last day", "They show up here as soon as one starts on the PC."),
          h("div", { className: "row" }, h("span", { className: "muted grow small", textContent: (d.hooks ? "Exact states from Claude Code's hooks where available. " : "States are read from the ends of the session logs; \"Needs you?\" is a guess (a long run looks the same). ") + `Read only: answer on the PC. Checked ${ago(d.checked)}.` }),
            btn("Refresh", "sm ghost", () => poll())));
      };
      openClaudeSessions.paint = paint;
      fill(body, view);
      if (window.ccsLatest) paint(window.ccsLatest); else fill(view, empty("Looking at the PC's Claude Code sessions", ""));
      await poll();
    }, { full: true });
  };
}
