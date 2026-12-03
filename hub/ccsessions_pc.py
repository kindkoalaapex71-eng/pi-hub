# Research Hub - Claude Code sessions board: Hari's live and recent Claude Code sessions on this PC, read only.
#
# For each session: the project folder's name, the git branch, when it was last active and its state:
#   working    - a turn is going (a prompt or a tool result came in, or a tool is running)
#   idle       - the turn is over (Claude answered), or nothing has happened for a while
#   needs_you  - waiting on you: a question (AskUserQuestion), a plan to approve (ExitPlanMode), or a permission prompt
#
# Where it comes from (idea from agents-deck, no code copied; it has no license):
# 1. The transcripts, ~/.claude/projects/<folder>/<session>.jsonl (CLAUDE_CONFIG_DIR is honoured). Only the end of
#    each file is read, and only line types, stop reasons, tool names, timestamps, cwd, git branch and permission mode
#    are looked at. A tool call with no result yet that has sat for ASK_AFTER seconds is probably a permission prompt,
#    but a long build looks the same in the transcript, so that guess is marked sure: false ("needs you?").
# 2. Optional, exact: hook events. hub/claude_session_hook.py, when Hari adds it to Claude Code's hooks (README),
#    writes one small file per session to ~/.claude/pihub-session-events/ with the last event's name, kind, tool name
#    and time, nothing else. A hook file at least as new as the transcript's last message wins, and is sure.
#
# Privacy: no prompt text, no message content, no titles or summaries (ai-title is written from the chat), no full
# paths. Only the project folder's last name, branch, times, state, tool name and permission mode leave this module.
#
# GET /api/claude-sessions -> {ok, sessions[], counts{working, idle, needs_you}, hooks, checked}. Never a 500.

import asyncio
import datetime
import json
import os
import time
from pathlib import Path

from aiohttp import web

CLAUDE_DIR = None        # tests set a folder here; None means CLAUDE_CONFIG_DIR or ~/.claude
EVENTS_NAME = "pihub-session-events"
RECENT_HOURS = 24        # sessions active in the last day are listed
MAX_SESSIONS = 40
TAIL_BYTES = 512 * 1024  # how much of the end of each transcript is read
ASK_AFTER = 20           # seconds a tool call can be out before it looks like a prompt waiting on you
WORKING_WINDOW = 5 * 60  # a turn with no line for this long is taken as stopped (crashed, closed, or Esc)
STALE_AFTER = 6 * 3600   # a prompt left this long is taken as abandoned: the window was probably closed
LIVE_WINDOW = 30 * 60    # "live" = active in the last half hour
# Tools that never show a permission prompt, or that run long on their own (subagents): out for a while = working.
NO_ASK = {"Task", "Agent", "Read", "Glob", "Grep", "LS", "TodoWrite", "TaskOutput", "BashOutput", "Monitor",
          "ToolSearch", "Skill", "NotebookRead", "TaskStop", "KillShell"}
ASK_TOOLS = {"AskUserQuestion": "question", "ExitPlanMode": "plan"}

_cache = {}              # path -> (size, mtime, parsed)


def claude_dir():
    if CLAUDE_DIR:
        return Path(CLAUDE_DIR)
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(env) if env else Path.home() / ".claude"


def _ts(s):
    if not isinstance(s, str) or not s:
        return None
    try:
        return datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _tail_lines(path, size):
    with open(path, "rb") as f:
        start = max(0, size - TAIL_BYTES)
        f.seek(start)
        raw = f.read(size - start)
    lines = raw.split(b"\n")
    if start > 0:
        lines = lines[1:]                     # the first line was cut in half
    return lines


def _head_time(path):
    try:
        with open(path, "rb") as f:
            for raw in f.read(64 * 1024).split(b"\n")[:40]:
                try:
                    t = _ts(json.loads(raw).get("timestamp"))
                except (ValueError, AttributeError):
                    continue
                if t:
                    return t
    except OSError:
        pass
    return None


def _interrupted(content):
    if isinstance(content, str):
        return False                          # a typed prompt is a plain string, never Claude Code's own note
    for b in content or []:
        if isinstance(b, dict) and b.get("type") == "text" and str(b.get("text", "")).startswith("[Request interrupted by user"):
            return True
    return False


