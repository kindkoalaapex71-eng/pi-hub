# Pi Hub - Factory, the PC half: each Factory ticket gets its own git worktree on its own branch
# (factory/<id>-<slug>), so the builder never touches your main checkout.
#
#   prepare   make the worktree and branch from the repo's current commit
#   build     hand the task to Claude Code / Codex, working inside that worktree only
#   commit    commit whatever the builder left in the worktree (so the diff and the merge see it)
#   check     run one allowed check in the worktree: a command from repos.json or a task from tasks.json
#   diff      what the branch changed since it started
#   merge     merge the branch into the repo's current branch. Only when the Pi says Hari tapped twice
#             (confirmed=true); never pushes. Refuses if the main checkout has uncommitted changes.
#   discard   delete the worktree and the branch
#   refresh   bring the branch up to date with the repo's current commit (a merge inside the worktree). If the same
#             lines changed on both sides it is undone and the clashing files are named, so the Pi can rebuild it.
#
# The Pi (pi/factory.py) runs the queue and decides what happens next. Paths and branch names are worked
# out here from the ticket number and a checked slug; the Pi never sends a path or a command line.
#
# Checks a repo allows: its commands in repos.json (not the built-in git ones) plus tasks.json command
# tasks that list the repo, e.g. {"id": "site_tests", "type": "command", "command": ["npm", "test"],
# "repos": ["site"], "default_test": true}. Tasks that need inputs or a confirm tap are left out.
# A repos.json command can be the default too: {"default_checks": {"site": "Tests"}}.
# Worktrees live in ~/.pihub-factory/<repo>/ (repos.json "factory_worktrees" moves them).

import asyncio
import json
import os
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path

from aiohttp import web

import coding
import pctasks

HERE = Path(__file__).parent
LOG = HERE / "factory.jsonl"
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
SHA = re.compile(r"[0-9a-f]{7,40}")
NAME_FALLBACK = ["-c", "user.name=Pi Hub Factory", "-c", "user.email=factory@pihub.local"]


class FactoryError(Exception):
    pass


def log(entry):
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps({**entry, "at": time.time()}) + "\n")


