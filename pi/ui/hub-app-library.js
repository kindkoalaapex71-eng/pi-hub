/* Apple-style app library: familiar shelves, saved apps, and quick recents. */
"use strict";

function openApps() {
  openSheet("apps", "Apps", (body) => {
    const groups = [
      { name: "Creativity", note: "Make, draw, design", color: "#f97370", icon: '<path d="m4 20 4.5-1 10-10-3.5-3.5-10 10L4 20zM13.5 7.5 17 11"/>', ids: ["ideas","graph","board","note","journal","colorlab","beatmachine","pixelstudio","ideaboard","promptradar","contrastlab","morseterminal","badgeforge"] },
      { name: "Games", note: "Play and explore", color: "#b084ff", icon: '<path d="M6 9h12a4 4 0 0 1 3.8 5l-1 3a2 2 0 0 1-3.3 1L15 15H9l-2.5 3a2 2 0 0 1-3.3-1l-1-3A4 4 0 0 1 6 9zM7 11v4M5 13h4M16 12h.01M19 14h.01"/>', ids: ["moodroom","pixelpet","memorymatch","reactionlab","storyportal","wordsprint","dungeondive","stars","livinggarden","shadowmaze","codebreaker","starbreaker"] },
      { name: "Learning", note: "Practice and discover", color: "#42c8e8", icon: '<path d="M3 6.5A2.5 2.5 0 0 1 5.5 4H12v16H5.5A2.5 2.5 0 0 0 3 22zM21 6.5A2.5 2.5 0 0 0 18.5 4H12v16h6.5A2.5 2.5 0 0 1 21 22z"/>', ids: ["learn","flashcards"] },
      { name: "Focus & Wellness", note: "Find your rhythm", color: "#3dcf9b", icon: '<path d="M12 21s-8-4.5-8-11a4.5 4.5 0 0 1 8-2.8A4.5 4.5 0 0 1 20 10c0 6.5-8 11-8 11z"/>', ids: ["timer","habits","sounds","breathe","sprint"] },
      { name: "Projects", note: "Plan, track, remember", color: "#f4b94f", icon: '<path d="M4 5h16v15H4zM8 9h8M8 13h5M8 17h3"/>', ids: ["briefings","missions","recap"] },
      { name: "Research", note: "Collect and connect", color: "#42d4a5", icon: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5M8 11l2 2 4-5"/>', ids: ["map","repoworlds","resourcevault","projectnotebook","pagewatch"] },
      { name: "Media & Places", note: "Watch, listen, wander", color: "#f16d9b", icon: '<rect x="3" y="5" width="18" height="14" rx="3"/><path d="m10 9 5 3-5 3z"/>', ids: ["videos","worldclock"] },
      { name: "Everyday Tools", note: "Small things, handled", color: "#7898ff", icon: '<rect x="5" y="3" width="14" height="18" rx="3"/><path d="M8 7h8M8 12h.01M12 12h.01M16 12h.01M8 16h.01M12 16h.01M16 16h.01"/>', ids: ["logins","calc","convert","pick"] },
    ];
    const read = (key) => { try { const v = JSON.parse(store.get(key, "[]")); return Array.isArray(v) ? v : []; } catch (e) { return []; } };
    const write = (key, val) => store.set(key, JSON.stringify(val));
    let favorites = read("appFavorites"), recent = read("appRecent"), active = "All apps";
    const search = h("input", { type: "search", className: "field app-search", placeholder: "Search all apps", ariaLabel: "Search apps" });
    const header = h("div", { className: "app-library-top" }, h("div", {}, h("span", { className: "lab", textContent: "YOUR PI HUB" }), h("h1", { textContent: "Apps" }), h("p", { className: "muted", textContent: "Your tools, sorted into places you expect." })), h("span", { className: "app-count", textContent: `${APPS.length} apps` }));
    const content = h("div", { className: "app-library-content" });
    const shell = h("div", { className: "app-library" }, header, search, content);
    const card = (entry, index) => {
      const [id, name, why, color, icon, open] = entry, starred = favorites.includes(id);
      const launch = h("button", { type: "button", className: "app", style: `--ac:${color};--i:${index % 18}`, onclick: () => { recent = [id, ...recent.filter((x) => x !== id)].slice(0, 8); write("appRecent", recent); open(); } }, h("span", { className: "ic", innerHTML: svg(icon) }), h("b", { textContent: name }), h("span", { textContent: why }));
      const star = h("button", { type: "button", className: "app-star" + (starred ? " saved" : ""), title: starred ? "Remove from favorites" : "Add to favorites", ariaLabel: starred ? `Remove ${name} from favorites` : `Add ${name} to favorites`, textContent: starred ? "★" : "☆", onclick: () => { favorites = starred ? favorites.filter((x) => x !== id) : [id, ...favorites]; write("appFavorites", favorites); render(); } });
      return h("article", { className: "app-card" }, launch, star);
    };
    const appSection = (apps) => apps.length ? h("div", { className: "appgrid" }, apps.map(card)) : empty("Nothing here yet", "Star an app to keep it close.");
    const settingToggle = (label, key) => btn(`${label}: ${store.get(key, "1") === "1" ? "on" : "off"}`, "sm", async (button) => { store.set(key, store.get(key, "1") === "1" ? "0" : "1"); button.textContent = `${label}: ${store.get(key, "1") === "1" ? "on" : "off"}`; chime(); });
    const settings = h("div", { className: "setrow app-settings" }, settingToggle("Chime", "sound"), settingToggle("Tap sounds", "taps"), (() => { const b = btn(`Keyboard: ${kb.on() ? "on" : "off"}`, "sm", async () => { store.set("kb", kb.on() ? "0" : "1"); b.textContent = `Keyboard: ${kb.on() ? "on" : "off"}`; chime(); }); b.title = "The on-screen keyboard for text fields"; return b; })(), btn("Connect", "sm", async () => { location.href = "/connectors"; }), btn("Classic screen", "sm ghost", async () => { location.href = "/classic"; }));
    function render() {
      const query = search.value.trim().toLowerCase();
      if (query) {
        const found = APPS.filter(([id,name,why]) => `${id} ${name} ${why}`.toLowerCase().includes(query));
        fill(content, h("div", { className: "app-section-title" }, h("div", {}, h("h2", { textContent: "Search results" }), h("p", { className: "muted", textContent: `${found.length} matching app${found.length === 1 ? "" : "s"}` }))), appSection(found), settings); return;
      }
      if (active === "Favorites" || active === "Recently used") {
        const ids = active === "Favorites" ? favorites : recent;
        const found = ids.map((id) => APPS.find((app) => app[0] === id)).filter(Boolean);
        fill(content, h("div", { className: "app-section-title app-back-row" }, btn("‹ All apps", "sm ghost", async () => { active = "All apps"; render(); }), h("div", {}, h("h2", { textContent: active }), h("p", { className: "muted", textContent: active === "Favorites" ? "Your starred apps, all together." : "Jump back into the apps you opened recently." }))), appSection(found), settings); return;
      }
      if (active !== "All apps") {
        const group = groups.find((g) => g.name === active);
        if (group) { const found = APPS.filter((a) => group.ids.includes(a[0])); fill(content, h("div", { className: "app-section-title app-back-row" }, btn("‹ All apps", "sm ghost", async () => { active = "All apps"; render(); }), h("div", {}, h("h2", { textContent: group.name }), h("p", { className: "muted", textContent: group.note }))), appSection(found), settings); return; }
      }
      const quick = h("div", { className: "app-library-quick" }, h("button", { type: "button", className: "app-quick-link", onclick: () => { active = "Favorites"; render(); } }, h("span", { className: "quick-symbol", textContent: "★" }), h("span", {}, h("b", { textContent: "Favorites" }), h("small", { textContent: `${favorites.length} saved` }))), h("button", { type: "button", className: "app-quick-link", onclick: () => { active = "Recently used"; render(); } }, h("span", { className: "quick-symbol recent-symbol", textContent: "↺" }), h("span", {}, h("b", { textContent: "Recent" }), h("small", { textContent: recent.length ? `${recent.length} apps` : "Nothing opened yet" }))));
      const title = h("div", { className: "app-section-title category-title" }, h("div", {}, h("h2", { textContent: "Browse categories" }), h("p", { className: "muted", textContent: "Pick a shelf to see just the apps for that moment." })));
      const categories = h("div", { className: "app-category-grid" }, groups.map((g) => h("button", { type: "button", className: "app-category-card", style: `--category-color:${g.color}`, onclick: () => { active = g.name; render(); } }, h("span", { className: "category-icon", innerHTML: svg(g.icon) }), h("span", { className: "category-mini-icons" }, APPS.filter((a) => g.ids.includes(a[0])).slice(0, 4).map((a) => h("i", { style: `--mini:${a[3]}`, textContent: a[1].slice(0,1).toUpperCase() }))), h("b", { textContent: g.name }), h("small", { textContent: `${g.ids.filter((id) => APPS.some((a) => a[0] === id)).length} apps · ${g.note}` }))));
      fill(content, quick, title, categories, settings);
    }
    search.oninput = () => { active = "All apps"; render(); };
    fill(body, shell); render();
  });
}
