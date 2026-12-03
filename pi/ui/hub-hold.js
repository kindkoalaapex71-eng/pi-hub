/* Hold to confirm. Replaces the browser's own OK / Cancel box, which ignored the realm's look and was easy to tap through.
   holdOk("Delete this?") shows the question in the realm's colours with a button you press and hold; it resolves true
   when the hold finishes, false on Cancel, Escape or a tap outside. A quick tap does nothing, so nothing is deleted by accident.
   The idea is kokonutui's Hold Button, written here in plain JS (no React, no build). */
(function () {
  const HOLD_MS = 800;
  const DANGER = ["delete", "remove", "clear", "release", "forget"];
  const VERBS = { delete: "delete", remove: "remove", clear: "clear", release: "release", forget: "forget", run: "run", send: "send", stop: "stop", cancel: "cancel it", start: "start", take: "remove" };
  let open = null;

  window.holdOk = function holdOk(message, opts = {}) {
    if (open) open(false);
    const first = String(message).trim().split(/\s+/)[0].toLowerCase().replace(/[^a-z]/g, "");
    const verb = opts.verb || VERBS[first] || "confirm";
    const danger = opts.danger != null ? opts.danger : DANGER.includes(first);
    const el = (tag, props, ...kids) => { const e = Object.assign(document.createElement(tag), props || {}); e.append(...kids); return e; };

    return new Promise((resolve) => {
      const fill = el("i", { className: "holdfill" }), label = el("span", { textContent: "Hold to " + verb });
      const hold = el("button", { type: "button", className: "btn holdbtn" + (danger ? " danger" : "") }, fill, label);
      const cancel = el("button", { type: "button", className: "btn ghost", textContent: "Cancel" });
      const said = el("p", { className: "holdsaid", role: "status" });
      const card = el("div", { className: "holdcard" }, el("p", { className: "holdmsg", textContent: String(message) }), el("div", { className: "holdrow" }, cancel, hold), said);
      const dlg = el("dialog", { className: "holddlg" }, card);
      dlg.setAttribute("aria-label", String(message).split("\n")[0]);
      const stage = document.getElementById("stage");
      if (stage) dlg.style.setProperty("--fit", String(stage.getBoundingClientRect().width / (stage.offsetWidth || 1280)));   // the page is scaled to the screen; so is this

      let anim = null, done = false, nudge = 0, swap = 0;
      const finish = (ok) => {
        if (done) return; done = true; open = null; clearTimeout(nudge); clearTimeout(swap);
        dlg.classList.add("leaving"); setTimeout(() => { try { dlg.close(); } catch (e) {} dlg.remove(); }, 160);
        resolve(ok);
      };
      open = finish;
      const start = () => {
        if (done || (anim && anim.playbackRate > 0 && anim.playState === "running")) return;
        clearTimeout(nudge); swap = setTimeout(() => { label.textContent = "Keep holding"; }, 150);    // no flicker on a quick tap
        if (anim) { anim.playbackRate = 1; anim.play(); return; }                                    // pressed again while it drained: carry on from there
        anim = fill.animate([{ transform: "scaleX(0)" }, { transform: "scaleX(1)" }], { duration: HOLD_MS, easing: "linear", fill: "both" });
        anim.onfinish = () => { if (anim.playbackRate > 0) { hold.classList.add("done"); label.textContent = "Done"; said.textContent = "Confirmed"; setTimeout(() => finish(true), 180); } else { anim = null; } };
      };
      const letGo = () => {
        clearTimeout(swap);
        if (done || !anim || hold.classList.contains("done") || anim.playbackRate < 0) return;
        const short = (anim.currentTime || 0) < 220;
        anim.playbackRate = -3;                                                                       // drains back, faster than it filled
        label.textContent = short ? "Press and hold" : "Hold to " + verb;
        if (short) nudge = setTimeout(() => { label.textContent = "Hold to " + verb; }, 1400);
      };
      hold.addEventListener("pointerdown", (e) => { if (e.button === 0) { try { hold.setPointerCapture(e.pointerId); } catch (x) {} start(); } });
      for (const ev of ["pointerup", "pointercancel", "lostpointercapture", "blur"]) hold.addEventListener(ev, letGo);
      hold.addEventListener("pointermove", (e) => { const r = hold.getBoundingClientRect(); if (e.clientX < r.left - 24 || e.clientX > r.right + 24 || e.clientY < r.top - 24 || e.clientY > r.bottom + 24) letGo(); });   // slid off
      hold.addEventListener("keydown", (e) => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); if (!e.repeat) start(); } });
      hold.addEventListener("keyup", (e) => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); letGo(); } });
      hold.addEventListener("contextmenu", (e) => e.preventDefault());                                 // a long press must not open the browser menu
      cancel.onclick = () => finish(false);
      dlg.addEventListener("cancel", (e) => { e.preventDefault(); finish(false); });                   // Escape
      dlg.addEventListener("pointerdown", (e) => { if (e.target === dlg) finish(false); });            // a tap on the dimmed page
      document.body.append(dlg);
      try { dlg.showModal(); } catch (e) { dlg.setAttribute("open", ""); }
      cancel.focus();
    });
  };
})();
