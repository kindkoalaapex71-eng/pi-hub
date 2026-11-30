"""Playing a lesson the hands-on way: you try first, the hub checks, then it explains.

Ideas taken from how Brilliant teaches (none of its content, art or brand): every lesson opens with a problem, most
steps ask you to do something, a wrong answer gets an explanation of that exact mistake and another try, and "Show me"
is always there. Practice sets bring back what you missed first, mixed across lessons.

The Pi grades everything here, from the answers it keeps, so the screen never gets the answers until you've tried.
XP, the daily goal and the streak are worked out from your own tries: no leaderboard, no one else's numbers.

Kinds of question (the "ask" on a step):
  choice  pick one         multi   pick all that fit    number  type a number (with a tolerance)
  blank   fill the gap     order   put in order         sort    sort into groups
  slider  move a value; with a "plot" the graph redraws as you move it, with a "goal" you have to land on it
Old lessons with a "predict" step still play: it's a choice question.

Tables: lesson_tries (one row per question per play), lesson_xp (what earned XP, once a day each), lesson_practice.
"""
import json
import math
import random
import re
import time

from aiohttp import web

ASK_KINDS = ("choice", "multi", "number", "blank", "order", "sort", "slider")
ROLES = ("hook", "build", "check", "recap")
FUNCS = {"sqrt", "sin", "cos", "tan", "abs", "log", "ln", "exp", "pi", "e", "min", "max", "round"}
XP_FIRST, XP_RETRY, XP_LESSON, XP_PRACTICE = 10, 5, 20, 2
GOAL_PROBLEMS = 5
WEIGHTS = (0.5, 0.7, 0.85, 0.95, 1.0)           # the last 5 tries, oldest to newest
DONE_AT = 0.8
BADGES = [("first", "First lesson", "Finished a lesson"), ("streak7", "7-day streak", "Hit the daily goal 7 days running"),
          ("streak30", "30-day streak", "Hit the daily goal 30 days running"), ("run10", "10 in a row", "10 right first try in a row"),
          ("hundred", "100 problems", "Answered 100 problems"), ("level5", "Level 5", "Reached level 5")]


class PlayError(Exception):
    pass


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS lesson_tries (id INTEGER PRIMARY KEY, lesson_id INTEGER, step INTEGER, run INTEGER, mode TEXT, "
              "tries INTEGER DEFAULT 0, right INTEGER DEFAULT 0, right_first INTEGER DEFAULT 0, shown INTEGER DEFAULT 0, "
              "last TEXT DEFAULT '', at REAL, day TEXT, UNIQUE(lesson_id, step, run, mode))")
    c.execute("CREATE TABLE IF NOT EXISTS lesson_xp (id INTEGER PRIMARY KEY, day TEXT, kind TEXT, ref TEXT, xp INTEGER, at REAL, UNIQUE(day, kind, ref))")
    c.execute("CREATE TABLE IF NOT EXISTS lesson_practice (id INTEGER PRIMARY KEY, project TEXT, items TEXT, created REAL, done REAL)")


def day_of(ts):
    return time.strftime("%Y-%m-%d", time.localtime(ts))


# ---------------- cleaning what the brain wrote ----------------

def _clip(v, n):
    return " ".join(str(v if v is not None else "").split())[:n]


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _texts(raw, lo, hi, n_chars):
    out, seen = [], set()
    for x in raw if isinstance(raw, list) else []:
        if isinstance(x, (dict, list)) or x is None:
            continue
        t = _clip(x, n_chars)
        if t and t.lower() not in seen:
            seen.add(t.lower()); out.append(t)
    return out if lo <= len(out) <= hi else None


TOKEN = re.compile(r"\s*(?:(\d+\.?\d*|\.\d+)|([a-z]+)|([-+*/^(),]))")


