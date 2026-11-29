/* Pi Hub - two small touches.
   1. Cut in: the moment the mic opens, anything the hub is saying out loud stops, so you can talk over it.
   2. The idle clock also says what is waiting for you (alerts from Lookout, jobs the Pi's brain is still doing).
   Uses hub.js helpers. No server side of its own. */
"use strict";

(() => {
  const md = navigator.mediaDevices;
  if (md && md.getUserMedia) {
    const real = md.getUserMedia.bind(md);
    md.getUserMedia = (constraints) => {
      if (constraints && constraints.audio) {
        try { if (window.speechSynthesis) speechSynthesis.cancel(); } catch (e) {}
        if (typeof status !== "undefined" && status && status.bluetooth) api("/api/speak/stop", {}).catch(() => {});
      }
      return real(constraints);
    };
  }

  const idle = $("idle");
  if (!idle) return;
  const line = h("div", { className: "next", id: "idleWaiting", style: "margin-top:8px;opacity:.75" });
  idle.append(line);
  let last = 0;
  const paint = async () => {
    if (!idle.classList.contains("on") || Date.now() - last < 60000) return;
    last = Date.now();
    const bits = [];
    try { const n = (await api("/api/lookout/now")).count || 0; if (n) bits.push(`${n} ALERT${n === 1 ? "" : "S"} WAITING`); } catch (e) {}
    const jobs = (typeof status !== "undefined" && status && status.jobs_waiting) || 0;
    if (jobs) bits.push(`THE PI'S BRAIN IS WORKING ON ${jobs} JOB${jobs === 1 ? "" : "S"}`);
    line.textContent = bits.join(" · ");
  };
  new MutationObserver(paint).observe(idle, { attributes: true, attributeFilter: ["class"] });
  setInterval(paint, 60000);
})();
