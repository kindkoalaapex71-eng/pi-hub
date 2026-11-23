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
}