def clean_expr(s, names=("x",)):
    """A formula the screen may draw: numbers, the given names, + - * / ^ ( ) and a few functions. None if anything else."""
    s = str(s or "").strip().lower().replace("**", "^").replace("×", "*").replace("÷", "/").replace("−", "-")
    if not s or len(s) > 80:
        return None
    pos, depth = 0, 0
    while pos < len(s):
        m = TOKEN.match(s, pos)
        if not m or m.end() == pos:
            return None
        if m.group(2) and m.group(2) not in FUNCS and m.group(2) not in names:
            return None
        if m.group(3) == "(":
            depth += 1
        elif m.group(3) == ")":
            depth -= 1
            if depth < 0:
                return None
        pos = m.end()
    return s if depth == 0 else None


def _choices(a, lo=2, hi=4):
    raw = a.get("choices") if isinstance(a.get("choices"), list) else []
    return _texts(raw, lo, hi, 120)


def _index(v, choices):
    if isinstance(v, bool):
        return None
    if isinstance(v, str) and not v.strip().lstrip("-").isdigit():
        low = [c.lower() for c in choices]
        return low.index(_clip(v, 120).lower()) if _clip(v, 120).lower() in low else None
    try:
        i = int(v)
    except (TypeError, ValueError):
        return None
    return i if 0 <= i < len(choices) else None


def clean_ask(a):
    """One question from the brain, checked. None when it can't be played."""
    if not isinstance(a, dict):
        return None
    kind = str(a.get("kind") or ("choice" if a.get("choices") else "")).lower()
    if kind not in ASK_KINDS:
        return None
    out = {"kind": kind, "ask": _clip(a.get("ask") or a.get("question") or "", 200)}
    for k, n in (("hint", 160), ("why", 300)):
        if _clip(a.get(k), n):
            out[k] = _clip(a.get(k), n)
    if kind == "choice":
        ch = _choices(a)
        ans = _index(a.get("answer"), ch) if ch else None
        if ans is None:
            return None
        out.update(choices=ch, answer=ans)
        wrong = a.get("wrong") if isinstance(a.get("wrong"), dict) else {}
        w = {str(i): _clip(wrong.get(str(i), wrong.get(i)), 200) for i in range(len(ch)) if i != ans and _clip(wrong.get(str(i), wrong.get(i)), 200)}
        if w:
            out["wrong"] = w
    elif kind == "multi":
        ch = _choices(a, 2, 6)
        raw = a.get("answer") if isinstance(a.get("answer"), list) else [a.get("answer")]
        ans = sorted({i for i in (_index(v, ch) for v in raw) if i is not None}) if ch else []
        if not ans:
            return None
        out.update(choices=ch, answer=ans)
    elif kind == "number":
        ans = _num(a.get("answer"))
        if ans is None:
            return None
        tol = _num(a.get("tol"))
        out.update(answer=ans, tol=abs(tol) if tol is not None else (0.0 if ans == int(ans) else round(abs(ans) * 0.01, 6)))
        if _clip(a.get("unit"), 12):
            out["unit"] = _clip(a.get("unit"), 12)
    elif kind == "blank":
        text = _clip(a.get("text") or out["ask"], 200)
        answers = _texts(a.get("answers") if isinstance(a.get("answers"), list) else [a.get("answer")], 1, 5, 60)
        if "___" not in text or not answers:
            return None
        out.update(text=text, answers=answers)
        out["ask"] = out["ask"] if out["ask"] and out["ask"] != text else "Fill the gap"
    elif kind == "order":
        items = _texts(a.get("items"), 3, 6, 80)
        if not items:
            return None
        out["items"] = items
    elif kind == "sort":
        buckets = _texts(a.get("buckets"), 2, 3, 30)
        if not buckets:
            return None
        items = []
        for it in a.get("items") if isinstance(a.get("items"), list) else []:
            if isinstance(it, dict) and _clip(it.get("t") or it.get("text"), 60):
                b = _index(it.get("b", it.get("bucket")), buckets)
                if b is not None:
                    items.append({"t": _clip(it.get("t") or it.get("text"), 60), "b": b})
        if not 3 <= len(items) <= 8:
            return None
        out.update(buckets=buckets, items=items)
    elif kind == "slider":
        v = a.get("var") if isinstance(a.get("var"), dict) else {}
        name = str(v.get("name") or "").strip().lower()
        lo, hi, step = _num(v.get("min")), _num(v.get("max")), _num(v.get("step"))
        if not re.fullmatch(r"[a-z]{1,8}", name) or name == "x" or name in FUNCS or lo is None or hi is None or not lo < hi:
            return None
        step = step if step and step > 0 and (hi - lo) / step <= 1000 else round((hi - lo) / 100, 6)
        start = _num(v.get("start"))
        start = start if start is not None and lo <= start <= hi else lo
        out["var"] = {"name": name, "min": lo, "max": hi, "step": step, "start": start}
        if a.get("plot") is not None:
            plot = clean_expr(a.get("plot"), ("x", name))
            if not plot:
                return None
            out["plot"] = plot
            rng = a.get("x") if isinstance(a.get("x"), list) and len(a.get("x")) == 2 else None
            xs = [_num(x) for x in rng] if rng else [None, None]
            out["x"] = xs if None not in xs and xs[0] < xs[1] else [-10, 10]
            pts = []
            for p in a.get("points") if isinstance(a.get("points"), list) else []:
                if isinstance(p, list) and len(p) == 2 and None not in (_num(p[0]), _num(p[1])):
                    pts.append([_num(p[0]), _num(p[1])])
            if pts:
                out["points"] = pts[:6]
        goal = a.get("goal") if isinstance(a.get("goal"), dict) else None
        if goal is not None:
            g = _num(goal.get("answer"))
            if g is None or not lo <= g <= hi:
                return None
            tol = _num(goal.get("tol"))
            out["goal"] = {"answer": g, "tol": abs(tol) if tol is not None else step / 2}
    if not out["ask"]:
        return None
    return out


