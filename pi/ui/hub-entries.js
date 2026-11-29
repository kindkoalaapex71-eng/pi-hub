/* Pi Hub - the ways in to Watchlist, Lessons and Wiring guides from the realm pages (they are also on the Apps page).
   Research: Watchlist. School: Lessons (and inside a class, lessons and the path for that class). Projects: Wiring guides.
   Loaded last, so it wraps the finished pages and only adds one row of buttons above them. Uses hub.js helpers. */
"use strict";

(() => {
  const has = (name) => typeof window[name] === "function";
  const bar = (...buttons) => h("div", { className: "row tight entrybar", style: "flex:none" }, buttons.filter(Boolean));
  const wrap = (realm, make) => {
    const inner = VIEWS[realm];
    if (!inner) return;
    VIEWS[realm] = (r, show) => {
      const extra = make(r);
      return inner(r, extra ? (...kids) => show(extra, ...kids) : show);
    };
  };
  wrap("research", (r) => (r.length === 1 && has("openWatchlist") ? bar(btn("Watchlist", "sm", () => openWatchlist())) : null));
  wrap("school", (r) => {
    if (!has("openLessons")) return null;
    if (r.length === 1) return bar(btn("Lessons", "sm", () => openLessons("")));
    const project = r[1];
    if (!project || r.length > 3 || (typeof SP !== "undefined" && project === SP)) return null;
    return bar(btn("Lessons for this class", "sm", () => openLessons(project)), btn("Path", "sm", () => openLessons(project, "path")));
  });
  wrap("coding", (r) => (r.length === 1 && has("openWiring") ? bar(btn("Wiring guides", "sm", () => openWiring("")), has("openLessons") ? btn("Lessons", "sm", () => openLessons("")) : null) : null));
})();
