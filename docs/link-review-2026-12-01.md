# Link review, 2026-12-01 (Hari's open tabs, about 70 links)

Checked against every project: Pi Hub, the Office, Coco (voice, face, CocoClicky), the Kinect/XR idea, the science
projects (RespSense, ECG/HRV), TARS, the traffic bot and the whiteboard tutor. Every page was fetched on 2026-12-01;
nothing was installed. Verdicts: **USE** (install or run it), **IDEA** (copy the idea, not the code), **WATCH**,
**SKIP**. Star counts and speed claims are the projects' own and were not checked.

Not readable: the two private chat links (chatgpt.com/c/..., claude.ai/chat/...) and the two Claude artifacts
("Chamber Directory Links", "Claude Code Repo Pack"). They need Hari's login. No Kinect project folder was found on
this PC, so Kinect fit is judged as "Xbox Kinect depth camera, body tracking".

## Do these first (best payoff for the effort)

| # | What | Where it lands | First step |
|---|---|---|---|
| 1 | **LearnHarness** inside Pi Hub | all four realms | in progress, see the README |
| 2 | **openset-llm** (MIT): a 27B model on CPU only, 8 GB RAM, OpenAI-style server | Pi Hub brains: free fallback for the tutor and night jobs | install in WSL2 on the PC, point one brain at it, time it |
| 3 | **claude-code-setup** (Anthropic): scans a repo and recommends hooks, skills, MCP servers; writes nothing | Claude Code setup for detceti, pi-hub, traffic bot | run once per repo, read, uninstall |
| 4 | **Modern Web Guidance** (Google, Apache-2.0): current web-platform guides plus `legacy-scan` | Pi Hub `hub.js`/`hub.css`, Office pages (plain platform features, fits no-build) | set `DISABLE_TELEMETRY=1`, run `legacy-scan` |
| 5 | **mcp-gsc** (MIT), read-only | nonprofit site: which Apex/Cary searches find us, which pages aren't indexed | verify the site in Search Console first; skip its Docker mode (no login) |
| 6 | **SlopMonster** scorer only (`tools/deslop.py`, MIT, stdlib Python) | Office: score outreach drafts before Hari reads them (only 1 of 198 drafts was usable) | run on 5 drafts; skip its "cleanse" step |
| 7 | **diagram-design** (MIT): one self-contained HTML+SVG diagram per request | science fair posters, nonprofit explainers | make one RespSense diagram |
| 8 | **Plannotator** (Apache-2.0): mark up an agent's plan in the browser, send notes back | Claude Code plan review; its "Inbox" idea fits Office approvals | install via `/plugin`, set `PLANNOTATOR_SHARE=disabled` |
| 9 | **healthchecks.io / UptimeRobot** (free tiers, from free-for-dev) | a ping when a Pi Hub night job or Office schedule stops running | add one heartbeat to night jobs |
| 10 | **chrome-devtools-mcp** new skills (already installed) | Pi kiosk speed: LCP, memory leaks, accessibility | update, profile the hub page |

## Ideas worth copying

| Idea | From | Lands in |
|---|---|---|
| Confidence score on each lesson, prune weak ones | ECC `continuous-learning-v2` | Coco's nightly dream (`coco-lessons.md`) |
| Log corrections and repeated workflows, propose skill updates with evidence, wait for approval | one-skill-to-rule-them-all | Coco skill lifecycle (DISCOVERED to CANDIDATE) |
| Retain / recall / reflect; merge observations before writing a lesson | Hindsight | dream job |
| Index, then timeline, then details when searching memory | claude-mem | vault search |
| Name the first, most average idea, then move away from it for a stated reason | antialgorithm | Idea Lab; flyers and names (never grant facts) |
| Face pictures in folders keyed by state (listening, thinking, speaking), all-local voice chain | be-more-agent | Coco's face, Pi talk button |
| Typed event stream: tokens, tool calls, "waiting for a human" | AG-UI | Coco face/voice state, Office approvals |
| Fallback chains with cooldowns, per-key requests-per-minute counters | OmniRoute, FreeLLMAPI | Pi Hub `brains.py` / spare quota, with his own keys |
| Mastery gates, retrieval scoring, Anki export | DeepTutor | School: Lessons and FSRS cards |
| To-dos and a day timeline pulled out of conversations | Bee | Office: from chat summaries he already has |
| Pomodoro and nudge reminders on a small screen; "quiet mode" | Tabbie, Taby | Pi Hub Timer and idle screen |
| Pinch and grab hand gestures | CardboardXR | Kinect/XR gesture reference |
| Content calendar with an approval state per post | Postiz | Office (drafts only; posting needs his OK each time) |
| Brief, build, then check in a headless browser | Claude-Code-Game-Studios | whiteboard tutor, science fair demos |
| One requirement question at a time (`interview-me`), `/a11y`, `/webperf` | addyosmani/agent-skills | single skills only; the full set clashes with superpowers |