def clean_graph(s):
    """A graph to show: up to 3 formulas in x and up to 6 points. None if it can't be drawn."""
    if not isinstance(s, dict):
        return None
    fns = [f for f in (clean_expr(x) for x in (s.get("fns") if isinstance(s.get("fns"), list) else [])[:3]) if f]
    pts = [[_num(p[0]), _num(p[1])] for p in (s.get("points") if isinstance(s.get("points"), list) else [])
           if isinstance(p, list) and len(p) == 2 and None not in (_num(p[0]), _num(p[1]))][:6]
    if not fns and not pts:
        return None
    rng = s.get("x") if isinstance(s.get("x"), list) and len(s.get("x")) == 2 else None
    xs = [_num(x) for x in rng] if rng else [None, None]
    return {"kind": "graph", "fns": fns, "points": pts, "x": xs if None not in xs and xs[0] < xs[1] else [-10, 10]}


def ask_of(step):
    """The question on a step, new style; an old "predict" step counts as a choice question."""
    if step.get("ask"):
        return step["ask"]
    p = step.get("predict")
    if p:
        return {"kind": "choice", "ask": p["ask"], "choices": p["choices"], "answer": p["answer"], **({"why": p["why"]} if p.get("why") else {})}
    return None


# ---------------- what the screen gets: no answers until you've tried ----------------

def _shuffled(n, seed):
    order = list(range(n))
    rnd = random.Random(seed)
    for _ in range(6):
        rnd.shuffle(order)
        if order != list(range(n)):
            break
    return order


def play_ask(a, seed=0):
    out = {k: v for k, v in a.items() if k not in ("answer", "wrong", "answers", "goal", "why")}
    if a["kind"] == "multi":
        out["picks"] = len(a["answer"])
    if a["kind"] == "order":
        out["items"] = [{"i": i, "t": a["items"][i]} for i in _shuffled(len(a["items"]), seed)]
    if a["kind"] == "sort":
        out["items"] = [{"i": i, "t": a["items"][i]["t"]} for i in _shuffled(len(a["items"]), seed)]
    if a["kind"] == "slider":
        out["goal"] = bool(a.get("goal"))
    return out


