# Research Hub - subscription brains: the official command-line apps on this PC, signed in with
# your own accounts (no API keys, no per-use cost).
#
#   claude  - Claude Code, signed in with your Claude plan     (https://claude.com/claude-code)
#   codex   - Codex, signed in with your ChatGPT plan          (npm i -g @openai/codex ; codex login)
#   gemini  - Gemini CLI, signed in with your Google account   (npm i -g @google/gemini-cli ; gemini)
#
# Each one is asked a single question and answers with text. They run with no tools, in an empty
# folder, so they can't read or change anything on this PC: the prompt goes in, words come out.
# Signing in is done once in a terminal with the app itself; this file never sees a password.

import asyncio
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

SYSTEM = "You are a careful study helper. Follow the requested format exactly and reply with nothing else."

ENGINES = {
    "claude": {"name": "Claude (your subscription)", "exe": "claude",
               "args": ["-p", "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence",
                        "--system-prompt", SYSTEM, "--output-format", "text"],
               "login": "Open a terminal on the PC, type  claude  and sign in once."},
    "codex": {"name": "ChatGPT (your subscription)", "exe": "codex",
              "args": ["exec", "--skip-git-repo-check", "--ephemeral", "-s", "read-only", "--color", "never", "-o", "{out}", "-"],
              "login": "Open a terminal on the PC and type  codex login  once."},
    "gemini": {"name": "Gemini (your Google account)", "exe": "gemini", "args": [],
               "login": "Open a terminal on the PC, type  gemini  and sign in once."},
}


class BrainError(Exception):
    pass


def available():
    return [{"id": f"cli:{k}", "name": e["name"]} for k, e in ENGINES.items() if shutil.which(e["exe"])]


def plain_error(key, text):
    """Turn a command-line app's complaint into one plain sentence."""
    e, low = ENGINES[key], (text or "").lower()
    who = e["name"].split(" (")[0]
    if "usage limit" in low or "rate limit" in low or "quota" in low:
        tail = text[low.find("try again"):].split("\n")[0].strip() if "try again" in low else ""
        return f"{who} has hit its usage limit on your plan." + (f" It says: {tail}" if tail else " Try again later, or pick another brain.")
    if "log in" in low or "login" in low or "not authenticated" in low or "sign in" in low or "api key" in low:
        return f"{who} isn't signed in on the PC. {e['login']}"
    last = next((ln.strip() for ln in reversed((text or "").splitlines()) if ln.strip()), "")
    return f"{who} couldn't answer. {last[:200]}".strip()


async def ask(key, prompt, timeout=420):
    """Ask one subscription brain one question. Returns its answer as text."""
    e = ENGINES.get(key)
    if not e:
        raise BrainError("Unknown brain")
    exe = shutil.which(e["exe"])
    if not exe:
        raise BrainError(f"{e['name'].split(' (')[0]} isn't installed on the PC.")
    with tempfile.TemporaryDirectory() as tmp:  # an empty folder: nothing of yours for it to read
        out = Path(tmp) / "answer.txt"
        argv = [a.replace("{out}", str(out)) for a in e["args"]]
        cmd = (["cmd", "/c", exe] if os.name == "nt" and exe.lower().endswith((".cmd", ".bat")) else [exe]) + argv
        proc = await asyncio.create_subprocess_exec(
            *cmd, cwd=tmp, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0)
        try:
            raw, _ = await asyncio.wait_for(proc.communicate(prompt.encode("utf-8")), timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            raise BrainError(f"{e['name'].split(' (')[0]} took longer than {timeout // 60} minutes and was stopped.")
        text = raw.decode("utf-8", errors="replace").strip()
        answer = out.read_text(encoding="utf-8", errors="replace").strip() if out.exists() else text
        if proc.returncode != 0 or not answer:
            raise BrainError(plain_error(key, text))
        return answer
