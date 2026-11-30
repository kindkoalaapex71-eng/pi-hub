# Pi Hub - Factory "patch lane", the PC half. Web chat models (and the subscription brains, which run with no tools)
# can't touch files, so they answer with text: whole files, each headed  FILE: relative/path  and ended with
# END FILE (a ``` fence around the content is fine), or a unified diff. This module:
#
#   files   lists the files in a ticket's worktree that may be shown to a model (never .env, secrets, data folders)
#   read    returns the contents of chosen files (size-capped) so the model can see them
#   apply   parses a reply and writes it ONLY inside that ticket's worktree and ONLY to files on the ticket's
#           allowed list. Paths with .., absolute paths, symlinks, and anything off the list are refused.
#
# Nothing here is trusted: the hub still reruns the checks and a different AI reviews the diff afterwards.

import os
import re
import tempfile
from pathlib import Path, PurePosixPath

from aiohttp import web

import factory_pc
from factory_pc import FactoryError

DENY_DIRS = {".git", "node_modules", ".venv", "venv", "env", "__pycache__", "data", "datasets", "dist", "build", "brain", "backups",
             "models", "secrets", ".ssh", ".aws", ".idea", ".vscode"}
DENY_NAME = re.compile(r"(^\.env|secret|token|credential|password|passwd|id_rsa|id_ed25519|\.pem$|\.key$|\.pfx$|\.p12$|\.db$|\.sqlite3?$|\.jsonl$|\.db-wal$|\.db-shm$)", re.I)
FILE_CAP, TOTAL_CAP, LIST_CAP = 30_000, 90_000, 1500
HEAD = re.compile(r"^[ \t>*#`]*FILE:[ \t]*`?([^`*\n]+?)`?[ \t*]*$", re.M)
END = re.compile(r"^[ \t>*`]*END FILE[ \t*`]*$", re.M)


def denied(rel):
    parts = PurePosixPath(rel).parts
    return any(p in DENY_DIRS for p in parts[:-1]) or any(DENY_NAME.search(p) for p in parts)


def clean(rel):
    """A path the model gave, made into a plain relative path, or a FactoryError saying why not."""
    p = str(rel or "").strip().strip("\"'").replace("\\", "/")
    if not p or p.startswith(("/", "~")) or re.match(r"^[A-Za-z]:", p) or "\x00" in p:
        raise FactoryError(f"Refused {p or 'an empty path'}: only paths inside the repo are allowed")
    parts = [x for x in p.split("/") if x not in ("", ".")]
    if not parts or ".." in parts:
        raise FactoryError(f"Refused {p}: it steps outside the repo")
    p = "/".join(parts)
    if denied(p):
        raise FactoryError(f"Refused {p}: secrets, .env files and data folders are never shown or changed")
    return p


def inside(root, rel):
    """The real path for rel under root; refuses symlinks anywhere on the way and anything that ends up outside."""
    root = Path(root).resolve()
    cur = root
    for part in PurePosixPath(rel).parts:
        cur = cur / part
        if cur.is_symlink():
            raise FactoryError(f"Refused {rel}: it goes through a link (symlink)")
    full = (root / rel).resolve()
    if full != root and root not in full.parents:
        raise FactoryError(f"Refused {rel}: it ends up outside this ticket's folder")
    return full


def check_path(root, rel, allowed):
    rel = clean(rel)
    if rel not in allowed:
        raise FactoryError(f"Refused {rel}: it isn't on this ticket's list of files it may change")
    return rel, inside(root, rel)


def parse(text):
    """{'kind': 'files', 'files': {path: content}} or {'kind': 'diff', 'diff': text}, or None if it isn't in a format we take."""
    text = (text or "").replace("\r\n", "\n")
    heads = list(HEAD.finditer(text))
    if heads:
        files = {}
        for i, m in enumerate(heads):
            body = text[m.end():heads[i + 1].start() if i + 1 < len(heads) else len(text)]
            e = END.search(body)
            if e:
                body = body[:e.start()]
            lines = body.strip("\n").split("\n")
            if lines and lines[0].strip().startswith("```"):
                lines = lines[1:]
                for j in range(len(lines) - 1, -1, -1):
                    if lines[j].strip().startswith("```"):
                        lines = lines[:j]
                        break
            elif not e:
                return None                     # no END FILE and no fence: we can't tell where the file stops
            files[m.group(1).strip()] = "\n".join(lines).rstrip("\n") + "\n"
        return {"kind": "files", "files": files}
    start = re.search(r"^(diff --git |--- (a/|/dev/null))", text, re.M)
    if start and re.search(r"^\+\+\+ b/", text, re.M) and re.search(r"^@@", text, re.M):
        lines = [ln for ln in text[start.start():].split("\n") if not ln.strip().startswith("```")]
        return {"kind": "diff", "diff": "\n".join(lines).rstrip("\n") + "\n"}
    return None


