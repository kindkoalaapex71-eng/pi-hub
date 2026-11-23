# Research Hub - Coding: your code folders on this PC, seen and driven from the Pi.
#
#   repos     git folders found under the roots in repos.json (or listed there by hand)
#   changes   recent commits and what is uncommitted
#   run       commands you allow for a repo (repos.json); nothing else can be run
#   agent     a task handed to Claude Code or Codex inside that repo
#
# repos.json (next to this file, optional):
#   {"roots": ["C:/Users/me/code"],
#    "repos": [{"name": "site", "path": "D:/work/site"}],
#    "commands": {"*": {"Status": ["git", "status", "-sb"]}, "site": {"Tests": ["npm", "test"]}}}
#
# The agent runs with full access to its repo (your choice): it can edit files, run commands, commit
# and push. Every agent task starts from a tap on the Pi, is logged to code_runs.jsonl with the task
# text, and can be stopped from the Pi. Commands never go through a shell.

import asyncio
import json
import os
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path

HERE = Path(__file__).parent
CONFIG = HERE / "repos.json"
LOG = HERE / "code_runs.jsonl"
DIFF_CAP = 200_000       # characters of a diff sent to the Pi
DEFAULT_COMMANDS = {"Status": ["git", "status", "-sb"], "Fetch": ["git", "fetch", "--all", "--prune"], "Pull": ["git", "pull", "--ff-only"]}
AGENTS = {
    "claude": {"name": "Claude Code", "exe": "claude", "args": ["-p", "--permission-mode", "bypassPermissions", "--output-format", "text"]},
    "codex": {"name": "Codex", "exe": "codex", "args": ["exec", "--skip-git-repo-check", "--dangerously-bypass-approvals-and-sandbox", "--color", "never", "-"]},
}
AGENT_TIMEOUT = 45 * 60
RUN_TIMEOUT = 10 * 60
runs = {}          # id -> run (newest kept in memory; every finished run is also written to code_runs.jsonl)
procs = {}


class CodeError(Exception):
    pass


def config():
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except Exception as e:
        raise CodeError(f"repos.json can't be read ({e})")


def find_repos():
    """name -> folder. Listed repos first, then every git folder up to two levels under each root."""
    cfg, found = config(), {}
    for r in cfg.get("repos") or []:
        p = Path(str(r.get("path", ""))).expanduser()
        if (p / ".git").exists():
            found[str(r.get("name") or p.name)] = p
    for root in cfg.get("roots") or [str(HERE.parent.parent)]:
        root = Path(str(root)).expanduser()
        if not root.is_dir():
            continue
        level = [root] + [d for d in sorted(root.iterdir()) if d.is_dir() and not d.name.startswith(".")]
        for d in level + [e for x in level[1:] for e in sorted(x.iterdir()) if e.is_dir() and not e.name.startswith((".", "node_modules"))][:400]:
            try:
                if (d / ".git").exists() and d.name not in found and d not in found.values():
                    found[d.name] = d
            except OSError:
                pass
    return found


def repo_path(name):
    p = find_repos().get(name)
    if not p:
        raise CodeError("No such repo on the PC")
    return p


