# Pi Hub / Research Hub

## Research apps

The Apps shelf includes **Resource Vault** for searchable, project-tagged links;
**Project Notebook** for persistent Markdown pages with a live preview; and
**Page Watch** for scheduled snapshots and change history on public HTML, text,
and JSON pages. Page Watch checks run while the Pi Hub server is running and
reject private/local network addresses, non-standard ports, and redirects.
These tools use Pi Hub's existing SQLite database. They do not import or run
the upstream GitHub projects themselves.

See [`docs/github-app-ideas-50.md`](docs/github-app-ideas-50.md) for 62
GitHub repositories and Pi Hub-native app concepts inspired by them. Repo
Worlds puts each one in the Apps shelf with category filters, search, a link
to its upstream repository, and a local interactive sketch.

Relays chat replies between Chrome profiles (hub + extension, on the PC) and a
Raspberry Pi touch panel (`pi/`). Full background, decisions and open items:
`HANDOFF.md` (written 2026-11-09).

## The touchscreen (redesigned 2026-11-20)

Spec: `docs/redesign-spec.md`. One app (`pi/ui/hub.html`, `hub.css`, `hub.js`, `hub-realms.js`) with five looks.
Every realm works the same way: big cards to pick from, then a short row of pages. Each tool lives in one place.

| Where | Opens on | Pages |
|---|---|---|
| Home | what needs you now, the assistant box, the four realm tiles | |
| School (notebook paper) | deadlines across classes + class cards | Due · Notes · Study · Ask |
| Research (green console) | project cards | Ask · Team · Notebook · Memory |
| Office (amber desk) | straight in | Coco · Today · Inbox · Tasks |
| Coding (violet studio) | repo cards + My PC | Agent · Changes · Run |

Dock on every screen: Home · Back · Assistant · Apps.

**LearnHarness** (added 2026-11-20). An open-source AI tutor (`../learnharness`, AGPL, run as its own app; its
code is not copied in here). It opens full screen from **School > Study** ("Learn it with LearnHarness") and from
**Apps**. On the PC, start it with `learnharness\start-learnharness.cmd`. It is shared on the tailnet with
`tailscale serve --bg --http=3000 "http://[::1]:3000"` (Next listens on IPv6 only); undo with
`tailscale serve --http=3000 off`. The Pi finds it at the hub's PC on port 3000, or at the **LearnHarness address**
setting. It has no login, so any device on the tailnet can open it.

**The cartoon layer (2026-11-20, later the same day).** `pi/ui/hub-x.css` and `hub-x.js` load last and hold the
illustrated look and the newer features; `hub-x.js` also starts the app. The pictures are `pi/ui/art-*.webp|jpg`
(four realm scenes, the robot mascot, the idle-clock backdrop); `pack_pi.py` puts them in the Pi zip.

- Home: tall illustrated realm cards that tilt toward your finger, show one live fact, carry shortcuts
  (your two most pressing classes, your two freshest projects, Coco / Today / Tasks, your repos) and open with a zoom.
- Each realm's first page has a banner with its picture. Swipe in from the left edge to go back.
- Apps: Idea Lab, Timer (keeps counting in the top bar, always rings), Whiteboard (Send to inbox files the sketch as a
  photo), Habits (`/api/habits`, tables `habits` and `habit_days`), Quick note, Focus sounds (made in the browser, no
  files), Calculator, Converter, Breathe, Pick for me, This week, Connect.
- Fonts come from Google Fonts; with no internet the screen falls back to system fonts and still works.

**Open-source pieces added 2026-11-20** (picked from `docs/useful-repos-2026-11-20.md`):

- **py-fsrs** (MIT, `pip install fsrs`, in `install.sh` and `update.sh`): spaced review of flashcards. Rate a card Again / Hard / Good / Easy and it comes back when you're about to forget it (`pi/study.py`, table `card_reviews`, `/api/study/item/{id}/rate`, `/api/study/due`). Due cards show on the Study page and on Home.
- **KaTeX 0.19.1** (MIT, `pi/ui/vendor/katex/`): maths written as `$...$`, `\(...\)` or `\[...\]` in answers, notes and cards is drawn as a formula. Loaded only when a page has maths.
- **diff2html 3.4.56** (MIT, `pi/ui/vendor/diff2html/`): Coding > Changes, tap a commit (or "See uncommitted changes") to read the diff. The PC hub serves it at `/api/code/repos/{name}/diff`.
- The two browser libraries are copied unchanged from the npm registry and checked against its sha512; `pi/ui/vendor/README.md` lists versions. They are files in the zip, so the Pi needs no internet for them.

**Research flows** (`pi/flows.py`). Ask a question, pick a flow (Everyone answers, Boss to worker, Answer then
audit, Chain, Custom; one is suggested from the wording), check the exact first message, tap Go. It runs its
steps once and stops; Stop is always there. Each teammate gets its own rules + the flow's rules. When it ends a
brain writes a summary (agree / disagree / still unknown / hard words). Answers have Explain simpler and a
big-text Reading mode.

**Planner** (`pi/planner.py`): deadlines per class, the Office task board, Home's "needs you now", search
across everything, and the weekly recap.

**Mission Control** (Apps): give any existing or new project a goal, add milestones and tasks, flag blockers
with a reason, and keep decisions and progress in a dated activity trail. Milestones show a live completion
bar. From a mission, you can also run tasks already allowlisted in `hub/tasks.json` on the PC; tasks marked
for confirmation ask before they start, and the result is filed in that mission's activity. Data lives in
`memory.db` (`missions`, `mission_items`, `mission_events`) and uses `/api/missions` and `/api/mission/...`.

**Project Briefings** (Apps) brings the saved AI project brief together with the latest notes, research,
mission blockers and milestones, and open deadlines. It recommends a next step from the live project state
and can queue a fresh AI brief. Data is served by `/api/project-briefing`; AI refresh uses the existing
Organizer brief job.

**World design and interaction refresh** (`pi/ui/hub-polish.css`, `pi/ui/hub-x.js`): School keeps ruled paper,
Research keeps its live green lab console, Office uses a warm desktop-window feel, and Coding keeps its violet
studio. The illustrated Home has world-specific portal entries, subtle ambient motion, drag-to-reorder worlds
and live-action chips (saved locally), an optional Worldwalker discovery badge and constellation glow, and
small milestone celebrations. Each realm has live Home shortcuts and its own deeper tools. The standalone
Connect page uses the refreshed control styling too.

**New mini apps** (Apps): Focus Sprint starts a 15, 25, or 50 minute work block on the shared timer and can
start rain audio; Daily Journal keeps dated entries on this device; Flashcards lets you build a personal deck,
flip cards, and sort what you know from what you want to practice again. Journal entries and flashcards are
stored locally in the browser.

**Video Portal** adds a mood-based YouTube discovery doorway and a saved local video/playlist queue. Paste a
YouTube link to play it inside Pi Hub; the player uses YouTube's privacy-enhanced embed domain and needs no
Data API key. Search shortcuts open YouTube in a new tab, where a chosen link can be copied back into the queue.

**Star Forge** is a tiny creative sky: tap to place up to 30 named stars, connect them into a constellation,
and return to the same locally saved map later.

**Arcade shelf** (`pi/ui/hub-arcade.js`) adds ten more apps: Mood Room, Pixel Pet, Memory Match, Reaction Lab,
Color Lab, Story Portal, Word Sprint, Dungeon Dive, World Clock, and Beat Machine. Their scenes, scores,
palettes, pet, clock list, and rhythm pattern are stored locally. The Apps screen now has a search field so the
growing collection stays easy to browse.

**Arcade shelf, round two** (`pi/ui/hub-arcade2.js`) adds ten new apps: Living Garden (an evolving weather and
plant simulation), Shadow Maze, Codebreaker, Starbreaker, Pixel Studio, Idea Board, Prompt Radar, Contrast Lab,
Morse Terminal, and Badge Forge. The garden changes as you tend it; each new maze is procedurally generated.
Pixel Studio exports PNG sprites and Badge Forge exports SVG emblems.

