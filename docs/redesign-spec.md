# Pi Hub redesign — spec (agreed with Hari, 2026-11-20)

Goal: a simpler Pi Hub where everything is grouped clearly and each screen has one obvious job.
Each tool lives in exactly one place. No sample or fake content: an empty screen says, in one line, what to do.

## Everywhere
- Four realms keep their own looks: School = notebook paper, Research = green lab console, Office = amber desk, Coding = violet studio.
- One pattern in every realm: pick a thing on big cards (project / class / repo), then a short row of page buttons.
- Dock on every screen: Home · Back · Assistant · Apps. Apps holds Idea Lab and small extras (calculator).
- Designed at 1280×720, scales to whatever screen it is plugged into (letterboxed, never scrolls sideways).
- Motion: calm by default (soft page slides, cards lift on tap); lively only at a few moments (realm entry, a flow finishing, a medal in Idea Lab). Reduced-motion respected.
- No emojis. Small generated creatures are allowed as characters.
- Extras: idle clock screen (calm clock + next deadline, dims at night); soft chime + banner when a flow finishes or Coco answers; one search on Home across everything; a Sunday weekly recap.

## Home
1. **Needs you now**: deadlines soon, things waiting for your OK, replies that came in, today's events.
2. **Assistant box**: Do it / Find / Teach me, plus search everything.
3. **Realm tiles**: School, Research, Office, Coding.

## Research
- Opens on **project cards** (name, last thing that happened, replies waiting) + New project.
- Inside a project, 4 pages: **Ask · Team · Notebook · Memory**.
- **Ask**: type a question, pick a flow, check the first message once, tap Go.
  - Flows: Everyone answers · Boss → worker · Answer → audit · Chain (A → B → C) · Recommended (suggested from the question, with a one-line reason, changeable) · Custom.
  - While running: toggle between a simple **story line** (Step 1 Gemini researching… done) and **side-by-side columns**. Stop button always visible. Runs its fixed steps once and stops; never loops on its own.
  - Results, easy to read: **summary first** (agree / disagree / still unknown), full answers folded underneath; **Explain simpler**; **Reading mode** (full screen, big text, swipe between answers); **key words** underlined with a one-line meaning on tap.
  - Summary written by Claude subscription by default; can switch to the Pi model or one of the project's teammates.
- **Team**: a simple book, one page per teammate: name, one-line job, on/off switch, its own rules. Add from presets.
- Rules combine: teammate rules + the flow's own rules box.
- **Notebook**: what the project has learned, written up automatically.
- **Memory** (was Sources): papers, links, photos, files.

## School
- Opens on **upcoming deadlines across all classes**, class cards below (+ New class).
- Inside a class, 4 pages: **Due · Notes · Study · Ask**.
  - Notes: typed notes + photos of the board/worksheets.
  - Study: guide, flashcards, quiz, mind map; the focus timer lives here.
  - Ask: answers from this class's notes.
- Claude subscription by default, the Pi model when the PC is off.

## Office
- Opens straight in (Kind Koalas, no picker). Main job: talk to Coco and see the office.
- 4 pages: **Coco · Today · Inbox · Tasks** (now / next / later).

## Coding
- Coding home: **My PC** tasks (status, screenshot, open a page, lock).
- **Repo cards** → 3 pages: **Agent** (send a task to Claude Code / Codex on the PC, see the result) · **Changes** (recent commits) · **Run** (allowed commands for that repo).
- Agent access: full, by Hari's choice (edits, runs, commits, push). Each task is started by a tap on the Pi and logged with what it did.

## Round 2: "a notch further" (Hari, 2026-11-20)
- Style: futuristic, interactive, clean cartoon. Bring back the tall realm cards from the original screens, and make them interactive.
- Built in `pi/ui/hub-x.css` + `hub-x.js`: illustrated tilting realm cards with live facts and shortcuts, a zoom into each realm, a banner on each realm's first page, the robot mascot (tap it for the assistant), chunky press-down buttons, an illustrated idle clock, swipe-from-the-left to go back, tap sounds.
- More apps: Timer, Whiteboard, Habits, Quick note, Focus sounds, Converter, Breathe, Pick for me (next to Idea Lab, Calculator, This week, Connect).
- Art: the four realm scenes were generated in Paper, the mascot and idle backdrop in Higgsfield. They are plain image files in `pi/ui/`, so the Pi needs no connection to show them.

## Round 3: school pages, a still assistant, more apps (Hari, 2026-11-21)

- **School pages.** "I have a Canvas page where assignments are posted, or a doc with the schedule. You should be able to find that and everything related, and fully and independently navigate it." One link in; it reads Canvas, the linked docs and class pages through Chrome on the PC, read-only, on a tap or when School is opened.
- **The assistant.** "Don't make it move, make it look even cooler, like each realm." Still portrait with a realm-coloured ring, and a banner in its sheet.
- **Repos.** On-screen keyboard, Graph, confetti, smooth whiteboard pen.

## Build order
Home → Research → School → Office → Coding → extras. Screenshot each and check before moving on.