def play_step(step, seed=0):
    out = {k: step[k] for k in ("say", "show", "role") if k in step}
    a = ask_of(step)
    if a:
        out["ask"] = play_ask(a, seed)
    return out


def reveal(a):
    """The right answer, both for the screen to draw and in words."""
    k = a["kind"]
    if k == "choice":
        return {"answer": a["answer"], "words": a["choices"][a["answer"]]}
    if k == "multi":
        return {"answer": a["answer"], "words": ", ".join(a["choices"][i] for i in a["answer"])}
    if k == "number":
        return {"answer": a["answer"], "words": f"{a['answer']:g}" + (" " + a["unit"] if a.get("unit") else "")}
    if k == "blank":
        return {"answer": a["answers"][0], "words": a["text"].replace("___", a["answers"][0], 1)}
    if k == "order":
        return {"answer": list(range(len(a["items"]))), "words": " → ".join(a["items"])}
    if k == "sort":
        return {"answer": [it["b"] for it in a["items"]],
                "words": "; ".join(f"{b}: " + ", ".join(it["t"] for it in a["items"] if it["b"] == bi) for bi, b in enumerate(a["buckets"]))}
    g = a.get("goal")
    return {"answer": g["answer"] if g else None, "words": f"{a['var']['name']} = {g['answer']:g}" if g else ""}


def allowed(a):
    """Tries before the answer is shown. Two choices get one try, so you can't just tap both."""
    return 1 if a["kind"] == "choice" and len(a["choices"]) == 2 else 2


def _parse_number(v):
    s = str(v if v is not None else "").strip().replace(",", "").replace("−", "-")
    m = re.match(r"^(-?\d+(?:\.\d+)?)\s*/\s*(-?\d+(?:\.\d+)?)", s)
    if m and float(m.group(2)) != 0:
        return float(m.group(1)) / float(m.group(2))
    m = re.match(r"^-?(\d+(?:\.\d*)?|\.\d+)(?:e-?\d+)?", s)
    return float(m.group(0)) if m else None


def grade(a, response):
    """-> (right, a nudge about this exact answer). Never raises on a strange response: it's just not right."""
    k = a["kind"]
    try:
        if k == "choice":
            i = int(response)
            return i == a["answer"], "" if i == a["answer"] else a.get("wrong", {}).get(str(i), "")
        if k == "multi":
            got = sorted({int(x) for x in response})
            if got == a["answer"]:
                return True, ""
            missing, extra = len(set(a["answer"]) - set(got)), len(set(got) - set(a["answer"]))
            return False, " and ".join(p for p in (f"{missing} missing" if missing else "", f"{extra} that don't fit" if extra else "") if p).capitalize() + "."
        if k == "number":
            v = _parse_number(response)
            if v is None:
                return False, "That isn't a number."
            if abs(v - a["answer"]) <= a["tol"] + 1e-9:
                return True, ""
            return False, "Too high." if v > a["answer"] else "Too low."
        if k == "blank":
            import study
            said = str(response or "")
            for ans in a["answers"]:
                if re.sub(r"\W+", "", said.lower()) == re.sub(r"\W+", "", ans.lower()) or (len(ans) > 3 and study.fuzzy_grade(said, ans)["verdict"] == "right"):
                    return True, ""
            return False, ""
        if k == "order":
            got = [int(x) for x in response]
            if got == list(range(len(a["items"]))):
                return True, ""
            ok = sum(1 for p, x in enumerate(got) if p == x)
            return False, f"{ok} of {len(a['items'])} are in the right place."
        if k == "sort":
            got = [int(x) for x in response]
            want = [it["b"] for it in a["items"]]
            if got == want:
                return True, ""
            return False, f"{sum(1 for g, w in zip(got, want) if g == w)} of {len(want)} are in the right group."
        if k == "slider":
            g = a.get("goal")
            if not g:
                return True, ""
            v = float(response)
            if abs(v - g["answer"]) <= g["tol"] + 1e-9:
                return True, ""
            return False, "Too high." if v > g["answer"] else "Too low."
    except (TypeError, ValueError):
        return False, ""
    return False, ""