**Coding** (`hub/coding.py`, on the PC). Repos are git folders under the roots in `hub/repos.json` (default:
the folder above `pi-hub`). Only commands listed there can be run. The Agent page hands a task to Claude Code
or Codex inside that repo with full access (edits, commands, commits, push); every task is started by a tap,
confirmed, and logged to `hub/code_runs.jsonl`.

```json
{"roots": ["C:/Users/you/code"], "commands": {"*": {"Tests": ["pytest", "-q"]}, "site": {"Build": ["npm", "run", "build"]}}}
```

Also: an idle clock after 3 minutes (dims 22:00-06:00), a chime when answers land, and it scales to any
screen from the 1280×720 design. Older screens are still at `/v6` and `/classic`.

### School pages (added 2026-11-21)

School > School pages reads the places your school posts things. You add one link (your Canvas, a Google Doc with the schedule, or a class web page) and it finds the rest by itself: every class, what's due and whether it's handed in, announcements, the syllabus, modules, and the docs and pages your teachers link to.

- **How it reads.** Chrome on the PC fetches each page with the sign-in it already has, through the Relay extension (version 0.3.0 or newer). No school password or key is stored. It only reads: it never clicks, types, hands anything in or marks anything.
- **When it reads.** When you tap Check now, and when you open School and the last check is more than 3 hours old. Never on a timer. One check reads at most 90 pages and follows the 14 most useful links.
- **Where it shows up.** Found work is in School's Coming up list next to your own deadlines, as a chip on Home, in Find, and in School pages > Ask ("what's due this week?").
- **What Ask sends.** The due list and the closest pages go to the brain that answers: Claude on the PC, or the model on this Pi when the PC is off. Announcements can contain other people's names.
- **Files.** `pi/pages.py` (the reader and what it saves), `pi/ui/hub-plus.js` (the screen), `hub/hub.py` `/api/read` and `extension/background.js` `readUrl` / `readTab` (the fetch).

### Kind Koalas HQ (Office rebuilt 2026-11-22)

The Office realm is now the nonprofit office: **HQ** (the team's questions answered with one tap, actions waiting for your OK with Approve / Not this one, give the team a job, outreach rings, who's working, this year's impact, pause or resume the office), **Coco**, **Today** (the office's own list), **Team** (all agents, what just happened), **Grants** (deadlines, fit, set interested / applied / not a fit) and **Volunteers** (confirm logged hours, award progress). Your personal **Inbox** and **Tasks** stay at the end. Home shows a chip when the team has questions.

Added 2026-11-23, all three read-only: **Outreach** (who replied, what just went out, 7-day numbers, where every contact stands, how many emails are held back), **Work** (jobs given to Coco and their state, and everything the team produced, tap to read) and **Health** (what the team is asking for, open issues, AI calls and spend, the office calendar). Releasing held emails and answering tool requests stay in the full office.

It goes through `/api/office/...` in `pi/app.py`, which allows a fixed list of office routes only (`OFFICE_GET`, `OFFICE_POST`); everything else is refused before it reaches the office. It needs the office's main key as the office token (Connect > Basics); a chat-only key shows the steps to fix it. Screen: `pi/ui/hub-office.js`.

**Full office** (added 2026-11-22) shows the office's own page inside HQ, signed in with the office key. `/api/office-link` gives that link to the Pi's own screen only, never to a phone. The office must trust the screen: set `KK_FRAME_ANCESTORS` on the PC (for example `http://127.0.0.1:8800,http://localhost:8800`) and restart the office; without it the office keeps refusing to be shown inside other pages.

**Inbox and Reading** (2026-11-22): posts from feeds (RSS and JSON connectors) go to Reading, next to Inbox, not into Inbox. Unfiled Reading items clear themselves after two weeks; Clear all empties it.

### Four worlds look (2026-11-22)

`pi/ui/hub-worlds.css` combines the two looks Hari liked: the backgrounds and type of the first design (cream dotted notebook for School, green lab console for Research, light desk for Office, dark dev studio for Coding) with the cartoon version's art, tilt cards, live chips and apps. It sets colours, type and card skins only. `hub-polish.css` (another per-realm restyle) is still in the folder but no longer loaded from `hub.html`.

### Saved passwords, dock buttons, version control (2026-11-22)

- **Saved passwords.** Logins > Save password keeps a username and password per login, locked with a PIN. The locking happens in the browser on the Pi's own screen (AES-GCM, key from the PIN by PBKDF2); the Pi stores only scrambled text in `login_keeper` and never receives the PIN or a password. `/api/logins/keeper` answers the Pi's own screen only. A forgotten PIN can't be recovered, only wiped. It does not type passwords into sites.
- **Dock.** Camera (photo to the inbox), Recorder (voice to words through Groq, then save to the inbox) and Note sit between Back and Assistant (`pi/ui/hub-worlds.js`).
- **Counts and shimmer everywhere.** Headings over a list of cards show how many there are, and "Loading…" is a shimmer, on Research, Coding and the rest.
- **Git.** The project is a git repository; `.gitignore` keeps tokens, config, databases and logs out.

### T3 Code in Coding (added 2026-11-22)

Coding has a T3 Code page (also a tile in Apps): the threads in T3 Code on the PC with their state, the last messages of a thread, Send to a thread, New thread in a project, and Stop. It uses T3 Code's own pairing: create a one-time link in T3 Code (Settings, Authorized clients, Create link) and paste it once. The hub swaps it for a token limited to reading threads and sending messages (no terminal, no settings), kept in `hub/t3code.json` on the PC (git-ignored, never sent to the Pi). A send needs two taps and is written to the hub's log. Revoke it in T3 Code under Authorized clients. Files: `hub/t3code.py`, `pi/ui/hub-t3.js`. The request shapes were read from T3 Code 0.0.45; a T3 Code update could change them.

### Polish pass (2026-11-22)

- **HQ layout from Google Stitch.** A Stitch design of HQ (project "Pi Hub" in Stitch) gave the current layout: no banner, answer buttons side by side with a Suggested tag, compact outreach rings with the percentage inside, impact as 2×2 tiles with icons, and a shimmer while loading.
- **Accessibility (Front-End-Checklist, axe).** `pi/ui/hub-a11y.css` and `hub-a11y.js` load last and fix what an axe scan found: text colours below 4.5:1, a closed sheet still reachable, unnamed buttons and regions, buttons inside buttons on the realm cards, a missing main heading. They also add visible keyboard focus and respect "reduce motion". The one rule left on purpose: the page blocks pinch-zoom, because it is a touchscreen kiosk.
- UI file names may now contain digits (`hub-a11y.js`, `hub-arcade2.js` were not being served).

### World map (added 2026-11-22)

The Map button in the top bar (also the first tile in Apps) opens a game-style map: one illustrated island (`art-island.webp`, an original picture) with a biome per realm, bold place names, a lettered grid, drag to move and pinch or scroll to zoom. The busiest places are named when you see the whole island; the rest show as small pins until you zoom in. Every class, research project, repo, office area and course found by School pages is a town, and tapping it lists the files that live there (notes, study material, research answers, deadlines, docs, commits); tapping a file goes to it. Islands grow with each town, a town you haven't seen yet shows a NEW flag, and a realm you haven't opened stays fogged. `GET /api/map` (`pi/worldmap.py`) builds the School and Research towns from what is saved; the screen (`pi/ui/hub-map.js`) adds Coding from the PC and Office from the office. Nothing is invented: no data, no town.

The Stitch pieces (count chips, icon tiles, compact rings, shimmer while loading) are now also on School's front page and on Today, Team, Grants and Volunteers.

### Other school sites, devices and Pages (added 2026-11-23)

