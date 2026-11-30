# Research Hub - the extra flow routes: brain health and stand-ins, closing, rematches, exports, and the
# saved presets (Grant check, Persona reviews). Kept apart from app.py so it only needs one line there.
#
#   GET  /api/flow-health?project=        each subscription brain: ready, or at its limit / not signed in, and until when
#   POST /api/flow-health                 {project, order, on} the fallback order; {engine, clear: true} "it's fixed, try it again"
#   GET  /api/flow-presets?project=       the saved templates and whether their team is set up
#   POST /api/flow-presets/setup          {project, preset} adds the preset's teammates (subscription brains) if missing
#   POST /api/flow-facts                  {path} reads a facts block from a .md/.txt file on this Pi
#   POST /api/flows/{id}/archive          {on} close a finished flow (or bring it back)
#   POST /api/flows/{id}/rematch          the same question again, roles swapped for a debate or grant check
#   POST /api/flows/{id}/export           keep the transcript in the project's notes and the summary in its notebook
#   POST /api/flows/{id}/steer            {text} Hari's note mid-run ("Ask me mid-run"): every later step follows it
#   POST /api/flows/{id}/audit            {engine?} check the final answer's claims against the sources (claimaudit.py)
#
# Nothing here sends anything outside: a preset is just a team and a flow.

import time

from aiohttp import web

import brainhealth
import flows

PRESETS = {
    "grant": {"name": "Grant check (internal)", "kind": "grant",
              "what": "Claude drafts from your facts block only. A rival plays a skeptical funder who flags every claim the facts don't back. Then a verdict. Nothing is sent anywhere.",
              "team": [{"name": "Grant drafter", "target": "cli:claude", "role": "drafts from the facts only",
                        "orders": "Use only the facts block you are given. Mark anything it doesn't say as TODO(what is missing). Never invent figures, names, EINs or outcomes."},
                       {"name": "Skeptical funder", "target": "cli:gemini", "role": "funder reviewer",
                        "orders": "You are a careful, skeptical program officer. Flag every claim the facts block does not support. Be specific and fair."}]},
    "personas": {"name": "Persona reviews", "kind": "personas", "personas": list(flows.PERSONAS),
                 "what": "One draft (a page, a flyer, a letter) read in turn by a parent, a teacher and a donor, then a combined verdict. One brain is enough.",
                 "team": [{"name": "Reader", "target": "cli:claude", "role": "plays each reader",
                           "orders": "Stay in the role you are given. Quote the exact words you react to."}]},
}


def _db(request):
    return request.app["db"]()


async def health(request):
    project = request.query.get("project") or "General"
    with _db(request) as c:
        return web.json_response({"brains": brainhealth.health(c), "fallback": brainhealth.settings(c, project), "names": brainhealth.NAMES})


async def health_set(request):
    body = await request.json()
    project = body.get("project") or "General"
    with _db(request) as c:
        if body.get("clear"):
            if body.get("engine") not in brainhealth.NAMES:
                raise flows.FlowError("Pick a brain")
            brainhealth.mark_ok(c, body["engine"])
        else:
            brainhealth.save_settings(c, project, body.get("order"), body.get("on", True))
        return web.json_response({"brains": brainhealth.health(c), "fallback": brainhealth.settings(c, project)})


def _team_has(c, project, target):
    return c.execute("SELECT 1 FROM members WHERE project = ? AND kind = 'brain' AND target = ? LIMIT 1", (project, target)).fetchone() is not None


async def presets(request):
    project = request.query.get("project") or "General"
    with _db(request) as c:
        out = []
        for key, p in PRESETS.items():
            missing = [m["name"] for m in p["team"] if not _team_has(c, project, m["target"])]
            out.append({"id": key, "name": p["name"], "kind": p["kind"], "what": p["what"], "personas": p.get("personas"), "missing": missing})
        return web.json_response({"presets": out})


async def preset_setup(request):
    body = await request.json()
    project, key = body.get("project") or "General", body.get("preset")
    if key not in PRESETS:
        raise flows.FlowError("Pick a preset")
    added = []
    with _db(request) as c:
        c.execute("INSERT OR IGNORE INTO projects (name) VALUES (?)", (project,))
        for m in PRESETS[key]["team"]:
            if not _team_has(c, project, m["target"]):
                c.execute("INSERT INTO members (project, name, kind, target, role, orders, created) VALUES (?,?,?,?,?,?,?)",
                          (project, m["name"], "brain", m["target"], m["role"], m["orders"], time.time()))
                added.append(m["name"])
    return web.json_response({"added": added})


async def facts_file(request):
    body = await request.json()
    return web.json_response({"facts": flows.load_facts(body.get("path"))})


async def archive(request):
    body = await request.json() if request.can_read_body else {}
    with _db(request) as c:
        return web.json_response({"flow": flows.archive(c, request.match_info["id"], body.get("on", True) is not False)})


async def rematch(request):
    with _db(request) as c:
        fid = flows.rematch(c, request.match_info["id"])
        flow = flows.get(c, fid)
        return web.json_response({"flow": flow, "preview": flows.preview(c, flow)})


async def export(request):
    with _db(request) as c:
        nid = flows.export(c, request.match_info["id"])
    return web.json_response({"note": nid, "said": "Saved to the project's notes and notebook"})


async def steer(request):
    body = await request.json()
    with _db(request) as c:
        return web.json_response({"flow": flows.add_steer(c, request.match_info["id"], body.get("text"))})


async def audit(request):
    body = await request.json() if request.can_read_body else {}
    with _db(request) as c:
        f = flows.get(c, request.match_info["id"])
        if f["status"] in ("review", "running"):
            raise flows.FlowError("Check the claims once it has finished.")
        if (f.get("audit") or {}).get("state") == "working":
            raise flows.FlowError("The claim check is already running.")
        flows.set_extra(c, f["id"], "audit", {"state": "working"})
    flows.start_audit(request.app, f["id"], body.get("engine"))
    return web.json_response({"started": True, "said": "Checking each claim against the sources…"})


def routes():
    return [
        web.get("/api/flow-health", health), web.post("/api/flow-health", health_set),
        web.get("/api/flow-presets", presets), web.post("/api/flow-presets/setup", preset_setup),
        web.post("/api/flow-facts", facts_file),
        web.post("/api/flows/{id}/archive", archive), web.post("/api/flows/{id}/rematch", rematch), web.post("/api/flows/{id}/export", export),
        web.post("/api/flows/{id}/steer", steer), web.post("/api/flows/{id}/audit", audit),
    ]