## Every link

### Hardware, XR, wearables, local models
| Link | What it is | Verdict |
|---|---|---|
| TRIIIS-LABS/firmware-taby, heytaby.com | ESP32-S3 desk companion firmware (Apache-2.0); the desktop app is closed | IDEA |
| lloyd-december/tabbie | DIY ESP32 desk robot with to-dos and Pomodoro; licence not found | IDEA |
| brenpoly/CardboardXR | Unity phone VR: 6DoF, passthrough, hand tracking (Apache-2.0) | USE the Android APK on an ARCore phone, else IDEA |
| MakerWorld mobile VR viewer | printable phone viewer, CC BY-NC-SA, sized for iPhone 15 Pro / Pixel 9 Pro | USE if he can print |
| brenpoly/be-more-agent | offline Pi voice agent: wake word, whisper.cpp, Ollama, Piper (MIT) | IDEA; needs Pi 5 or Pi 4 4 GB; don't ship the BMO voice |
| Brilliant Labs (site, GitHub, docs) | SDK and firmware for Frame/Halo AR glasses | WATCH; needs the glasses |
| bee.computer, "Bee Frontier" | wearable that records conversations ($52.49, subscription) | SKIP the device (records other people), IDEA |
| peetzweg/opendisplay | second display for a Mac | SKIP, Mac only |
| Niko1221/Strata | one-click local model runner with OpenAI/Anthropic-style API (MIT) | USE only if the PC has RTX 20+/RX 6000+/Arc; check the GPU first |
| ISTA-DASLab Qwen3.8-Flash-Next GGUF | 125B model, 66-84 GB | SKIP, too big |
| thinkingmachines/Inkling-2-Mini | 26B multimodal model, about 20 GB, wants 32 GB | WATCH |
| SamsungLabs/LittleBit + the YouTube short | research code for 0.1-1 bit weights (CC BY-NC); no ready model to run | SKIP |
| "Ollama isn't the fastest..." (YouTube) | promotes Strata; the 3x speed claim is the creator's | no action |
| opensetlabs/openset-llm | CPU-only server for a 27B ternary model (MIT), x86 Linux/WSL2 | **USE (test)** |
| p-e-w/heretic | strips refusals from models; archived 2026-11-28, AGPL | SKIP; unsafe behind Coco or the Office |

### Agent harness, skills, memory
| Link | What it is | Verdict |
|---|---|---|
| affaan-m/ECC | 72 agents, 328 skills, hooks (MIT) | IDEA; don't install, overlaps superpowers |
| backnotprop/plannotator | plan and code review surface for agents | **USE (try)** |
| anthropics/skills | official skills and template | reference; already have these |
| claude-plugins-official/claude-code-setup | read-only automation recommender | **USE once** |
| rebelytics/one-skill-to-rule-them-all | meta-skill that proposes skill updates (CC-BY-4.0) | IDEA or trial |
| thedotmack/claude-mem | observer agent + SQLite/Chroma memory, Bun daemon, analytics on by default | SKIP; duplicates vault and dream, costs tokens |
| headroomlabs-ai/headroom | compresses tool output before the model (Apache-2.0) | WATCH; try the library on Pi Hub/Office calls, not the Claude Code proxy |
| addyosmani/agent-skills | 26 engineering skills (MIT) | IDEA; two or three singles |
| snap-stanford/memorilla | research memory tokens; needs an H100 | SKIP |
| vectorize-io/hindsight (now hindsightai) | memory server, Docker + Postgres (MIT) | IDEA; too heavy next to the vault |
| juliusbrussee/caveman | terse-answer skill; v5 adds a proxy with telemetry | WATCH; plain skill only, about 8% saving |
| HKUDS/CLI-Anything | agent CLIs for desktop apps (Obsidian, Zotero, Blender, FreeCAD) | WATCH; audit one before installing |
| Donchitos/Claude-Code-Game-Studios | game studio template | SKIP, IDEA |
| msitarzewski/agency-agents | persona files | SKIP; the roster is stricter |
| the-agency-ai/the-agency | multi-agent framework, no licence, `curl \| bash` install | SKIP |
| ComposioHQ/trustclaw | cloud assistant on Vercel, accounts go through Composio | SKIP; clashes with outreach rules |
| davidondrej/superbot | Rust bot daemon on a VPS, approvals "soon" | WATCH |
| mvanhorn/last30days-skill | researches a topic across Reddit, HN, GitHub (MIT) | USE (trial) for Research and Idea Lab; keep the logged-in Reddit option off |
| mankidev/antialgorithm | steers away from the average first pick (MIT) | IDEA |
| nshkrdotcom/anti_agents | Elixir prototype, stale | SKIP |

