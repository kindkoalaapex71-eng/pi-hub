# Useful GitHub repos for Pi Hub (candidates, 2026-11-20)

Fifty repos that could help Pi Hub. **Every one is "not inspected / not installed"**: these are candidates, not adopted. Nothing was cloned or run.

How they were checked: each repo's existence, star count, license and last-push date were read from the public GitHub API on 2026-11-20 (stars rounded; "pushed" is the last push date GitHub reported). "NOASSERTION" means GitHub could not auto-detect a single license, so read the LICENSE file before using. Not on this list on purpose: repos the project already knows, and amosblomqvist/learnharness (being integrated separately).

Flags: **GPL/AGPL** = copyleft, fine to run as a separate tool, think before bundling into the app. **Archived** = no more updates. Nothing here needs a paid account unless noted.

## 1. Pi kiosk, touch UI and Pi system tooling

| # | Repo | What it is | How Pi Hub would use it | Stars | License | Notes |
|---|---|---|---|---|---|---|
| 1 | [guysoft/FullPageOS](https://github.com/guysoft/FullPageOS) | Pi OS image that boots straight into a full-page browser | Reference for how `pi/install.sh` should boot a Chromium kiosk into `pi/ui/hub.html` | 4.5k | GPL-3.0 | Pushed 2026-11-11. Copy ideas/config, not code |
| 2 | [Igalia/cog](https://github.com/Igalia/cog) | Lightweight WPE WebKit launcher / web-app container | Lighter-than-Chromium way to show the hub UI on a Pi 5 if RAM gets tight | 354 | MIT | Pushed 2026-09-01. Touch/CSS behaviour differs from Chrome; test first |
| 3 | [gpiozero/gpiozero](https://github.com/gpiozero/gpiozero) | Simple Python API for Pi GPIO (buttons, LEDs, sensors) | Physical button / LED for the Pi backend (`pi/`), e.g. a hardware "stop flow" or mute button | 2.1k | BSD-3-Clause | Pushed 2026-11-19. Needs hardware |
| 4 | [tailscale/tailscale](https://github.com/tailscale/tailscale) | Zero-config WireGuard mesh VPN | Pi reaches the PC relay (`hub/`, 127.0.0.1:8794) from school/home without opening ports | 39k | BSD-3-Clause | Pushed 2026-11-21. Client is open source; the free personal plan needs a Tailscale account |

## 2. Local/offline voice (wake word, speech-to-text, text-to-speech)

| # | Repo | What it is | How Pi Hub would use it | Stars | License | Notes |
|---|---|---|---|---|---|---|
| 5 | [dscripka/openWakeWord](https://github.com/dscripka/openWakeWord) | Open-source wake-word detection, light enough for a Pi | "Hey Coco" wake word for the Assistant on Home/Office | 3.0k | Apache-2.0 | Last push 2025-12-30, so slower-moving; custom wake-word training is some work |
| 6 | [ggml-org/whisper.cpp](https://github.com/ggml-org/whisper.cpp) | Whisper speech recognition in C/C++ | Offline dictation for the Assistant box and class-notes capture (School > Notes) | 55k | MIT | Pushed 2026-11-20. Use tiny/base models on a Pi |
| 7 | [SYSTRAN/faster-whisper](https://github.com/SYSTRAN/faster-whisper) | Faster Whisper via CTranslate2 | Higher-accuracy transcription on the PC side for lecture recordings | 27k | MIT | Pushed 2026-11-12. Better on PC than on a Pi |
| 8 | [k2-fsa/sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) | Offline STT, TTS, VAD and more in one ONNX toolkit | One runtime for the whole voice loop on the Pi instead of three projects | 16k | Apache-2.0 | Pushed 2026-11-21. Check its Pi/ARM build notes |
| 9 | [alphacep/vosk-api](https://github.com/alphacep/vosk-api) | Small offline speech recognizer (Pi, Android, Python) | Fallback low-RAM STT for the Pi 4 GB case | 15k | Apache-2.0 | Pushed 2026-10-15. Less accurate than Whisper |
| 10 | [snakers4/silero-vad](https://github.com/snakers4/silero-vad) | Voice activity detector | Know when the user stopped talking so the mic closes itself | 11k | MIT | Pushed 2026-11-20 |
| 11 | [OHF-Voice/piper1-gpl](https://github.com/OHF-Voice/piper1-gpl) | Fast local neural TTS (the maintained Piper) | Read answers aloud in Reading mode (`hub.js`) | 6.3k | GPL-3.0 | Pushed 2026-11-20. GPL: run it as a separate process |
| 12 | [thewh1teagle/kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx) | Kokoro TTS on ONNX runtime | More natural voice than Piper for Coco replies | 2.9k | MIT | Pushed 2026-09-01. Check model-weight license separately |
| 13 | [moonshine-ai/moonshine](https://github.com/moonshine-ai/moonshine) | Very low-latency edge STT, intent recognition, TTS | Streaming voice commands on the Pi ("open School", "start a flow") | 12k | NOASSERTION | Pushed 2026-11-10. Read LICENSE: model licenses may differ by language |

## 3. Local LLM serving and small models

| # | Repo | What it is | How Pi Hub would use it | Stars | License | Notes |
|---|---|---|---|---|---|---|
| 14 | [ggml-org/llama.cpp](https://github.com/ggml-org/llama.cpp) | LLM inference in C/C++ | The engine for the 1.5B/3B on-Pi model the README mentions | 136k | MIT | Pushed 2026-11-21 |
| 15 | [ollama/ollama](https://github.com/ollama/ollama) | Easy local model runner with an HTTP API | PC-side local brain for summaries and "Explain simpler" without a chat tab | 188k | MIT | Pushed 2026-11-21. Easiest path; heavier than raw llama.cpp |
| 16 | [mozilla-ai/llamafile](https://github.com/mozilla-ai/llamafile) | Run an LLM as a single executable file | Zero-install offline fallback for the Pi | 27k | NOASSERTION | Pushed 2026-11-09. Check LICENSE |
| 17 | [BerriAI/litellm](https://github.com/BerriAI/litellm) | One OpenAI-style API in front of 100+ model providers | Single adapter so `pi/flows.py` can mix local and hosted models | 64k | NOASSERTION | Pushed 2026-11-21. Hosted providers need their own paid keys. Check LICENSE |

## 4. Multi-agent orchestration and LLM evaluation (Research flows)

| # | Repo | What it is | How Pi Hub would use it | Stars | License | Notes |
|---|---|---|---|---|---|---|
| 18 | [langchain-ai/langgraph](https://github.com/langchain-ai/langgraph) | Graph/state-machine framework for agents | Pattern reference for "boss to worker", "answer then audit", "chain" in `pi/flows.py` | 45k | MIT | Pushed 2026-11-20. Probably too heavy to adopt; borrow the ideas |
| 19 | [pydantic/pydantic-ai](https://github.com/pydantic/pydantic-ai) | Typed Python agent framework | Validate the structured summary (agree/disagree/unknown/hard words) from a brain | 21k | MIT | Pushed 2026-11-21 |
| 20 | [huggingface/smolagents](https://github.com/huggingface/smolagents) | Small, readable agent library | Readable reference for a tiny boss/worker loop | 30k | Apache-2.0 | Pushed 2026-11-20 |
| 21 | [stanfordnlp/dspy](https://github.com/stanfordnlp/dspy) | Programming (not prompting) LLMs, with prompt optimisation | Tune the flow prompts and the summary prompt against examples | 39k | MIT | Pushed 2026-11-19 |
| 22 | [promptfoo/promptfoo](https://github.com/promptfoo/promptfoo) | Test and compare prompts/models from config files | Regression-test flow prompts and the audit step before changing them | 27.5k | MIT | Pushed 2026-11-21 |
| 23 | [confident-ai/deepeval](https://github.com/confident-ai/deepeval) | LLM evaluation framework with judge-style metrics | Score "answer then audit" results; evidence of flow quality for the science fair | 19.6k | Apache-2.0 | Pushed 2026-11-19. Judge metrics usually call a hosted model |
| 24 | [UKGovernmentBEIS/inspect_ai](https://github.com/UKGovernmentBEIS/inspect_ai) | Rigorous LLM evaluation framework | Reproducible experiments comparing flows (good for a science-fair project) | 3.3k | MIT | Pushed 2026-11-20 |

## 5. Browser / Chrome-extension automation and chat-relay helpers

| # | Repo | What it is | How Pi Hub would use it | Stars | License | Notes |
|---|---|---|---|---|---|---|
| 25 | [ai-shifu/ChatALL](https://github.com/ai-shifu/ChatALL) | Desktop app that sends one prompt to many chatbots at once | Study how it drives each chat site; compare with `extension/` selectors | 16.5k | Apache-2.0 | **Archived**, last push 2026-10-25. Idea source only; site selectors will be stale |
| 26 | [wxt-dev/wxt](https://github.com/wxt-dev/wxt) | Modern web-extension framework (MV3) | Only if `extension/` outgrows plain JS (hot reload, typed messaging) | 10.8k | MIT | Pushed 2026-11-20. Adds a build step, which conflicts with the no-build style |
| 27 | [mozilla/readability](https://github.com/mozilla/readability) | The Firefox Reader View article extractor | Clean text from a page for Research summaries / School notes | 11.6k | Apache-2.0 | Pushed 2026-08-04 |
| 28 | [mixmark-io/turndown](https://github.com/mixmark-io/turndown) | HTML to Markdown converter | Turn a chat reply's HTML into Markdown in the extension before relaying | 11.5k | MIT | Pushed 2026-11-04 |
| 29 | [browser-use/browser-use](https://github.com/browser-use/browser-use) | Python library letting an AI drive a browser | Idea source for Coding/Research; **careful**: automating chat sites may break their terms of service | 122k | MIT | Pushed 2026-11-21. Has a paid cloud side; the library itself is local |

## 6. Knowledge, notes and memory

| # | Repo | What it is | How Pi Hub would use it | Stars | License | Notes |
|---|---|---|---|---|---|---|
| 30 | [chroma-core/chroma](https://github.com/chroma-core/chroma) | Embeddable vector database | Research > Memory semantic search across answers and notes | 29.7k | Apache-2.0 | Pushed 2026-11-20 |
| 31 | [asg017/sqlite-vec](https://github.com/asg017/sqlite-vec) | Vector search inside SQLite | Lightest option for `pi/` search over notes if Pi data is already SQLite | 8.3k | Apache-2.0 | Pushed 2026-05-18 (slower). Small enough for a Pi |
| 32 | [mem0ai/mem0](https://github.com/mem0ai/mem0) | Memory layer for AI assistants | Pattern for what Coco remembers between sessions (Research > Memory) | 69k | Apache-2.0 | Pushed 2026-11-18. Likely overkill; read for design ideas |
| 33 | [docling-project/docling](https://github.com/docling-project/docling) | Converts PDFs/DOCX/slides to clean Markdown/JSON | Ingest class handouts and papers for School > Notes and Study | 71k | MIT | Pushed 2026-11-20. Heavy models; run on the PC, not the Pi |

## 7. Study tools (spaced repetition, math, citations)

| # | Repo | What it is | How Pi Hub would use it | Stars | License | Notes |
|---|---|---|---|---|---|---|
| 34 | [open-spaced-repetition/py-fsrs](https://github.com/open-spaced-repetition/py-fsrs) | Python implementation of the FSRS scheduling algorithm | Scheduling engine for School > Study flashcards (`pi/planner.py`) | 532 | MIT | Pushed 2026-11-13 |
| 35 | [st3v3nmw/obsidian-spaced-repetition](https://github.com/st3v3nmw/obsidian-spaced-repetition) | Flashcards and note review inside Obsidian | Pattern for turning vault notes into cards (card syntax) | 2.6k | MIT | Pushed 2026-11-16 |
| 36 | [KaTeX/KaTeX](https://github.com/KaTeX/KaTeX) | Fast math typesetting for the web | Render LaTeX in answers and notes in `pi/ui/` without a build step | 20.5k | MIT | Pushed 2026-11-21 |
| 37 | [josdejong/mathjs](https://github.com/josdejong/mathjs) | Math library with expression parser, units, matrices | Upgrade the calculator dock app (units, fractions, functions) | 15k | Apache-2.0 | Pushed 2026-11-20 |
| 38 | [citation-js/citation-js](https://github.com/citation-js/citation-js) | Parse DOIs/BibTeX and format citations (CSL) | "Cite this" for science-fair and class sources in Research > Notebook | 214 | MIT | Pushed 2026-11-02. Small project |

## 8. Calendar, task, deadline planners and school LMS

| # | Repo | What it is | How Pi Hub would use it | Stars | License | Notes |
|---|---|---|---|---|---|---|
| 39 | [ucfopen/canvasapi](https://github.com/ucfopen/canvasapi) | Python wrapper for the Canvas LMS API | Pull assignments and due dates into School > Due | 681 | MIT | Pushed 2026-04-16. Needs a Canvas API token; the school may restrict that |
| 40 | [googleworkspace/python-samples](https://github.com/googleworkspace/python-samples) | Official Google Workspace Python samples (Classroom, Calendar) | Starting code for Classroom coursework and Calendar sync | 1.4k | Apache-2.0 | Pushed 2026-10-27. Needs Google OAuth setup; school accounts may block third-party apps |
| 41 | [PyCalendar/icalendar](https://github.com/PyCalendar/icalendar) | iCalendar (.ics) parser and writer | Import a school calendar feed; export deadlines (`pi/planner.py`) | 1.2k | BSD-2-Clause | Pushed 2026-11-20. Repo moved from collective/icalendar |
| 42 | [fullcalendar/fullcalendar](https://github.com/fullcalendar/fullcalendar) | JavaScript event calendar, drag and drop | Week/month view for the Due and Today pages | 20.8k | MIT | Pushed 2026-11-12. Some premium plugins are paid; core is free. Check it fits 1280x720 touch |

## 9. Coding-agent UIs, dashboards and git tooling

| # | Repo | What it is | How Pi Hub would use it | Stars | License | Notes |
|---|---|---|---|---|---|---|
| 43 | [siteboon/claudecodeui](https://github.com/siteboon/claudecodeui) | Web/mobile UI for Claude Code, Codex and others | Closest prior art for the Coding realm's Agent page (`hub/coding.py`) | 14.7k | AGPL-3.0 | Pushed 2026-11-19. AGPL: read for ideas, do not copy code |
| 44 | [rtfpessoa/diff2html](https://github.com/rtfpessoa/diff2html) | Renders git diffs as HTML | Nicer Changes page in the Coding realm | 3.4k | MIT | Pushed 2026-05-08 |
| 45 | [tsl0922/ttyd](https://github.com/tsl0922/ttyd) | Share a terminal over the web | Live view of a running agent/command from the Pi | 12.7k | MIT | Pushed 2026-08-12. Security risk if exposed; keep it on localhost/Tailscale |
| 46 | [jesseduffield/lazygit](https://github.com/jesseduffield/lazygit) | Terminal UI for git | Reference for which git actions deserve big touch buttons | 84k | MIT | Pushed 2026-11-18. Idea source more than a dependency |

## 10. Small web UI libraries (no build step)

| # | Repo | What it is | How Pi Hub would use it | Stars | License | Notes |
|---|---|---|---|---|---|---|
| 47 | [alpinejs/alpine](https://github.com/alpinejs/alpine) | Tiny reactive behaviour layer written in your HTML | Replace hand-rolled DOM updates in `hub.js` / `hub-realms.js` | 32k | MIT | Pushed 2026-11-04. One script tag |
| 48 | [bigskysoftware/htmx](https://github.com/bigskysoftware/htmx) | HTML-over-the-wire with attributes, no build | Let the Python backend return HTML fragments for realm pages | 49.6k | NOASSERTION | Pushed 2026-11-20. Check LICENSE (GitHub shows no SPDX) |

## 11. Home-dashboard projects (for ideas)

| # | Repo | What it is | How Pi Hub would use it | Stars | License | Notes |
|---|---|---|---|---|---|---|
| 49 | [MagicMirrorOrg/MagicMirror](https://github.com/MagicMirrorOrg/MagicMirror) | Modular smart-mirror platform with many modules | Idle-clock and Home widget ideas (weather, calendar, countdowns) | 24k | MIT | Pushed 2026-11-18 |
| 50 | [glanceapp/glance](https://github.com/glanceapp/glance) | Self-hosted dashboard for feeds and widgets | Layout ideas for Home's "needs you now" | 38k | AGPL-3.0 | Pushed 2026-11-07. AGPL: look, do not copy |

## Top 10 to try first

1. **ggml-org/whisper.cpp (#6)**: offline speech-to-text is the biggest missing Pi capability and runs on a Pi 5.
2. **dscripka/openWakeWord (#5)**: gives the Assistant a hands-free "Hey Coco" trigger.
3. **OHF-Voice/piper1-gpl (#11)**: fast local read-aloud for Reading mode (run as a separate process because of GPL).
4. **ggml-org/llama.cpp (#14)**: the proper engine for the on-Pi 1.5B/3B model.
5. **tailscale/tailscale (#4)**: removes the hardest networking problem between the Pi and the PC relay.
6. **open-spaced-repetition/py-fsrs (#34)**: a small, drop-in scheduler for School > Study.
7. **KaTeX/KaTeX (#36)**: math rendering with no build step, an immediate win for School answers.
8. **promptfoo/promptfoo (#22)**: test flow prompts before changing them, and produce data for the science fair.
9. **rtfpessoa/diff2html (#44)**: quick upgrade to the Coding > Changes page.
10. **docling-project/docling (#33)**: turns PDFs and handouts into clean text for Notes and Study.

## Dropped or swapped during verification

- picocss/pico: exists but **archived**, so not listed.
- sunner/ChatALL and collective/icalendar had moved; the new locations (ai-shifu/ChatALL, PyCalendar/icalendar) were checked and are the ones listed.
- Verified but left out to keep exactly 50 (lower fit): microsoft/BitNet, Aider-AI/aider, gethomepage/homepage, GothenburgBitFactory/taskwarrior.
- No candidate was dropped for being unverifiable.

## Adopted so far (2026-11-20)

- #34 py-fsrs: spaced review of flashcards in School > Study.
- #36 KaTeX: maths in answers, notes and cards.
- #44 diff2html: the diff view in Coding > Changes.
- Already in use before this list: #14 llama.cpp, #4 Tailscale.
- Looked at and left for later: the voice stack (#5 to #13) needs a mic and speaker on the real Pi to test; #37 mathjs and #42 fullcalendar are large for what they'd add; #47 Alpine.js would mean rewriting the screen.
