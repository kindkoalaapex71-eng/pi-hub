# Research Hub - Claude Code usage: tokens and cost per day for the last two weeks, and this week so far.
#
# Reads the PC's own Claude Code logs through ccusage (https://github.com/ryoppippi/ccusage), an offline CLI:
#   npx --yes ccusage@latest claude daily  --json --offline --since <14 days ago>
#   npx --yes ccusage@latest claude weekly --json --offline --last 2
# "claude daily" is "daily" limited to Claude Code (plain "daily" mixes in every coding CLI it finds).
# --offline uses ccusage's built-in prices instead of downloading the latest ones, and DO_NOT_TRACK=1 keeps its
# usage telemetry off, so nothing leaves the PC. The answer is kept for CACHE_SECONDS; a slow first read (npx
# fetching the package, ccusage reading every log) is shared by everyone asking at the same time.
#
# A third read, `claude blocks --json --offline --recent`, gives ccusage's 5-hour blocks: the active one has the
# current burn rate. With the real plan allowance (claude_limits.py, written by tools/claude_statusline.py) that turns
# into "runs out at": % used per hour = burn ($/h) x (% used / $ spent this block). Without the snapshot it falls back
# to a rough guess against your busiest recent block. All of it is worked out here; no outside service is asked.
#
# GET /api/claude-usage[?fresh=1] -> {ok, days[], week, totals, models[], checked, limits, forecast} or {ok: false, error}.
# Never a 500: when Node.js is missing or ccusage fails, the answer says so in plain words. A failed blocks read only
# leaves the forecast out.

import asyncio
import datetime
import json
import os
import shutil
import time

from aiohttp import web

import claude_limits
import pctasks

CACHE_SECONDS = 300
TIMEOUT = 240
DAYS = 14
BASE = None          # tests set a stand-in program here; None means npx with the package below
PACKAGE = "ccusage@latest"

cache = {"at": 0.0, "data": None}
_locks = {}


def _lock():
    loop = asyncio.get_running_loop()
    if loop not in _locks:
        _locks.clear()
        _locks[loop] = asyncio.Lock()
    return _locks[loop]


def _base():
    if BASE:
        return list(BASE)
    npx = shutil.which("npx")
    if not npx:
        raise pctasks.TaskError("Node.js isn't installed on the PC (no npx found), so Claude Code usage can't be read. "
                                "Install Node.js LTS from nodejs.org and try again.")
    return [npx, "--yes", PACKAGE]


async def _ccusage(args):
    env = dict(os.environ, DO_NOT_TRACK="1", NO_COLOR="1", CI="1")
    code, out = await pctasks.run_program(_base() + args, TIMEOUT, env=env)
    text = out.strip()
    start = text.find("{")
    if code != 0 or start < 0:
        last = next((l.strip() for l in reversed(text.splitlines()) if l.strip()), "")
        raise pctasks.TaskError(f"ccusage stopped with an error{': ' + last[:200] if last else ''}")
    try:
        return json.loads(text[start:])           # npm can print notices before the JSON
    except json.JSONDecodeError as e:
        raise pctasks.TaskError("ccusage gave an answer the hub couldn't read") from e


def _num(x):
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def _row(r):
    return {"input": int(_num(r.get("inputTokens"))), "output": int(_num(r.get("outputTokens"))),
            "cache_write": int(_num(r.get("cacheCreationTokens"))), "cache_read": int(_num(r.get("cacheReadTokens"))),
            "tokens": int(_num(r.get("totalTokens"))), "cost": round(_num(r.get("totalCost")), 2),
            "models": [m for m in r.get("modelsUsed") or [] if isinstance(m, str)]}


def summarise(daily, weekly, today=None):
    """The two ccusage answers as {days, week, totals, models}: every one of the last DAYS days (0 when unused)."""
    today = today or datetime.date.today()
    rows = (daily or {}).get("daily") or (daily or {}).get("data") or []
    by_day = {str(r.get("date") or r.get("period") or "")[:10]: r for r in rows if isinstance(r, dict)}
    days, models = [], {}
    for i in range(DAYS - 1, -1, -1):
        d = (today - datetime.timedelta(days=i)).isoformat()
        row = {"date": d} | _row(by_day.get(d, {}))
        days.append(row)
    for r in rows:
        for m in r.get("modelBreakdowns") or []:
            if isinstance(m, dict) and m.get("modelName"):
                models[m["modelName"]] = models.get(m["modelName"], 0) + _num(m.get("cost"))
    totals = {k: sum(d[k] for d in days) for k in ("input", "output", "cache_write", "cache_read", "tokens", "cost")}
    totals["cost"] = round(totals["cost"], 2)
    weeks = [w for w in (weekly or {}).get("weekly") or (weekly or {}).get("data") or [] if isinstance(w, dict)]
    weeks = [w for w in weeks if str(w.get("week") or w.get("period") or "")[:10] <= today.isoformat()]
    week = None
    if weeks:
        w = max(weeks, key=lambda x: str(x.get("week") or x.get("period") or ""))
        week = {"start": str(w.get("week") or w.get("period") or "")[:10]} | _row(w)
    return {"days": days, "week": week, "totals": totals,
            "models": [{"model": k, "cost": round(v, 2)} for k, v in sorted(models.items(), key=lambda x: -x[1])]}