# ---------------- tries, XP, mistakes ----------------

def _lesson(c, lid):
    import lessons
    return lessons.get_lesson(c, lid)


def _award(c, kind, ref, xp, now):
    cur = c.execute("INSERT OR IGNORE INTO lesson_xp (day, kind, ref, xp, at) VALUES (?,?,?,?,?)", (day_of(now), kind, ref, xp, now))
    return xp if cur.rowcount else 0


def _file_mistake(c, L, step, a, last, now):
    """A first-try miss goes in the mistakes notebook, so it comes back in 1, 3, 7, 16 and 35 days. Lessons use minus
    the lesson id as the item, so they never clash with study items."""
    import study
    picked = last
    if a["kind"] in ("choice",):
        try:
            picked = a["choices"][int(last)]
        except (TypeError, ValueError, IndexError):
            pass
    wrong = f'In the lesson "{L["title"]}" you answered: {str(picked)[:200]}' if str(picked).strip() else f'In the lesson "{L["title"]}" you asked to be shown.'
    study._file_mistake(c, {"id": -int(L["id"]), "project": L.get("project") or "General"}, step, "lesson", a["ask"],
                        reveal(a)["words"] + (f" ({a['why']})" if a.get("why") else ""), wrong, now)


def check(c, lid, step, response=None, mode="lesson", run=None, show=False, now=None):
    """One try at a question. -> {right, done, tries, left, note, why?, answer?, xp}"""
    now = now or time.time()
    L = _lesson(c, lid)
    try:
        step = int(step)
    except (TypeError, ValueError):
        raise PlayError("That step is gone.")
    if not 0 <= step < len(L["steps"]) or not ask_of(L["steps"][step]):
        raise PlayError("That step has no question.")
    a = ask_of(L["steps"][step])
    mode = "practice" if mode == "practice" else "lesson"
    run = int(run) if run is not None else int(L.get("plays") or 0)
    row = c.execute("SELECT * FROM lesson_tries WHERE lesson_id = ? AND step = ? AND run = ? AND mode = ?", (L["id"], step, run, mode)).fetchone()
    if row and (row["right"] or row["shown"]):                      # already settled: say the same thing again
        return {"right": bool(row["right"]), "done": True, "tries": row["tries"], "left": 0, "note": "", "why": a.get("why", ""), "xp": 0, **reveal(a)}
    tries = row["tries"] if row else 0
    if show:
        right, note = False, ""
    else:
        if response is None or response == "" or response == []:
            raise PlayError("Answer first, or tap Show me.")
        right, note = grade(a, response)
        tries += 1
    done = right or show or tries >= allowed(a)
    first = bool(right and tries == 1)
    xp = 0
    if right:
        xp = _award(c, "q", f"{mode}:{L['id']}:{step}", (XP_FIRST if first else XP_RETRY) if mode == "lesson" else XP_PRACTICE, now)
    if mode == "lesson" and ((not show and not right and tries == 1) or (show and tries == 0)):     # a first-try miss, once
        _file_mistake(c, L, step, a, "" if show else response, now)
    last = json.dumps(response)[:400] if response is not None else ""
    if row:
        c.execute("UPDATE lesson_tries SET tries = ?, right = ?, right_first = ?, shown = ?, last = ?, at = ?, day = ? WHERE id = ?",
                  (tries, int(right), int(first), int(done and not right), last, now, day_of(now), row["id"]))
    else:
        c.execute("INSERT INTO lesson_tries (lesson_id, step, run, mode, tries, right, right_first, shown, last, at, day) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                  (L["id"], step, run, mode, tries, int(right), int(first), int(done and not right), last, now, day_of(now)))
    out = {"right": right, "done": done, "tries": tries, "left": 0 if done else allowed(a) - tries, "note": note, "xp": xp}
    if done:
        out.update(why=a.get("why", ""), **reveal(a))
    return out


def finish_play(c, lid, now=None):
    """The end of a play: score from first tries, XP for finishing (once a day per lesson), the next play starts fresh."""
    now = now or time.time()
    L = _lesson(c, lid)
    run = int(L.get("plays") or 0)
    asks = [i for i, s in enumerate(L["steps"]) if ask_of(s)]
    rows = {r["step"]: r for r in c.execute("SELECT * FROM lesson_tries WHERE lesson_id = ? AND run = ? AND mode = 'lesson'", (L["id"], run))}
    right = sum(1 for i in asks if rows.get(i) and rows[i]["right_first"])
    xp = _award(c, "lesson", str(L["id"]), XP_LESSON, now)
    c.execute("UPDATE lessons SET done = ?, score = ?, total = ?, plays = plays + 1, pos = 0, answers = '{}', updated = ? WHERE id = ?",
              (now, right, len(asks), now, L["id"]))
    began = min([r["at"] for r in rows.values()] or [now])
    gained = xp + c.execute("SELECT COALESCE(SUM(xp), 0) FROM lesson_xp WHERE kind = 'q' AND ref LIKE ? AND at >= ?", (f"lesson:{L['id']}:%", began)).fetchone()[0]
    return {"right": right, "total": len(asks), "xp": gained, "mastery": mastery(c, L["id"]), "stats": stats(c, now)}


# ---------------- mastery, streak, level ----------------

def mastery_of(results):
    """0..1 from first tries, newest counting most. One lucky answer can't max it: at most 0.5 after one, 0.8 after two."""
    last = list(results)[-len(WEIGHTS):]
    if not last:
        return None
    w = WEIGHTS[-len(last):]
    score = sum(wi * (1 if r else 0) for wi, r in zip(w, last)) / sum(w)
    return round(min(score, 0.5 if len(last) == 1 else 0.8 if len(last) == 2 else 1.0), 3)


def mastery(c, lid):
    rows = [r["right_first"] for r in c.execute("SELECT right_first FROM lesson_tries WHERE lesson_id = ? AND (right = 1 OR shown = 1) ORDER BY at", (int(lid),))]
    return mastery_of(rows)


def streak_of(goal_days, today):
    """(current streak, freezes left, best). One freeze is earned every 7 days running (2 at most) and covers a missed day."""
    if not goal_days:
        return 0, 0, 0
    import datetime
    d = datetime.date.fromisoformat(min(goal_days))
    end = datetime.date.fromisoformat(today)
    streak = freezes = best = 0
    while d <= end:
        key = d.isoformat()
        if key in goal_days:
            streak += 1
            best = max(best, streak)
            if streak % 7 == 0:
                freezes = min(2, freezes + 1)
        elif key != today:                            # today isn't missed yet
            if streak and freezes:
                freezes -= 1
            else:
                streak = 0
        d += datetime.timedelta(days=1)
    return streak, freezes, best


def level_of(xp):
    """Level n needs 100 * n * (n - 1) / 2 XP: 0, 100, 300, 600, 1000..."""
    n = int((1 + math.sqrt(1 + 8 * max(0, xp) / 100)) / 2)
    lo, hi = 100 * n * (n - 1) // 2, 100 * (n + 1) * n // 2
    return {"level": n, "from": lo, "to": hi, "into": xp - lo, "need": hi - lo}


def stats(c, now=None):
    now = now or time.time()
    today = day_of(now)
    total = c.execute("SELECT COALESCE(SUM(xp), 0) FROM lesson_xp").fetchone()[0]
    per_day = {r["day"]: r["n"] for r in c.execute("SELECT day, COUNT(*) AS n FROM lesson_tries WHERE right = 1 OR shown = 1 GROUP BY day")}
    lessons_day = {r["day"]: r["n"] for r in c.execute("SELECT day, COUNT(*) AS n FROM lesson_xp WHERE kind = 'lesson' GROUP BY day")}
    goal_days = {d for d in set(per_day) | set(lessons_day) if lessons_day.get(d, 0) >= 1 or per_day.get(d, 0) >= GOAL_PROBLEMS}
    streak, freezes, best = streak_of(goal_days, today)
    week_start = now - (time.localtime(now).tm_wday * 86400)
    wk = day_of(week_start)
    last_wk = day_of(week_start - 7 * 86400)
    week = c.execute("SELECT COALESCE(SUM(xp), 0) FROM lesson_xp WHERE day >= ?", (wk,)).fetchone()[0]
    last_week = c.execute("SELECT COALESCE(SUM(xp), 0) FROM lesson_xp WHERE day >= ? AND day < ?", (last_wk, wk)).fetchone()[0]
    firsts = [r["right_first"] for r in c.execute("SELECT right_first FROM lesson_tries WHERE right = 1 OR shown = 1 ORDER BY at")]
    run = best_run = 0
    for f in firsts:
        run = run + 1 if f else 0
        best_run = max(best_run, run)
    lv = level_of(total)
    have = {"first": bool(lessons_day), "streak7": best >= 7, "streak30": best >= 30, "run10": best_run >= 10,
            "hundred": len(firsts) >= 100, "level5": lv["level"] >= 5}
    return {"xp": total, "today_xp": c.execute("SELECT COALESCE(SUM(xp), 0) FROM lesson_xp WHERE day = ?", (today,)).fetchone()[0],
            "level": lv, "week": week, "last_week": last_week,
            "goal": {"lessons": lessons_day.get(today, 0), "problems": per_day.get(today, 0), "need_problems": GOAL_PROBLEMS,
                     "met": today in goal_days},
            "streak": {"days": streak, "freezes": freezes, "best": best}, "best_run": best_run, "run": run,
            "badges": [{"key": k, "name": n, "what": w, "have": have[k]} for k, n, w in BADGES]}


# ---------------- practice sets: weak spots first, mixed across lessons ----------------

def practice(c, project=None, lesson_id=None, n=5, now=None):
    now = now or time.time()
    if lesson_id:
        L = _lesson(c, lesson_id)
        pool = [L]
    else:
        import lessons
        pool = [_lesson(c, r["id"]) for r in c.execute("SELECT id FROM lessons WHERE project = ? ORDER BY updated DESC LIMIT 30", (project or "",))]
    cands = []
    for L in pool:
        m = mastery(c, L["id"])
        for i, s in enumerate(L["steps"]):
            if not ask_of(s) or s.get("role") == "recap":
                continue
            miss = c.execute("SELECT 1 FROM lesson_tries WHERE lesson_id = ? AND step = ? AND right_first = 0 AND (right = 1 OR shown = 1) "
                             "AND at > COALESCE((SELECT MAX(at) FROM lesson_tries WHERE lesson_id = ? AND step = ? AND right_first = 1), 0)",
                             (L["id"], i, L["id"], i)).fetchone()
            weak = 0 if miss else 1 if (m is not None and m < DONE_AT) else 2
            cands.append((weak, L["id"], i))
    if not cands:
        raise PlayError("No questions to practise yet. Play a lesson first.")
    rnd = random.Random(int(now))
    rnd.shuffle(cands)
    picked = []
    for weak in (0, 1, 2):                       # weak first; within a level, take one from each lesson in turn
        by_lesson = {}
        for w, lid, i in cands:
            if w == weak:
                by_lesson.setdefault(lid, []).append(i)
        while by_lesson and len(picked) < n:
            for lid in list(by_lesson):
                if len(picked) >= n:
                    break
                picked.append((lid, by_lesson[lid].pop(0)))
                if not by_lesson[lid]:
                    del by_lesson[lid]
    pid = c.execute("INSERT INTO lesson_practice (project, items, created) VALUES (?,?,?)", (project or "", json.dumps(picked), now)).lastrowid
    items = []
    for k, (lid, i) in enumerate(picked):
        L = next(x for x in pool if x["id"] == lid)
        st = play_step(L["steps"][i], seed=pid * 100 + k)
        items.append({"lesson": lid, "step": i, "title": L["title"], **({"show": st["show"]} if st.get("show") else {}), "ask": st["ask"]})
    return {"id": pid, "items": items}


def practice_finish(c, pid, now=None):
    now = now or time.time()
    r = c.execute("SELECT * FROM lesson_practice WHERE id = ?", (int(pid),)).fetchone()
    if not r:
        raise PlayError("That practice set is gone.")
    picked = json.loads(r["items"] or "[]")
    right = 0
    for lid, i in picked:
        t = c.execute("SELECT right_first FROM lesson_tries WHERE lesson_id = ? AND step = ? AND run = ? AND mode = 'practice'", (lid, i, r["id"])).fetchone()
        right += 1 if t and t["right_first"] else 0
    c.execute("UPDATE lesson_practice SET done = ? WHERE id = ?", (now, r["id"]))
    return {"right": right, "total": len(picked), "stats": stats(c, now)}


# ---------------- routes ----------------

def _err(fn):
    async def run(request):
        try:
            return web.json_response(await fn(request))
        except PlayError as e:
            return web.json_response({"error": str(e)}, status=400)
        except Exception as e:                      # lessons.LessonError and bad numbers
            if e.__class__.__name__ in ("LessonError", "ValueError", "TypeError"):
                return web.json_response({"error": str(e) or "That didn't work."}, status=400)
            raise
    return run


async def _body(request):
    try:
        b = await request.json()
    except Exception:
        b = {}
    return b if isinstance(b, dict) else {}


async def api_play(request):
    with request.app["db"]() as c:
        L = _lesson(c, request.query.get("id"))
        seed = int(L["id"]) * 1000 + int(L.get("plays") or 0)
        rows = {r["step"]: dict(r) for r in c.execute("SELECT * FROM lesson_tries WHERE lesson_id = ? AND run = ? AND mode = 'lesson'", (L["id"], int(L.get("plays") or 0)))}
        steps, done = [], {}
        for i, s in enumerate(L["steps"]):
            steps.append(play_step(s, seed + i))
            r = rows.get(i)
            if r and (r["right"] or r["shown"]):        # coming back mid-lesson: settled questions stay settled
                a = ask_of(s)
                done[str(i)] = {"right": bool(r["right"]), "done": True, "tries": r["tries"], "why": a.get("why", ""), **reveal(a)}
        out = {k: L[k] for k in ("id", "title", "project", "topic", "made_by", "pos", "plays", "done", "score", "total")}
        return {"lesson": {**out, "steps": steps, "settled": done, "mastery": mastery(c, L["id"])}, "stats": stats(c)}


async def api_check(request):
    b = await _body(request)
    with request.app["db"]() as c:
        out = check(c, b.get("id"), b.get("step"), b.get("response"), b.get("mode") or "lesson", b.get("run"), bool(b.get("show")))
        if b.get("pos") is not None and (b.get("mode") or "lesson") == "lesson":
            c.execute("UPDATE lessons SET pos = ?, updated = ? WHERE id = ?", (int(b["pos"]), time.time(), int(b["id"])))
        return out


async def api_finish(request):
    b = await _body(request)
    with request.app["db"]() as c:
        return finish_play(c, b.get("id"))


async def api_stats(request):
    with request.app["db"]() as c:
        return stats(c)


async def api_practice(request):
    b = await _body(request)
    with request.app["db"]() as c:
        return practice(c, b.get("project"), b.get("lesson") or None)


async def api_practice_finish(request):
    b = await _body(request)
    with request.app["db"]() as c:
        return practice_finish(c, b.get("id"))


def setup(app, db):
    with db() as c:
        init(c)
    app.add_routes([
        web.get("/api/lessons/play", _err(api_play)),
        web.post("/api/lessons/check", _err(api_check)),
        web.post("/api/lessons/finish_play", _err(api_finish)),
        web.get("/api/lessons/stats", _err(api_stats)),
        web.post("/api/lessons/practice", _err(api_practice)),
        web.post("/api/lessons/practice/finish", _err(api_practice_finish)),
    ])
