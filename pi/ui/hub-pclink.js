/* Pi Hub - PC control (pi/pclink.py). Watch the PC's screen, approve or refuse what Coco wants to do there, stop
   everything, and tell Coco what to do next. Works on the touchscreen and on your phone.
   Apps > PC control. Everything shown comes from CocoClicky on the PC or the HDMI stick; it's put on screen as text. */
"use strict";

(() => {
  const P = { timer: null, shot: null, busy: false };

  async function screenBlob(from) {
    const r = await fetch(BASE + "/api/pclink/screen.jpg" + (from ? "?from=" + from : ""), { headers: authHeaders() });
    if (!r.ok) { let m = ""; try { m = (await r.json()).error; } catch (e) {} throw new Error(m || "No picture of the PC right now"); }
    return URL.createObjectURL(await r.blob());
  }

  function card(item) {
    const lines = item.steps ? item.steps.map((s, i) => h("li", { textContent: s })) : null;
    const decide = (approve) => async () => {
      try {
        const r = await api("/api/pclink/decide", { kind: item.kind, id: item.id, hash: item.hash, approve });
        toast(approve ? (r.status === "approved" || r.status === "running" ? "Approved" : "Sent: " + r.status) : "Refused", approve ? "good" : "");
      } catch (e) { toast(plain(e), "bad"); }
      refresh();
    };
    return h("div", { className: "card pcl-ask" },
      h("div", { className: "row nowrap" }, tag(item.kind === "plan" ? "Plan" : item.kind === "job" ? "Job" : "Action", "acc"), h("b", { className: "grow", textContent: item.title }),
        item.secondsLeft != null ? h("small", { className: "muted", textContent: item.secondsLeft + " s left" }) : null),
      item.what ? h("div", { className: "pcl-what", textContent: item.what }) : null,
      item.why ? h("div", { className: "muted small", textContent: item.why }) : null,
      lines ? h("ol", { className: "pcl-steps" }, lines) : null,
      h("div", { className: "row" }, btn("Approve", "main", decide(true)), btn("No", "", decide(false))));
  }

  /* Saved workflows: run one again (it still waits for your OK), or save a run Coco just did. */
  function wfCard() {
    const box = h("div", { className: "card" }, lab("Workflows"), h("div", { className: "muted small", textContent: "Loading…" }));
    api("/api/pclink/workflows").then((d) => {
      const runs = (d.runs || []).filter((r) => r.outcome === "done");
      fill(box, lab("Workflows"),
        (d.workflows || []).length ? d.workflows.map((w) => h("div", { className: "pcl-way" }, h("div", {}, h("b", { textContent: w.name }), h("div", { className: "muted small", textContent: w.steps.join(" · ").slice(0, 120) })),
          h("div", { className: "row" }, btn("Run", "main sm", async () => { const r = await api("/api/pclink/workflow", { do: "run", id: w.id }); toast(r.note || "Asked", "good"); refresh(); }),
            btn("Delete", "sm ghost", async (b) => { if (!b.dataset.sure) { b.dataset.sure = 1; b.textContent = "Sure?"; return; } await api("/api/pclink/workflow", { do: "delete", id: w.id }); refresh(); }))))
          : h("div", { className: "muted small", textContent: "None yet. After Coco finishes a run on the PC, save it here and run it again with one tap." }),
        runs.length ? [h("div", { className: "muted small", style: "margin-top:8px", textContent: "Save a finished run:" }), runs.slice(0, 3).map((r) => h("div", { className: "pcl-way" }, h("span", { textContent: (r.goal || "A run") + ` (${r.steps} steps)` }),
          btn("Save", "sm", async () => { const name = prompt("Name this workflow", r.goal || ""); if (!name) return; await api("/api/pclink/workflow", { do: "save", run: r.id, name }); toast("Saved", "good"); refresh(); })))] : null);
    }).catch(() => fill(box, lab("Workflows"), h("div", { className: "muted small", textContent: "Couldn't load them." })));
    return box;
  }

  function paint(body, st) {
    const sw = st.software || {}, parts = st.parts, pending = sw.pending || [];
    const pic = h("img", { className: "pcl-screen", alt: "The PC's screen", hidden: true });
    const picBox = h("div", { className: "pcl-shot" }, pic, h("div", { className: "muted small pcl-shotnote", textContent: "Loading the PC's screen…" }));
    const say = h("input", { type: "text", placeholder: "Tell Coco what to do on the PC", maxLength: 2000, className: "grow" });
    const send = btn("Send", "main", async () => { if (!say.value.trim()) return; await api("/api/pclink/say", { text: say.value }); say.value = ""; toast("Sent to Coco", "good"); });
    say.onkeydown = (e) => { if (e.key === "Enter") send.click(); };

    const status = [];
    if (!st.paired) status.push(h("div", { className: "card accent" }, lab("Pair with the PC"),
      h("div", { textContent: "Pairing lets this Pi (and your phone, through it) see the PC's screen and approve or stop what Coco does there. CocoClicky has to be running on the PC." }),
      h("div", { className: "row" }, btn("Pair", "main", async () => { const r = await api("/api/pclink/pair", {}); P.pairing = true; fill(status[0], lab("Check the PC"), h("div", { className: "pcl-code", textContent: r.code }), h("div", { textContent: r.message }), h("div", { className: "row" }, btn("I clicked Allow", "main", () => { P.pairing = false; return refresh(); }))); }))));
    else if (st.error) status.push(h("div", { className: "card" }, lab("PC"), h("div", { className: "muted", textContent: st.error })));

    const run = sw.run && !["done", "stopped", "cancelled", "failed"].includes(sw.run.status) ? sw.run : null;
    fill(body, h("div", { className: "pcl" },
      h("div", { className: "pcl-left" }, picBox,
        h("div", { className: "row nowrap" }, say, send),
        h("div", { className: "row" }, btn("Stop everything", "danger", async () => { await api("/api/pclink/stop", {}); toast("Stopped", "good"); refresh(); }),
          sw.away && sw.away.pinSet ? btn(sw.away.on ? "End Away mode" : "Away mode", "", async () => {
            const r = await api("/api/pclink/away", { on: !sw.away.on }); if (r.error) { toast(r.error, "bad"); return; }
            toast(r.away && r.away.on ? "Away mode on: the PC is covered and stays awake" : "Away mode off", "good"); refresh(); }) : null,
          parts && parts.ready ? btn("Wake PC", "", async () => { await api("/api/pclink/wake", {}); toast("Pressed Shift on the PC", "good"); }) : null,
          parts && parts.ready ? btn("Unlock PC", "", async (b) => { if (!b.dataset.sure) { b.dataset.sure = 1; b.textContent = "Tap again to unlock"; return; } await api("/api/pclink/unlock", {}); toast("Typed your PIN on the PC", "good"); }) : null)),
      h("div", { className: "pcl-right" }, status,
        pending.length ? [h("div", { className: "row nowrap needhead" }, h("h1", { className: "sm grow", textContent: "Waiting on you" }), h("span", { className: "countchip", textContent: String(pending.length) })), pending.map(card)]
          : st.paired && !st.error ? h("div", { className: "card" }, lab("Waiting on you"), h("div", { className: "muted", textContent: "Nothing. When Coco wants to click, type, send or delete something on the PC, it shows up here first." })) : null,
        run ? h("div", { className: "card" }, lab("Coco's run"), h("ol", { className: "pcl-steps" }, run.steps.map((s) => h("li", { className: "st-" + s.state, textContent: s.what + (s.state ? " · " + s.state : "") }))), run.reason ? h("div", { className: "muted small", textContent: run.reason }) : null) : null,
        (sw.jobs || []).length ? h("div", { className: "card" }, lab("Jobs"), sw.jobs.map((j) => h("div", { className: "pcl-job" }, h("b", { textContent: j.title }), tag(j.status), j.last ? h("div", { className: "muted small", textContent: j.last }) : null))) : null,
        (st.saved || sw.saved) ? ((s) => h("div", { className: "card" }, lab("Answered on the PC, not the cloud"), h("div", { textContent: `${s.local} of ${s.total} quick questions never went to Claude (${s.pct}%).` })))(st.saved || sw.saved) : null,
        st.paired && !st.error ? wfCard() : null,
        h("div", { className: "card" }, lab("Ways in"),
          h("div", { className: "pcl-way" }, h("b", { textContent: "CocoClicky on the PC" }), tag(st.paired && !st.error ? "connected" : "not connected", st.paired && !st.error ? "good" : "")),
          h("div", { className: "pcl-way" }, h("b", { textContent: "HDMI stick + Pico" }), tag(parts ? (parts.ready ? "ready" : "not ready") : "not set up", parts && parts.ready ? "good" : "")),
          parts && !parts.ready ? h("div", { className: "muted small", textContent: [parts.eyes && parts.eyes.reason, parts.hands && parts.hands.reason, parts.error].filter(Boolean).join(" · ") || "See pico/README.md" }) : null,
          !parts ? h("div", { className: "muted small", textContent: "With about $20 of parts the Pi can see and type on any computer, and wake or unlock a locked PC. See pico/README.md." }) : null),
        st.paired ? h("div", { className: "row" }, btn("Save Windows PIN", "sm", async () => {
          const pin = h("input", { type: "password", placeholder: "Windows PIN or password", autocomplete: "off" });
          openSheet("pcpin", "Windows PIN", (b) => fill(b, h("div", { className: "card" }, lab("For Unlock PC"), h("div", { className: "muted", textContent: "It's saved on the PC, locked to your Windows account, not on this Pi. It's only typed when you tap Unlock PC, through the Pico." }), pin,
            h("div", { className: "row" }, btn("Save", "main", async () => { await api("/api/pclink/unlock-pin", { pin: pin.value }); pin.value = ""; toast("Saved on the PC", "good"); closeSheet(); }), btn("Forget it", "", async () => { await api("/api/pclink/unlock-pin", { pin: "" }); toast("Forgotten", "good"); closeSheet(); })))));
        }), btn("Unpair", "sm ghost", async (b) => { if (!b.dataset.sure) { b.dataset.sure = 1; b.textContent = "Tap again to unpair"; return; } await api("/api/pclink/unpair", {}); refresh(); })) : null)));

    if (st.paired || (parts && parts.ready)) {
      screenBlob().then((url) => { if (P.shot) URL.revokeObjectURL(P.shot); P.shot = url; pic.src = url; pic.hidden = false; picBox.lastChild.remove(); })
        .catch((e) => { picBox.lastChild.textContent = plain(e); });
    } else picBox.lastChild.textContent = "Pair with the PC (or plug in the HDMI stick) to see its screen here.";
  }

  async function refresh() {
    if (sheetName !== "pclink" || P.busy || P.pairing) return;
    const typing = document.activeElement && document.activeElement.tagName === "INPUT" && $("sheetBody").contains(document.activeElement);
    if (typing && document.activeElement.value) return;               // don't wipe what you're typing
    P.busy = true;
    try { paint($("sheetBody"), await api("/api/pclink/state")); }
    catch (e) { fill($("sheetBody"), empty("Can't reach PC control", plain(e))); }
    finally { P.busy = false; }
  }

  function openPcLink() {
    openSheet("pclink", "PC control", async () => {
      clearInterval(P.timer);
      await refresh();
      P.timer = setInterval(() => { if (sheetName !== "pclink") return clearInterval(P.timer); refresh(); }, 4000);
    }, { full: true });
  }

  window.openPcLink = openPcLink;
  APPS.push(["pclink", "PC control", "See the PC's screen, approve what Coco does there, or stop it", "#f97316",
    '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>', () => openPcLink()]);
})();