def parse(path):
    """What the end of one transcript says, as metadata only. Cached while the file doesn't change."""
    st = os.stat(path)
    hit = _cache.get(str(path))
    if hit and hit[0] == st.st_size and hit[1] == st.st_mtime:
        return hit[2]
    out = {"cwd": None, "branch": None, "mode": None, "last": None, "turn": "unknown", "tool": None,
           "started": _head_time(path), "mtime": st.st_mtime}
    trailing_tools, last_kind = [], None
    for raw in _tail_lines(path, st.st_size):
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        if isinstance(d.get("cwd"), str):
            out["cwd"] = d["cwd"]
        if isinstance(d.get("gitBranch"), str) and d["gitBranch"]:
            out["branch"] = d["gitBranch"]
        if d.get("type") == "permission-mode" and isinstance(d.get("permissionMode"), str):
            out["mode"] = d["permissionMode"]
        if d.get("type") not in ("user", "assistant") or d.get("isMeta") or d.get("isSidechain") \
                or d.get("isCompactSummary") or d.get("isVisibleInTranscriptOnly"):
            continue
        msg = d.get("message")
        if not isinstance(msg, dict):
            continue
        t = _ts(d.get("timestamp"))
        if t:
            out["last"] = t
        content = msg.get("content")
        if d["type"] == "assistant":
            if last_kind != "assistant":
                trailing_tools = []
            last_kind = "assistant"
            for b in content if isinstance(content, list) else []:
                if isinstance(b, dict) and b.get("type") == "tool_use" and isinstance(b.get("name"), str):
                    trailing_tools.append(b["name"])
            reason = msg.get("stop_reason")
            if d.get("isApiErrorMessage") or reason in ("end_turn", "stop_sequence", "max_tokens", "refusal"):
                out["turn"] = "over"
            elif reason == "tool_use" or trailing_tools:
                out["turn"] = "tool"
            else:
                out["turn"] = "going"
        else:
            last_kind = "user"
            trailing_tools = []
            out["turn"] = "over" if _interrupted(content) else "going"
    out["tool"] = trailing_tools[-1] if out["turn"] == "tool" and trailing_tools else None
    _cache[str(path)] = (st.st_size, st.st_mtime, out)
    return out


def state_from_log(p, now):
    """-> (status, sure, why) from the transcript alone."""
    last = p["last"] or p["mtime"]
    age = now - last
    if p["turn"] == "tool":
        if p["tool"] in ASK_TOOLS:
            return ("needs_you", True, ASK_TOOLS[p["tool"]]) if age < STALE_AFTER else ("idle", True, "left")
        if p["tool"] in NO_ASK or p["mode"] == "bypassPermissions" or age < ASK_AFTER:
            return ("working", age < WORKING_WINDOW, "tool") if age < STALE_AFTER else ("idle", False, "left")
        return ("needs_you", False, "permission") if age < STALE_AFTER else ("idle", False, "left")
    if p["turn"] == "going":
        return ("working", True, "thinking") if age < WORKING_WINDOW else ("idle", False, "stopped")
    return ("idle", True, "done")


HOOK_STATES = {
    "permission": ("needs_you", "permission"), "question": ("needs_you", "question"), "plan": ("needs_you", "plan"),
    "working": ("working", "tool"), "idle": ("idle", "done"), "ended": ("idle", "ended"),
}


def read_hook(events_dir, sid):
    try:
        d = json.loads((events_dir / f"{sid}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or d.get("kind") not in HOOK_STATES or not isinstance(d.get("at"), (int, float)):
        return None
    return d


def project_name(p, folder):
    if p["cwd"]:
        name = Path(p["cwd"].replace("\\", "/").rstrip("/")).name
        if name:
            return name
    return folder.split("-")[-1] or folder     # the folder name is the cwd with every non-letter made "-"


def sessions(now=None):
    now = now or time.time()
    base = claude_dir()
    events_dir = base / EVENTS_NAME
    found = []
    for f in (base / "projects").glob("*/*.jsonl"):
        try:
            m = f.stat().st_mtime
        except OSError:
            continue
        if now - m <= RECENT_HOURS * 3600:
            found.append((m, f))
    found.sort(reverse=True)
    out, hooks_seen = [], events_dir.is_dir()
    for _, f in found[:MAX_SESSIONS]:
        try:
            p = parse(f)
        except OSError:
            continue
        sid = f.stem
        status, sure, why = state_from_log(p, now)
        source = "log"
        hook = read_hook(events_dir, sid) if hooks_seen else None
        last = p["last"] or p["mtime"]
        if hook and hook["at"] >= last - 2:
            status, why = HOOK_STATES[hook["kind"]]
            sure, source = True, "hooks"
            if status == "needs_you" and now - hook["at"] > STALE_AFTER:
                status, why = "idle", "left"
        tool = (hook.get("tool") if source == "hooks" else p["tool"]) if status == "needs_you" else None
        out.append({"id": sid, "project": project_name(p, f.parent.name), "branch": p["branch"],
                    "started": p["started"], "last_active": max(last, hook["at"]) if source == "hooks" else last,
                    "status": status, "sure": sure, "why": why, "tool": tool if isinstance(tool, str) else None,
                    "mode": p["mode"], "live": now - last < LIVE_WINDOW or status != "idle", "source": source})
    order = {"needs_you": 0, "working": 1, "idle": 2}
    out.sort(key=lambda s: (order[s["status"]], -s["last_active"]))
    counts = {k: sum(1 for s in out if s["status"] == k) for k in order}
    return {"ok": True, "sessions": out, "counts": counts, "hooks": hooks_seen, "checked": now}


async def api_sessions(request):
    try:
        return web.json_response(await asyncio.to_thread(sessions))
    except OSError as e:
        return web.json_response({"ok": False, "error": f"The PC couldn't read Claude Code's sessions ({type(e).__name__})",
                                  "checked": time.time()})


def routes():
    return [web.get("/api/claude-sessions", api_sessions)]
