/* Pi Hub - calm moving backgrounds (Radiant shaders by Paul Bakaus, MIT, copied unchanged into vendor/radiant/).
 *   Off (default)        nothing moves
 *   Clock                the idle clock gets a slow moonlit-water backdrop
 *   Clock and realms     also a faint backdrop on Home, Research and Coding (School and Office stay light and still)
 * Kept light for the Pi 5: each shader draws at half size and is scaled up (a quarter of the pixels), only one runs
 * at a time, it is removed (not just hidden) whenever it isn't on screen or the page is hidden, never at night on the
 * clock, and never at all when the system asks for reduced motion. The setting is a tile on the Apps sheet.
 * Uses the helpers in hub.js.
 */
"use strict";

const radiant = (() => {
  const REALM = { home: "shifting-veils", research: "aurora-veil", coding: "stardust-veil" };
  const SLOW = { "moonlit-ripple": ["RIPPLE_SPEED", 0.3], "aurora-veil": ["AURORA_SPEED", 0.5], "shifting-veils": ["LAYER_SPEED", 0.5], "stardust-veil": ["DRIFT_SPEED", 0.5] };
  const MODES = [["off", "Moving backgrounds: off"], ["clock", "Moving backgrounds: clock"], ["all", "Moving backgrounds: clock and realms"]];
  const calm = matchMedia("(prefers-reduced-motion: reduce)");
  const mode = () => store.get("radiant", "off");
  const allowed = () => mode() !== "off" && !calm.matches && !document.hidden;

  function frame(name, opacity) {
    const box = h("div", { className: "radiant", style: `position:absolute;inset:0;overflow:hidden;pointer-events:none;z-index:0;opacity:${opacity}` });
    const f = h("iframe", { src: `/vendor/radiant/${name}.html`, title: "", tabIndex: -1, loading: "eager",
      style: "position:absolute;left:0;top:0;width:50%;height:50%;border:0;transform:scale(2);transform-origin:0 0;pointer-events:none" });
    f.dataset.shader = name; box.setAttribute("aria-hidden", "true");
    f.onload = () => {
      try { const lab = f.contentDocument.querySelector(".label"); if (lab) lab.style.display = "none"; } catch (e) {}      // same origin: hide the shader's name tag
      const slow = SLOW[name]; if (slow) f.contentWindow.postMessage({ type: "param", name: slow[0], value: slow[1] }, location.origin);
    };
    box.append(f);
    return box;
  }
  function place(host, name, opacity) {
    const have = host.querySelector(":scope > .radiant");
    if (!name) { if (have) have.remove(); return; }
    if (have && have.firstChild.dataset.shader === name) return;
    if (have) have.remove();
    host.prepend(frame(name, opacity));
  }
  function paint() {
    const idle = $("idle"), back = $("backdrop"), idleOn = idle && idle.classList.contains("on");
    if (idle) place(idle, allowed() && idleOn && !idle.classList.contains("night") ? "moonlit-ripple" : null, 0.85);
    if (back) place(back, allowed() && mode() === "all" && !idleOn ? REALM[document.body.dataset.realm] : null, 0.35);   // only one runs at a time
  }
  function cycle() {
    const i = MODES.findIndex(([k]) => k === mode()), next = MODES[(i + 1) % MODES.length];
    store.set("radiant", next[0]); paint();
    toast(calm.matches && next[0] !== "off" ? "Your system asks for less motion, so they stay still." : next[1], "good");
    return next[1];
  }
  const label = () => (MODES.find(([k]) => k === mode()) || MODES[0])[1];
  if ($("idle")) new MutationObserver(paint).observe($("idle"), { attributes: true, attributeFilter: ["class"] });
  new MutationObserver(paint).observe(document.body, { attributes: true, attributeFilter: ["data-realm"] });
  document.addEventListener("visibilitychange", paint);
  if (calm.addEventListener) calm.addEventListener("change", paint);
  paint();
  return { cycle, label, paint };
})();
