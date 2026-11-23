# Research Hub - PC tasks: things the Pi (or your phone) may ask this PC to do.
#
# Safety rules, on purpose:
#   - Only tasks listed in tasks.json (next to this file) can run. Nothing else,
#     ever: there is no "run any command" route. Editing that file needs the PC itself.
#   - Values you type (a web address, a search word) are checked against the
#     task's pattern and passed straight to the program, never through a shell,
#     so they can't sneak in extra commands.
#   - Tasks marked "confirm": true must be tapped on screen; the Organizer can't run them alone.
#   - Every run is logged to task_runs.jsonl.
#
# Task types:
#   builtin  - status, open_url, lock, screenshot, sleep (written in Python below)
#   command  - a program and its arguments, e.g. ["git", "-C", "C:/code/tars", "pull"].
#              {name} in an argument is replaced by the value typed for that input.

import asyncio
import ctypes
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import uuid
import webbrowser
from pathlib import Path

HERE = Path(__file__).parent
TASKS_FILE = HERE / "tasks.json"
RUN_LOG = HERE / "task_runs.jsonl"
SHOTS = HERE / "screens"
OUTPUT_KEEP = 8000
RUNS_KEEP = 30

DEFAULT_TASKS = [
    {"id": "status", "name": "PC status", "type": "builtin", "action": "status",
     "description": "Battery, memory, disk space and how long the PC has been on."},
    {"id": "open_url", "name": "Open a web page", "type": "builtin", "action": "open_url",
     "description": "Opens a link in the PC's browser.",
     "inputs": [{"name": "url", "label": "Web address", "pattern": r"^https?://\S+$"}]},
    {"id": "screenshot", "name": "Screenshot", "type": "builtin", "action": "screenshot",
     "description": "See what's on the PC screen right now."},
    {"id": "lock", "name": "Lock the PC", "type": "builtin", "action": "lock", "confirm": True,
     "description": "Locks the screen (you'll need your PC password to get back in)."},
    {"id": "sleep", "name": "Put the PC to sleep", "type": "builtin", "action": "sleep", "confirm": True,
     "description": "Sleeps the PC. The chat tabs stop until it wakes."},
    {"id": "git_pull_example", "name": "Example: update a code folder", "type": "command", "enabled": False,
     "command": ["git", "-C", "C:/path/to/your/repo", "pull"], "timeout": 120, "confirm": True,
     "description": "Turn this on and change the folder in hub/tasks.json to use it."},
]


class TaskError(Exception):
    pass


# ---------------- the task list ----------------

def load_tasks():
    if not TASKS_FILE.exists():
        TASKS_FILE.write_text(json.dumps(DEFAULT_TASKS, indent=2), encoding="utf-8")
    try:
        tasks = json.loads(TASKS_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise TaskError(f"tasks.json on the PC has a typo (line {e.lineno}). Fix it and try again.")
    return [t for t in tasks if isinstance(t, dict) and t.get("id")]


def public(t):
    return {"id": t["id"], "name": t.get("name", t["id"]), "description": t.get("description", ""),
            "inputs": [{k: i.get(k) for k in ("name", "label", "pattern")} for i in t.get("inputs", [])],
            "confirm": bool(t.get("confirm")), "type": t.get("type")}


def find(task_id):
    t = next((t for t in load_tasks() if t["id"] == task_id), None)
    if not t:
        raise TaskError(f"No task called {task_id!r} in tasks.json")
    if t.get("enabled") is False:
        raise TaskError(f"{t.get('name', task_id)} is switched off in tasks.json")
    return t


def check_inputs(t, given):
    """Every declared input must be given and match its pattern. Unknown inputs are refused."""
    given = given or {}
    declared = {i["name"]: i for i in t.get("inputs", [])}
    extra = set(given) - set(declared)
    if extra:
        raise TaskError(f"{t.get('name')} doesn't take: {', '.join(sorted(extra))}")
    out = {}
    for name, spec in declared.items():
        v = str(given.get(name, "")).strip()
        if not v:
            raise TaskError(f"Fill in: {spec.get('label', name)}")
        if len(v) > 2000 or (spec.get("pattern") and not re.fullmatch(spec["pattern"], v)):
            raise TaskError(f"That doesn't look like a valid {spec.get('label', name).lower()}")
        out[name] = v
    return out


# ---------------- builtins ----------------

def _windows_status():
    class MEM(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong), ("avail", ctypes.c_ulonglong),
                    ("tp", ctypes.c_ulonglong), ("ap", ctypes.c_ulonglong), ("tv", ctypes.c_ulonglong), ("av", ctypes.c_ulonglong), ("ae", ctypes.c_ulonglong)]

    class POWER(ctypes.Structure):
        _fields_ = [("ac", ctypes.c_byte), ("flag", ctypes.c_byte), ("pct", ctypes.c_byte), ("saver", ctypes.c_byte),
                    ("life", ctypes.c_ulong), ("full", ctypes.c_ulong)]
    m = MEM(); m.len = ctypes.sizeof(MEM)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    p = POWER(); ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(p))
    up = ctypes.windll.kernel32.GetTickCount64() / 1000
    battery = "no battery" if p.pct in (-1, 255) or p.flag == -128 else f"{p.pct}%{' charging' if p.ac == 1 else ' on battery'}"
    return {"memory_used_pct": m.load, "battery": battery, "uptime_h": round(up / 3600, 1)}