- **Infinite Campus and Blackboard** (`pi/sites.py`): add either link in School pages and Check reads it through Chrome like Canvas. Infinite Campus gives a grade per class; Blackboard gives courses, graded work with due dates, the course total and the calendar. Both were written from the sites' published data formats and tested against stand-ins, **not yet against real pages**. They skip anything they don't recognise, and if an answer comes in an unexpected form the hub saves only its field names (never grades) in the `site_shapes` table so the reader can be corrected. Absences are not read.
- **DeltaMath, AP Classroom, Outlook**: no data feed is used; the page is opened in a background tab and its words are kept, with lines that say something is due pulled out. Rough by design until a real page has been seen.
- **Grade changes**: when a check finds a different grade than last time, the hub asks you about it and the grade calculator fills in your current grade for that class.
- **Which Chrome profile**: when more than one Chrome profile is connected, the hub asks which is yours for school and then reads pages and turns work in only through that one (`school_profile` in config.json).
- **Devices** (Apps, `pi/devices.py`): add a gadget you built and it gets its own key (shown once; only its fingerprint is stored) and MicroPython starter code for an ESP32. A device can only send a button press, a note (lands in the inbox) or pen strokes (land on a page), and pick up messages you queued for it. Devices use a separate door (`device_port`, 8801), closed until you open it on the Devices screen; nothing else on the hub is reachable through it, and wrong keys are slowed down. The starter code has **not been run on a real board**.
- **Pages** (Apps): handwritten pages saved on the Pi. The page grows as you write, each page keeps up to 20 older versions, and strokes sent by a pen device appear while you watch. Any stylus works; once a real pen is seen, a hand scrolls the page and never draws.
- A thing School pages finds again now keeps its number between checks, so a scheduled turn-in still points at the right assignment.

### Turn it in, and four more apps (added 2026-11-23)

