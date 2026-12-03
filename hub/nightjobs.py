# Research Hub - night jobs: heavy but useful local jobs, run one after another while you sleep, so the week's
# Claude allowance gets used before it resets.
#
#   hub\.venv\Scripts\python hub\nightjobs.py run            run every job that is switched on
#   hub\.venv\Scripts\python hub\nightjobs.py run --only ID  just that one
#   hub\.venv\Scripts\python hub\nightjobs.py list           the jobs, and whether each can run
#   hub\.venv\Scripts\python hub\nightjobs.py last           how the last run went
#
# Nothing runs this by itself. README.md has the schtasks line that turns on a weekly run; Hari picks the day/time.
#
# The list is nightjobs.json next to this file (written with the defaults on first use, never committed). Each job:
#   {"id", "name", "command": [program, args...], "cwd", "timeout" (seconds), "enabled", "description"}
#
# Safety rules, on purpose:
#   - Local jobs only. A job is refused if its program is a shell or a tool that reaches out (git, gh, curl, ssh,
#     powershell, cmd, ...) or if any argument is a word like push / publish / upload / deploy / send / email.
#     Jobs never send email, post, or push git. This is a seatbelt, not a sandbox: the list itself needs the PC.
#   - No shell: the program gets its arguments directly.
#   - Each job has a timeout; a job that runs over is stopped with everything it started.
#   - One run at a time (night_runs/running.lock).
#   - Results go to night_runs/runs.jsonl (last RUNS_KEEP runs, output tails only). GET /api/night-jobs shows them.
#   - Waits while the PC is busy: before each job, if the CPU is over CPU_BUSY %, it checks again every CHECK_EVERY
#     seconds and gives up after CPU_MAX_WAIT; the job (and the ones after it) are then logged as "held", not run.
#     It never stops or kills anything to make room.
#   - Waits while the Claude plan is nearly used up: when the allowance snapshot (claude_limits.py, from the status
#     line) shows the 5-hour window at ALLOWANCE_HOLD % or more, it waits for that window to reset if that's within
#     ALLOWANCE_MAX_WAIT, and otherwise holds the jobs. A job with "hold_for_allowance": false skips this check.
#     No snapshot, or an old one, means no allowance hold.

import argparse
import datetime
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path

from aiohttp import web

import claude_limits

HERE = Path(__file__).parent
JOBS_FILE = HERE / "nightjobs.json"
DATA = HERE / "night_runs"
RUNS_KEEP = 60
OUTPUT_KEEP = 6000
LOCK_STALE = 12 * 3600
ROOT = HERE.parent.parent            # C:\Users\sokku\KindKoalas


def _env_num(name, default):
    try:
        return float(os.environ.get(name) or default)
    except ValueError:
        return float(default)


CPU_BUSY = _env_num("PIHUB_NIGHT_CPU_BUSY", 80)                # % CPU above which the PC counts as busy
ALLOWANCE_HOLD = _env_num("PIHUB_NIGHT_ALLOWANCE_HOLD", 85)    # % of the 5-hour Claude window
CHECK_EVERY = 60
CPU_MAX_WAIT = 45 * 60
ALLOWANCE_MAX_WAIT = 75 * 60

DEFAULT_JOBS = [
    {"id": "office_tests", "name": "Office test suite", "enabled": True,
     "command": ["python", "-m", "unittest", "-q"], "cwd": str(ROOT / "detceti" / "kindkoala" / "tests"), "timeout": 1800,
     "description": "The Kind Koala office's own tests (fakes only, nothing is sent)."},
    {"id": "graphify_update", "name": "Refresh the code map", "enabled": True,
     "command": ["graphify", "update", "."], "cwd": str(ROOT), "timeout": 1800,
     "description": "graphify update . in the KindKoalas folder (AST only, no API cost)."},
]