async def git(path, *args, timeout=60):
    """Run git; returns (exit code, output). Never through a shell."""
    proc = await asyncio.create_subprocess_exec("git", *args, cwd=str(path), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
                                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill(); await proc.wait()
        return 1, "git took too long"
    return proc.returncode, out.decode("utf-8", errors="replace").strip()


def worktree_root():
    return Path(str(coding.config().get("factory_worktrees") or (Path.home() / ".pihub-factory"))).expanduser()


def place(name, tid, slug):
    """The branch and folder for one ticket, worked out here from checked parts only."""
    try:
        tid = int(tid)
    except (TypeError, ValueError):
        raise FactoryError("Bad ticket number")
    if tid <= 0 or not SLUG.fullmatch(str(slug or "")):
        raise FactoryError("Bad ticket name")
    repo = coding.repo_path(name)
    safe_repo = re.sub(r"[^A-Za-z0-9._-]", "_", name)[:60]
    return repo, f"factory/{tid}-{slug}", worktree_root() / safe_repo / f"{tid}-{slug}"


# ---------------- checks a repo allows ----------------

def checks(name):
    coding.repo_path(name)
    cfg = coding.config()
    default = str((cfg.get("default_checks") or {}).get(name) or "")
    out = [{"id": "cmd:" + label, "label": label, "line": " ".join(argv), "default": label == default}
           for label, argv in coding.commands(name).items() if label not in coding.DEFAULT_COMMANDS]
    try:
        tasks = pctasks.load_tasks()
    except pctasks.TaskError:
        tasks = []
    for t in tasks:
        repos = t.get("repos") or []
        if t.get("type") != "command" or t.get("enabled", True) is False or t.get("inputs") or t.get("confirm"):
            continue
        if not isinstance(t.get("command"), list) or not (name in repos or "*" in repos):
            continue
        out.append({"id": "task:" + t["id"], "label": t.get("name") or t["id"], "line": " ".join(map(str, t["command"])),
                    "default": bool(t.get("default_test")) and not default})
    return out


def resolve_check(name, check_id):
    """(label, argv, timeout) for an allowed check; anything else is refused."""
    check_id = str(check_id or "")
    if check_id.startswith("cmd:"):
        label = check_id[4:]
        argv = coding.commands(name).get(label)
        if argv and label not in coding.DEFAULT_COMMANDS:
            return label, argv, coding.RUN_TIMEOUT
    elif check_id.startswith("task:") and any(c["id"] == check_id for c in checks(name)):
        t = pctasks.find(check_id[5:])
        return t.get("name") or t["id"], [str(a) for a in t["command"]], int(t.get("timeout") or coding.RUN_TIMEOUT)
    raise FactoryError("That check isn't on the allowed list for this repo")


# ---------------- runs inside a worktree (they show up with the repo's other runs and can be stopped) ----------------

def start_in(name, path, kind, label, argv, stdin=None, task="", timeout=coding.RUN_TIMEOUT):
    run = {"id": uuid.uuid4().hex[:8], "repo": name, "path": str(path), "kind": kind, "label": label, "task": task,
           "status": "running", "output": "", "started": time.time(), "finished": None}
    coding.runs[run["id"]] = run
    run["_task"] = asyncio.create_task(coding._run(run, argv, stdin, timeout))
    return coding.public(run)


def run_info(run_id):
    r = coding.runs.get(str(run_id))
    if not r:
        raise FactoryError("RUN_GONE")
    return coding.public(r)


def _worktree(name, tid, slug):
    repo, branch, path = place(name, tid, slug)
    if not (path / ".git").exists():
        raise FactoryError("This ticket's copy of the repo isn't there any more")
    return repo, branch, path


async def prepare(name, tid, slug):
    repo, branch, path = place(name, tid, slug)
    if (path / ".git").exists():
        code, base_sha = await git(repo, "merge-base", "HEAD", branch)
        _, base_branch = await git(repo, "rev-parse", "--abbrev-ref", "HEAD")
        return {"path": str(path), "branch": branch, "base_branch": base_branch, "base_sha": base_sha if code == 0 else ""}
    code, base_branch = await git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    if code != 0 or base_branch == "HEAD":
        raise FactoryError(f"{name} isn't on a branch right now (or has no commits), so there's nothing to build from")
    _, base_sha = await git(repo, "rev-parse", "HEAD")
    path.parent.mkdir(parents=True, exist_ok=True)
    existed, _ = await git(repo, "rev-parse", "--verify", "--quiet", branch)
    code, out = (await git(repo, "worktree", "add", str(path), branch)) if existed == 0 else (await git(repo, "worktree", "add", "-b", branch, str(path), base_sha))
    if code != 0:
        raise FactoryError(f"Couldn't make a separate copy to work in. git said: {out[-300:]}")
    if existed == 0:
        _, base_sha = await git(repo, "merge-base", "HEAD", branch)
    log({"kind": "prepare", "repo": name, "branch": branch, "base": base_branch, "sha": base_sha})
    return {"path": str(path), "branch": branch, "base_branch": base_branch, "base_sha": base_sha}


def build(name, tid, slug, task, agent="claude"):
    _, branch, path = _worktree(name, tid, slug)
    task = str(task or "").strip()
    if not task:
        raise FactoryError("The ticket is empty")
    a = coding.AGENTS.get(agent)
    if not a or not shutil.which(a["exe"]):
        raise FactoryError(f"{(a or {}).get('name', 'That agent')} isn't installed on the PC")
    log({"kind": "build", "repo": name, "branch": branch, "agent": agent, "task": task[:4000]})
    return start_in(name, path, "agent", f"{a['name']} · Factory #{int(tid)}", [a["exe"], *a["args"]], stdin=task, task=task[:4000], timeout=coding.AGENT_TIMEOUT)


async def identity(path):
    code, email = await git(path, "config", "user.email")
    return [] if code == 0 and email else NAME_FALLBACK


async def commit(name, tid, slug, message):
    _, branch, path = _worktree(name, tid, slug)
    _, dirty = await git(path, "status", "--porcelain")
    committed = False
    if dirty:
        await git(path, "add", "-A")
        code, out = await git(path, *(await identity(path)), "commit", "-q", "-m", str(message or f"Factory #{tid}")[:200])
        if code != 0:
            raise FactoryError(f"Couldn't commit the builder's work. git said: {out[-300:]}")
        committed = True
    _, head = await git(path, "rev-parse", "HEAD")
    return {"committed": committed, "head": head}


def check(name, tid, slug, check_id):
    _, branch, path = _worktree(name, tid, slug)
    label, argv, timeout = resolve_check(name, check_id)
    log({"kind": "check", "repo": name, "branch": branch, "check": check_id})
    return start_in(name, path, "check", f"Factory #{int(tid)} check: {label}", argv, timeout=timeout)


async def diff(name, tid, slug, base):
    repo, branch, _ = place(name, tid, slug)
    if not SHA.fullmatch(str(base or "")):
        raise FactoryError("Bad starting point")
    code, text = await git(repo, "diff", "--no-color", "--no-ext-diff", f"{base}...{branch}", timeout=60)
    if code != 0:
        raise FactoryError("Couldn't read what changed. The branch may have been deleted.")
    _, stat = await git(repo, "diff", "--shortstat", f"{base}...{branch}")
    return {"diff": text[:coding.DIFF_CAP], "cut": len(text) > coding.DIFF_CAP, "stat": stat}


async def merge(name, tid, slug, confirmed=False):
    if not confirmed:
        raise FactoryError("Merging needs your two taps on the Pi")
    repo, branch, path = place(name, tid, slug)
    _, dirty = await git(repo, "status", "--porcelain", "--untracked-files=no")
    if dirty:
        raise FactoryError(f"{name} has changes that aren't committed in its main folder. Commit or put them away first, then merge.")
    code, _ = await git(repo, "rev-parse", "--verify", "--quiet", branch)
    if code != 0:
        raise FactoryError("This ticket's branch is gone, so there's nothing to merge")
    _, into = await git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    if into == "HEAD":
        raise FactoryError(f"{name} isn't on a branch right now, so there's nowhere to merge into")
    ff, _ = await git(repo, "merge-base", "--is-ancestor", "HEAD", branch)
    code, out = await git(repo, *(await identity(repo)), "merge", "--no-edit", branch, timeout=120)
    if code != 0:
        await git(repo, "merge", "--abort")
        raise FactoryError("It didn't merge cleanly: the same lines changed on both sides. Nothing was changed. Rebuild it on the latest code, or merge it by hand.")
    _, sha = await git(repo, "rev-parse", "--short", "HEAD")
    await git(repo, "worktree", "remove", "--force", str(path))
    await git(repo, "branch", "-d", branch)
    await git(repo, "worktree", "prune")
    log({"kind": "merge", "repo": name, "branch": branch, "into": into, "sha": sha, "fast_forward": ff == 0})
    return {"into": into, "sha": sha, "fast_forward": ff == 0}


async def refresh(name, tid, slug):
    """Is the branch built on the repo's current commit? If not, merge that commit in (inside the worktree only)."""
    repo, branch, path = _worktree(name, tid, slug)
    code, head = await git(repo, "rev-parse", "HEAD")
    if code != 0 or not SHA.fullmatch(head):
        raise FactoryError(f"{name} has no current commit to catch up with")
    up, _ = await git(repo, "merge-base", "--is-ancestor", head, branch)
    if up == 0:
        return {"stale": False, "head": head}
    _, dirty = await git(path, "status", "--porcelain")
    if dirty:
        await commit(name, tid, slug, f"Factory #{int(tid)}: work so far")
    code, out = await git(path, *(await identity(path)), "merge", "--no-edit", head, timeout=120)
    if code != 0:
        _, files = await git(path, "diff", "--name-only", "--diff-filter=U")
        await git(path, "merge", "--abort")
        log({"kind": "refresh", "repo": name, "branch": branch, "head": head, "conflict": True})
        return {"stale": True, "conflict": True, "files": [f for f in files.splitlines() if f.strip()][:40], "head": head}
    log({"kind": "refresh", "repo": name, "branch": branch, "head": head})
    return {"stale": True, "updated": True, "base_sha": head, "head": head}


async def discard(name, tid, slug):
    repo, branch, path = place(name, tid, slug)
    if (path / ".git").exists():
        await git(repo, "worktree", "remove", "--force", str(path))
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)
    await git(repo, "worktree", "prune")
    await git(repo, "branch", "-D", branch)
    log({"kind": "discard", "repo": name, "branch": branch})
    return {"ok": True}


