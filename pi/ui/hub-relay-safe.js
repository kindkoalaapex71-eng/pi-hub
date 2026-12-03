/* Pi Hub - relay replies that need you (hub + Relay extension 0.4.1).
   When a chat's reply couldn't be collected (its tab closed, or no finished reply in time), the hub holds it and asks:
   Retry (send it again under a new request id), Skip (this teammate) or Cancel (the whole relay or flow step).
   When a send is "uncertain" (typed, but Chrome couldn't confirm it left the box) nothing is ever sent again by itself:
   you look at the tab, then say "It went" or, if it isn't there, Retry. hub.js calls relayNeeds(state) on every refresh. */
"use strict";

const relaySafe = { box: null, seen: "" };
const RELAY_WORDS = { retry: "Retry", skip: "Skip this one", cancel: "Cancel all", sent: "It went", wait: "Keep waiting" };

function relayNeeds(st) {
  const ws = ((st && st.watches) || []).filter((w) => w.status === "waiting" && w.needs && (w.choices || []).length);
  if (!relaySafe.box) { relaySafe.box = h("div", { className: "relay-needs", role: "status", ariaLive: "polite" }); document.body.append(relaySafe.box); }
  const key = ws.map((w) => `${w.id}:${w.needs}:${w.attempt}:${w.problem}`).join("|");
  if (key === relaySafe.seen) return;
  relaySafe.seen = key;
  if (!ws.length) { fill(relaySafe.box); relaySafe.box.classList.remove("on"); return; }
  relaySafe.box.classList.add("on");
  fill(relaySafe.box, ws.slice(0, 4).map((w) => h("div", { className: "card accent" },
    h("div", { className: "row nowrap" }, tag(w.needs === "uncertain" ? "Check the tab" : "Needs you", "warn"), h("b", { className: "grow", textContent: short(w.target) + (w.project ? ` · ${w.project}` : "") + (w.attempt > 1 ? ` · try ${w.attempt}` : "") })),
    h("div", { className: "muted small", textContent: plain(w.problem || "") }),
    h("div", { className: "row" }, w.choices.map((c) => btn(RELAY_WORDS[c] || c, c === "retry" || c === "sent" ? "sm main" : "sm", async (b) => {
      let sure = false;
      if (c === "retry" && w.needs === "uncertain") {
        if (!await holdOk(`It may already be in ${short(w.target)}. Look at that tab first.\n\nSend it again anyway?`, { verb: "send again" })) return;
        sure = true;
      }
      if (c === "cancel" && !await holdOk("Cancel this for every chat it went to?")) return;
      b.disabled = true;
      try { await api(`/api/relay/watches/${w.id}/choose`, { choice: c, ...(sure ? { sure: true } : {}) }); toast({ retry: "Sent again", skip: "Skipped", cancel: "Cancelled", sent: "OK, waiting for its reply", wait: "Waiting again" }[c] || "Done", "good"); }
      catch (e) { fail(e); }
      relaySafe.seen = ""; if (typeof refresh === "function") refresh();
    }))))));
}

document.head.append(h("style", { textContent: ".relay-needs{position:fixed;right:12px;bottom:12px;z-index:60;max-width:min(420px,calc(100vw - 24px));display:none;flex-direction:column;gap:8px}.relay-needs.on{display:flex}.relay-needs .card{margin:0;box-shadow:0 6px 24px #0006}" }));