BLOCKED_PROGRAMS = {"git", "gh", "curl", "wget", "ssh", "scp", "sftp", "rsync", "ftp", "tftp", "telnet", "nc", "ncat",
                    "cmd", "powershell", "pwsh", "bash", "sh", "zsh", "wsl", "schtasks", "at", "start", "explorer",
                    "twine", "msiexec", "reg", "net", "sc", "mail", "sendmail", "outlook"}
BLOCKED_WORDS = {"push", "publish", "upload", "deploy", "send", "post", "email", "mail", "tweet", "release"}


class JobError(Exception):
    pass


def _lock_file():
    return DATA / "running.lock"


def _log_file():
    return DATA / "runs.jsonl"


# ---------------- the list ----------------

def load_jobs():
    if not JOBS_FILE.exists():
        JOBS_FILE.write_text(json.dumps(DEFAULT_JOBS, indent=2), encoding="utf-8")
    try:
        jobs = json.loads(JOBS_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise JobError(f"{JOBS_FILE.name} has a mistake on line {e.lineno}: {e.msg}")
    if not isinstance(jobs, list):
        raise JobError(f"{JOBS_FILE.name} should be a list of jobs")
    return [j for j in jobs if isinstance(j, dict) and j.get("id")]


def problem(job):
    """Why this job may not run, or "" if it may."""
    argv = job.get("command")
    if not isinstance(argv, list) or not argv or not all(isinstance(a, str) and a for a in argv):
        return "Its command should be a list like [\"python\", \"-m\", \"unittest\"]"
    prog = re.sub(r"\.(exe|cmd|bat|com|ps1)$", "", Path(argv[0]).name.lower())
    if prog in BLOCKED_PROGRAMS:
        return f"{argv[0]} isn't allowed in night jobs (local jobs only: no shells, git, or network tools)"
    word = next((a for a in argv[1:] if a.lower().lstrip("-") in BLOCKED_WORDS), None)
    if word:
        return f"The argument {word!r} isn't allowed in night jobs (they never send, post, or push)"
    if not shutil.which(argv[0]) and not Path(argv[0]).is_file():
        return f"The PC can't find the program {argv[0]!r}"
    cwd = job.get("cwd")
    if cwd and not Path(cwd).is_dir():
        return f"The folder {cwd} doesn't exist"
    try:
        if float(job.get("timeout", 600)) <= 0:
            return "Its timeout should be more than 0 seconds"
    except (TypeError, ValueError):
        return "Its timeout should be a number of seconds"
    return ""


def public(job):
    return {"id": job["id"], "name": job.get("name") or job["id"], "description": job.get("description", ""),
            "command": " ".join(job.get("command") or []), "cwd": job.get("cwd", ""), "timeout": job.get("timeout", 600),
            "enabled": job.get("enabled") is not False, "problem": problem(job)}


# ---------------- running ----------------

def _stop_tree(proc):
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            proc.kill()


def _cpu_times():
    """(busy, total) CPU time since boot, or None where it can't be read. Standard library only."""
    if os.name == "nt":
        import ctypes
        idle, kernel, user = ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong()
        if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
            return None
        total = kernel.value + user.value                 # kernel time includes idle time
        return total - idle.value, total
    try:
        f = [int(x) for x in Path("/proc/stat").read_text().splitlines()[0].split()[1:]]
    except (OSError, ValueError, IndexError):
        return None
    idle = f[3] + (f[4] if len(f) > 4 else 0)
    return sum(f) - idle, sum(f)


def cpu_percent(sample=1.0):
    """How busy the whole CPU was over `sample` seconds, 0-100, or None if it can't be told."""
    a = _cpu_times()
    time.sleep(sample)
    b = _cpu_times()
    if not a or not b or b[1] <= a[1]:
        return None
    return round(100.0 * (b[0] - a[0]) / (b[1] - a[1]), 1)


# Swapped out by the tests, so they don't wait or depend on how busy the machine is.
_cpu = cpu_percent
_sleep = time.sleep
_clock = time.time


def _allowance():
    """The 5-hour Claude window from the status line snapshot, or None (no snapshot, or it's old)."""
    return claude_limits.current(claude_limits.read(), _clock()).get("five_hour")


def wait_until_free(job, say=None):
    """Wait while the PC is busy or the Claude allowance is nearly used. Never stops anything.
    -> (go, waited_seconds, notes): go False means give up and hold the job."""
    start, notes, said = _clock(), [], set()

    def note(key, text):
        if key not in said:
            said.add(key)
            notes.append(text)
            if say:
                say(f"[night] {job['id']}: {text}")

    while True:
        now = _clock()
        waited = now - start
        five = _allowance() if job.get("hold_for_allowance") is not False else None
        if five and five["used"] >= ALLOWANCE_HOLD:
            resets_in = five["resets_at"] - now
            if waited + resets_in > ALLOWANCE_MAX_WAIT:
                note("allow-give-up", f"Claude's 5-hour allowance is at {five['used']:g}% (hold at {ALLOWANCE_HOLD:g}%) and "
                                      f"doesn't reset for {resets_in / 60:.0f} min, so this job was held, not run.")
                return False, round(waited, 1), notes
            note("allow", f"waiting: Claude's 5-hour allowance is at {five['used']:g}%, it resets in {resets_in / 60:.0f} min")
            _sleep(max(1.0, min(CHECK_EVERY, resets_in + 5)))
            continue
        cpu = _cpu()
        if cpu is not None and cpu > CPU_BUSY:
            if waited >= CPU_MAX_WAIT:
                note("cpu-give-up", f"The PC stayed busy (CPU {cpu:g}%, over {CPU_BUSY:g}%) for {waited / 60:.0f} min, "
                                    "so this job was held, not run. Nothing was stopped.")
                return False, round(waited, 1), notes
            note("cpu", f"waiting: the PC is busy (CPU {cpu:g}%, over {CPU_BUSY:g}%); checking every {CHECK_EVERY} s")
            _sleep(CHECK_EVERY)
            continue
        if notes and say:
            say(f"[night] {job['id']}: free after {waited / 60:.1f} min")
        return True, round(waited, 1), notes


def run_job(job):
    started = time.time()
    out = {"id": job["id"], "name": job.get("name") or job["id"], "started": started}
    why = problem(job)
    if why:
        return out | {"status": "skipped", "output": why, "seconds": 0.0}
    timeout = float(job.get("timeout", 600))
    env = dict(os.environ, PIHUB_NIGHT_JOB="1", PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
    kw = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt" else {"start_new_session": True}
    try:
        proc = subprocess.Popen(job["command"], cwd=job.get("cwd") or None, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, **kw)
    except OSError as e:
        return out | {"status": "error", "output": f"Couldn't start it: {e}", "seconds": round(time.time() - started, 1)}
    try:
        text, _ = proc.communicate(timeout=timeout)
        status = "passed" if proc.returncode == 0 else "failed"
    except subprocess.TimeoutExpired:
        _stop_tree(proc)
        try:
            text, _ = proc.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            text = b""
        status = "timed_out"
    text = (text or b"").decode("utf-8", errors="replace")
    if status == "timed_out":
        text += f"\n[stopped after {timeout:g} seconds]"
    return out | {"status": status, "exit_code": proc.returncode, "seconds": round(time.time() - started, 1),
                  "output": text[-OUTPUT_KEEP:] or "(no output)"}


def _take_lock():
    DATA.mkdir(parents=True, exist_ok=True)
    lock = _lock_file()
    if lock.exists() and time.time() - lock.stat().st_mtime < LOCK_STALE:
        raise JobError("Night jobs are already running (night_runs/running.lock). Delete that file if a run crashed.")
    lock.write_text(str(os.getpid()), encoding="utf-8")


def _save(run):
    log = _log_file()
    lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    lines = (lines + [json.dumps(run, ensure_ascii=False)])[-RUNS_KEEP:]
    log.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_all(only=None, say=None):
    """Run the switched-on jobs one by one. Returns the run record (also saved to night_runs/runs.jsonl)."""
    jobs = [j for j in load_jobs() if (j["id"] == only if only else j.get("enabled") is not False)]
    if only and not jobs:
        raise JobError(f"No night job called {only!r}")
    _take_lock()
    run = {"id": uuid.uuid4().hex[:8], "started": time.time(), "jobs": []}
    try:
        held = None                     # once one job gives up waiting, the rest are held for the same reason
        for job in jobs:
            if say:
                say(f"[night] {job['id']} ...")
            if held is None and not problem(job):
                go, waited, notes = wait_until_free(job, say)
                if not go:
                    held = notes[-1] if notes else "Held."
            else:
                waited, notes = 0.0, []
            if held is not None:
                res = {"id": job["id"], "name": job.get("name") or job["id"], "started": time.time(), "status": "held",
                       "seconds": 0.0, "waited": waited, "output": held}
            else:
                res = run_job(job) | ({"waited": waited, "note": "; ".join(notes)} if notes else {})
            run["jobs"].append(res)
            if say:
                say(f"[night] {job['id']}: {res['status']} in {res['seconds']}s")
    finally:
        run["finished"] = time.time()
        run["ok"] = bool(run["jobs"]) and all(j["status"] == "passed" for j in run["jobs"])
        _save(run)
        _lock_file().unlink(missing_ok=True)
    return run


def runs(limit=10):
    log = _log_file()
    if not log.exists():
        return []
    out = []
    for line in log.read_text(encoding="utf-8").splitlines()[-limit:]:
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return list(reversed(out))


def running():
    lock = _lock_file()
    return lock.exists() and time.time() - lock.stat().st_mtime < LOCK_STALE


# ---------------- the hub route (read only: the jobs run from the scheduler or the command line) ----------------

async def api_night_jobs(request):
    try:
        jobs, error = [public(j) for j in load_jobs()], ""
    except JobError as e:
        jobs, error = [], str(e)
    history = runs(8)
    last = history[0] if history else None
    if last:
        last = last | {"jobs": [j | {"output": (j.get("output") or "")[-2000:]} for j in last.get("jobs", [])]}
    return web.json_response({"jobs": jobs, "error": error, "running": running(), "last": last,
                              "holds": {"cpu_busy": CPU_BUSY, "cpu_max_wait": CPU_MAX_WAIT, "allowance_hold": ALLOWANCE_HOLD},
                              "history": [{k: r.get(k) for k in ("id", "started", "finished", "ok")} for r in history]})


def routes():
    return [web.get("/api/night-jobs", api_night_jobs)]


# ---------------- command line ----------------

def _when(t):
    return datetime.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M") if t else "?"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Pi Hub night jobs: heavy local jobs, one after another, with timeouts.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run the switched-on jobs now")
    r.add_argument("--only", help="run just this job id (even if it is switched off)")
    sub.add_parser("list", help="show the jobs")
    sub.add_parser("last", help="show how the last run went")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "list":
            for j in load_jobs():
                p = public(j)
                print(f"{p['id']:<18} {'on ' if p['enabled'] else 'off'} {p['command']}  ({p['cwd'] or '.'})"
                      + (f"\n{'':<22}cannot run: {p['problem']}" if p["problem"] else ""))
            return 0
        if a.cmd == "last":
            last = (runs(1) or [None])[0]
            if not last:
                print("No night run yet.")
                return 0
            print(f"Run {last['id']} at {_when(last.get('started'))}: {'all passed' if last.get('ok') else 'not all passed'}")
            for j in last.get("jobs", []):
                print(f"  {j['id']:<18} {j['status']:<9} {j.get('seconds', 0)}s"
                      + (f"  (waited {j['waited'] / 60:.0f} min)" if j.get("waited") else "")
                      + (f"\n{'':<20}{j['output']}" if j["status"] == "held" else ""))
            return 0 if last.get("ok") else 1
        run = run_all(a.only, say=print)
        return 0 if run["ok"] else 1
    except JobError as e:
        print(f"Night jobs: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    if sys.stdout:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
