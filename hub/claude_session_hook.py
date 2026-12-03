# Pi Hub - optional Claude Code hook that makes the sessions board's "needs you" exact (hub/ccsessions_pc.py).
#
# NOT turned on by itself: adding it changes Claude Code's settings, so Hari adds it by hand (see the README,
# "Claude sessions board"). Claude Code runs it on each hook event with the event as JSON on stdin. It writes one
# small file per session, ~/.claude/pihub-session-events/<session_id>.json:
#   {"event": "Notification", "kind": "permission", "tool": null, "at": 1764540000.0}
# Only the event's name, a one-word kind, the tool's name (for AskUserQuestion/ExitPlanMode) and the time are kept.
# Never the prompt, the message, the tool's input or output, or any path. It always exits 0 and prints nothing,
# so it can never block or change what Claude Code does.

import json
import os
import re
import sys
import time
from pathlib import Path

ASK_TOOLS = {"AskUserQuestion": "question", "ExitPlanMode": "plan"}


def kind_of(ev):
    name = ev.get("hook_event_name") or ""
    tool = ev.get("tool_name") if isinstance(ev.get("tool_name"), str) else None
    ntype = ev.get("notification_type") or ""
    if name == "PermissionRequest":
        return ASK_TOOLS.get(tool, "permission"), tool
    if name == "Notification":
        if ntype == "permission_prompt":
            return "permission", None
        if ntype == "elicitation_dialog":
            return "question", None
        if ntype == "idle_prompt":
            return "idle", None
        return None, None                      # other notices (auth etc.) change nothing
    if name == "PreToolUse" and tool in ASK_TOOLS:
        return ASK_TOOLS[tool], tool
    if name in ("UserPromptSubmit", "PreToolUse", "PostToolUse", "SubagentStop", "PreCompact"):
        return "working", None
    if name == "Stop":
        return "idle", None
    if name == "SessionEnd":
        return "ended", None
    return None, None


def write(ev, base=None, now=None):
    sid = ev.get("session_id")
    if not isinstance(sid, str) or not re.fullmatch(r"[A-Za-z0-9-]{8,64}", sid):
        return None
    if ev.get("agent_id"):
        return None                            # a subagent's own events don't decide the session's state
    kind, tool = kind_of(ev)
    if not kind:
        return None
    base = Path(base) if base else Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    folder = base / "pihub-session-events"
    folder.mkdir(parents=True, exist_ok=True)
    rec = {"event": ev.get("hook_event_name"), "kind": kind, "tool": tool, "at": now or time.time()}
    tmp = folder / f".{sid}.tmp"
    tmp.write_text(json.dumps(rec), encoding="utf-8")
    os.replace(tmp, folder / f"{sid}.json")
    return rec


def main():
    try:
        ev = json.loads(sys.stdin.read() or "{}")
        if isinstance(ev, dict):
            write(ev)
    except Exception:  # noqa: BLE001 - a hook must never get in Claude Code's way
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