async def git(path, *args, timeout=20):
    proc = await asyncio.create_subprocess_exec("git", *args, cwd=str(path), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
                                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill(); await proc.wait()
        return ""
    return out.decode("utf-8", errors="replace").strip() if proc.returncode == 0 else ""


async def repo_card(name, path):
    branch, dirty, last = await asyncio.gather(git(path, "rev-parse", "--abbrev-ref", "HEAD"), git(path, "status", "--porcelain"),
                                               git(path, "log", "-1", "--format=%s\x1f%ct"))
    subject, _, when = last.partition("\x1f")
    return {"name": name, "path": str(path), "branch": branch or "?", "changed": len([ln for ln in dirty.splitlines() if ln.strip()]),
            "last": subject[:120], "when": int(when) if when.isdigit() else None,
            "running": sum(1 for r in runs.values() if r["repo"] == name and r["status"] == "running")}


async def repos():
    cards = await asyncio.gather(*(repo_card(n, p) for n, p in find_repos().items()))
    return sorted(cards, key=lambda r: -(r["when"] or 0))


async def changes(name):
    path = repo_path(name)
    log, status = await asyncio.gather(git(path, "log", "-25", "--format=%h\x1f%s\x1f%an\x1f%ct"), git(path, "status", "--short"))
    commits = []
    for ln in log.splitlines():
        h, s, a, t = (ln.split("\x1f") + ["", "", "", ""])[:4]
        commits.append({"hash": h, "subject": s[:160], "author": a, "when": int(t) if t.isdigit() else None})
    return {"commits": commits, "uncommitted": [ln for ln in status.splitlines() if ln.strip()][:60]}


async def diff(name, commit=""):
    """One commit as a patch, or with no commit, everything not committed yet. Capped so the Pi never gets a huge page."""
    path = repo_path(name)
    if commit and not re.fullmatch(r"[0-9a-fA-F]{4,40}", commit):
        raise CodeError("That isn't a commit")
    out = await (git(path, "show", "--patch", "--stat", "--format=%h %s%n%an, %ad", "--date=relative", commit) if commit else git(path, "diff", "HEAD"))
    return {"diff": out[:DIFF_CAP], "cut": len(out) > DIFF_CAP}


def commands(name):
    cfg = config().get("commands") or {}
    out = {**DEFAULT_COMMANDS, **(cfg.get("*") or {}), **(cfg.get(name) or {})}
    return {k: v for k, v in out.items() if isinstance(v, list) and v and all(isinstance(x, str) for x in v)}


def public(r):
    return {k: v for k, v in r.items() if not k.startswith("_")}


def agents():
    return [{"id": k, "name": a["name"]} for k, a in AGENTS.items() if shutil.which(a["exe"])]


async def _run(run, argv, stdin, timeout):
    exe = shutil.which(argv[0]) or argv[0]
    cmd = (["cmd", "/c", exe] if os.name == "nt" and exe.lower().endswith((".cmd", ".bat")) else [exe]) + argv[1:]
    try:
        proc = await asyncio.create_subprocess_exec(*cmd, cwd=run["path"], stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
                                                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
                                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0)
        procs[run["id"]] = proc
        raw, _ = await asyncio.wait_for(proc.communicate(stdin.encode("utf-8") if stdin is not None else None), timeout)
        run["output"] = raw.decode("utf-8", errors="replace").strip()[-12000:]
        if run["status"] == "running":
            run["status"] = "done" if proc.returncode == 0 else "failed"
    except asyncio.TimeoutError:
        proc.kill(); await proc.wait()
        run.update(status="failed", output=f"Stopped after {timeout // 60} minutes.")
    except Exception as e:
        run.update(status="failed", output=f"Couldn't start it ({type(e).__name__}: {e})")
    finally:
        procs.pop(run["id"], None)
        run["finished"] = time.time()
        with LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(public(run)) + "\n")
        for old in sorted(runs, key=lambda k: runs[k]["started"])[:-40]:
            runs.pop(old, None)


def start(name, kind, label, argv, stdin=None, task="", timeout=RUN_TIMEOUT):
    run = {"id": uuid.uuid4().hex[:8], "repo": name, "path": str(repo_path(name)), "kind": kind, "label": label, "task": task,
           "status": "running", "output": "", "started": time.time(), "finished": None}
    runs[run["id"]] = run
    run["_task"] = asyncio.create_task(_run(run, argv, stdin, timeout))
    return public(run)


def run_command(name, label):
    argv = commands(name).get(label)
    if not argv:
        raise CodeError("That command isn't on the allowed list for this repo")
    return start(name, "command", label, argv)


def run_agent(name, task, agent="claude"):
    task = (task or "").strip()
    if not task:
        raise CodeError("Describe the task first")
    a = AGENTS.get(agent)
    if not a or not shutil.which(a["exe"]):
        raise CodeError(f"{(a or {}).get('name', 'That agent')} isn't installed on the PC")
    return start(name, "agent", a["name"], [a["exe"], *a["args"]], stdin=task, task=task[:4000], timeout=AGENT_TIMEOUT)


def stop(run_id):
    run, proc = runs.get(run_id), procs.get(run_id)
    if not run:
        raise CodeError("No such run")
    if proc and run["status"] == "running":
        run["status"] = "stopped"
        if os.name == "nt":      # the CLI starts children; end the whole tree
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            proc.kill()
    return public(run)


def list_runs(name=None):
    out = [public(r) for r in runs.values() if not name or r["repo"] == name]
    return sorted(out, key=lambda r: -r["started"])