# ---------------- routes (added to the hub in hub.py; not reachable through the Pi's /api/code pass-through) ----------------

async def _body(request):
    return await request.json() if request.can_read_body else {}


def _ticket(b):
    return b.get("id"), str(b.get("slug") or "")


async def api_checks(request):
    return web.json_response({"checks": checks(request.match_info["name"])})


async def api_prepare(request):
    b = await _body(request)
    return web.json_response(await prepare(request.match_info["name"], *_ticket(b)))


async def api_build(request):
    b = await _body(request)
    return web.json_response(build(request.match_info["name"], *_ticket(b), b.get("task"), str(b.get("agent") or "claude")))


async def api_commit(request):
    b = await _body(request)
    return web.json_response(await commit(request.match_info["name"], *_ticket(b), b.get("message")))


async def api_check(request):
    b = await _body(request)
    return web.json_response(check(request.match_info["name"], *_ticket(b), b.get("check")))


async def api_diff(request):
    b = await _body(request)
    return web.json_response(await diff(request.match_info["name"], *_ticket(b), b.get("base")))


async def api_merge(request):
    b = await _body(request)
    return web.json_response(await merge(request.match_info["name"], *_ticket(b), confirmed=b.get("confirmed") is True))


async def api_discard(request):
    b = await _body(request)
    return web.json_response(await discard(request.match_info["name"], *_ticket(b)))


async def api_refresh(request):
    b = await _body(request)
    return web.json_response(await refresh(request.match_info["name"], *_ticket(b)))


async def api_run(request):
    return web.json_response(run_info(request.match_info["id"]))


def routes():
    import factory_patch            # the patch lane for models that answer with text (hub/factory_patch.py)
    p = "/api/factory/repos/{name}/"
    return factory_patch.routes() + [web.get(p + "checks", api_checks), web.post(p + "prepare", api_prepare), web.post(p + "build", api_build),
            web.post(p + "commit", api_commit), web.post(p + "check", api_check), web.post(p + "diff", api_diff),
            web.post(p + "merge", api_merge), web.post(p + "discard", api_discard), web.post(p + "refresh", api_refresh), web.get("/api/factory/runs/{id}", api_run)]
