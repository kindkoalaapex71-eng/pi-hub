/* Apple-style app library: familiar shelves, saved apps, and quick recents. */
"use strict";

const APP_GROUPS = [
  { name: "Creativity", note: "Make, draw, design", color: "#f97370", icon: '<path d="m4 20 4.5-1 10-10-3.5-3.5-10 10L4 20zM13.5 7.5 17 11"/>', ids: ["ideas","graph","board","note","journal","colorlab","beatmachine","pixelstudio","ideaboard","promptradar","contrastlab","morseterminal","badgeforge","photos"] },
  { name: "Games", note: "Play and explore", color: "#b084ff", icon: '<path d="M6 9h12a4 4 0 0 1 3.8 5l-1 3a2 2 0 0 1-3.3 1L15 15H9l-2.5 3a2 2 0 0 1-3.3-1l-1-3A4 4 0 0 1 6 9zM7 11v4M5 13h4M16 12h.01M19 14h.01"/>', ids: ["moodroom","pixelpet","memorymatch","reactionlab","storyportal","wordsprint","dungeondive","stars","livinggarden","shadowmaze","codebreaker","starbreaker"] },
  { name: "Learning", note: "Practice and discover", color: "#42c8e8", icon: '<path d="M3 6.5A2.5 2.5 0 0 1 5.5 4H12v16H5.5A2.5 2.5 0 0 0 3 22zM21 6.5A2.5 2.5 0 0 0 18.5 4H12v16h6.5A2.5 2.5 0 0 1 21 22z"/>', ids: ["learn","flashcards","kits-school"] },
  { name: "Focus & Wellness", note: "Find your rhythm", color: "#3dcf9b", icon: '<path d="M12 21s-8-4.5-8-11a4.5 4.5 0 0 1 8-2.8A4.5 4.5 0 0 1 20 10c0 6.5-8 11-8 11z"/>', ids: ["timer","habits","sounds","breathe","sprint"] },
  { name: "Projects", note: "Plan, track, remember", color: "#f4b94f", icon: '<path d="M4 5h16v15H4zM8 9h8M8 13h5M8 17h3"/>', ids: ["briefings","missions","recap","kits-coding","kits-office","boards"] },
  { name: "Research", note: "Collect and connect", color: "#42d4a5", icon: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5M8 11l2 2 4-5"/>', ids: ["map","repoworlds","resourcevault","projectnotebook","pagewatch","kits-research","papers","watchlist"] },
  { name: "Media & Places", note: "Watch, listen, wander", color: "#f16d9b", icon: '<rect x="3" y="5" width="18" height="14" rx="3"/><path d="m10 9 5 3-5 3z"/>', ids: ["videos","worldclock"] },
  { name: "Everyday Tools", note: "Small things, handled", color: "#7898ff", icon: '<rect x="5" y="3" width="14" height="18" rx="3"/><path d="M8 7h8M8 12h.01M12 12h.01M16 12h.01M8 16h.01M12 16h.01M16 16h.01"/>', ids: ["logins","calc","convert","pick","trash","timebars","screencare","tabs","anysite"] },
  { name: "Coco & your PC", note: "AI, sessions, PC", color: "#7ee3ff", icon: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4M9 9h.01M15 9h.01M9.5 12.5c1.5 1 3.5 1 5 0"/>', ids: ["pclink","ccsessions","claudeusage","spare","nightjobs","cocolearns","talkbutton","tokenpet"] },
  /* Anything not named on a shelf above lands here when Apps opens, so a new app is never findable by search only. */
  { name: "More", note: "Everything else", color: "#94a3b8", icon: '<circle cx="6" cy="12" r="1.5"/><circle cx="12" cy="12" r="1.5"/><circle cx="18" cy="12" r="1.5"/>', ids: [], auto: true },
];

const APP_GUIDES = {
  map: ["Use the map as a visual index of your real projects and places.", "Zoom into a realm, select a pin, then jump straight to its page."],
  briefings: ["Turn scattered project notes into a clear next move.", "Save a few dated notes first, then refresh the brief to see what changed."],
  missions: ["Break a big goal into milestones you can actually finish.", "Mark blockers as soon as they appear; the project briefing will surface them."],
  ideas: ["Build stronger ideas by combining promising starting points.", "Keep the best seed, breed it with a surprising one, then save the strongest version."],
  learn: ["Use the tutor to learn one small concept at a time.", "Ask for a worked example, try one yourself, then ask the tutor to check your reasoning."],
  timer: ["Keep a timer running while you move around Pi Hub.", "Pick a preset, start it, then close this sheet; the timer stays in the top bar."],
  logins: ["Keep account details in the local PIN-protected vault.", "Lock the vault whenever you finish. Passwords are intentionally excluded from saved moments and copy tools."],
  graph: ["Compare equations by changing one part at a time.", "Add a second expression, then trace where the lines meet."],
  board: ["Sketch freely, then keep a clean copy of the result.", "Use undo before exporting; switch pen color or thickness to separate ideas."],
  habits: ["Track a few habits you can repeat on a normal day.", "Review the week before adding another habit; consistency beats a crowded checklist."],
  note: ["Catch a thought now and connect it to a project later.", "Add a short title and project name so search can find this note again."],
  sounds: ["Build a focus mix that fits the task you are doing.", "Start with one quiet layer, set a stop time, then add sound only if it helps."],
  calc: ["Use the calculator as a quick scratchpad, not just a keypad.", "Keep the expression visible and copy the result into the app where you need it."],
  convert: ["Convert units without losing the original value.", "Check the unit labels before copying a result into a lab note."],
  breathe: ["Use a short guided breathing cycle to reset between tasks.", "Follow the ring for a few rounds, then stop when your breathing feels comfortable."],
  sprint: ["Give one task a protected block of time.", "Write the finish line first, silence distractions, and use the wrap-up to record what moved."],
  journal: ["Make a useful daily record with a small, honest entry.", "Use the prompt when the blank page feels hard; tag one thing you want to remember."],
  flashcards: ["Turn class notes into short recall questions.", "Rate each answer honestly so harder cards come back sooner."],
  videos: ["Make a focused watch queue for one topic or project.", "Save the useful video with a short note about the exact idea you want to revisit."],
  stars: ["Make a constellation with a shape or story in mind.", "Try a new seed when the sky feels familiar, then save the pattern you like."],
  pick: ["Let a fair random choice break a tie.", "Put only real options in the list and remove a choice once it is no longer possible."],
  recap: ["Use the weekly recap to notice what actually changed.", "Pick one completed thing and one next step; leave the rest for another week."],
  moodroom: ["Shape an atmosphere for the kind of work or rest you need.", "Save a favorite mix, then adjust one layer at a time to learn what changes the mood."],
  pixelpet: ["Care for a tiny companion through small, repeatable choices.", "Check the pet's needs before using a boost so the interaction feels earned."],
  memorymatch: ["Train visual recall while building a better personal best.", "Look for pairs in rows, then change difficulty after you can finish steadily."],
  reactionlab: ["Measure reflexes across several rounds, not one lucky tap.", "Use the average time as your baseline and retry after a short rest."],
  colorlab: ["Explore palettes that stay readable and feel intentional.", "Choose a base color, compare harmonies, then run the contrast check before exporting."],
  storyportal: ["Your choices shape the route, clues, and ending of a longer story.", "Keep an eye on the items you carry; some choices only appear after you find a clue."],
  wordsprint: ["Practice quick word recognition in short rounds.", "Use the hint only after trying a rearrangement; your streak rewards accurate answers."],
  dungeondive: ["Explore the maze with a plan, then adapt when it changes.", "Track the exits you have ruled out and keep a route back to the entrance."],
  worldclock: ["Compare local times before planning a call or collaboration.", "Pin the places you use most and check the date as well as the hour."],
  beatmachine: ["Build a beat one layer at a time and keep the groove simple.", "Mute and solo tracks to hear what each pattern contributes."],
  livinggarden: ["Grow a small ecosystem and watch how each choice changes it.", "Check the garden's current conditions before adding something new."],
  shadowmaze: ["Solve a fresh maze by keeping your route legible.", "Mark a branch when you reach it so you can backtrack without repeating dead ends."],
  codebreaker: ["Use each guess to eliminate possibilities systematically.", "Write down what each color clue proves before spending another guess."],
  starbreaker: ["Aim ahead of the ball and use rebounds to reach hidden bricks.", "Watch the next bounce, not just the current position."],
  pixelstudio: ["Create pixel art that stays crisp at any size.", "Zoom in to edit, preview at actual size, then export the clean image."],
  photos: ["Give a photo a thoughtful crop and a consistent color mood.", "Try a preset first, then tune the light and color; your original file is never changed."],
  ideaboard: ["Turn loose thoughts into a board you can rearrange.", "Group related notes, draw one connection, then promote the strongest idea."],
  promptradar: ["Track prompt ideas that are worth trying again.", "Add the goal and the result beside each prompt so the best ones are reusable."],
  contrastlab: ["Check that text and colors remain easy to read.", "Test the smallest text size and the least favorable color pair before settling on a palette."],
  morseterminal: ["Translate a message and practice reading it back.", "Switch directions and test yourself without looking at the decoded text."],
  badgeforge: ["Make a badge that clearly communicates one achievement.", "Keep the label short, choose a strong color pair, and preview it at small size."],
  resourcevault: ["Keep useful sources connected to the project that needs them.", "Add a note explaining what the source supports, then filter by project when you return."],
  projectnotebook: ["Write structured project notes with a live preview.", "Use headings for decisions, bullets for actions, and save before switching pages."],
  pagewatch: ["Watch public pages for meaningful changes over time.", "Run a first check to set the baseline, then open the change history when it updates."],
  repoworlds: ["Explore the repositories as places with real files and changes.", "Start with a project goal, then follow a changed file into its commit or notes."],
};

const APP_CATEGORY = new Map(APP_GROUPS.flatMap((g) => g.ids.map((id) => [id, g.name])));
const APP_MOMENTS_KEY = "appMoments";
const APP_SETUPS_KEY = "appSetups";
const APP_SETUP_DATA = {
  graph: ["graphFns"], board: ["board"], pixelpet: ["pixelPet"], colorlab: ["colorPalettes"], storyportal: ["storyPortalLong"],
  moodroom: ["moodRoom"], worldclock: ["worldClockZones"], beatmachine: ["beatMachinePattern"], livinggarden: ["livingGarden"],
  pixelstudio: ["pixelStudioArt"], ideaboard: ["ideaBoard"], flashcards: ["personalFlashcards"],
  videos: ["videoPortalQueue"], stars: ["starForgeMap"], pick: ["picks"]
};
const appMoments = () => { try { const v = JSON.parse(store.get(APP_MOMENTS_KEY, "[]")); return Array.isArray(v) ? v : []; } catch (e) { return []; } };
const saveAppMoments = (v) => store.set(APP_MOMENTS_KEY, JSON.stringify(v.slice(0, 40)));
const appSetups = () => { try { const v = JSON.parse(store.get(APP_SETUPS_KEY, "{}")); return v && typeof v === "object" && !Array.isArray(v) ? v : {}; } catch (e) { return {}; } };
const saveAppSetups = (v) => {
  const rows = Object.entries(v).flatMap(([app, items]) => (items || []).map((item) => ({ app, item }))).sort((a, b) => b.item.at - a.item.at).slice(0, 40);
  const compact = {}; for (const { app, item } of rows) (compact[app] ||= []).push(item);
  store.set(APP_SETUPS_KEY, JSON.stringify(compact));
};

/* Add the same useful tools to every app sheet, with a guide tailored to that app. */
function installAppCompanions() {
  const baseOpenSheet = openSheet;
  let launching = null;
  openSheet = function (name, title, paint, opts = {}) {
    const app = launching;
    launching = null;
    if (!app || name === "apps") return baseOpenSheet(name, title, paint, opts);
    const [id, appTitle, description] = app, [purpose, tip] = APP_GUIDES[id] || [description, "Try one small task, save the result, and come back to it from Recent apps."];
    return baseOpenSheet(name, title, async (body, tools) => {
      body.classList.remove("app-focus-view");
      await paint(body, tools);
      const guide = h("details", { className: "app-guide" }, h("summary", { textContent: "Quick guide" }), h("div", { className: "app-guide-copy" }, h("b", { textContent: purpose }), h("p", { textContent: tip })));
      const savedPanel = h("details", { className: "app-moments" }, h("summary", { textContent: `Saved moments (${appMoments().filter((m) => m.app === id).length})` }));
      const momentsList = h("div", { className: "app-moments-list" });
      const refreshMoments = () => {
        const moments = appMoments().filter((m) => m.app === id);
        fill(momentsList, moments.length ? moments.map((m) => h("article", { className: "app-moment" }, h("div", { className: "app-moment-meta" }, h("b", { textContent: m.title }), h("small", { textContent: new Date(m.at).toLocaleString() }), h("p", { textContent: m.text.slice(0, 280) })), h("div", { className: "row" }, btn("Copy", "sm", async () => { try { await navigator.clipboard.writeText(m.text); toast("Saved moment copied", "good"); } catch (e) { toast("Clipboard isn't available here", "bad"); } }), btn("Remove", "sm ghost", async () => { saveAppMoments(appMoments().filter((x) => x.id !== m.id)); refreshMoments(); savedPanel.querySelector("summary").textContent = `Saved moments (${appMoments().filter((x) => x.app === id).length})`; })))) : h("p", { className: "muted small", textContent: "Save a useful result and it will stay on this device." }));
      };
      savedPanel.append(momentsList); refreshMoments();
      const setupName = h("input", { className: "field app-setup-name", type: "text", maxLength: 48, placeholder: "Name this setup", ariaLabel: `Name a saved setup for ${appTitle}` });
      const setupsList = h("div", { className: "app-moments-list" });
      const setupsPanel = h("details", { className: "app-moments app-setups" }, h("summary", { textContent: `Saved setups (${(appSetups()[id] || []).length})` }));
      const currentControls = () => [...body.querySelectorAll("input:not([type=password]):not([type=file]):not([type=hidden]),textarea,select")].filter((field) => !field.closest(".app-companion") && !field.disabled);
      const savedData = () => (APP_SETUP_DATA[id] || []).map((key) => [key, store.get(key, null)]).filter(([, value]) => value !== null);
      const applyFields = (preset) => {
        const fields = currentControls(); let applied = 0;
        for (const saved of preset.fields || []) {
          let field = saved.id ? document.getElementById(saved.id) : null;
          if (!field) field = fields[saved.index];
          if (!field || field.tagName !== saved.tag || field.type === "password") continue;
          if (field.type === "checkbox" || field.type === "radio") field.checked = !!saved.checked;
          else field.value = saved.value;
          field.dispatchEvent(new Event("input", { bubbles: true })); field.dispatchEvent(new Event("change", { bubbles: true })); applied++;
        }
        return applied;
      };
      const refreshSetups = () => {
        const presets = appSetups()[id] || [];
        fill(setupsList, presets.length ? presets.map((preset) => h("article", { className: "app-moment app-setup" },
          h("div", { className: "app-moment-meta" }, h("b", { textContent: preset.name }), h("small", { textContent: `${preset.fields.length} controls · ${(preset.data || []).length} saved pieces · ${new Date(preset.at).toLocaleString()}` })),
          h("div", { className: "row" },
            btn("Apply", "sm main", async () => {
              for (const [key, value] of preset.data || []) store.set(key, value);
              if ((preset.data || []).length) {
                closeSheet(); app[5]();
                const started = Date.now();
                const restore = () => {
                  if (!document.querySelector(`#sheetBody .app-companion[data-app="${id}"]`)) { if (Date.now() - started < 5000) setTimeout(restore, 80); return; }
                  const applied = applyFields(preset);
                  toast(`Restored ${preset.name}${applied ? ` · ${applied} settings` : ""}`, "good");
                };
                setTimeout(restore, 80);
              } else {
                const applied = applyFields(preset);
                toast(applied ? `Applied ${preset.name}` : "This screen has changed; the setup no longer matches", applied ? "good" : "bad");
              }
            }),
            btn("Remove", "sm ghost", async () => { const all = appSetups(); all[id] = (all[id] || []).filter((x) => x.id !== preset.id); saveAppSetups(all); refreshSetups(); setupsPanel.querySelector("summary").textContent = `Saved setups (${all[id].length})`; })))) : h("p", { className: "muted small", textContent: "Save your favorite settings so you can get back to the same starting point." }));
      };
      const saveSetup = btn("Save setup", "sm", async () => {
        const name = setupName.value.trim(), fields = currentControls();
        if (!name) { setupName.focus(); return toast("Give this setup a short name", ""); }
        const data = savedData().filter(([, value]) => value.length <= 75000);
        if (!fields.length && !data.length) return toast("This screen has no adjustable settings or saved work yet", "");
        const saved = fields.map((field, index) => ({ index, tag: field.tagName, id: field.id || "", type: field.type || "", value: field.value, checked: !!field.checked }));
        const all = appSetups(); all[id] = [{ id: `${Date.now()}-${Math.random().toString(36).slice(2)}`, name, at: Date.now(), fields: saved, data }, ...(all[id] || [])].slice(0, 12);
        saveAppSetups(all); setupName.value = ""; refreshSetups(); setupsPanel.querySelector("summary").textContent = `Saved setups (${all[id].length})`; setupsPanel.open = true; toast("Setup saved on this device", "good");
      });
      setupsPanel.append(h("div", { className: "app-setup-create" }, setupName, saveSetup), setupsList);
      refreshSetups();
      const panel = h("section", { className: "app-companion", "data-app": id },
        h("div", { className: "app-companion-main" }, h("span", { className: "app-companion-category", textContent: APP_CATEGORY.get(id) || "Pi Hub" }), h("div", {}, h("b", { textContent: `Make more of ${appTitle}` }), h("p", { textContent: purpose }))),
        h("div", { className: "app-companion-actions" },
          btn("Quick guide", "sm", async () => { guide.open = !guide.open; if (guide.open) guide.scrollIntoView({ block: "nearest", behavior: "smooth" }); }),
          id === "logins" ? null : btn("Save moment", "sm main", async () => {
            if (id === "logins") return toast("Saved moments are disabled in Logins to protect account details", "bad");
            const text = [...body.children].filter((node) => node !== panel).map((node) => node.innerText || node.textContent || "").join("\n\n").trim();
            const fields = [...body.querySelectorAll("input:not([type=password]),textarea,select")].filter((field) => field.value && !field.closest(".app-companion")).map((field) => `${field.getAttribute("aria-label") || field.placeholder || field.name || "Value"}: ${field.value}`);
            const snapshot = [text, fields.length ? `\nCurrent inputs\n${fields.join("\n")}` : ""].join("").trim().slice(0, 8000);
            if (!snapshot) return toast("There isn't anything to save on this screen yet", "");
            const list = appMoments(); list.unshift({ id: crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`, app: id, title: appTitle, at: Date.now(), text: snapshot }); saveAppMoments(list); refreshMoments(); savedPanel.querySelector("summary").textContent = `Saved moments (${list.filter((m) => m.app === id).length})`; savedPanel.open = true; toast("Saved on this device", "good");
          }),
          id === "logins" ? null : btn("Copy result", "sm", async () => {
            if (id === "logins") return toast("Copy is disabled in Logins to protect account details", "bad");
            const text = [...body.children].filter((node) => node !== panel).map((node) => node.innerText || node.textContent || "").join("\n\n").trim();
            if (!text) return toast("Nothing to copy yet", "");
            try { await navigator.clipboard.writeText(text.slice(0, 12000)); toast("App result copied", "good"); } catch (e) { toast("Clipboard isn't available here", "bad"); }
          }),
          id === "logins" ? null : btn("Saved setups", "sm", async () => { setupsPanel.open = !setupsPanel.open; if (setupsPanel.open) setupsPanel.scrollIntoView({ block: "nearest", behavior: "smooth" }); }),
          btn("Focus view", "sm ghost", async (button) => { const focused = body.classList.toggle("app-focus-view"); panel.classList.toggle("focus-on", focused); button.textContent = focused ? "Exit focus" : "Focus view"; })
        ), guide, savedPanel, id === "logins" ? null : setupsPanel);
      body.prepend(panel);
      if (id !== "logins") {
        const copy = panel.querySelector(".app-companion-actions button:nth-of-type(3)");
        copy.title = "Copy visible results and non-sensitive text fields";
      }
    }, { ...opts, full: true });
  };
  for (const app of APPS) {
    const original = app[5];
    app[5] = (...args) => { launching = app; try { return original(...args); } finally { launching = null; } };
  }
}
installAppCompanions();

function openApps() {
  { const auto = APP_GROUPS.find((g) => g.auto), named = new Set(APP_GROUPS.filter((g) => !g.auto).flatMap((g) => g.ids));
    auto.ids = APPS.map((a) => a[0]).filter((id) => !named.has(id)); auto.ids.forEach((id) => APP_CATEGORY.set(id, auto.name)); }
  $("sheetBody").classList.remove("app-focus-view");
  openSheet("apps", "Apps", (body) => {
    const read = (key) => { try { const v = JSON.parse(store.get(key, "[]")); return Array.isArray(v) ? v : []; } catch (e) { return []; } };
    const write = (key, val) => store.set(key, JSON.stringify(val));
    let favorites = read("appFavorites"), recent = read("appRecent"), active = "All apps";
    const search = h("input", { type: "search", className: "field app-search", placeholder: "Search all apps", ariaLabel: "Search apps" });
    const header = h("div", { className: "app-library-top" }, h("div", {}, h("span", { className: "lab", textContent: "YOUR PI HUB" }), h("h1", { textContent: "Apps" }), h("p", { className: "muted", textContent: "Your tools, sorted into places you expect." })), h("span", { className: "app-count", textContent: `${APPS.length} apps · ${APP_GROUPS.length} shelves` }));
    const content = h("div", { className: "app-library-content" });
    const dailySeed = new Date().toISOString().slice(0, 10).replaceAll("-", "").split("").reduce((n, c) => n + Number(c), 0);
    const featured = APPS.find((a) => a[0] === recent[0]) || APPS[dailySeed % APPS.length];
    const featuredCard = h("section", { className: "app-spotlight", style: `--spot:${featured[3]}` }, h("div", { className: "app-spotlight-icon", innerHTML: svg(featured[4]) }), h("div", { className: "app-spotlight-copy" }, h("span", { className: "lab", textContent: recent.includes(featured[0]) ? "PICK UP WHERE YOU LEFT OFF" : "TODAY'S PICK" }), h("b", { textContent: featured[1] }), h("p", { textContent: featured[2] })), btn(recent.includes(featured[0]) ? "Continue" : "Open app", "sm main", async () => { recent = [featured[0], ...recent.filter((x) => x !== featured[0])].slice(0, 8); write("appRecent", recent); featured[5](); }));
    const shell = h("div", { className: "app-library" }, header, featuredCard, search, content);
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
      if (active === "Saved moments") {
        const moments = appMoments();
        fill(content, h("div", { className: "app-section-title app-back-row" }, btn("‹ All apps", "sm ghost", async () => { active = "All apps"; render(); }), h("div", {}, h("h2", { textContent: "Saved moments" }), h("p", { className: "muted", textContent: "Small results you chose to keep on this device." }))), moments.length ? h("div", { className: "app-moments-list" }, moments.map((m) => h("article", { className: "app-moment" }, h("div", { className: "app-moment-meta" }, h("b", { textContent: m.title }), h("small", { textContent: `${APP_CATEGORY.get(m.app) || "Pi Hub"} · ${new Date(m.at).toLocaleString()}` }), h("p", { textContent: m.text.slice(0, 320) })), h("div", { className: "row" }, btn("Copy", "sm", async () => { try { await navigator.clipboard.writeText(m.text); toast("Saved moment copied", "good"); } catch (e) { toast("Clipboard isn't available here", "bad"); } }), btn("Remove", "sm ghost", async () => { saveAppMoments(appMoments().filter((x) => x.id !== m.id)); render(); }))))) : empty("No saved moments yet", "Open an app and tap Save moment to keep a result here."), settings); return;
      }
      if (active === "Favorites" || active === "Recently used") {
        const ids = active === "Favorites" ? favorites : recent;
        const found = ids.map((id) => APPS.find((app) => app[0] === id)).filter(Boolean);
        fill(content, h("div", { className: "app-section-title app-back-row" }, btn("‹ All apps", "sm ghost", async () => { active = "All apps"; render(); }), h("div", {}, h("h2", { textContent: active }), h("p", { className: "muted", textContent: active === "Favorites" ? "Your starred apps, all together." : "Jump back into the apps you opened recently." }))), appSection(found), settings); return;
      }
      if (active !== "All apps") {
        const group = APP_GROUPS.find((g) => g.name === active);
        if (group) { const found = APPS.filter((a) => group.ids.includes(a[0])); fill(content, h("div", { className: "app-section-title app-back-row" }, btn("‹ All apps", "sm ghost", async () => { active = "All apps"; render(); }), h("div", {}, h("h2", { textContent: group.name }), h("p", { className: "muted", textContent: group.note }))), appSection(found), settings); return; }
      }
      const momentsCount = appMoments().length;
      const quick = h("div", { className: "app-library-quick" }, h("button", { type: "button", className: "app-quick-link", onclick: () => { active = "Favorites"; render(); } }, h("span", { className: "quick-symbol", textContent: "★" }), h("span", {}, h("b", { textContent: "Favorites" }), h("small", { textContent: `${favorites.length} saved` }))), h("button", { type: "button", className: "app-quick-link", onclick: () => { active = "Recently used"; render(); } }, h("span", { className: "quick-symbol recent-symbol", textContent: "↺" }), h("span", {}, h("b", { textContent: "Recent" }), h("small", { textContent: recent.length ? `${recent.length} apps` : "Nothing opened yet" }))), h("button", { type: "button", className: "app-quick-link", onclick: () => { active = "Saved moments"; render(); } }, h("span", { className: "quick-symbol moments-symbol", textContent: "✦" }), h("span", {}, h("b", { textContent: "Saved moments" }), h("small", { textContent: `${momentsCount} kept on this device` }))));
      const title = h("div", { className: "app-section-title category-title" }, h("div", {}, h("h2", { textContent: "Browse categories" }), h("p", { className: "muted", textContent: "Pick a shelf to see just the apps for that moment." })));
      const categories = h("div", { className: "app-category-grid" }, APP_GROUPS.filter((g) => g.ids.some((id) => APPS.some((a) => a[0] === id))).map((g) => h("button", { type: "button", className: "app-category-card", style: `--category-color:${g.color}`, onclick: () => { active = g.name; render(); } }, h("span", { className: "category-icon", innerHTML: svg(g.icon) }), h("span", { className: "category-mini-icons" }, APPS.filter((a) => g.ids.includes(a[0])).slice(0, 4).map((a) => h("i", { style: `--mini:${a[3]}`, textContent: a[1].slice(0,1).toUpperCase() }))), h("b", { textContent: g.name }), h("small", { textContent: `${g.ids.filter((id) => APPS.some((a) => a[0] === id)).length} apps · ${g.note}` }))));
      fill(content, quick, title, categories, settings);
    }
    search.oninput = () => { active = "All apps"; render(); };
    fill(body, shell); render();
  });
}