def status_text():
    info = {}
    try:
        info = _windows_status() if os.name == "nt" else {}
    except Exception:
        pass
    du = shutil.disk_usage(Path.home().anchor or "/")
    lines = [f"{platform.node()} ({platform.system()} {platform.release()})",
             f"Disk: {du.free / 1e9:.0f} GB free of {du.total / 1e9:.0f} GB"]
    if info:
        lines += [f"Memory: {info['memory_used_pct']}% used", f"Battery: {info['battery']}", f"On for: {info['uptime_h']} hours"]
    return "\n".join(lines)


SCREENSHOT_PS = (
    "Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
    "$b=[System.Windows.Forms.SystemInformation]::VirtualScreen;"
    "$bmp=New-Object System.Drawing.Bitmap $b.Width,$b.Height;"
    "$g=[System.Drawing.Graphics]::FromImage($bmp);"
    "$g.CopyFromScreen($b.Left,$b.Top,0,0,$bmp.Size);"
    "$bmp.Save($env:SHOT_PATH,[System.Drawing.Imaging.ImageFormat]::Png)"
)


async def builtin(run, t, values):
    action = t.get("action")
    if action == "status":
        return status_text()
    if action == "open_url":
        if not webbrowser.open(values["url"]):
            raise TaskError("The PC couldn't open a browser")
        return f"Opened {values['url']}"
    if action == "lock":
        if os.name != "nt":
            raise TaskError("Locking is only set up for Windows")
        ctypes.windll.user32.LockWorkStation()
        return "Locked"
    if action == "sleep":
        if os.name != "nt":
            raise TaskError("Sleep is only set up for Windows")
        # Answer first, then sleep a moment later so the reply gets back to the Pi.
        asyncio.get_running_loop().call_later(2, lambda: subprocess.Popen(
            ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)))
        return "Going to sleep in 2 seconds"
    if action == "screenshot":
        if os.name != "nt":
            raise TaskError("Screenshots are only set up for Windows")
        SHOTS.mkdir(exist_ok=True)
        for old in sorted(SHOTS.glob("*.png"))[:-10]:
            old.unlink()
        path = SHOTS / f"{time.strftime('%Y%m%d-%H%M%S')}-{run['id']}.png"
        code, out = await run_program(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", SCREENSHOT_PS], 30,
                                      env={**os.environ, "SHOT_PATH": str(path)})
        if code != 0 or not path.exists():
            raise TaskError("Screenshot failed: " + out[-300:])
        run["file"] = path.name
        return "Screenshot taken"
    raise TaskError(f"Unknown builtin {action!r}")


# ---------------- running ----------------

runs = {}   # run id -> {id, task, name, status, output, started, finished, file}


async def run_program(argv, timeout, env=None, cwd=None):
    """Run a program (no shell). Returns (exit code, combined output). Kills it after `timeout` seconds."""
    proc = await asyncio.create_subprocess_exec(
        *argv, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, stdin=asyncio.subprocess.DEVNULL,
        env=env, cwd=cwd, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise TaskError(f"Stopped after {timeout} seconds (took too long)")
    return proc.returncode, out.decode(errors="replace")


def log(entry):
    with RUN_LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


async def _execute(run, t, values):
    try:
        if t.get("type") == "builtin":
            run["output"] = await builtin(run, t, values)
            run["status"] = "done"
        elif t.get("type") == "command":
            argv = [str(a).format(**values) if values else str(a) for a in t["command"]]
            if not shutil.which(argv[0]) and not Path(argv[0]).exists():
                raise TaskError(f"The PC can't find the program {argv[0]!r}")
            code, out = await run_program(argv, float(t.get("timeout", 120)), cwd=t.get("cwd"))
            run["output"] = out[-OUTPUT_KEEP:] or "(no output)"
            run["status"] = "done" if code == 0 else "failed"
            run["exit_code"] = code
        else:
            raise TaskError(f"Unknown task type {t.get('type')!r}")
    except TaskError as e:
        run.update(status="failed", output=str(e))
    except Exception as e:
        run.update(status="failed", output=f"{type(e).__name__}: {e}")
    run["finished"] = time.time()
    log({k: v for k, v in run.items() if k != "output"} | {"output": (run.get("output") or "")[:500]})


def start(task_id, given, confirmed=False):
    """Check everything, then run in the background. Returns the run record straight away."""
    t = find(task_id)
    values = check_inputs(t, given)
    if t.get("confirm") and not confirmed:
        raise TaskError(f"{t.get('name')} needs you to tap Run on the screen")
    rid = uuid.uuid4().hex[:8]
    run = {"id": rid, "task": t["id"], "name": t.get("name", t["id"]), "inputs": values, "status": "running",
           "output": "", "started": time.time(), "finished": None, "file": None}
    runs[rid] = run
    while len(runs) > RUNS_KEEP:
        runs.pop(next(iter(runs)))
    asyncio.get_running_loop().create_task(_execute(run, t, values))
    return run


def shot_path(run_id):
    run = runs.get(run_id)
    if not run or not run.get("file"):
        raise TaskError("No screenshot for that run")
    return SHOTS / run["file"]
