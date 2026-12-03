/* Motion that answers the hand, 2026-12-01. Everything here moves with transform and opacity only, so it stays light on the Pi.
   - a soft light in the realm's accent sits under the page and follows the finger or mouse
   - every press leaves a ring where it landed
   - the art on a realm's banner leans toward the pointer and hops when tapped
   People who ask their system for less motion get none of it. Styles are in hub-motion.css. */
(function () {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const stage = document.getElementById("stage"), backdrop = document.getElementById("backdrop");
  if (!stage || !backdrop) return;
  const light = Object.assign(document.createElement("i"), { id: "touchlight" });
  const ring = Object.assign(document.createElement("i"), { id: "tapring" });
  backdrop.append(light); stage.append(ring);

  /* a point on the screen, in the stage's own 1280x720 units */
  const at = (e) => { const b = stage.getBoundingClientRect(), s = b.width / (stage.offsetWidth || 1280); return [(e.clientX - b.left) / s, (e.clientY - b.top) / s]; };
  const PRESSABLE = "button, a, input, select, textarea, [role=button], [tabindex], label";
  let fade = 0, frame = 0, next = null, banner = null;

  const move = () => {
    frame = 0; if (!next) return;
    light.style.transform = `translate3d(${next[0] - 210}px, ${next[1] - 210}px, 0)`;
    if (banner) {
      const r = banner.getBoundingClientRect();
      banner.style.setProperty("--hx", (((next[2] - r.left) / r.width) * 2 - 1).toFixed(3));
      banner.style.setProperty("--hy", (((next[3] - r.top) / r.height) * 2 - 1).toFixed(3));
    }
  };
  addEventListener("pointermove", (e) => {
    const [x, y] = at(e); next = [x, y, e.clientX, e.clientY];
    const b = e.target.closest ? e.target.closest(".hero") : null;
    if (banner && banner !== b) { banner.style.removeProperty("--hx"); banner.style.removeProperty("--hy"); }
    banner = b;
    light.classList.add("on"); clearTimeout(fade); fade = setTimeout(() => light.classList.remove("on"), 1600);
    if (!frame) frame = requestAnimationFrame(move);
  }, { passive: true });

  addEventListener("pointerdown", (e) => {
    const [x, y] = at(e); next = [x, y, e.clientX, e.clientY]; move();
    light.classList.add("on"); clearTimeout(fade); fade = setTimeout(() => light.classList.remove("on"), 1600);
    const strong = !!(e.target.closest && e.target.closest(PRESSABLE));
    ring.style.left = x + "px"; ring.style.top = y + "px";
    ring.animate([{ transform: "translate(-50%, -50%) scale(.25)", opacity: strong ? 0.6 : 0.28 }, { transform: "translate(-50%, -50%) scale(1)", opacity: 0 }],
      { duration: strong ? 460 : 620, easing: "cubic-bezier(.16, 1, .3, 1)" });
    const art = e.target.closest && e.target.closest(".hero");
    if (art) { const img = art.querySelector("img"); if (img) img.animate([{ translate: "0 0" }, { translate: "0 -14px", offset: 0.35 }, { translate: "0 0" }], { duration: 520, easing: "cubic-bezier(.16, 1, .3, 1)", composite: "add" }); }
  }, { passive: true, capture: true });
  addEventListener("pointerleave", () => light.classList.remove("on"));
})();
