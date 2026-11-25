/* Accessibility fixes from an axe scan (2026-11-22). Loaded last; it adjusts what the other scripts draw instead of editing them. */
{
  const sheet = $("sheet"), banner = $("banner"), brand = $("brand");
  // A closed sheet is out of reach for screen readers and the keyboard, and has no empty title to announce.
  const sheetState = () => { const open = sheet.classList.contains("on"); sheet.inert = !open; sheet.toggleAttribute("aria-hidden", !open); };
  new MutationObserver(sheetState).observe(sheet, { attributes: true, attributeFilter: ["class"] }); sheetState();
  const head = sheet.querySelector("header"); if (head) head.setAttribute("role", "group");      // not a second page banner
  // The notice button only exists for people when it has something to say.
  const bannerState = () => { const empty = !banner.textContent.trim(); if (empty) banner.setAttribute("aria-label", "No notices"); else banner.removeAttribute("aria-label"); banner.tabIndex = empty ? -1 : 0; };
  new MutationObserver(bannerState).observe(banner, { childList: true, characterData: true, subtree: true }); bannerState();
  if (brand) brand.setAttribute("aria-label", "Pi Hub home");                                      // the name includes the visible words
  // The section row: a landmark, and its title is the page's main heading.
  const tabs = $("tabs"); tabs.setAttribute("role", "navigation"); tabs.setAttribute("aria-label", "Sections");
  const titles = () => tabs.querySelectorAll(".title:not([role])").forEach((t) => { t.setAttribute("role", "heading"); t.setAttribute("aria-level", "1"); });
  new MutationObserver(titles).observe(tabs, { childList: true, subtree: true }); titles();
  // Scrolling boxes can be reached with the keyboard too.
  const scrollers = () => document.querySelectorAll("#view .scroll").forEach((x, i) => { if (!x.hasAttribute("tabindex")) x.tabIndex = 0; x.setAttribute("role", "region"); x.setAttribute("aria-label", `List ${i + 1}`); });
  new MutationObserver(scrollers).observe($("view"), { childList: true, subtree: true }); scrollers();
  const swipe = $("swipe"); if (swipe) swipe.setAttribute("aria-hidden", "true");                 // a touch-only gesture strip
  // Realm cards: the whole card stays tappable, but the buttons inside it are the controls (no button inside a button).
  const cards = () => document.querySelectorAll('.realm2[role="button"]').forEach((c) => { c.removeAttribute("role"); c.removeAttribute("tabindex"); c.removeAttribute("aria-label"); });
  new MutationObserver(cards).observe($("view"), { childList: true, subtree: true }); cards();
  // Inside any app (apps pass, 2026-11-25): a dropdown or box with no name gets one from the words next to it, and a
  // scrolling area can be reached with the keyboard. Found by opening all 65 apps; fixed here once instead of in each app.
  const sheetBody = $("sheetBody");
  const nearby = (el) => {
    const prev = el.previousElementSibling, box = el.closest(".card, .col, .row, label, section, div");
    const words = (n) => (n && n !== el && !n.querySelector("select, input, textarea") ? (n.textContent || "").trim() : "");
    return words(prev) || words(box && box.querySelector(".lab, label, b, h2, h3")) || (el.options && el.options[0] ? el.options[0].textContent.trim() : "") || "Choose";
  };
  const nameThings = () => {
    sheet.querySelectorAll("select, input:not([type=hidden]), textarea").forEach((el) => {
      if (el.getAttribute("aria-label") || el.getAttribute("aria-labelledby") || el.title || el.placeholder || el.closest("label") || (el.id && document.querySelector(`label[for="${el.id}"]`))) return;
      el.setAttribute("aria-label", nearby(el).replace(/\s+/g, " ").slice(0, 60));
    });
    sheetBody.querySelectorAll(".inkwrap, .scroll").forEach((x) => { if (!x.hasAttribute("tabindex") && x.scrollHeight > x.clientHeight + 4) { x.tabIndex = 0; if (!x.getAttribute("aria-label")) { x.setAttribute("role", "region"); x.setAttribute("aria-label", "Scrolling area"); } } });
    sheetBody.querySelectorAll("header:not([role])").forEach((x) => x.setAttribute("role", "group"));      // an app's own heading strip is not a second page banner
  };
  let nameTimer = 0;
  if (sheetBody) new MutationObserver(() => { clearTimeout(nameTimer); nameTimer = setTimeout(nameThings, 150); }).observe(sheet, { childList: true, subtree: true });
  // The clock opens Controls: its name starts with the time it shows, so what's read out matches what's seen.
  const clock = $("clock");
  if (clock) { const clockName = () => { const want = `${clock.textContent.trim()}, open controls`; if (clock.getAttribute("aria-label") !== want) clock.setAttribute("aria-label", want); }; new MutationObserver(clockName).observe(clock, { childList: true, characterData: true, subtree: true }); setTimeout(clockName, 1500); }
}