### UI, design, video, computer use
| Link | What it is | Verdict |
|---|---|---|
| GoogleChrome/modern-web-guidance | web guides for agents | **USE** |
| meta/astryx | React 19 design system | SKIP, React only |
| vercel-labs/ui, ui-sdk.dev | behaviour library with a Web Components adapter (beta) | WATCH; no-build use unconfirmed |
| ag-ui-protocol/ag-ui | agent-to-frontend event protocol (MIT) | IDEA |
| xiiiabu/motionsites.ai | 65 landing-page prompts, no licence | SKIP, layout ideas only |
| cathrynlavery/diagram-design | HTML+SVG diagram skill (MIT) | **USE** |
| pbakaus/impeccable (installed) | unused parts: `detect` (62-rule check), `document` (writes DESIGN.md), `live` | USE `detect` and `document` on the Office |
| zionbuilder/animatejs | tiny scroll-reveal script, 1 star, no licence | SKIP; 20 lines of IntersectionObserver does it |
| bklit/bklit-ui | React charts | SKIP for Pi Hub |
| kokonut-labs/kokonutui | React/Tailwind components | IDEA (Status Island, Hold Button, Synced Transcript) |
| motion.dev | animation library; mini `animate` is 3 kB | WATCH; check licence and Pi speed |
| ItsssssJack/power-design | slide/website design rules skill (MIT) | IDEA; rules as a checklist |
| ItsssssJack/SlopMonster | AI-writing scorer | **USE the scorer** |
| lemomo-ai/lemo-opuscar | 99 film styles built in code; 30-60 min and many tokens per film | WATCH |
| cardboard.ai | paid AI video editor, local app is Mac only | SKIP |
| bradautomates/claude-video | `/watch`: frames + transcript from a video (MIT) | USE for kiosk bug recordings; Gemini mode uploads footage to Google |
| dream-num/univer, univer.ai | spreadsheet/doc SDK, React + bundler; site sells from $99/mo | WATCH the repo, SKIP the site |
| ChromeDevTools/chrome-devtools-mcp (installed) | new LCP, memory, accessibility skills | USE |
| vercel-labs/agent-desktop | agent control of desktop apps by accessibility tree (Apache-2.0) | WATCH; possible Windows backend for CocoClicky, needs strict approvals |

### Free tiers, gateways, SEO, social, learning
| Link | What it is | Verdict |
|---|---|---|
| ripienaar/free-for-dev | list of free tiers. Picks: Cloudflare Pages + DNS, Tailscale, healthchecks.io, UptimeRobot, cron-job.org, Tally, GoatCounter, Mail-tester | USE as a bookmark |
| ChrisCompton/omniroute | LLM gateway; advertises fingerprint spoofing and account rotation, stale since April | IDEA only; risks provider bans |
| open-free-llm-api/awesome-freellm-apis | directory. No-card free tiers: Gemini, Groq, Mistral, Cohere, Cloudflare Workers AI | reference; School/Research content only |
| tashfeenahmed/freellmapi | local router pooling free tiers; "personal experimentation only" | IDEA; no Office data or keys |
| apinex.bond | resells model access "10x cheaper"; no named operator, terms and privacy pages 404 | **SKIP; don't pay it or send it anything** |
| AminForou/mcp-gsc | Search Console MCP (MIT) | **USE read-only** |
| saurabhsharma2u/search-console-mcp | same plus Bing/GA4, has write tools | WATCH |
| gitroomhq/postiz-app | social scheduler (AGPL); self-host needs Postgres, Redis, Temporal | WATCH, IDEA |
| browserbase.com | hosted browsers; free tier is 1 browser hour | SKIP; TinyFish covers it |
| HKUDS/DeepTutor | AI tutoring workspace (Apache-2.0) | IDEA; try on the PC for SAT/calculus |
| storytold (GitHub org) | "Craft" suite of open creative apps in Rust (PdfCraft, DeckCraft...); maturity unchecked | WATCH |
| amosblomqvist/learnharness | the AI tutor | **USE**, being built in |
| Jack Roberts list | Firecrawl (SKIP, TinyFish covers it), Higgsfield (already connected), Glaido (SKIP, Win+H is free), "Agentic OS" (SKIP, a paid course; Coco already is this) | - |

## Warnings

- **Free LLM routers and resellers** (freellmapi, OmniRoute, APInex): never send Office, student or Coco data
  through them. Free tiers may train on prompts. Use each provider's own key, for School and Research content.
- **Telemetry on by default**: Modern Web Guidance, chrome-devtools-mcp, Caveman CLI, claude-mem. Turn it off.
- **Anything that posts** (Postiz, the write tools in search-console-mcp) stays in draft until Hari approves.
- **Needs founder approval before install** under `detceti/CLAUDE.md`: any new outside service for the Office
  (mcp-gsc, healthchecks.io, new LLM providers).