def _when(s):
    try:
        return datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def blocks_of(answer):
    """ccusage's `blocks` answer -> {"active": {...} or None, "peak_cost": the most a recent finished block cost}."""
    rows = [b for b in (answer or {}).get("blocks") or [] if isinstance(b, dict) and not b.get("isGap")]
    active = next((b for b in rows if b.get("isActive")), None)
    done = [_num(b.get("costUSD")) for b in rows if not b.get("isActive")]
    out = {"active": None, "peak_cost": round(max(done), 2) if done else 0.0}
    if active:
        burn = active.get("burnRate") or {}
        out["active"] = {"start": _when(active.get("startTime")), "end": _when(active.get("endTime")),
                         "cost": round(_num(active.get("costUSD")), 2), "tokens": int(_num(active.get("totalTokens"))),
                         "cost_per_hour": round(_num(burn.get("costPerHour")), 2),
                         "tokens_per_minute": int(_num(burn.get("tokensPerMinute")))}
    return out


def forecast(blocks, windows, now=None):
    """Burn rate now, and when the 5-hour allowance runs out at that rate.

    basis "plan": the real % used from the status line snapshot, scaled by this block's spend.
    basis "busiest block": no snapshot, so the limit is guessed as your busiest recent finished block (rough).
    runs_out is None when there's nothing to go on; lasts is True when it runs out after the window resets anyway."""
    now = now or time.time()
    blk = (blocks or {}).get("active")
    if not blk or not blk.get("end") or blk["end"] <= now:
        return {"active": False}
    out = {"active": True, "cost_per_hour": blk["cost_per_hour"], "tokens_per_minute": blk["tokens_per_minute"],
           "block_cost": blk["cost"], "resets_at": blk["end"], "used": None, "pct_per_hour": None,
           "runs_out": None, "lasts": None, "basis": None}
    five = (windows or {}).get("five_hour")
    if five and blk["cost"] > 0 and five["used"] > 0:
        used, pph, out["basis"], out["resets_at"] = five["used"], blk["cost_per_hour"] * five["used"] / blk["cost"], "plan", five["resets_at"]
    elif (blocks or {}).get("peak_cost", 0) > blk["cost"] > 0:
        peak = blocks["peak_cost"]
        used, pph, out["basis"] = 100 * blk["cost"] / peak, 100 * blk["cost_per_hour"] / peak, "busiest block"
    else:
        return out
    out["used"], out["pct_per_hour"] = round(used, 1), round(pph, 1)
    if used >= 100:
        out["runs_out"], out["lasts"] = now, False
    elif pph > 0:
        out["runs_out"] = round(now + (100 - used) / pph * 3600)
        out["lasts"] = out["runs_out"] >= out["resets_at"]
    else:
        out["lasts"] = True
    return out


def _with_live(data):
    """The cached ccusage answer plus what changes minute to minute: the allowance snapshot and the forecast."""
    lim = claude_limits.status()
    return data | {"limits": lim, "codex_limits": claude_limits.codex_limits.status(),
                   "forecast": forecast(data.get("blocks"), lim.get("windows"))}


async def usage(fresh=False):
    if not fresh and cache["data"] and time.time() - cache["at"] < CACHE_SECONDS:
        return _with_live(cache["data"]) | {"cached": True}
    async with _lock():
        if not fresh and cache["data"] and time.time() - cache["at"] < CACHE_SECONDS:
            return _with_live(cache["data"]) | {"cached": True}       # someone else just fetched it
        since = (datetime.date.today() - datetime.timedelta(days=DAYS - 1)).strftime("%Y%m%d")
        try:     # one after the other: two npx installs of the same package at once can trip over each other
            daily = await _ccusage(["claude", "daily", "--json", "--offline", "--since", since])
            weekly = await _ccusage(["claude", "weekly", "--json", "--offline", "--last", "2"])
            data = {"ok": True, "checked": time.time()} | summarise(daily, weekly)
            try:     # the forecast is extra: without it the panel still shows the days
                data["blocks"] = blocks_of(await _ccusage(["claude", "blocks", "--json", "--offline", "--recent"]))
            except (pctasks.TaskError, OSError):
                data["blocks"] = None
        except pctasks.TaskError as e:
            return {"ok": False, "error": str(e), "checked": time.time()}
        except OSError as e:
            return {"ok": False, "error": f"The PC couldn't start ccusage ({type(e).__name__})", "checked": time.time()}
        cache.update(at=time.time(), data=data)
        return _with_live(data) | {"cached": False}


async def api_usage(request):
    return web.json_response(await usage(fresh=bool(request.query.get("fresh"))))


def routes():
    return [web.get("/api/claude-usage", api_usage), *claude_limits.routes()]     # + GET /api/claude-limits
