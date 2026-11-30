# GitHub feature scan, 2026-11-25

Goal: find features in real GitHub repos that Pi Hub, CocoClicky and the Kind Koalas office do not have yet, and rank them into a build list. Nothing was built. Repos already reviewed in earlier docs (useful-repos, batch A/B, app-ideas-50, the 2026-11-21 handoff section 5) were skipped.

Method: GitHub search via TinyFish, then repo metadata from `api.github.com/repos/...` (stars, license, `pushed_at`) and README fetches. "Last activity" is the `pushed_at` date where the API answered; otherwise "not shown" (README pages did not show commit dates). Stars are approximate, as of the fetch. I did not read source code, only READMEs, so every spec below is an idea to re-implement, not a verified algorithm.

License rule: AGPL, GPL, CC-BY-NC, Polyform-NC, FSL = idea only, copy no code.

## (a) Repos checked

| Repo | License | Stars | Last push | Verdict |
|---|---|---|---|---|
| [karpathy/llm-council](https://github.com/karpathy/llm-council) | none listed | ~25.8k | 2025-11-22 | Idea: 3 stages (first opinions, anonymous peer ranking, chairman). We have "chain"/"debate"; the anonymized ranking stage is the gap. Author says unmaintained. USE IDEA |
| [arvindand/llm-deliberate](https://github.com/arvindand/llm-deliberate) | MIT | ~5 | not shown | 8 vote aggregators, agreement matrix, diversity score, explicit "unresolved". USE IDEA (MIT, could port) |
| [Solvely-Colin/Quorum](https://github.com/Solvely-Colin/Quorum) | MIT | ~13 | not shown | 7-phase deliberation, minority report, hash-chained audit ledger, YAML guardrails, pause/inject. USE IDEA |
| [msitarzewski/duh](https://github.com/msitarzewski/duh) | AGPL-3.0 | ~78 | not shown | Forced-disagreement challenge, sycophancy flag, preserved dissent, Jaccard convergence stop. IDEA ONLY |
| [trekhleb/yesbrainer](https://github.com/trekhleb/yesbrainer) | AGPL-3.0 | ~38 | not shown | Trial (anonymous vote + judge) and Consensus (mediator, round cap, "what changed" view). IDEA ONLY |
| [Wholeheartednesssierra488/llmcouncil](https://github.com/Wholeheartednesssierra488/llmcouncil) | not checked | n/a | n/a | Seen in search only (MCP voting/debate). Skipped |
| [aiedwardyi/quorum](https://github.com/aiedwardyi/quorum) | not checked | n/a | n/a | Seen in search only (4 AIs, vote split, strongest objection). Skipped, "vote split + strongest objection" output noted |
| [niveshdandyan/llm-council](https://github.com/niveshdandyan/llm-council) | not checked | n/a | n/a | Seen in search only. Skipped |
| [togethercomputer/MoA](https://github.com/togethercomputer/MoA) | Apache-2.0 | ~3.0k | 2025-01-07 | Layered proposers then aggregator. Our "everyone" + "boss" already approximates it; stale. SKIP |
| [TED-H-com/multi-ai-chat](https://github.com/TED-H-com/multi-ai-chat) | MIT | ~26 | not shown | Chrome side panel relaying signed-in chat tabs, modes Debate/Consult/Roundtable; Retry/Skip/Cancel on failure; request IDs isolate late replies; no auto-repeat of uncertain sends. Closest match to our relay. USE IDEA (MIT) |
| [Manho/Panelize](https://github.com/Manho/Panelize) | MIT | ~79 | not shown | Side-by-side panels, prompt library with `{topic}` variables, per-origin permissions for custom sites. Prompt variables = IDEA |
| [cccnam5158/sync-multi-chat](https://github.com/cccnam5158/sync-multi-chat) | Polyform Noncommercial | ~18 | not shown | Anonymous aliases for cross-check, session save/restore, prompt builder. UA spoofing (ToS risk). IDEA ONLY, avoid the spoofing |
| [askchorus/chorus](https://github.com/askchorus/chorus), [jackyr/simple-chat-hub-extension](https://github.com/jackyr/simple-chat-hub-extension), [codeAshu/1context](https://github.com/codeAshu/1context), [Ellebam/heechocha](https://github.com/Ellebam/heechocha) | not checked | n/a | n/a | Seen in search only; same category as above. Skipped |
| [smtg-ai/claude-squad](https://github.com/smtg-ai/claude-squad) | AGPL-3.0 | ~8.8k | 2026-11-13 | tmux + worktree per task, pause/resume, review before apply. We have most of this. IDEA ONLY (pause/resume) |
| [BloopAI/vibe-kanban](https://github.com/BloopAI/vibe-kanban) | Apache-2.0 | ~28.8k | 2026-11-15 | Inline diff comments sent back to agent, preview with devtools/device emulation. Repo says it is sunsetting. USE IDEA, do not depend on it |
| [stravu/crystal](https://github.com/stravu/crystal) | MIT | ~3.1k | 2026-02-26 | Now Nimbalyst; parallel worktree sessions. Nothing new beyond Factory. SKIP |
| [cline/kanban](https://github.com/cline/kanban) | Apache-2.0 | ~1k | not shown | Card links (finishing a card auto-starts linked cards), per-card checkpoint diff, line comments back to agent, latest tool call on card. Bypasses permissions via hooks (risk). USE IDEA |
| [ShreyPaharia/octomux](https://github.com/ShreyPaharia/octomux) | MIT | ~26 | not shown | One permission inbox, loop-until-verify-command-passes, cron tasks, agent-drafted review walkthrough with human-gated batched review, rejected comments remembered. Plugins have full process.env (risk). USE IDEA |
| [kazuya83/worktree-kanban](https://github.com/kazuya83/worktree-kanban) | FSL-1.1-ALv2 | ~3 | not shown | Pipelines chaining agents with branches/loops (implement with Codex, review with Claude), competition mode, Slack approval buttons, remote phone access. Source-available, IDEA ONLY |
| [JSCOP/atc-kanban](https://github.com/JSCOP/atc-kanban) | MIT | ~1 | not shown | Task locks with TTL, dead-agent PID polling releases locks, merge-conflict check blocks completion, dependency DAG with cycle check. USE IDEA |
| [dagger/container-use](https://github.com/dagger/container-use) | Apache-2.0 | ~4.1k | not shown | Container per agent on its own branch, full command log, drop into agent terminal. Heavy (Docker), early. IDEA only for the action log |
| [OrchestratorInc/agent-orchestrator](https://github.com/composiohq/agent-orchestrator) | Apache-2.0 | ~15.1k | 2026-11-25 | Planner spawns workers; CI failures, review comments and merge conflicts routed back to the owning worker; reviewer agent before human; phone push alerts. USE IDEA |
| [github/spec-kit](https://github.com/github/spec-kit) | MIT | ~151k | 2026-11-25 | constitution, specify, plan, tasks, implement, converge loop; bug-fix verdicts (verified/partial/failed); idea assessment go/clarify/kill. USE IDEA |
| [eyaltoledano/claude-task-master](https://github.com/eyaltoledano/claude-task-master) | Other (NOASSERTION) | ~28.3k | 2026-04-28 | Task breakdown from a PRD; not read in depth, license unclear. SKIP |
| [Dicklesworthstone/claude_code_agent_farm](https://github.com/Dicklesworthstone/claude_code_agent_farm) | Other (NOASSERTION) | ~925 | 2026-09-21 | Lock-based coordination, tmux monitoring of 20+ agents. Overlaps atc-kanban. SKIP |
| [SWE-agent/SWE-agent](https://github.com/SWE-agent/SWE-agent) | MIT | ~20.8k | 2026-11-16 | Constrained agent-computer interface, trajectory logs; superseded by mini-SWE-agent. IDEA (trajectory viewer) |
| [Aider-AI/aider](https://github.com/Aider-AI/aider) | Apache-2.0 | ~50k | 2026-05-22 | Pair-programming CLI; checked metadata only. SKIP |
| [All-Hands-AI/OpenHands](https://github.com/All-Hands-AI/OpenHands), [devflowinc/uzi](https://github.com/devflowinc/uzi), [TabbyML/tabby](https://github.com/TabbyML/tabby) | n/a | n/a | n/a | API returned empty; not evaluated |
| [bytedance/UI-TARS-desktop](https://github.com/bytedance/UI-TARS-desktop) | Apache-2.0 | ~39.6k | 2026-10-09 | Archived. SKIP |
| [microsoft/OmniParser](https://github.com/microsoft/OmniParser) | CC-BY-4.0 code/README; v3 icon weights MIT, older detectors AGPL | ~25.6k | 2026-07-20 | Numbered set-of-marks screen parsing. Heavy GPU models; keep as an optional fallback idea |
| [OthersideAI/self-operating-computer](https://github.com/OthersideAI/self-operating-computer) | MIT | ~10.3k | 2026-10-19 | OCR click-by-text hash map, voice objective. We have voice already. SKIP (small idea: OCR text-click fallback) |
| [Jeomon/Windows-Use](https://github.com/CursorTouch/Windows-Use) | MIT | ~549 | 2026-11-24 | UI Automation tree control without vision; event stream THOUGHT/TOOL_CALL/TOOL_RESULT; max consecutive failures abort. No sandbox (risk). USE IDEA |
| [trycua/cua](https://github.com/trycua/cua) | MIT SDK/Driver/Bench; FSL Spaces; AGPL cua-som and cua-perception | ~32.7k | 2026-11-21 | Background control without stealing focus, Cua Bench tasks with evaluator rewards and trajectory export, human step-in/hand-back, credential approval vault. IDEA only, mixed licenses |
| [simular-ai/Agent-S](https://github.com/simular-ai/Agent-S), [OpenInterpreter/open-interpreter](https://github.com/OpenInterpreter/open-interpreter) | n/a | n/a | n/a | API returned empty; not evaluated |
| [chuk-development/computer-use-atspi](https://github.com/chuk-development/computer-use-atspi) | not shown | ~0 | not shown | Grounding router: app API/CDP first, then accessibility tree, screenshot last. Linux only, 3 commits. IDEA (router order) |
| [deucebucket/cerebellum-cua](https://github.com/deucebucket/cerebellum-cua) | MIT | ~1 | not shown | UIA tree as token-bounded snapshots with epoch diffs, verify-after-action. Tiny project, IDEA only |
| [stanford-oval/storm](https://github.com/stanford-oval/storm) | MIT | ~31.9k | 2025-09-30 | Perspective-guided questions, simulated writer/expert chat, outline-then-write, Co-STORM moderator and human injection. USE IDEA |
| [assafelovic/gpt-researcher](https://github.com/assafelovic/gpt-researcher) | Apache-2.0 | ~30.9k | 2026-11-23 | Sub-question planner, passage usefulness filter, recursive depth/breadth, local doc research. USE IDEA |
| [dzhng/deep-research](https://github.com/dzhng/deep-research) | MIT | ~19.9k | not shown | Minimal recursive loop carrying "learnings" and "next directions" between rounds. USE IDEA |
| [ItzCrazyKns/Perplexica](https://github.com/ItzCrazyKns/Perplexica) (now Vane) | MIT | ~37.2k | 2026-09-01 | Answering engine; metadata only. SKIP |
| [langchain-ai/open_deep_research](https://github.com/langchain-ai/open_deep_research) | MIT | ~12.7k | 2026-08-10 | Archived. SKIP |
| [imbad0202/academic-research-skills](https://github.com/imbad0202/academic-research-skills) | CC-BY-NC 4.0 | ~57.3k | not shown | Claim-to-source audit, integrity gates, reviewer concession threshold, human confirm per stage. IDEA ONLY (NC license, no code) |
| [florianlanx/tabpilot](https://github.com/florianlanx/tabpilot) | MIT | ~4 | not shown | 155 domain rules first, AI only for unclassified tabs; spotlight search over open and recently closed tabs. USE IDEA |
| [karpovantonme/tabzen](https://github.com/karpovantonme/tabzen) | MIT | ~1 | not shown | Spaces/sessions, sleep idle tabs, lock tabs, duplicate merge, no network. USE IDEA |
| [ivan-unstuck/chrome-tab-groups](https://github.com/ivan-unstuck/chrome-tab-groups), [Nixxx19/TabGrid](https://github.com/Nixxx19/TabGrid), [elminson/tab-organizer](https://github.com/elminson/tab-organizer), [twisterdotcom/smart-tab-organiser](https://github.com/twisterdotcom/smart-tab-organiser), [krashnakant/group-tabs](https://github.com/krashnakant/group-tabs) | not checked | n/a | n/a | Seen in search only; same rules-plus-AI pattern as TabPilot |
| [helixnow/deep-student](https://github.com/helixnow/deep-student) | AGPL-3.0-or-later | ~326 | not shown | Mind map "recite" mode turns missed nodes into flashcards; citations to PDF page; Ask/Plan/Craft modes; per-turn diff and revert. IDEA ONLY |
| [luumlabs/aula](https://github.com/luumlabs/aula) | AGPL-3.0-only | ~26 | not shown | Mistake notebook resurfacing at 1/3/7/16/35 days, deterministic rubric grading, mock exams with topic report, viewable/editable AI memory, read-only LMS access. IDEA ONLY |
| [kalainilavan314/voice-study-assistant-edge-ai](https://github.com/kalainilavan314/voice-study-assistant-edge-ai) | not checked | n/a | n/a | Pi study assistant with wake word and RAG over own notes; we already have the parts. Seen in search only |

Total checked: about 55 repos seen; 31 with metadata or README read; the rest "seen in search only" and not scored.

## (b) Ranked build list

Ranking = value to Hari's daily use, divided by effort and risk, favouring things we can re-implement natively without installing anything heavy.

### 1. Anonymous peer-ranking stage plus a chairman, as a new council flow (Pi Hub research)
Source: karpathy/llm-council (idea), yesbrainer and sync-multi-chat (anonymous aliasing, idea only).
Spec: new flow "Council". Stage 1, every teammate answers independently. Stage 2, each teammate receives all answers relabelled A/B/C (labels reshuffled per reader, own answer hidden or flagged) and returns a ranking plus one-line reason. Stage 3, a chairman (the boss seat) writes the synthesis and sees the rank table. Show a leaderboard and an agreement/disagreement view. Works with web-tab teammates and CLIs since it only needs three prompts per seat.
Effort: S. Risk: low (more tokens per run; ranking bias toward verbose answers, so cap answer length shown).

### 2. Voting schemes and an "unresolved" state for debate and grant check (Pi Hub research)
Source: llm-deliberate (MIT, safe to port), Quorum (MIT).
Spec: add a small pure-Python aggregator module offering plurality, Borda, approval and Condorcet/Copeland over the rankings from item 1, plus an agreement matrix and a diversity score. Output an explicit "no consensus" result instead of forcing a winner, and always attach a minority report (the strongest dissent, attributed). Include a unit-test table of ballots with known winners.
Effort: S. Risk: low. Note: four to six voters make fancy methods nearly identical; ship Borda + approval + "unresolved", skip the rest.

### 3. Anti-sycophancy challenge round and convergence stop for "Frenemies" (Pi Hub research)
Source: duh (AGPL, idea only), Quorum, yesbrainer.
Spec: in the debate flow, the challenger seat must name at least one concrete flaw (forced-disagreement prompt); detect rubber-stamp replies ("I agree", no new claim) and re-ask once; stop early when consecutive rounds' key claims overlap above a threshold or at a round cap of 3; show a "what changed this round" diff and list conflicts still open at the cap. Do not copy duh code.
Effort: M. Risk: low.

### 4. Relay robustness rules for the Chrome extension (Pi Hub research and workspace)
Source: TED-H-com/multi-ai-chat (MIT).
Spec: per-request IDs so a late reply from a cancelled turn is dropped; on provider failure pause with Retry / Skip this turn / Cancel instead of failing the whole flow; never auto-resend a message whose send is uncertain (verify the composer is empty or the message appears before retrying); Stop cancels all waiters. Read their README for the exact states, then compare with our relay.
Effort: M. Risk: medium (touches the working relay; add tests first). Privacy: still automates provider web UIs, same ToS exposure as today.

### 5. Loop-until-verify plus linked cards in the Factory (Pi Hub factory)
Source: octomux (MIT), cline/kanban (Apache-2.0).
Spec: a ticket option "repeat until check passes": hub-run check command must exit 0, with a max-iteration cap and a ledger of each attempt's output summary. Add card links: finishing ticket A auto-starts linked ticket B (still stops at the rival reviewer and two-tap merge). Per-ticket checkpoint diff (changes since last agent turn, not since branch start).
Effort: M. Risk: medium (runaway cost; hard cap iterations and respect spend watch).

### 6. Failure feedback routing and merge-conflict gate (Pi Hub factory)
Source: agent-orchestrator (Apache-2.0), atc-kanban (MIT).
Spec: when a hub-run check fails, a reviewer comment arrives, or the branch conflicts with base, route that text back to the ticket's owning builder automatically as a new turn, with a retry budget. Block "ready to merge" while a merge-conflict check is red. Add task locks with TTL and release on dead CLI process, so two builders never claim one ticket.
Effort: M. Risk: low-medium.

### 7. Inline diff comments that go back to the agent, plus batched human-gated review (Pi Hub factory)
Source: vibe-kanban, cline/kanban, octomux.
Spec: in the diff view, tapping a line (touchscreen friendly) adds a comment; "send back" bundles all comments into one prompt for the builder. Optionally the rival reviewer drafts a walkthrough and comments, which Hari approves or rejects as a batch; rejected comments are remembered so the reviewer stops repeating them.
Effort: M. Risk: low.

### 8. Spec-first ticket flow: specify, plan, tasks, converge (Pi Hub factory and office builder proposals)
Source: spec-kit (MIT).
Spec: optional "spec mode" for a ticket: constitution (project rules file we already have as CLAUDE.md), then spec, plan, task list, each stopping for approval, then implement, then a converge loop that checks the result against the spec and says "Converged" or lists gaps. Add a bug-fix variant ending in verdict verified/partial/failed, and an idea-assessment verdict go / needs-clarification / kill for new feature ideas. Re-implement the prompts natively; do not install the toolkit.
Effort: M. Risk: low. Fits the builder-proposals gate (D-0002) naturally.

### 9. Perspective-guided research and outline-then-write (Pi Hub research)
Source: STORM (MIT), gpt-researcher (Apache-2.0), dzhng/deep-research (MIT).
Spec: new "Deep Brief" flow: (1) generate 3-5 perspectives for the topic, (2) each perspective asks questions to a teammate acting as expert with page-watch/search results as evidence, (3) a recursive loop with breadth and depth caps carrying "learnings" and "next questions" between rounds, (4) outline first, then write with numbered citations, (5) a usefulness filter drops passages that do not answer the sub-question. Add a human "inject a question" button mid-run (Co-STORM style).
Effort: L. Risk: medium (needs the search backend we use today; cost per run; citations must be checked, see item 10).

### 10. Claim-to-source audit before a research answer is accepted (Pi Hub research, grant check)
Source: academic-research-skills (CC-BY-NC, idea only), STORM's citation recall/precision measure.
Spec: after any flow that cites sources, run a separate pass that lists each claim, the source and the quoted locator, and marks supported / partly / unsupported. Unsupported claims are flagged in the output, never silently kept. For grant check this must also stop on any TODO in Standard-Answers.md (existing rule). Write the prompts ourselves.
Effort: M. Risk: low. Directly serves the "never invent facts" rule.

### 11. Single permission inbox and action log for CocoClicky and Factory agents (CocoClicky, factory)
Source: octomux (MIT), container-use (action log idea), Windows-Use (event stream).
Spec: one queue showing every pending "allow this action?" from CLI builders and from CocoClicky computer use, with allow / deny with reason / always allow for this ticket, and a numbered event stream (thought, tool call, result, done, error) saved per run. Add a consecutive-failure abort (stop after N failed steps) to CocoClicky's verify-each-step loop. Keeps the kill switch as the top control.
Effort: M. Risk: medium (permission "always allow" must be scoped and expiring).

### 12. Grounding router: app API first, accessibility tree second, screenshot last (CocoClicky)
Source: computer-use-atspi (idea), Windows-Use (UI Automation), cerebellum-cua (token-bounded tree snapshots with diffs).
Spec: before taking a screenshot, try Windows UI Automation to list interactive elements (role, name, bounding box); send the model a compact numbered list; fall back to screenshots only when the tree is empty. Cheaper, more exact pointing for the plan-on-screen and coach modes; verify after each action by diffing the tree. Optional later: OmniParser-style set-of-marks for apps with no tree (watch GPU cost and the weights license).
Effort: L. Risk: medium (UIA coverage varies by app; no sandbox, so approval gating stays on).

### 13. Tab rules first, AI only for leftovers, plus sessions with sleep and lock (workspace, task tab groups)
Source: TabPilot (MIT), TabZen (MIT).
Spec: task tab groups get a deterministic rules table (domain and keyword to group) and only unmatched tabs go to a model; spotlight search across open and recently closed tabs; save and restore named sessions; sleep idle tabs and show RAM reclaimed; lock tabs against bulk close; merge duplicate URLs. Tab titles reach a model only for unmatched tabs, so state that in the UI.
Effort: S-M. Risk: low.

### 14. Mistake notebook with expanding intervals and a recite mode (Study)
Source: aula (AGPL) and deep-student (AGPL), ideas only.
Spec: every wrong answer is stored in a "mistake notebook" with a common-mistake tag and resurfaces on its own schedule (they use 1/3/7/16/35 days; our FSRS already schedules, so this is mostly the tagging and a separate review view). Add a "recite" mode for notes: hide chosen words or nodes, and each miss becomes an FSRS card. Add a mock-exam mode with a timer and a per-topic report. Show the AI's stored memory about the student in an editable page. Student privacy: blind IDs only, nothing leaves the Pi.
Effort: M. Risk: low.

### 15. Cua-style trajectory export and mini benchmark for CocoClicky (CocoClicky)
Source: cua (Bench is MIT), SWE-agent (trajectory logging).
Spec: record each computer-use run as a step list (screen hash or tree, action, result, verdict) and add a handful of scripted regression tasks (open Notepad, type, save) with a pass/fail evaluator, run before shipping a CocoClicky change. Do not adopt the AGPL parts of cua.
Effort: M-L. Risk: low.

### Dropped or not recommended
- Hash-chained audit ledger and YAML policy guardrails (Quorum): good idea, but the office already has an activity log and safe mode. Revisit for spend watch if needed.
- Remote phone control over Cloudflare Tunnel (worktree-kanban, octomux Tailscale): we already use Tailscale; the license (FSL) and exposure risk make it not worth copying.
- Anything that spoofs user agents or evades bot detection (sync-multi-chat): ToS-violating browser automation, covered by the standing rule.
- Heavy installs (OpenHands, container-use Docker stack, OmniParser GPU models, cua sandboxes): skip on a Pi.

## Suggested dispatch order
Quick wins first (S): items 1, 2. Then M batches in parallel by area: research (3, 10), relay (4), factory (5, 6, 7, 8), CocoClicky (11), workspace (13), Study (14). Large items last: 9 and 12, 15.

## Caveats
- Stars and push dates are approximate and only as fresh as 2026-11-25; many README pages did not show commit dates.
- Some search results (about 15 repos) were noted but not read; they are listed as "seen in search only".
- Three repos (OpenHands, uzi, tabby) and two more (Agent-S, open-interpreter) returned empty API results and were not evaluated.
- A real code or license review is still needed before porting anything marked MIT, and ideas from AGPL/NC/Polyform/FSL repos must be written from scratch.