- **Turn it in** (`pi/submits.py`, `pi/ui/hub-work.js`, extension 0.3.2): open a Canvas assignment the hub found and press Turn it in. Type your answer or paste a link to your work, then either press Submit twice, or pick a time and schedule it. A scheduled one goes at its time through Chrome on the PC (Canvas's own submit route, with the sign-in Chrome already has) and can be cancelled any time before; if the PC is off it waits up to six hours, then says it failed. One per assignment can be scheduled at a time, and never after the due time. Only typed text and links: file uploads, quizzes, discussions and other sites are not built. Every send is logged in `hub/relays.jsonl` and listed on the assignment. **Reload the extension in Chrome after updating** (it now asks for the cookies permission, which Canvas needs for its page token).
- **AI usage** (Apps): each subscription AI on the PC with how many times the hub asked it today and this week, and a flag the moment one says it has hit its limit. Plans don't report what's left, so there is a box to type your plan and reset time.
- **Repo library** (Apps): paste a GitHub link and it joins a Word doc the hub keeps (`Repo library.docx` in the brain folder, also downloadable). "Ideas to try" asks your AI, using only the repo's own description.
- **Goals** (Apps): a research goal broken into questions. "Plan it for me" asks your AI for the steps; you edit them. Each step opens as a question for your AI team and you press Go, so nothing runs by itself. A step counts as answered when that question's research answer finishes.
- **Competitions** (Apps): twelve real programs, each matched to your research projects by words in your own notes. No dates are stored because they change yearly.
- **Pen only**: on the Whiteboard, once a real pen has touched it, fingers and palms stop drawing.

### The island and What next (added 2026-11-23)

- **The island** is the pill in the top bar (`pi/ui/hub-island.js`). It shows what is live: the research team working, an answer waiting, the next deadline, a week with three or more things due, new inbox items. It hides when nothing is live. Other code can put something on it with `islandShow(key, {text, go})`.
- **What next** (`pi/nextup.py`, `pi/ui/hub-next.js`): the hub asks you things by itself. The questions are plain rules over what is saved (no AI): a site it doesn't know yet, a deadline in two days with nothing made to study, a project with files and no summary, a class with nothing due, a project that hasn't moved in two weeks. A new question drops down from the island once, with its answer buttons; "Not now" brings it back tomorrow, "Don't ask again" ends it. Tap the island for the full list, and for every feature in the spec marked works now, needs you, or not built yet.
- **Inside a class**, a bar at the top says what that class still needs (class page, syllabus, how it's graded, teacher, its practice site) with a box right there. What you give it is saved in the class's memory; a class page or syllabus link is also followed by School pages.
- **School sections**: chips on the School page filter classes by High school, Wake Tech, Science Olympiad team, Learning and college. "Sort your classes" sets them.
- **Activities**: your extracurriculars with role, years, hours, numbers, a 150-character line and proof. Total hours are worked out for you.
- **Grade calculator**: on the School page and in each class.
- Sites added from a question are remembered and put in Logins. For now only Canvas has a proper reader; the others are read as plain pages until a real page has been seen.

### My stuff: your own files in the hub (added 2026-11-23)

Files you already have on the PC become notes in the hub, so each class and project is a place on the map and Ask can use them.

- `hub/mystuff_list.json` says which files go to which class or project (kind is `school`, `research` or `office`). Edit it to add or drop files.
- `hub\.venv\Scripts\python hub\mystuff.py` reads the words out of them (markdown, text, web pages, Word, PDF, notebooks) and writes `pi/ui/mystuff.json`. Anything that looks like a key or password is replaced with `[hidden]`. Scanned PDFs have no words and are skipped (it lists them).
- The Pi app loads that file each time it starts. Loading twice changes nothing; a changed file swaps its note; a note you delete on the Pi stays deleted. A class you already made with the same name gets the files instead of a twin.
- Only the words are copied (up to 9,000 characters a file), not the files. Neither JSON file is in git. `pack_pi.py` puts `mystuff.json` in the Pi zip, so run `mystuff.py` first, then pack.
- Nothing is sent to any AI when it loads. It is only sent when you press Ask, Study or Update in that class or project, like any other note.
- On the map, tapping one of these files opens it to read. The Kind Koalas vault notes show as a place in Office.

### Logins (added 2026-11-21)

Apps > Logins (also linked from the Connect page) shows which accounts Chrome on the PC is signed in to: Google, GitHub, a Canvas for each school page on Canvas, and any site you add by name and link. Sign in opens the real sign-in page in Chrome on the PC; you type the password there and Chrome keeps it. Pi Hub never sees, types or saves a password: the `logins` table holds a name and a link only, and the last check's results are kept in memory. Needs the Relay extension 0.3.1 or newer. Files: `pi/logins.py`, `openLogins` in `pi/ui/hub-plus.js`, `/api/open` in `hub/hub.py`.

### More from the repos list (added 2026-11-21)

`pi/ui/hub-plus.js` also adds: an **on-screen keyboard** (simple-keyboard; pops up when you tap a text box on a touchscreen, switch in Apps), a **Graph** app (JSXGraph; type equations, drag a point along the curve, pinch to zoom), **confetti** (canvas-confetti; an Easy card, a finished timer, every habit ticked) and a **smooth pen** on the Whiteboard (perfect-freehand). All four are in `pi/ui/vendor/`, copied unchanged.

The assistant no longer moves. It has a round portrait on Home with a ring in the colour of the realm you're in, and a banner at the top of its sheet (`art-assistant.webp`, `art-face.webp`).

## Layout

| Folder | Runs on | What |
|---|---|---|
| `hub/` | PC, `127.0.0.1:8794` | Relay server and control page. Token in `hub/hub_token.txt`. |
| `extension/` | Each Chrome profile | Load unpacked at `chrome://extensions`. |
| `pi/` | Raspberry Pi | Touch app; `install.sh` sets it up. |
| `tests/` | PC | `hub\.venv\Scripts\python -m unittest discover -s tests` (stand-in profiles, no real sites). |

## Putting it on your Raspberry Pi 5

**What you need**
- A Raspberry Pi 5. 8 GB is best: it runs the 3B model. 4 GB works and picks
  the 1.5B model automatically.
- The official 27 W USB-C power supply and the Active Cooler. The local AI runs
  the processor hard, and a weak supply makes the Pi slow itself down.
- A 32 GB+ microSD card (an A2 card or a USB SSD is faster).
- A touchscreen: the Pi Touch Display 2 or the original 7" (layout checked at
  800×480, 1280×720 and 720×1280 portrait).
- A USB mic. A Bluetooth speaker is optional.

**Steps**
1. **Flash the card (on the PC).** Use Raspberry Pi Imager and pick Raspberry
   Pi OS (64-bit, with desktop). In its settings, set your Wi-Fi, a username,
   and turn on SSH.
2. **Build the zip (on the PC):** `hub\.venv\Scripts\python pack_pi.py`. That
   makes `dist\pi-hub-pi-<date>.zip` (code only, never your settings or notes).
3. **Copy it over.** Use a USB stick, or
   `scp dist\pi-hub-pi-*.zip <user>@<pi-name>.local:~`.
4. **Install (on the Pi, in a terminal or over SSH):**
   - `unzip pi-hub-pi-*.zip -d ~`
   - `bash ~/pi-hub/pi/install.sh`

   It installs everything:
   - the app;
   - Tailscale (when it says so, run `sudo tailscale up` once);
   - llama.cpp (ready-made on current Raspberry Pi OS; compiled on older
     Bookworm, adding about 15 min);
   - the model, a 1–2 GB download;
   - autostart.
5. **Reboot.** The Research Hub opens full screen. The **Brain** dot turns
   green about a minute after boot, once the model has loaded.
6. **Fill in the settings.** Tap **⚙ Connectors**. Under Basics, add the PC hub
   address and token (from `hub\hub_token.txt`) and the Groq key. Then add any
   connectors you want.
7. **Check it:** `bash ~/pi-hub/pi/doctor.sh` gives OK/WARN/FAIL lines with
   fixes. It never prints passwords.

**Updating later:** build a new zip on the PC, copy it over, and run
`bash ~/pi-hub/pi/update.sh pi-hub-pi-*.zip`. It backs up first, replaces only
the code, restarts, and runs the doctor.

**Your data on the Pi** (`~/pi-hub/pi/`):
- `memory.db`: everything;
- `brain/`: markdown copies;
- `backups/`: automatic daily copies, last 7 kept. There's also "Back up now"
  on the Connectors page.

Copy `backups/` to a USB stick now and then; SD cards do fail.

**Tuned for the Pi 5:**
- The model keeps the Organizer's long, fixed instructions cached
  (`-np 1`, with the parts that change sent separately), and is warmed up at
  boot, so requests skip re-reading them.
- The database uses WAL mode: fewer SD-card writes, and safe through a power cut.
- The header shows the Pi's temperature and warns about under-voltage,
  overheating and low disk space.
- Screen blanking is off, and the kiosk waits for the app before opening.

## Running on the PC

- Starts at Windows login through the Startup shortcut "Research Hub"
  (`pythonw hub.py` in `hub/`, output to `hub/hub.log`). To stop it starting,
  delete `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Research Hub.lnk`.
- Start by hand: `hub\.venv\Scripts\python hub\hub.py`.
- Control page: `http://127.0.0.1:8794/#token=<hub token>`.

## Added 2026-11-10

- **Audit fan-out.** A relay can go to several chats at once (`"to": [..]`).
  One failing destination doesn't stop the others; each result is reported.
  Preset prefixes: Audit, Fact-check, Simplify, Continue.
- **Reply-finished alerts.** After a relay is sent, the hub watches each
  destination until a new reply has stopped changing (not busy, different from
  before, same on two checks in a row; every 4 s, gives up after 10 min).
  `GET /api/state` lists `watches`. The control page shows the replies with Copy
  and pops a browser notification.
- **Watch a tab.** `POST /api/watch {target}` for a chat you started yourself.
  `POST /api/watches/{id}/dismiss` to clear one.
- **Pi:** pick several destinations, preset chips, a Replies list on the
  Command screen, a popup and a spoken line (Bluetooth only) when replies
  finish. Each finished reply is saved to the project's memory once. Voice:
  "send Gemini to Claude and Perplexity", "tell me when Claude is done".
  New project has its own box. SQLite connections are now closed after each use.
- **Extension 0.1.1 (same day):** the popup now sends the id of the tab it sits
  on (registering no longer depends on which window Chrome thinks was last
  focused), says plainly when the background part doesn't answer, and when not
  connected explains why: settings missing, token refused, or hub unreachable.
  Watching still uses the existing `grab` command.

## Second brain (added 2026-11-11, local AI + connectors same day)

The Pi is the controller and the brain. Projects, teams, playbooks, memory
**and the AI** all run on the Pi. Data lives in `memory.db`, plus a markdown copy
in `pi/brain/`. The PC only runs the chat tabs (hub + extension). Code:
- `pi/brain.py`: notebook, brief and job logic;
- `pi/connectors.py`: outside feeds;
- `pi/app.py`: routes and the tool-calling assistant.

- **Local brain.** `llama-server` from llama.cpp runs on the Pi
  (`brain-llm.service`, `127.0.0.1:8080`, OpenAI-style API, tool calling on).
  - The default model is Qwen2.5-3B-Instruct Q4 (2.1 GB). Install with
    `BRAIN=small` for 1.5B (1.1 GB).
  - `install.sh` uses the ready-made ARM64 llama.cpp build and compiles it only
    if that build won't run.
  - Nothing goes to a PC or the cloud for thinking.
- **Commands.**
  - Clear-cut commands use strict word rules and are instant: "send Gemini to
    Claude and Perplexity", "get Claude to audit what Gemini said", "note …",
    "ask Coco …", "tell me when Claude is done".
  - Anything else goes to the **Organizer**, which calls tools: search memory,
    save note, create project, get brief, list chats/team, prepare a relay or
    message, watch a chat, list/file inbox, today's calendar.
  - It stops as soon as it has prepared one send, and nothing goes out until
    you tap Send.
  - Its reply is written from what the tools actually did, not the model's
    wording.
- **Project types.** Each project is general, research or school (Brain tab).
  Research and school projects keep a **notebook** with key findings, open
  questions, disagreements and sources. It's append-only, so nothing the
  Organizer wrote earlier is lost.
- **Teams (Team tab).** Each project has members:
  - a chat tab, e.g. `main/gemini`;
  - the **Organizer**;
  - or a person (listed with a role; nothing is ever sent to people).

  Each member has a role and standing orders. Relaying to members puts each
  one's orders on top of its own copy. The hub's `prefixes` field (per
  destination) carries them.
- **Playbooks.** Saved chains, e.g. Gemini researches → Claude audits. Each step
  is a pending item you check and Send. "Prepare next step" uses the previous
  step's reply. Cancelling a step rewinds the run.
- **Background jobs** (one at a time, queued; if the model is busy or still
  loading they retry later):
  - refresh the project **brief**;
  - update the **notebook**;
  - flag **disagreements** between fan-out replies;
  - play agent members;
  - read photos (only with `llm_vision` on and a vision model loaded);
  - suggest a project for inbox items.
- **Connectors page** (`/connectors`, the ⚙ button). Tap a tile, follow the
  2-3 steps shown, and Connect. Each one is tested straight away, and the card
  shows a green or red dot with the last problem in plain words.
  - **Gmail:** starred mail, read-only, using an app password.
  - **News/blog feed:** RSS or Atom.
  - **Calendar:** a secret iCal link; events go on the morning card.
  - **Phone shortcut / webhook:** a private `POST /in/<key>` link.
  - **Telegram:** your own bot. It only talks to the chat you approve, and
    "ask …" answers from your notes.

  New items land in the **Inbox** to file. **Basics** on the same page sets the
  PC hub, office, Groq and local-brain settings. Secrets are never shown again;
  leave a box blank to keep the saved one. To add a connector type, add an
  entry to `TYPES` in `connectors.py` plus a `test_` and a `poll_` function.
- **Readable brain.** `brain/<project>/` has `brief.md`, `notebook.md`,
  `team.md` and `notes/*.md`. You can open it as an Obsidian vault.
- **Morning card** shows today's events, plus what changed per project since
  "Got it".
- **Control from anywhere.** `tailscale serve --bg 8800` (tailnet only).
  Remote requests need `pi_token` (`#token=` in the link). The Pi's own screen
  needs no token.

**Easy connectors and a new look (added 2026-11-11).**
- **Add anything.** The box at the top of the Connectors page takes whatever you
  paste and works out the connector, then shows it filled in for you to check:
  - a feed or a page that has a feed;
  - a calendar link;
  - a JSON API;
  - any other page (watched for changes);
  - a Gmail address or a Telegram bot token;
  - `owner/repo` (GitHub releases);
  - plain words (a news search).
- **One-tap recipes:** arXiv, bioRxiv, news, YouTube, GitHub releases, a
  subreddit, Hacker News.
- **New types:**
  - **Watch a web page.** Reports what's new and what's gone, and can be limited
    to the part near a word.
  - **Any web API (JSON).** Finds the list of items by itself, nested too.
- To add a recipe, add a line to `RECIPES` in `connectors.py`.
- **Shared dark "aurora" theme** (`pi/theme.css`) for both pages: an icon nav
  bar, glowing status lights and a gradient mic button. No blur effects, so it
  stays smooth on the Pi 5.
- **Chat tabs by their first word.** "claude" finds "Claude Science Brain
  Imaging". A tab can also be named by its site; if a word fits two tabs, the
  name match wins.

**Live test run, 2026-11-11** (Pi app on the PC, real llama-server with
Qwen2.5-3B, the real hub through the Tailscale share, real Chrome tabs):
- The hub, office and local brain were all green.
- "Get Claude to audit what Gemini said": instant and correct.
- "How much disk space is free on my PC": 1 s, real numbers.
- "Make a research project called Brain Imaging": 12 s.
- The arXiv recipe found 20 papers.
- Pasting a Nature Neuroscience link was recognised as a feed.

Problems the test found, now fixed:
- Long tab names weren't matched.
- The Organizer once prepared a message instead of a relay, with an internal
  context line in it. It was cancelled, never sent; that line is now stripped.
- It guessed a PC task name that doesn't exist; common PC questions now use a
  rule.

The hub is shared on the tailnet: `tailscale serve --bg --http=8794 http://127.0.0.1:8794`
(tailnet only; the token is still required). To undo it: `tailscale serve --http=8794 off`.

**Three worlds and a new Connect page (2026-11-12).**
- **Main screen.** `pi/index.html` is now a home screen with three worlds, each
  with its own look: School ("Notebook OS"), Research ("Lab Console") and
  Office ("Desk"). Each world shows only its own kind of project.
- **Agents.** Every tab has a small generated agent (eyes, legs, a name), and
  "New look" re-rolls it. There are no emojis anywhere.
- **Team editing.** Members and playbooks are edited inside the Team tab. The
  older `/classic` screen and `theme.css` are gone.
- **Connect page** (`/connectors`), in three parts:
  - **Chats on your PC.** Every tab open in each connected Chrome profile is
    listed, AI chat sites first, with a suggested name. One tap connects it,
    and Test and Disconnect sit beside each. No extension popup is needed.
  - **Everything else.** One paste box for feeds, mail, calendars, pages, APIs
    and logins, plus one-tap recipes.
  - **Basics.**
- **Extension 0.2.0** is needed for tap-to-connect. In each Chrome profile,
  open `chrome://extensions` and click the reload arrow on Research Hub Relay.
  It sends only tab titles and sites, never page contents. A new Chrome profile
  still needs the extension loaded and the hub token pasted once.
- **Hub routes:** `POST /api/tabs/connect {profile, tab_id, name}` and
  `/api/tabs/disconnect {target}`.

**Study (2026-11-12): a notebook-style study helper in every world.** Code: `pi/study.py`.
- **Sources** are the project's own material: notes, photos, filed mail and
  links, replies, plus anything pasted in as a source. A pasted link is fetched
  once and its page text is saved.
- **It makes** a study guide, flashcards (flip, "again later", "got it"), a
  multiple-choice quiz (scored, with the reason and the source), and answers
  to questions. Everything is told to use only the numbered sources and to
  cite them like [S1].
- **Two brains:**
  - **This Pi:** the local model, as a background job. Flashcards come out
    well. Quizzes are written one question at a time, because the small model
    won't write several at once, so they come out short.
  - **A connected chat tab** (Claude, Gemini…): the stronger model. The request
    is prepared like any relay, so you see it and tap Send. When that chat
    finishes, its reply becomes the study material. The reply is not filed as a
    note or reused as a source.
- **No PDF reading yet.** Paste the text, or use a link.

Real run 2026-11-12 with Qwen2.5-3B on the PC's CPU: 8 flashcards plus a quiz
took about 3 minutes, and the flashcards were correct and cited. The first quiz
came back with "a/b/c/d" as the choices (now rejected, and the prompt is fixed).
After the fix, a 5-question request produced 2 good questions in about 100 s.
For real studying, use the chat-tab brain.

**Study with your own subscriptions (2026-11-12).** Code: `hub/brains.py`.
- **How it signs in.** The hub can ask the official command-line apps on the
  PC, which sign in with your normal accounts. There are no API keys and no
  per-use cost:
  - Claude Code = your Claude plan;
  - Codex = your ChatGPT plan;
  - Gemini CLI = your Google account.

  Sign in once in a terminal (`claude`, `codex login`, `gemini`). Pi Hub never
  sees a password.
- **How they run.** Each runs with no tools, in an empty folder, with the prompt
  on stdin (`POST /api/brains/ask`).
- **In Study** they appear first in "Who does the thinking" and need no Send
  tap. They get up to about 90,000 characters of sources. A usage limit or a
  sign-in problem is shown in plain words.
- **New source types:** upload a PDF, Word (.docx), PowerPoint (.pptx) or text
  file; only the text is kept. PDFs need `pypdf`, which the installer now adds.
  Scanned PDFs have no text to read.
- **New output:** mind maps.

Real run 2026-11-12, Claude Code on the subscription: a 10-question quiz plus a
5-branch mind map in 25 s, all correct and cited. Codex was signed in, but the
account was at its usage limit (free plan), and the screen says so. Gemini CLI
is not installed; its wiring is untested.

**Idea Lab (2026-11-13): the idea board as a mini game.** It opens from the strip under the three worlds on the home screen and is not a tab inside them. Each idea is a generated creature, bigger with a better score and glowing with its medal. Hatch = add an idea, Breed = cross two, Mutate = branch, Release = remove. Stats show medals, generation and best score, and each project has its own board. Code: `pi/ideas.py` (logic) and the Idea Lab section of `pi/index.html`.
- Each project's board has a **goal**. You seed ideas, then a brain:
  - **branches** one into 3 different takes;
  - **crosses** two into a new one;
  - writes a **brief** for a strong one.
- **The jury.** Every idea is scored 1-5 on originality, feasibility and impact,
  with a reason and keywords. The medal is computed in code: bronze from 9/15,
  silver from 11, gold from 13.
- **Evolve one step** picks two parents by tournament on score and breeds once.
  There is no autopilot on purpose: every step is a tap.
- **Brains:** your subscriptions through the PC, or the Pi's own model.

Real run 2026-11-13 with Claude on the subscription: two seeds judged in 35 s
(both 8/15, no medal), a cross in 12 s (bronze), a branch in 15 s (one silver,
one 7/15), and a useful brief. The first evolve failed because the reply came
back in a different shape; the parser now accepts a bare list, a single
object, and fenced JSON.

**PC tasks (PC tab on the Pi; added 2026-11-11).** The Pi can ask the PC to do
things, but only the tasks listed in `hub/tasks.json` on the PC. There is no
"run any command" route, and changing the list needs the PC itself.
- **Built in:** PC status (battery, memory, disk, uptime), open a web page,
  screenshot (shown on the Pi, can be saved to the inbox), lock 🔒 and sleep 🔒.
- **Your own tasks:** add an entry with `"type": "command"`, the program and its
  arguments as a list, and optional `inputs` with a `pattern`. The values you
  type are checked against the pattern and passed straight to the program,
  never through a shell. There's a switched-off example (`git pull`) in the file.
- **🔒 tasks** (`"confirm": true`) only run when tapped on screen. If the
  Organizer asks for one ("put my PC to sleep"), it waits on the Command screen
  for your Run tap.
- **Every run** is logged to `hub/task_runs.jsonl`.
- **Wake the PC:** Wake-on-LAN from the Pi. Set the PC's network card address in
  Connectors > Basics. It works best wired; many laptops can't be woken over
  Wi-Fi.
- **Reaching the PC from the Pi** uses the hub's tailnet share (set up 2026-11-11).

**Tested 2026-11-11.** 84 unit tests (`tests/`, with a fake model, chats,
feed, calendar and Telegram) passed. I also ran the real Pi app against real
`llama-server` b12284 with Qwen2.5-3B Q4 on the PC's CPU (no GPU):
- quick commands: instant;
- "create a research project … and save a note": correct, 65 s;
- "pass the newest Gemini answer to Claude": correct single relay, 53 s;
- the brief and notebook filled correctly.

`llama3.2:3b` did noticeably worse at tool calling (extra and backwards
relays), which is why the default is Qwen. Expect a Pi 5 to be slower than
this PC for multi-step requests (roughly 1-3 minutes).

Also checked: the Pi code parses as Python 3.11 (Bookworm); the ready-made llama.cpp ARM64 build needs glibc 2.38, so it
runs on Trixie and is compiled on Bookworm (install.sh does this by itself).

Still untested against the real Gemini / Perplexity / Claude pages and on a real
Raspberry Pi 5 (see HANDOFF.md section 6).

## The assistant

The Ask button opens one conversation. It knows what is saved on the Pi (notes, deadlines, grades, goals), knows
which class or project is on screen, and can do things on the hub.

- **It asks before it changes anything.** A new deadline, a new project or filing an inbox item shows up as a card,
  and only happens when you tap Do it. Notes and "remember this" are saved straight away and can be deleted.
- **It opens with a rundown.** What is due today and tomorrow, grade changes, flashcards and inbox counts, and the
  hub's next question for you. The rundown is plain rules and uses no brain.
- **Memory.** Tell it "remember that ..." and it keeps the fact and uses it every time. The Memory button lists
  everything it remembers, each with a Forget button.
- **The brain is your choice** (Brain button in the sheet, or Settings):
  - Inkling 2 Mini online through OpenRouter: paste a key. Pay as you go.
  - A brain on a computer you own: the address of Ollama or llama-server, and the model name.
  - The small model on the Pi (the default when nothing is set).
- **It only runs when you ask.** Nothing calls the brain in the background, so an online brain can't spend money
  by itself. The Brain sheet shows today's questions and tokens.
- **An online brain never gets the Kind Koalas office's notes.** They are left out of what it can search, and the
  answer says so.
- It drafts; it never sends, posts or hands anything in.

Find and Teach me are still there, as buttons in the same sheet. Code: `pi/assistant.py`, `pi/ui/hub-assistant.js`,
tests in `tests/test_assistant.py`.

### Instant commands

Plain commands are answered by rules, with no brain: they come back at once, cost nothing, and work with the PC
off. Type `/` in the assistant (or tap Commands) for the list. Anything that isn't an exact command goes to the brain.

- **School:** `next`, `due` (also `due today`, `due tomorrow`, `late`), `week`, `busiest`, `today`, `grades`, `classes`,
  `deadline: lab report by friday`, `finished: lab report`, `plan: unit 6 quiz`, `days until dec 18`.
- **To-dos and habits:** `todo: buy poster board`, `tasks`, `done: poster board`, `habits`.
- **Reminders:** `remind me to email Ms Lee tomorrow at 4pm`, `reminders`. A reminder whose time has come shows at
  the front of the island with a chime; tap it for Done, In 10 min or In 1 hour.
- **Notes and memory:** `note: ...`, `find ...`, `recent`, `remember ...`, `forget ...`, `memory`.
- **Study:** `quiz me` (flashcards from the class on screen, one at a time), `cards`, `goals`.
- **Small tools:** `grade: have 85 want 90 worth 20`, `calc 15% of 80` (or just type the sum), `convert 5 km to miles`,
  `pick: pizza, tacos, pasta`, `flip a coin`, `roll a die`, `timer 25` (counts down on the island), `time`.
- **Other:** `inbox`, `activities`, `usage`, `help`.

Dates can be said the normal way: today, tonight, tomorrow, friday, nov 30, 12/3, in 20 minutes, at 5pm.
Adding a deadline, finishing one and setting a study plan still wait for your tap.

### More the brain can do

Besides looking things up, the brain can add and tick off to-dos, tick habits, do exact sums, work out the grade
you need, read one note in full, list classes, set and list reminders, plan study sessions before a deadline,
mark a deadline done (you confirm) and forget a remembered fact.

### On the screen

Talk (needs the Groq key), Read aloud, Copy, Save as note, Simpler, More detail, Ask the brain instead, Try again
and Stop waiting. A clock shows how long the brain has been thinking, and a slow answer chimes when it lands. The
chat is kept when the page reloads (Clear chat empties it). The up arrow brings back your last question. The Brain
sheet has an answer length setting and a daily token limit for an online brain (200k by default, 0 for none);
at the limit the brain stops for the day and instant commands keep working. Code: `pi/quick.py`, tests in
`tests/test_quick.py`.

## NFC shortcuts

Stick a tag on something; tapping it on the hub's reader does a thing. The **NFC shortcuts** app (in Apps) is
where the list of "this tag does this" is edited.

- **What a tag can do:** open a class, project or realm; open an app; run one of the assistant's instant commands
  (`timer 25`, `done: water`, `next`, `quiz me on biology`, ...); or clock you in and out so hours add up.
- **A tag never calls the brain, unlocks saved logins or sends anything.** Cheap tags can be copied, so a tap is
  treated as a button anyone at your desk could press.
- **No reader yet.** `pi/nfc_reader.py` is a placeholder: the loop, the "reader connected" hello and the call to
  the hub are real, but `read_uid()` returns nothing until a reader is wired up. That one function is the only part
  to fill in (notes at the top of the file say which library fits a PN532 board or a USB ACR122U; neither has
  been tried). Until then, **Try** in the app does exactly what a tap would do, and
  `python3 nfc_reader.py --pretend 04a21b9c` sends a pretend tap.
- **Linking tags later.** A shortcut can be saved with no tag id. When a tag the hub doesn't know is tapped, the
  app offers to link it to a shortcut.
- Taps are only accepted from the Pi itself. Code: `pi/nfc.py`, `pi/ui/hub-nfc.js`, tests in `tests/test_nfc.py`.

## The assistant pill

The pill in the middle of the top bar is the assistant. Tap it (or press `/` or Ctrl+K) to ask without leaving
the screen you're on: the answer shows right under it, with Do it / No for anything that needs confirming. While
the brain works the pill shows the question, a clock and a Stop button; when the answer is ready it turns green.
With nothing asked, a running focus timer or a due reminder takes the pill. "Open full assistant" opens the whole
chat. The dock's Assistant button is gone; Camera, Recorder and Note now sit before Apps.

## Morning page, weekly review, photo to notes, phone page

- **Today** (the morning page). One page: the one thing to start with, what's late and due today and tomorrow,
  reminders, today's calendar and habits you can tick. It comes up by itself the first time the screen is used
  each day (after 5 am); a switch on the page turns that off. Also in Apps, or type `morning`. Plain rules, no brain.
- **Weekly review.** The last seven days (finished, slipped, hours clocked with NFC, habits, new notes) and the
  next seven, with a plan: study sessions before each test or project and a catch-up reminder for anything late.
  Untick what you don't want and tap Accept. Accepting only sets reminders. On Sundays the morning page has a
  button for it; otherwise it's in Apps, or type `weekly review`. Plain rules, no brain.
- **Photo to notes.** Point the camera at a worksheet or the board, pick the class, and the assistant's brain reads
  it into a note you can search and quiz from. The photo is always kept, read or not. It needs a brain that can
  read pictures (Inkling 2 Mini can; the small Pi model only if photo reading is on). With an online brain the
  photo goes to that company; office photos are never sent to one.
- **Phone page** at `/phone`. A small page for your phone: ask or run a command, add a note, a to-do or a
  reminder, and see what's due. It uses the same token as the hub, so it only works where the hub already does
  (the Pi's own screen, or remote access turned on).

Code: `pi/daily.py`, `pi/ui/hub-daily.js`, `pi/ui/pi-hub-phone.html`, tests in `tests/test_daily.py`.

## Macros, progress, boot screen and the rest of the deck

- **Macros** (in Apps). One big button that runs several steps. A step is an instant command; at most one line
  can start with `ask:` to send a question to the brain after the other steps. Run one by tapping it, by typing
  `run` and its name, or from an NFC tag (a tag skips the `ask:` step, since a tag never calls the brain).
- **Progress** (in Apps). XP, level and a day streak. Nothing is stored: XP is counted from what's really saved
  (a deadline handed in 25, a to-do 8, a habit day 5, a finished 25 minute focus timer 10, an hour clocked at a
  tag 10, a note 2). Undo the thing and its XP goes too. Your level shows on the pill's avatar.
- **Boot screen.** The first time the page opens in a sitting, an energy core shows while the hub checks the Pi,
  memory, the PC hub and the brain. Tap the core to boost it, or Skip. It never waits longer than about 3.5
  seconds. Turn it off in Controls.
- **Pill.** Your avatar and level when idle; while the assistant is busy, a running focus timer gets its own
  bubble beside the pill.
- **Controls** (tap the clock). Wake the PC, sounds, the morning page and boot screen switches, the Pi's
  temperature and memory, and what's wired to the pins.
- **Swipe the review queue.** Drag a waiting message right to send it, left to cancel. The buttons still work.
- **Fuel gauge.** The Brain sheet shows how much of today's limit an online brain has left.
- **NFC.** A tag can now wake the PC, and a tag can run a macro (`run` and its name).
- **Send from your phone.** The phone page has a Send tab: a link, some words or a photo lands in the hub's
  inbox, and the hub's screen shows a ripple along the top edge. Stick an NFC sticker that holds the `/phone`
  link on the hub and tapping your phone to it opens the page.
- **Pins (placeholder).** `pi/hardware.py` has a buzz for a vibration motor (on a tap or a drop) and a desk light
  that follows the realm. With no pins set in config.json it does nothing. It has not run on real pins.

Code: `pi/deck.py`, `pi/hardware.py`, `pi/ui/hub-deck.js`, tests in `tests/test_deck.py`.

## Live answers, Tonight and Focus mode

- **Live answers.** The assistant shows what it's doing while it works ("Searching your notes…", "Checking what's
  due…") and the answer appears word by word, in the full sheet and under the pill. Stop really stops: the brain
  call is dropped. A thinking model's own working is never shown. A brain on your own computer gets up to 15
  minutes to start answering; an online one that's silent for 4 minutes is treated as stuck.
- **Tonight** (in Apps, or type `plan tonight`). Your evening as timed blocks, built by rules from what's really
  due: late work first, then the soonest deadline, a guess of 30 to 50 minutes each by kind of work, at most 45
  minutes before a 10 minute break, stopping at the bedtime you set. What doesn't fit is listed, not hidden.
  Start any block, or set a reminder at the start of each. Near bedtime it plans tomorrow from 4 pm instead.
- **Focus mode** (in Apps, `focus on lab report`, or Start on a Tonight block). One thing, full screen, with a
  ring that runs down. Pause, +5 min, Finish early, or Hide (the timer stays on the pill; tap it to come back).
  When it ends: Mark it done (hands in the deadline or ticks the to-do), a 5 minute break, or the next block.
  A finished session is logged for XP; a break earns nothing.
- **Accessibility.** Every screen added in this work was run through the axe checker and is clean. Controls now
  carry their labels for screen readers and voice control.

Code: `pi/assistant.py` (`chat`, `read_stream`), `pi/daily.py` (`tonight`), `pi/ui/hub-focus.js`, tests in
`tests/test_stream.py` and `tests/test_daily.py`.

## Patterns: the hub learns what you usually do

The hub keeps a small log of what you do and when, and offers things just before you'd do them yourself.

- **What it notices.** A time pattern is the same thing on at least 3 different days, around the same time of
  day, on at least 40% of the days you used the hub (weekdays and weekends are counted apart). A follow-on
  pattern is "after A you usually do B": B within 10 minutes of A, at least 3 times and at least half the time.
- **What it does with them.** From half an hour before your usual time, the pill says so ("Usually: open
  Calculus") and its panel has a card for it. A lookup (what's due, grades, to-dos) comes with its answer already
  on the card. Nothing else happens by itself: opening a page, a timer or a macro is one tap.
- **Not now / Stop.** Not now quiets it for today, Stop for good. Both apply to the thing itself, so it doesn't
  come back for a different reason. Something you already did today isn't offered again.
- **What it learns quietly.** Your usual focus length (`timer` and Focus mode use it), when you usually start
  work on a school day (Tonight's plan starts then), how long each kind of assignment really took you (Tonight
  uses that in place of its guesses), and which lookups you use most (they become the pill's quick buttons).
  Each needs three examples first.
- **The Patterns app** shows everything it has noticed and why, what it has learned, how much is logged, a switch
  to turn learning off, and Forget everything.
- **What is logged.** Only which class or project you opened, which commands and macros you ran, and focus
  sessions, each with the time. Never what you typed or what a note says. It stays on the Pi, is never sent to
  a brain, and is dropped after 60 days. It is all counting; no brain is involved.

Code: `pi/patterns.py`, `pi/ui/hub-patterns.js`, tests in `tests/test_patterns.py`.

## Lookout: the hub keeps watch and speaks up first

Open **Lookout** in Apps. Everything it finds goes on the pill; anything urgent takes over the screen.

- **Checks, every 5 minutes, no brain.** Due in under 3 hours, late work, three things due one day, two tests on
  one day, a test in the next 2 days with no study time logged, tonight's work not fitting before bedtime, a grade
  that dropped, a deadline set on a weekend, the same deadline twice, a turn-in that failed or is about to go, a
  streak about to end, to-dos sitting for two weeks, a goal step due or overdue, and a watched page that changed.
  An alert clears itself when the problem goes away.
- **The brain's second look, at 7:00, 15:00 and 19:00.** The brain you picked reads the same picture and adds up
  to three things the checks can't see. It only writes alerts and never changes anything. It counts toward the
  daily limit, and office work is left out for an online brain. Ask it now runs one on the spot.
- **Three levels.** Urgent pops up over the whole screen and buzzes. Heads-up shows on the pill and the phone page
  with one buzz. For later sits on the pill. Nothing pops up or buzzes between bedtime and 7 am, and the hub never
  plays a sound. Each alert has Later, Done and Stop these (switches that kind off; turn it back on in Lookout).
- **Rules: when this happens, do that.** Triggers: a time of day, a new deadline, a grade change, a watched page
  changing, some hours before something is due, or any kind of alert. Steps: any instant command, plus
  `show: words`, `phone: words`, `ask: a question for the brain`, `buzz`, `wake pc` and `send turn-in`.
  `{title}`, `{class}` and `{when}` stand for whatever set the rule off. Rules run by themselves (each has an
  Asks you first switch), once per cause and at most 20 times a day. Say a rule in your own words and Draft it
  fills in the form: common shapes by pattern, the rest by the brain; a step the hub doesn't know is refused.
- **`send turn-in`** sends, right then, a Canvas turn-in you already typed and scheduled in School. It never writes
  one and can't send anything else.
- **Details picked up.** A note that names work and a day ("Calc test on Friday") is offered as a deadline within
  a few minutes. Nothing is added until you tap.
- **Night shift, 2:30 am.** Reads the day's notes and offers details worth remembering, makes flashcards for a
  class with a test in the next 3 days, and writes a short brief for the morning. Needs a brain; with none it does
  the rule-based parts and says what it skipped.
- **Goals.** A goal with a date, split into dated steps (by you, by the brain, or weekly check-ins). This week's
  step shows on the pill and you're told when you fall behind.
- **Pages.** The page watcher that was already in the Vault, with its changes now raised as alerts.
- **Activity.** Everything the hub did by itself, newest first, with Undo for things it added.
- **Phone.** The phone page shows urgent and heads-up alerts and vibrates when a new one arrives, while the page
  is open. A closed page can't be reached without an outside push service, so that isn't done.
- **Watch (placeholder, untested).** Set `"watch_url": "http://192.168.x.x/buzz"` in config.json and the hub calls
  it with `?pattern=300,120,300` (milliseconds on, off, on). Any small Wi-Fi board with a vibration motor on a strap
  can answer that. Only addresses on your own network are called.

Settings in config.json: `lookout_on`, `lookout_brain`, `lookout_tick` (seconds, 300), `night_on`, `night_at`.

Code: `pi/watcher.py`, `pi/ui/hub-lookout.js`, tests in `tests/test_lookout.py`.

## Pilot: the assistant runs the hub

Three switches, all in Lookout under "The assistant runs the hub".

- **Does it itself (on).** Changes the assistant used to show as a card to tap (a deadline, a study plan, filing
  an inbox item, a new project) now just happen. Switch it to Asks before changes to get the cards back.
- **The whole hub as tools.** On top of what it had, it can run any instant command (timers, focus, plans, notes,
  to-dos, macros), open any app or screen, make, switch and remove rules, set goals and tick their steps, watch
  a page, settle alerts, save macros, and change a few settings (bedtime, the night shift, the lookout, patterns,
  autopilot). So one sentence can become several changes.
- **Autopilot (on).** At 7:00, 15:00 and 19:00, after the second look, it takes its own turn: nobody asked, and
  it does up to a few things that help (a reminder, a study plan, a to-do, a rule), then says what and why on the
  pill. Give it a turn now does one on the spot.

What stays fixed whatever the switches say:

- Only `send_turnin` and `wake_pc` reach outside the hub. They run when your own message asks for exactly that.
  Autopilot isn't offered them, and a rule it writes by itself can't contain them.
- On its own turns it can't delete anything, mark work as done, or change settings.
- It never emails, posts or messages anyone, and never writes graded work for you to hand in.
- Every change is in Activity as Assistant or Autopilot, with Undo for whatever it added.

Settings in config.json: `assistant_auto`, `autopilot_on`.

Code: `pi/pilot.py`, the kit in `pi/app.py` (`pilot_kit`, `assistant_turn`, `autopilot_run`), tests in `tests/test_pilot.py`.

## Apps pass (2026-11-25): every app opened and measured

`sweep_apps.py` (in the test folder, not shipped) opens all 65 apps in a browser and records errors, failed
requests, accessibility violations, cut-off text and controls too small for a finger. What it found and what changed:

- **About thirty apps had lost their layout.** Their styles lived inside `hub-polish.css`, the per-realm restyle
  that was switched off on 2026-11-22 to bring the cartoon look back. Beat Machine, Shadow Maze, Codebreaker and
  others drew their grids as rows of dashes. The app layouts are now in `pi/ui/hub-apps.css` (copied out
  unchanged, loaded where the restyle used to be). The restyle itself stays off.
- **The bar every app shares** took a third of the screen and listed its panels twice. It is one slim row now;
  Quick guide, Saved moments and Saved setups only take space once opened. Its buttons are 44px tall.
- **Touch sizes.** Small buttons, sliders, checkboxes, colour pickers and game controls inside apps are at least
  44px. Labels that were 9 to 11px are 12px or more.
- **No emojis.** Pixel Pet's creatures are drawn as pixel art, Memory Match uses plain shapes, and Dungeon Dive
  uses letter tiles with a legend.
- **Accessibility.** Unnamed dropdowns and boxes get a name from the words beside them, scrolling areas can be
  reached by keyboard, and an app's own heading strip is no longer announced as a second page banner. The sweep
  ends with zero axe violations across all apps.

Code: `pi/ui/hub-apps.css`, the "apps pass" section of `pi/ui/hub-island.css`, `pi/ui/hub-a11y.js`, `pi/ui/hub-arcade.js`.

## Things every app can do (2026-11-25)

Added to the bar at the top of each of the 65 apps, so they all get these at once (`pi/ui/hub-app-extras.js`):

- **Ask.** Ask the assistant about what's on this app's screen. The screen's words go with the question, except in
  project apps when the brain is online (they can show office work), where only the question is sent.
- **To notes.** Saves the words on screen as a note in a class or project you pick.
- **Remind me.** A reminder to come back to this app: in an hour, tonight, tomorrow, or a time you type.
- **More.** The guide, saved moments and saved setups (moved here), how much you've used this app with a five-week
  heat map and a streak, and **Today's three**: three apps picked for the day, two minutes in each.
- **Nudges.** After 45 minutes in one app, a line suggesting a break. After 20 minutes in a game, a line that says
  what's due next. Each shows once per sitting.
- **Patterns learns apps.** Opening an app is logged by its name, so the pill can offer the app you usually open
  about now.

Ask needs a brain; nothing else does. Use counts and Today's three stay in the browser. Logins gets none of the
reading features. The ideas came from open-source apps on GitHub: the heat map and streak from Pomotroid and
neumanos, the break reminder and the play nudge from Super Productivity, daily quests from neumanos, and saving
to linked notes from anywhere from Logseq. No code was copied.

### Coding is shown as Projects (2026-11-27)

The fourth realm holds hardware builds as well as code, so everywhere you see its name it now says **Projects**: the Home card, the page heading, the trail at the top, What's next, NFC tags, the feature list and the T3 Code messages. Only the name changed. Inside, the key is still `coding` (the address is `#/coding`, the files are `hub/coding.py` and friends), so saved home order, NFC tags, patterns and rules keep working. "open projects", "open builds" and "open hardware" go there, "open coding" still does, and the assistant accepts either word. Where this README says Coding, read Projects.

### Watchlist, Lessons, wiring guides, answer cards and a tougher brain (2026-11-29)

Ideas taken from a batch of videos about AI tools, built the hub's own way. No code was copied.

- **Watchlist** (Research, and the Apps page). Paste a YouTube link and the hub keeps its title and channel. Paste a
  summary or your notes and it pulls out every link and GitHub repo as a **find** you can mark To try / Tried /
  Skip, search, or send to a project's notes. **Import a document** splits a long pasted document into one entry
  per video. **Channels** follows a channel through its free feed and shows new uploads for you to save or dismiss;
  nothing is saved by itself. The hub can't watch a video: there is no free way to get what was said, so it never
  claims to have summarised one. `pi/watchlist.py`, `pi/ui/hub-watchlist.js`.
- **Lessons** (School, a class, Projects, and the Apps page). Type a topic and the brain writes a short lesson you
  play one step at a time, with a scrubber and a "what do you think happens?" question before each reveal. The
  brain can only pick from blocks the hub knows how to draw (text, list, code, working, table, compare); anything
  else is dropped, and nothing it writes is treated as HTML. **Path** is an ordered list of topics for a class, made
  by the brain from your notes or by hand. `pi/lessons.py`, `pi/ui/hub-lessons.js`.
- **Wiring guides** (Projects). A guide is a list of steps (part, from, to, note) played on a drawn breadboard that
  lights up the holes for each step. Type one by hand, or let the brain draft it. A drafted guide always carries a
  line telling you to check it against the part's datasheet before powering anything.
- **Answer cards.** The assistant can put a ready-made card in the chat: due, grades, flashcards, goals, tasks, or
  a project's newest notes. It only names the card; the hub fills it in, so the list never goes to the brain.
  `pi/cards.py`, `GET /api/card?card=due`.
- **Free pool brain.** A new choice in the brain sheet for FreeLLMAPI, a program on your PC that shares out many
  companies' free allowances. It sits on your network but passes questions on, so the hub treats it as online and
  never sends office notes.
- **The Pi's brain steps in.** When the chosen brain is down, over its limit or out of credit, the small brain on
  the Pi answers instead and the brain sheet says so. Turn off with `"assistant_fallback": false` in config.json.
- **MiniCPM5 2B on the Pi (optional).** `BRAIN=minicpm ./install.sh` loads it with the two settings it needs
  (`--min-p 0 --repeat-penalty 1.15`). It thinks before every answer, so it suits background jobs more than chat.
  Not yet tried on a real Pi.
- **Words the mic should know.** Speech-to-text is given your class and project names (never office ones) plus a
  list of your own in Settings, Voice.
- **Cut in.** Opening the mic stops anything the hub is saying.
- **Idle clock.** Also shows alerts waiting and jobs the Pi's brain is still doing.
- **Safer updates.** `update.sh` keeps a copy of the version you had and puts it back by itself if the new one
  doesn't start within a minute.