def nothing_to_change(text):
    return bool(re.search(r"^\s*NO CHANGES\s*$", text or "", re.M))


# ---------------- what the routes do ----------------

async def list_files(name, tid, slug):
    _, _, path = factory_pc._worktree(name, tid, slug)
    code, out = await factory_pc.git(path, "ls-files")
    files = [f for f in out.splitlines() if f and not denied(f)] if code == 0 else []
    return {"files": files[:LIST_CAP], "cut": len(files) > LIST_CAP}


def read_files(name, tid, slug, paths):
    _, _, root = factory_pc._worktree(name, tid, slug)
    out, total = [], 0
    for p in list(paths or [])[:40]:
        rel = clean(p)
        full = inside(root, rel)
        if not full.exists():
            out.append({"path": rel, "new": True, "text": ""}); continue
        data = full.read_bytes()
        if b"\x00" in data[:4000]:
            out.append({"path": rel, "binary": True, "text": ""}); continue
        text = data.decode("utf-8", errors="replace")
        cut = text[:min(FILE_CAP, max(0, TOTAL_CAP - total))]
        total += len(cut)
        out.append({"path": rel, "text": cut, "cut": len(cut) < len(text)})
    return {"files": out}


async def apply(name, tid, slug, allowed, reply):
    _, _, root = factory_pc._worktree(name, tid, slug)
    allowed = {clean(a) for a in (allowed or [])}
    if not allowed:
        raise FactoryError("This ticket has no list of files it may change")
    got = parse(reply)
    if not got:
        if nothing_to_change(reply):
            return {"format": "none", "changed": []}
        return {"malformed": True, "changed": []}
    try:
        return await _write(name, tid, root, allowed, got)
    except FactoryError as e:                   # the model asked for something it may not touch: nothing was written
        factory_pc.log({"kind": "patch_refused", "repo": name, "ticket": int(tid), "why": str(e)[:300]})
        return {"rejected": str(e), "changed": []}


async def _write(name, tid, root, allowed, got):
    if got["kind"] == "files":
        checked = [(check_path(root, rel, allowed), content) for rel, content in got["files"].items()]     # every path first, then write
        for (rel, full), content in checked:
            full.parent.mkdir(parents=True, exist_ok=True)
            full.write_text(content, encoding="utf-8", newline="\n")
        factory_pc.log({"kind": "patch", "repo": name, "ticket": int(tid), "files": [r for (r, _), _ in checked]})
        return {"format": "files", "changed": sorted(r for (r, _), _ in checked)}
    fd, tmp = tempfile.mkstemp(suffix=".diff")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(got["diff"])
        code, out = await factory_pc.git(root, "apply", "--numstat", tmp)                   # git's own reading of the paths
        if code != 0:
            return {"malformed": True, "changed": [], "why": out[-300:]}
        paths = [ln.split("\t", 2)[2] for ln in out.splitlines() if ln.count("\t") >= 2]
        for rel in paths:
            for one in re.split(r" => ", rel.replace("{", "").replace("}", "")):
                check_path(root, one, allowed)
        code, out = await factory_pc.git(root, "apply", "--whitespace=nowarn", tmp)
        if code != 0:
            return {"malformed": True, "changed": [], "why": "The diff doesn't fit the files as they are now. " + out[-300:]}
        factory_pc.log({"kind": "patch", "repo": name, "ticket": int(tid), "files": paths})
        return {"format": "diff", "changed": sorted(paths)}
    finally:
        os.unlink(tmp)


async def api_files(request):
    b = await factory_pc._body(request)
    return web.json_response(await list_files(request.match_info["name"], *factory_pc._ticket(b)))


async def api_read(request):
    b = await factory_pc._body(request)
    return web.json_response(read_files(request.match_info["name"], *factory_pc._ticket(b), b.get("paths")))


async def api_apply(request):
    b = await factory_pc._body(request)
    return web.json_response(await apply(request.match_info["name"], *factory_pc._ticket(b), b.get("allowed"), str(b.get("reply") or "")))


def routes():
    p = "/api/factory/repos/{name}/"
    return [web.post(p + "files", api_files), web.post(p + "read", api_read), web.post(p + "apply", api_apply)]
