# Pi Hub - Tool kits: ten small tools for each realm (School, Research, Office, Projects). 2026-12-10.
#
# Two shapes of tool, both described by one entry in KITS:
#   list  - rows you add (a form made from the entry's fields), plus a summary worked out from those rows
#   calc  - a form you fill in and a worked answer; nothing is saved
# Every summary and answer is a set of answer blocks (pi/blocks.py), so the screen draws it with the same checked
# pieces the assistant uses: tiles, tables, charts, checklists, Copy, CSV, Pin to Boards.
# Nothing here calls an AI or the network, and nothing is ever sent anywhere. Numbers come only from what you typed.
# Deleted rows go to the recycle bin (pi/trash.py). Privacy: the Office forms ask for an organization or first name
# only; never put a student's name or health details in them.

import datetime
import json
import math
import re
import time
from decimal import Decimal, InvalidOperation

from aiohttp import web

import blocks

REALMS = ("school", "research", "office", "coding")
GRADES = {"A+": 4.0, "A": 4.0, "A-": 3.7, "B+": 3.3, "B": 3.0, "B-": 2.7, "C+": 2.3, "C": 2.0, "C-": 1.7, "D+": 1.3, "D": 1.0, "F": 0.0}
LEVEL_BONUS = {"Regular": 0.0, "Honors": 0.5, "AP / IB": 1.0}
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


class KitError(Exception):
    pass


def F(k, label, type="text", **more):
    return {"k": k, "label": label, "type": type, **more}


# ---------------- small helpers ----------------

def _date(s):
    try:
        return datetime.date.fromisoformat(str(s or "")[:10])
    except ValueError:
        return None


def _money(x):
    return ("-" if x < 0 else "") + f"${abs(x):,.2f}"


def _n(x, digits=2):
    if x is None:
        return "?"
    r = round(float(x), digits)
    return str(int(r)) if r == int(r) else f"{r:.{digits}f}".rstrip("0").rstrip(".")


def _lines(s):
    return [x.strip(" \t-*•") for x in str(s or "").splitlines() if x.strip(" \t-*•")]


def _numbers(s):
    out = []
    for tok in re.split(r"[\s,;]+", str(s or "").strip()):
        if not tok:
            continue
        try:
            v = float(tok)
        except ValueError:
            raise KitError(f"'{tok[:20]}' is not a number")
        if not math.isfinite(v):
            raise KitError("numbers must be ordinary numbers")
        out.append(v)
    return out[:500]


def _mean(v):
    return sum(v) / len(v)


def _sd(v):
    if len(v) < 2:
        return 0.0
    m = _mean(v)
    return math.sqrt(sum((x - m) ** 2 for x in v) / (len(v) - 1))


def _median(v):
    s = sorted(v)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def _betacf(a, b, x):
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > 1e-30 else 1e-30)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        for aa in (m * (b - m) * x / ((qam + m2) * (a + m2)), -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))):
            d = 1.0 + aa * d
            d = 1.0 / (d if abs(d) > 1e-30 else 1e-30)
            c = 1.0 + aa / c
            c = c if abs(c) > 1e-30 else 1e-30
            h *= d * c
        if abs(d * c - 1.0) < 3e-12:
            break
    return h


def _betai(a, b, x):
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def t_p(t, df):
    """Two-sided p for Student's t."""
    return _betai(df / 2.0, 0.5, df / (df + t * t))


def welch(a, b):
    va, vb = _sd(a) ** 2 / len(a), _sd(b) ** 2 / len(b)
    if va + vb == 0:
        return None
    t = (_mean(a) - _mean(b)) / math.sqrt(va + vb)
    df = (va + vb) ** 2 / ((va ** 2 / (len(a) - 1)) + (vb ** 2 / (len(b) - 1)))
    pooled = math.sqrt((_sd(a) ** 2 + _sd(b) ** 2) / 2)
    return {"t": t, "df": df, "p": t_p(t, df), "d": (_mean(a) - _mean(b)) / pooled if pooled else 0.0}


def round_sig(text, n):
    try:
        d = Decimal(str(text).replace(",", "").strip())
    except InvalidOperation:
        raise KitError("That isn't a number")
    if not d.is_finite():
        raise KitError("That isn't a number")
    if d == 0:
        return "0"
    n = max(1, min(int(n), 12))
    q = Decimal(1).scaleb(d.adjusted() - n + 1)
    r = d.quantize(q)
    return format(r, "f") if -6 < r.adjusted() < 9 else f"{r:.{n - 1}E}"


UNITS = {"m": ("length", 1.0), "cm": ("length", 0.01), "mm": ("length", 0.001), "km": ("length", 1000.0), "in": ("length", 0.0254),
         "ft": ("length", 0.3048), "mi": ("length", 1609.344), "g": ("mass", 1.0), "kg": ("mass", 1000.0), "mg": ("mass", 0.001),
         "lb": ("mass", 453.59237), "oz": ("mass", 28.349523125), "s": ("time", 1.0), "min": ("time", 60.0), "h": ("time", 3600.0),
         "L": ("volume", 1.0), "mL": ("volume", 0.001), "gal": ("volume", 3.785411784), "C": ("temp", 0), "F": ("temp", 0), "K": ("temp", 0)}


def convert(v, a, b):
    if a not in UNITS or b not in UNITS:
        raise KitError("Pick both units")
    if UNITS[a][0] != UNITS[b][0]:
        raise KitError(f"{a} is {UNITS[a][0]} and {b} is {UNITS[b][0]}; they can't be converted")
    if UNITS[a][0] == "temp":
        c = v if a == "C" else (v - 32) * 5 / 9 if a == "F" else v - 273.15
        return c if b == "C" else c * 9 / 5 + 32 if b == "F" else c + 273.15
    return v * UNITS[a][1] / UNITS[b][1]


E12 = [10, 12, 15, 18, 22, 27, 33, 39, 47, 56, 68, 82]


def e12_at_least(r):
    for dec in range(-1, 7):
        for v in E12:
            if v * 10 ** dec >= r - 1e-9:
                return v * 10 ** dec
    return r


def _ohms(r):
    return f"{_n(r / 1e6)} MΩ" if r >= 1e6 else f"{_n(r / 1000)} kΩ" if r >= 1000 else f"{_n(r)} Ω"


def _stat(label, value, sub=""):
    return {"label": label, "value": str(value), "sub": sub}


def _texts(title, text):
    """A long text as heading + text blocks of at most 1100 characters, cut at line ends."""
    out, cur = [{"type": "heading", "text": title}], ""
    for line in str(text).splitlines():
        if len(cur) + len(line) + 1 > 1100 and cur:
            out.append({"type": "text", "text": cur.strip()})
            cur = ""
        cur += line + "\n"
    if cur.strip():
        out.append({"type": "text", "text": cur.strip()})
    return out[:10]


# ---------------- School ----------------

def s_gpa(rows, ctx):
    pts = [(r, GRADES.get(r.get("grade"), 0.0), float(r.get("credits") or 1) or 1.0) for r in rows]
    cr = sum(p[2] for p in pts)
    un = sum(g * c for _, g, c in pts) / cr
    we = sum((g + (LEVEL_BONUS.get(r.get("level"), 0.0) if g > 0 else 0.0)) * c for r, g, c in pts) / cr
    low = min(pts, key=lambda p: p[1])
    out = [{"type": "stats", "items": [_stat("Unweighted GPA", f"{un:.2f}", "out of 4.0"), _stat("Weighted GPA", f"{we:.2f}", "Honors +0.5, AP/IB +1"), _stat("Credits", _n(cr))]}]
    if low[1] < 4.0:
        up = (4.0 - low[1]) * low[2] / cr
        out.append({"type": "callout", "tone": "tip", "text": f"Biggest lift: {low[0]['class']} ({low[0]['grade']}). Getting it to an A would add {up:.2f} to your GPA."})
    out.append({"type": "callout", "tone": "note", "text": "Schools count GPA in different ways. Check this against your transcript."})
    return out


def s_exams(rows, ctx):
    today, items, tl, heavy = ctx["today"], [], [], []
    for r in sorted(rows, key=lambda r: r.get("date") or "9"):
        d = _date(r.get("date"))
        if not d or d < today:
            continue
        left = (d - today).days
        hrs = float(r.get("hours") or 0)
        per = hrs / max(left, 1)
        tl.append({"when": f"{d.strftime('%a %b')} {d.day}", "what": f"{r['what']}: {left} day{'s' if left != 1 else ''} left" + (f", {_n(per, 1)} h a day" if hrs else "")})
        if hrs and per > 3:
            heavy.append(r["what"])
        items.append((left, hrs))
    if not tl:
        return [{"type": "callout", "tone": "good", "text": "No exams coming up."}]
    out = [{"type": "stats", "items": [_stat("Exams ahead", len(tl)), _stat("Next one in", f"{items[0][0]} d"), _stat("Study hours planned", _n(sum(h for _, h in items)))]},
           {"type": "timeline", "title": "Coming up", "items": tl}]
    if heavy:
        out.append({"type": "callout", "tone": "warning", "text": "More than 3 hours a day needed for: " + ", ".join(heavy) + ". Start today or trim the plan."})
    return out


def s_table(cols, keys, title=""):
    def fn(rows, ctx):
        return [{"type": "table", "title": title, "columns": cols, "rows": [[str(r.get(k) or "-") for k in keys] for r in rows[:20]]}]
    return fn


def s_timetable(rows, ctx):
    now = ctx["now"]
    day, hm = DAYS[now.weekday()], now.strftime("%H:%M")
    mine = sorted((r for r in rows if r.get("day") in (day, "Every day")), key=lambda r: r.get("start") or "")
    if not mine:
        return [{"type": "callout", "tone": "note", "text": f"Nothing on your timetable for {day}."}]
    cur = next((r for r in mine if (r.get("start") or "") <= hm < (r.get("end") or "")), None)
    nxt = next((r for r in mine if (r.get("start") or "") > hm), None)
    return [{"type": "stats", "items": [_stat("Now", cur["what"] if cur else "Free", (f"until {cur['end']}" + (f", {cur['room']}" if cur.get("room") else "")) if cur else ""),
                                        _stat("Next", nxt["what"] if nxt else "Done for today", (f"at {nxt['start']}" + (f", {nxt['room']}" if nxt.get("room") else "")) if nxt else "")]},
            {"type": "table", "title": f"Today ({day})", "columns": ["Time", "Class", "Room"], "rows": [[f"{r.get('start')}-{r.get('end')}", r["what"], r.get("room") or "-"] for r in mine]}]


def s_reading(rows, ctx):
    out = []
    for r in rows[:6]:
        total, at = float(r.get("pages") or 0), float(r.get("at") or 0)
        left, d = max(total - at, 0), _date(r.get("by"))
        days = (d - ctx["today"]).days if d else None
        sub = "finished" if left == 0 and total else (f"{math.ceil(left / max(days, 1))} pages a day" if days is not None and days >= 0 else "past its date" if days is not None else "no finish date")
        out.append(_stat(r["what"], f"{int(at)} / {int(total)}", sub))
    return [{"type": "stats", "items": out}]


def s_group(rows, ctx):
    today = ctx["today"]
    people, late = {}, []
    for r in rows:
        if r.get("status") != "Done":
            people[r.get("who") or "Nobody yet"] = people.get(r.get("who") or "Nobody yet", 0) + 1
            d = _date(r.get("due"))
            if d and d < today:
                late.append(f"{r['what']} ({r.get('who') or 'nobody'})")
    done = sum(1 for r in rows if r.get("status") == "Done")
    out = [{"type": "stats", "items": [_stat("Done", f"{done} of {len(rows)}")] + [_stat(k, v, "still open") for k, v in sorted(people.items())[:5]]}]
    if late:
        out.append({"type": "callout", "tone": "warning", "text": "Late: " + "; ".join(late[:6])})
    if "Nobody yet" in people:
        out.append({"type": "callout", "tone": "tip", "text": f"{people['Nobody yet']} task(s) have nobody on them."})
    return out


def c_outline(d, ctx):
    pts = _lines(d.get("points"))
    if not pts:
        raise KitError("Add at least one point, one per line")
    words = int(d.get("words") or 500)
    edge = max(40, round(words * 0.1 / 10) * 10)
    body = max(60, round((words - 2 * edge) / len(pts) / 10) * 10)
    steps = [{"title": f"Introduction (about {edge} words)", "detail": "Hook, a line of background, then your thesis: " + str(d["thesis"])[:300]}]
    for i, p in enumerate(pts[:8], 1):
        steps.append({"title": f"Body {i}: {p[:80]} (about {body} words)", "detail": "Topic sentence, evidence, explain how it proves the thesis, link to the next point."})
    steps.append({"title": f"Conclusion (about {edge} words)", "detail": "Restate the thesis in new words, sum up the points, end with why it matters."})
    out = [{"type": "steps", "title": f"Outline for {words} words", "items": steps}]
    if len(pts) < 2:
        out.append({"type": "callout", "tone": "tip", "text": "One point is thin. Most essays need two or three."})
    return out


def c_labreport(d, ctx):
    parts = [("Question", "question"), ("Hypothesis", "hypothesis"), ("Materials", "materials"), ("Method", "method"), ("Data", "data"), ("Analysis", "analysis"), ("Conclusion", "conclusion")]
    missing = [name for name, k in parts if not str(d.get(k) or "").strip()]
    text = "\n\n".join(f"{name}\n{str(d.get(k)).strip()}" for name, k in parts if str(d.get(k) or "").strip())
    out = []
    if missing:
        out.append({"type": "checklist", "title": "Still to write", "items": missing})
    hyp = str(d.get("hypothesis") or "").lower()
    if hyp and not ("if" in hyp and "then" in hyp):
        out.append({"type": "callout", "tone": "tip", "text": "A hypothesis is easiest to test as: If (what you change), then (what you expect), because (why)."})
    if str(d.get("conclusion") or "").strip() and "hypothesis" not in str(d.get("conclusion")).lower():
        out.append({"type": "callout", "tone": "tip", "text": "The conclusion should say whether the data supported the hypothesis."})
    if not missing:
        out.append({"type": "callout", "tone": "good", "text": f"All seven sections are there ({len(text.split())} words)."})
    return out + (_texts("Your report", text) if text else [])


def c_sigfig(d, ctx):
    raw = str(d.get("value") or "").strip()
    out = [_stat(f"{int(d.get('figs') or 3)} sig figs", round_sig(raw, d.get("figs") or 3))]
    a, b = d.get("from") or "-", d.get("to") or "-"
    if a != "-" or b != "-":
        v = convert(float(raw.replace(",", "")), a, b)
        out.append(_stat(f"{raw} {a} in {b}", round_sig(repr(v), max(int(d.get("figs") or 3), 3)), f"rounded; exact: {v:.6g}"))
    return [{"type": "stats", "items": out}]


# ---------------- Research ----------------

def s_runs(rows, ctx):
    groups = {}
    for r in rows:
        if r.get("result") is not None:
            groups.setdefault(r.get("what") or "?", []).append(float(r["result"]))
    if not groups:
        return None
    unit = next((r.get("unit") for r in rows if r.get("unit")), "") or ""
    names = list(groups)[:12]
    out = [{"type": "table", "title": "By condition", "columns": ["Condition", "Trials", "Average", "Spread (SD)", "Lowest", "Highest"],
            "rows": [[k, str(len(groups[k])), _n(_mean(groups[k])), _n(_sd(groups[k])), _n(min(groups[k])), _n(max(groups[k]))] for k in names]},
           {"type": "chart", "title": "Average by condition", "kind": "bar", "labels": [k[:40] for k in names], "values": [round(_mean(groups[k]), 4) for k in names], "unit": (" " + unit)[:12] if unit else ""}]
    thin = [k for k in names if len(groups[k]) < 3]
    if thin:
        out.append({"type": "callout", "tone": "warning", "text": "Fewer than 3 trials for: " + ", ".join(thin) + ". Judges look for at least 3, and more is better."})
    return out


def s_hypotheses(rows, ctx):
    count = {}
    for r in rows:
        count[r.get("status") or "Untested"] = count.get(r.get("status") or "Untested", 0) + 1
    out = [{"type": "stats", "items": [_stat(k, v) for k, v in count.items()]}]
    bare = [r["what"][:60] for r in rows if r.get("status") in ("Supported", "Not supported", "Mixed") and not str(r.get("evidence") or "").strip()]
    if bare:
        out.append({"type": "callout", "tone": "warning", "text": "Marked as decided but no evidence written down: " + "; ".join(bare[:4])})
    return out


def c_stats(d, ctx):
    a, b = _numbers(d.get("a")), _numbers(d.get("b"))
    if len(a) < 2:
        raise KitError("Group A needs at least 2 numbers")
    def row(name, v):
        return [name, str(len(v)), _n(_mean(v), 3), _n(_median(v), 3), _n(_sd(v), 3), f"{_n(min(v), 3)} to {_n(max(v), 3)}"]
    out = [{"type": "table", "title": "Summary", "columns": ["Group", "Count", "Average", "Median", "Spread (SD)", "Range"], "rows": [row("A", a)] + ([row("B", b)] if b else [])}]
    if b:
        if len(b) < 2:
            raise KitError("Group B needs at least 2 numbers, or leave it empty")
        w = welch(a, b)
        if w is None:
            out.append({"type": "callout", "tone": "note", "text": "Every number in each group is the same, so there is no spread to test."})
            return out
        size = "tiny" if abs(w["d"]) < 0.2 else "small" if abs(w["d"]) < 0.5 else "medium" if abs(w["d"]) < 0.8 else "large"
        out.append({"type": "stats", "items": [_stat("t", _n(w["t"], 3), "Welch's t-test"), _stat("p", f"{w['p']:.4f}" if w["p"] >= 0.0001 else "< 0.0001", f"df {_n(w['df'], 1)}"), _stat("Effect size d", _n(w["d"], 2), size)]})
        diff = _mean(a) - _mean(b)
        if w["p"] < 0.05:
            out.append({"type": "callout", "tone": "good", "text": f"A is {'higher' if diff > 0 else 'lower'} than B by {_n(abs(diff), 3)} on average. A gap this big would show up by chance less than 5% of the time (p = {w['p']:.3g}), so it counts as statistically significant."})
        else:
            out.append({"type": "callout", "tone": "note", "text": f"The averages differ by {_n(abs(diff), 3)}, but a gap that size could easily be chance (p = {w['p']:.3g}). That is not proof they are the same; more trials may settle it."})
        if min(len(a), len(b)) < 5:
            out.append({"type": "callout", "tone": "warning", "text": "With fewer than 5 numbers in a group, treat this test as a rough guide."})
    return out


def c_limits(d, ctx):
    text = str(d.get("text") or "")
    words = re.findall(r"\b[\w'’-]+\b", text)
    limit = int(d.get("limit") or 250)
    sents = [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]
    longest = max(sents, key=lambda s: len(s.split()), default="")
    over = len(words) - limit
    out = [{"type": "stats", "items": [_stat("Words", len(words), f"limit {limit}"), _stat("Over" if over > 0 else "Room left", abs(over)), _stat("Characters", len(text)),
                                       _stat("Out loud", f"{len(words) / 130:.1f} min", "at 130 words a minute")]}]
    out.append({"type": "callout", "tone": "warning" if over > 0 else "good", "text": f"{over} words over the limit. Cut them before you submit." if over > 0 else "Inside the limit."})
    if len(longest.split()) > 30:
        out.append({"type": "callout", "tone": "tip", "text": f"Longest sentence is {len(longest.split())} words. Split it: \"{longest[:160]}...\""})
    return out


def s_pitch(rows, ctx):
    lv = {"Shaky": 0, "OK": 0, "Solid": 0}
    for r in rows:
        lv[r.get("confidence") if r.get("confidence") in lv else "Shaky"] += 1
    blank = [r["what"][:80] for r in rows if not str(r.get("answer") or "").strip()]
    words = sum(len(str(r.get("answer") or "").split()) for r in rows)
    out = [{"type": "stats", "items": [_stat("Solid", lv["Solid"]), _stat("OK", lv["OK"]), _stat("Shaky", lv["Shaky"]), _stat("All answers out loud", f"{words / 130:.1f} min")]}]
    if blank:
        out.append({"type": "checklist", "title": "No answer written yet", "items": blank[:15]})
    return out


def c_chart(d, ctx):
    labels, values = [], []
    for line in _lines(d.get("data")):
        m = re.match(r"^(.*?)[\s,;:\t]+(-?[\d.,]+(?:e-?\d+)?)\s*$", line)
        if not m:
            raise KitError(f"Can't read '{line[:30]}'. Write a name, then a number, on each line")
        labels.append(m.group(1).strip()[:40] or "?")
        values.append(_numbers(m.group(2).replace(",", ""))[0])
    if not values:
        raise KitError("Paste one name and one number per line")
    labels, values = labels[:12], values[:12]
    hi, lo = max(range(len(values)), key=values.__getitem__), min(range(len(values)), key=values.__getitem__)
    return [{"type": "chart", "title": str(d.get("title") or "Chart")[:100], "kind": "line" if d.get("kind") == "Line" else "bar", "labels": labels, "values": values, "unit": (" " + str(d.get("unit")))[:12] if d.get("unit") else ""},
            {"type": "stats", "items": [_stat("Highest", _n(values[hi]), labels[hi]), _stat("Lowest", _n(values[lo]), labels[lo]), _stat("Average", _n(_mean(values)))]}]


def s_variables(rows, ctx):
    kinds = {"Independent": [], "Dependent": [], "Controlled": []}
    for r in rows:
        kinds.setdefault(r.get("kind") or "Controlled", []).append(r)
    warn = []
    if not kinds["Independent"]:
        warn.append("No independent variable yet: the one thing you change on purpose.")
    if len(kinds["Independent"]) > 1:
        warn.append(f"{len(kinds['Independent'])} independent variables. Changing more than one at a time makes it hard to say which caused the result.")
    if not kinds["Dependent"]:
        warn.append("No dependent variable yet: what you measure.")
    if len(kinds["Controlled"]) < 3:
        warn.append("Fewer than 3 controlled variables. List what you keep the same (amounts, timing, tools, place).")
    unsaid = [r["what"] for r in rows if not str(r.get("how") or "").strip()]
    if unsaid:
        warn.append("No 'how' written for: " + ", ".join(unsaid[:6]))
    out = [{"type": "stats", "items": [_stat(k, len(v)) for k, v in kinds.items()]}]
    out += [{"type": "callout", "tone": "warning", "text": w} for w in warn[:4]] or [{"type": "callout", "tone": "good", "text": "One thing changed, something measured, and the rest held steady. That's a fair test."}]
    return out


def c_samplesize(d, ctx):
    diff, sd = float(d.get("diff") or 0), float(d.get("sd") or 0)
    if diff <= 0 or sd <= 0:
        raise KitError("Both numbers must be more than 0")
    n = max(2, math.ceil(2 * ((1.96 + 0.8416) * sd / diff) ** 2))
    return [{"type": "stats", "items": [_stat("Trials per group", n), _stat("Total for 2 groups", 2 * n), _stat("Effect size", _n(diff / sd, 2), "difference ÷ spread")]},
            {"type": "callout", "tone": "note", "text": f"With {n} trials in each group you'd catch a real difference of {_n(diff)} about 4 times out of 5 (80% power, 5% false-alarm rate). This is the standard rough formula; it assumes bell-shaped data."},
            {"type": "callout", "tone": "tip", "text": "Don't know the spread yet? Run 5 pilot trials and use their SD from the Stats calculator."}]


def s_milestones(rows, ctx):
    today, tl, late, soon = ctx["today"], [], [], []
    for r in sorted(rows, key=lambda r: r.get("due") or "9"):
        d = _date(r.get("due"))
        if not d:
            continue
        start = d - datetime.timedelta(days=int(float(r.get("days") or 0)))
        done = bool(r.get("done"))
        tl.append({"when": f"{d.strftime('%b')} {d.day}", "what": ("✓ " if done else "") + r["what"] + ("" if done else f" (start by {start.strftime('%b')} {start.day})")})
        if not done and d < today:
            late.append(r["what"])
        elif not done and start <= today:
            soon.append(r["what"])
    if not tl:
        return None
    out = [{"type": "stats", "items": [_stat("Done", f"{sum(1 for r in rows if r.get('done'))} of {len(rows)}"), _stat("Late", len(late)), _stat("Should be under way", len(soon))]},
           {"type": "timeline", "title": "Milestones", "items": tl[:15]}]
    if late:
        out.append({"type": "callout", "tone": "warning", "text": "Past due: " + ", ".join(late[:6])})
    if soon:
        out.append({"type": "callout", "tone": "tip", "text": "Start now to finish on time: " + ", ".join(soon[:6])})
    return out


# ---------------- Office ----------------

def kits_possible(rows):
    """(kits you can make, the item that runs out first, cost of one kit or None)"""
    used = [r for r in rows if float(r.get("per_kit") or 0) > 0]
    if not used:
        return None, None, None
    made = [(int(float(r.get("have") or 0) // float(r["per_kit"])), r["what"]) for r in used]
    cost = sum(float(r["per_kit"]) * float(r["cost"]) for r in used) if all(r.get("cost") is not None for r in used) else None
    n, limit = min(made)
    return n, limit, cost


def s_stock(rows, ctx):
    n, limit, cost = kits_possible(rows)
    low = [f"{r['what']} ({_n(r.get('have') or 0)} left)" for r in rows if r.get("low") is not None and float(r.get("have") or 0) <= float(r["low"])]
    out = [{"type": "stats", "items": [_stat("Kits you can make now", n if n is not None else "?", f"{limit} runs out first" if limit else "set 'per kit' on the items"),
                                       _stat("Cost of one kit", _money(cost) if cost is not None else "?", "" if cost is not None else "needs a cost on every kit item"), _stat("Items tracked", len(rows))]}]
    if low:
        out.append({"type": "callout", "tone": "warning", "text": "Running low: " + ", ".join(low[:8])})
    return out


def c_kitgoal(d, ctx):
    goal = int(float(d.get("kits") or 0))
    if goal <= 0:
        raise KitError("How many kits do you want to make?")
    rows = [r for r in rows_of(ctx["c"], "stock") if float(r.get("per_kit") or 0) > 0]
    if not rows:
        raise KitError("Add your items to Supply stock first, with how many go in one kit")
    table, total, unknown = [], 0.0, False
    for r in rows:
        need = max(0, math.ceil(goal * float(r["per_kit"]) - float(r.get("have") or 0)))
        c = need * float(r["cost"]) if r.get("cost") is not None else None
        unknown = unknown or (need > 0 and c is None)
        total += c or 0
        table.append([r["what"], _n(goal * float(r["per_kit"])), _n(r.get("have") or 0), str(need), _money(c) if c is not None else "no cost set"])
    short = sum(1 for t in table if t[3] != "0")
    return [{"type": "stats", "items": [_stat("Goal", f"{goal} kits"), _stat("Items to get more of", short), _stat("Cost to get there", _money(total) + ("+" if unknown else ""), "some items have no cost" if unknown else "from your own unit costs")]},
            {"type": "table", "title": "What it takes", "columns": ["Item", "Needed", "Have", "Still to get", "Cost"], "rows": table[:20]}]


def s_events(rows, ctx):
    today = ctx["today"]
    ahead = sorted((r for r in rows if (_date(r.get("date")) or today) >= today and r.get("status") != "Done"), key=lambda r: r.get("date") or "9")
    if not ahead:
        return [{"type": "callout", "tone": "note", "text": "No events coming up."}]
    out = [{"type": "timeline", "title": "Coming up", "items": [{"when": r["date"][5:] if r.get("date") else "no date", "what": r["what"] + (f" at {r['place']}" if r.get("place") else "") + f" [{r.get('status') or 'Idea'}]"} for r in ahead[:15]]}]
    nolead = [r["what"] for r in ahead if not r.get("lead")]
    if nolead:
        out.append({"type": "callout", "tone": "tip", "text": "Nobody is leading: " + ", ".join(nolead[:5])})
    return out


def s_meetings(rows, ctx):
    today = ctx["today"]
    openr = [r for r in rows if str(r.get("action") or "").strip() and not r.get("done")]
    if not openr:
        return [{"type": "callout", "tone": "good", "text": "No open action items."}]
    late = [r for r in openr if (_date(r.get("due")) or today) < today]
    return [{"type": "stats", "items": [_stat("Open actions", len(openr)), _stat("Late", len(late))]},
            {"type": "table", "title": "Open action items", "columns": ["Action", "Owner", "Due", "From"], "rows": [[r["action"], r.get("owner") or "nobody", r.get("due") or "-", f"{r.get('date') or ''} {r['what']}".strip()] for r in openr[:20]]}]


def s_thanks(rows, ctx):
    today = ctx["today"]
    waiting = [r for r in rows if r.get("status") != "Sent by Hari"]
    old = [r["what"] for r in waiting if (today - (_date(r.get("date")) or today)).days > 7]
    out = [{"type": "stats", "items": [_stat("To write", sum(1 for r in rows if (r.get("status") or "To write") == "To write")), _stat("Drafted", sum(1 for r in rows if r.get("status") == "Drafted")),
                                       _stat("Sent by Hari", len(rows) - len(waiting))]}]
    if old:
        out.append({"type": "callout", "tone": "warning", "text": "Waiting more than a week: " + ", ".join(old[:6])})
    out.append({"type": "callout", "tone": "note", "text": "This only keeps track. The hub never sends a thank-you; Hari sends each one himself."})
    return out


def s_ledger(rows, ctx):
    month = ctx["today"].strftime("%Y-%m")
    amt = lambda r: float(r.get("amount") or 0)
    cats = {}
    for r in rows:
        if amt(r) < 0:
            cats[r.get("category") or "Other"] = cats.get(r.get("category") or "Other", 0) - amt(r)
    mine = [r for r in rows if str(r.get("date") or "").startswith(month)]
    out = [{"type": "stats", "items": [_stat("Balance", _money(sum(amt(r) for r in rows))), _stat("In, all time", _money(sum(amt(r) for r in rows if amt(r) > 0))), _stat("Out, all time", _money(-sum(amt(r) for r in rows if amt(r) < 0))),
                                       _stat("This month", _money(sum(amt(r) for r in mine)), f"{len(mine)} entries")]}]
    if cats:
        top = sorted(cats.items(), key=lambda kv: -kv[1])[:12]
        out.append({"type": "chart", "title": "Spending by category", "kind": "bar", "labels": [k[:40] for k, _ in top], "values": [round(v, 2) for _, v in top], "unit": "$"})
    return out


def s_grantdocs(rows, ctx):
    today = ctx["today"]
    missing = [r["what"] for r in rows if not r.get("have")]
    exp = [f"{r['what']} ({r['expires']})" for r in rows if r.get("have") and _date(r.get("expires")) and (_date(r["expires"]) - today).days <= 60]
    out = [{"type": "stats", "items": [_stat("Ready", f"{len(rows) - len(missing)} of {len(rows)}"), _stat("Missing", len(missing)), _stat("Expiring in 60 days", len(exp))]}]
    if missing:
        out.append({"type": "checklist", "title": "Still to get", "items": missing[:15]})
    if exp:
        out.append({"type": "callout", "tone": "warning", "text": "Expiring or expired: " + ", ".join(exp[:6])})
    return out


def s_wishlist(rows, ctx):
    openr = [r for r in rows if r.get("status") != "Received"]
    rank = {"High": 0, "Medium": 1, "Low": 2}
    openr.sort(key=lambda r: rank.get(r.get("priority"), 1))
    out = [{"type": "stats", "items": [_stat(s, sum(1 for r in rows if (r.get("status") or "Needed") == s)) for s in ("Needed", "Asked", "Pledged", "Received")]}]
    if openr:
        out.append({"type": "table", "title": "Still open, most important first", "columns": ["Item", "How many", "Priority", "Status", "Where from"],
                    "rows": [[r["what"], _n(r.get("qty")) if r.get("qty") is not None else "-", r.get("priority") or "Medium", r.get("status") or "Needed", r.get("source") or "-"] for r in openr[:20]]})
    return out


def s_roles(rows, ctx):
    today = ctx["today"]
    ending = [f"{r['what']} ({r.get('who') or 'open'}, {r['ends']})" for r in rows if _date(r.get("ends")) and (_date(r["ends"]) - today).days <= 60]
    empty = [r["what"] for r in rows if not str(r.get("who") or "").strip()]
    out = [{"type": "stats", "items": [_stat("Roles", len(rows)), _stat("Open seats", len(empty)), _stat("Terms ending in 60 days", len(ending))]}]
    if ending:
        out.append({"type": "callout", "tone": "warning", "text": "Ending soon or ended: " + "; ".join(ending[:6])})
    if empty:
        out.append({"type": "callout", "tone": "tip", "text": "Nobody in: " + ", ".join(empty[:6])})
    return out


def c_monthly(d, ctx):
    month = str(d.get("month") or "")[:7]
    if not re.fullmatch(r"\d{4}-\d{2}", month):
        raise KitError("Pick a month")
    c = ctx["c"]
    inm = lambda rows, k="date": [r for r in rows if str(r.get(k) or "").startswith(month)]
    led, ev, mt, th = inm(rows_of(c, "ledger")), inm(rows_of(c, "events")), inm(rows_of(c, "meetings")), inm(rows_of(c, "thanks"))
    stock = rows_of(c, "stock")
    n, limit, _ = kits_possible(stock)
    amt = lambda r: float(r.get("amount") or 0)
    lines = [f"Kind Koalas monthly report: {month}", "",
             "Money", f"- In: {_money(sum(amt(r) for r in led if amt(r) > 0))}", f"- Out: {_money(-sum(amt(r) for r in led if amt(r) < 0))}", f"- Entries this month: {len(led)}", "",
             "Events", *([f"- {r.get('date')}: {r['what']} [{r.get('status') or 'Idea'}]" for r in ev] or ["- None recorded"]), "",
             "Meetings", *([f"- {r.get('date')}: {r['what']}" + (f" Decision: {r['decision']}" if r.get("decision") else "") for r in mt] or ["- None recorded"]), "",
             "Supplies", f"- Kits that can be made from stock today: {n if n is not None else 'not set up'}" + (f" ({limit} runs out first)" if limit else ""), "",
             "Thank-yous", f"- Logged this month: {len(th)}, sent by Hari: {sum(1 for r in th if r.get('status') == 'Sent by Hari')}"]
    empty = not (led or ev or mt or th)
    return ([{"type": "callout", "tone": "warning", "text": f"Nothing was entered for {month} in the ledger, events, meetings or thank-yous."}] if empty else []) + _texts(f"Report for {month}", "\n".join(lines)) + [
        {"type": "callout", "tone": "note", "text": "Built only from what was typed into these office tools. Check every figure before it goes in a grant or to a funder."}]


# ---------------- Projects ----------------

def s_bom(rows, ctx):
    cost = lambda r: float(r.get("qty") or 1) * float(r.get("each") or 0)
    need = [r for r in rows if not r.get("have")]
    noprice = [r["what"] for r in rows if r.get("each") is None]
    out = [{"type": "stats", "items": [_stat("Whole build", _money(sum(cost(r) for r in rows))), _stat("Still to buy", _money(sum(cost(r) for r in need)), f"{len(need)} parts"), _stat("Parts", len(rows))]}]
    if need:
        out.append({"type": "table", "title": "Shopping list", "columns": ["Part", "Qty", "Each", "Total", "Where"], "rows": [[r["what"], _n(r.get("qty") or 1), _money(float(r["each"])) if r.get("each") is not None else "?", _money(cost(r)), r.get("where") or "-"] for r in need[:20]]})
    if noprice:
        out.append({"type": "callout", "tone": "note", "text": "No price yet for: " + ", ".join(noprice[:8]) + ". The totals leave them out."})
    return out


def s_pins(rows, ctx):
    seen, dup = {}, []
    for r in rows:
        k = str(r["what"]).strip().upper()
        if k in seen and r.get("mode") not in ("Power", "Ground", "I2C", "SPI"):
            dup.append(f"{r['what']}: {seen[k]} and {r.get('to') or '?'}")
        seen.setdefault(k, r.get("to") or "?")
    out = [{"type": "table", "title": "Pin map", "columns": ["Pin", "Goes to", "Mode", "Note"], "rows": [[r["what"], r.get("to") or "-", r.get("mode") or "-", r.get("note") or "-"] for r in sorted(rows, key=lambda r: str(r["what"]))[:20]]}]
    out += [{"type": "callout", "tone": "warning", "text": "Used twice: " + "; ".join(dup[:5])}] if dup else []
    return out


def s_bugs(rows, ctx):
    openr = [r for r in rows if r.get("status") != "Fixed"]
    rank = {"High": 0, "Medium": 1, "Low": 2}
    openr.sort(key=lambda r: rank.get(r.get("severity"), 1))
    out = [{"type": "stats", "items": [_stat("Open", len(openr)), _stat("High", sum(1 for r in openr if r.get("severity") == "High")), _stat("Fixed", len(rows) - len(openr))]}]
    if openr:
        out.append({"type": "table", "title": "Open, worst first", "columns": ["Bug", "Severity", "Status"], "rows": [[r["what"], r.get("severity") or "Medium", r.get("status") or "Open"] for r in openr[:20]]})
    nosteps = [r["what"][:50] for r in openr if not str(r.get("steps") or "").strip()]
    if nosteps:
        out.append({"type": "callout", "tone": "tip", "text": "No steps to make it happen for: " + "; ".join(nosteps[:4]) + ". A bug you can repeat is half fixed."})
    return out


def s_changelog(rows, ctx):
    vers = {}
    for r in rows:
        vers.setdefault((r.get("what") or "Unreleased", r.get("date") or ""), {}).setdefault(r.get("kind") or "Changed", []).append(r.get("change") or "")
    lines = []
    for (v, d), kinds in sorted(vers.items(), key=lambda kv: kv[0][1], reverse=True):
        lines.append(f"## {v}" + (f" ({d})" if d else ""))
        for k in ("Added", "Changed", "Fixed", "Removed"):
            if kinds.get(k):
                lines += [f"### {k}"] + [f"- {x}" for x in kinds[k]]
        lines.append("")
    return _texts("Changelog (tap Copy)", "\n".join(lines))


def s_buildlog(rows, ctx):
    rows = sorted(rows, key=lambda r: r.get("date") or "")
    res = {"Worked": 0, "Partly": 0, "Failed": 0}
    for r in rows:
        res[r.get("result") if r.get("result") in res else "Partly"] += 1
    last = rows[-1]
    out = [{"type": "stats", "items": [_stat("Tries", len(rows)), _stat("Worked", res["Worked"]), _stat("Partly", res["Partly"]), _stat("Failed", res["Failed"])]}]
    if str(last.get("next") or "").strip():
        out.append({"type": "callout", "tone": "tip", "text": f"Next step from your last try ({last.get('date') or 'no date'}): {last['next']}"})
    tail = [r.get("result") for r in rows[-3:]]
    if len(tail) == 3 and all(t == "Failed" for t in tail):
        out.append({"type": "callout", "tone": "warning", "text": "Three failed tries in a row. Change one thing only, or test a smaller piece by itself."})
    return out


def c_ohm(d, ctx):
    out, tiles = [], []
    vs, vf, ma = d.get("vs"), d.get("vf"), d.get("ma")
    if vs is not None and vf is not None and ma is not None:
        if ma <= 0:
            raise KitError("LED current must be more than 0")
        if vf >= vs:
            out.append({"type": "callout", "tone": "warning", "text": f"The supply ({_n(vs)} V) must be higher than the LED's forward voltage ({_n(vf)} V), or it won't light."})
        else:
            r = (vs - vf) / (ma / 1000)
            pick = e12_at_least(r)
            real = (vs - vf) / pick * 1000
            p = (vs - vf) ** 2 / pick
            tiles += [_stat("Resistor", _ohms(pick), f"exact {_n(r, 1)} Ω, next standard size up"), _stat("LED current", f"{_n(real, 1)} mA"), _stat("Resistor heat", f"{_n(p * 1000, 1)} mW", "a 1/4 W resistor is fine" if p < 0.2 else "use a bigger-wattage resistor")]
    r1, r2 = d.get("r1"), d.get("r2")
    if r1 is not None and r2 is not None and vs is not None:
        if r1 <= 0 or r2 <= 0:
            raise KitError("Both divider resistors must be more than 0")
        vout = vs * r2 / (r1 + r2)
        tiles.append(_stat("Divider output", f"{_n(vout, 3)} V", f"{_n(vs / (r1 + r2) * 1000, 3)} mA flows through it"))
        if vout > 3.3 and vs > 3.3:
            out.append({"type": "callout", "tone": "warning", "text": f"{_n(vout, 2)} V is too high for a 3.3 V pin (Raspberry Pi, ESP32)."})
    if not tiles and not out:
        raise KitError("Fill in supply voltage plus either the LED boxes or both divider resistors")
    return ([{"type": "stats", "items": tiles}] if tiles else []) + out


def c_battery(d, ctx):
    cap, act, slp, pct = float(d.get("mah") or 0), float(d.get("active") or 0), float(d.get("sleep") or 0), float(d.get("pct") if d.get("pct") is not None else 100)
    if cap <= 0 or act <= 0 or not 0 <= pct <= 100:
        raise KitError("Capacity and active current must be more than 0, and the awake share between 0 and 100")
    avg = act * pct / 100 + slp * (100 - pct) / 100
    hours = cap * 0.8 / avg
    out = [{"type": "stats", "items": [_stat("Runs for about", f"{_n(hours, 1)} h" if hours < 72 else f"{_n(hours / 24, 1)} days"), _stat("Average draw", f"{_n(avg, 3)} mA"), _stat("Usable", f"{_n(cap * 0.8)} mAh", "80% of the label")]}]
    if pct == 100 and slp == 0 and hours < 48:
        half = cap * 0.8 / (act * 0.1 + 0.05 * 0.9)
        out.append({"type": "callout", "tone": "tip", "text": f"Awake only 10% of the time with a deep sleep of 0.05 mA, the same battery would last about {_n(half / 24, 1)} days."})
    out.append({"type": "callout", "tone": "note", "text": "A rough figure: cold, old batteries and voltage regulators all shorten it."})
    return out


def s_democheck(rows, ctx):
    todo = [r["what"] for r in rows if not r.get("done")]
    out = [{"type": "stats", "items": [_stat("Ready", f"{len(rows) - len(todo)} of {len(rows)}")]}]
    out.append({"type": "checklist", "title": "Still to check", "items": todo[:15]} if todo else {"type": "callout", "tone": "good", "text": "Everything is checked. Ready to demo."})
    return out


def c_spec(d, ctx):
    must, nots = _lines(d.get("must")), _lines(d.get("nots"))
    warn = []
    if len(must) > 5:
        warn.append(f"{len(must)} must-haves. Pick the 3 to 5 that make it work at all; move the rest to version 2.")
    if not nots:
        warn.append("Nothing under 'not doing'. Writing down what you'll skip is what keeps a project small enough to finish.")
    if not str(d.get("done") or "").strip():
        warn.append("No 'done when'. Without a finish line you can't tell when to stop.")
    text = "\n".join([f"Project: {d['name']}", "", "Problem", str(d.get("problem") or "(not written)"), "", "Who it's for", str(d.get("who") or "(not written)"), "",
                      "Must have", *([f"- {m}" for m in must] or ["(none)"]), "", "Not doing (this version)", *([f"- {m}" for m in nots] or ["(none)"]), "", "Done when", str(d.get("done") or "(not written)")])
    return [{"type": "callout", "tone": "warning", "text": w} for w in warn] + _texts("One-page spec", text)


# ---------------- the forty ----------------

def _unit_field(k, label):
    return F(k, label, "choice", options=["-"] + list(UNITS))


KITS = {
    # School
    "gpa": dict(realm="school", name="GPA planner", desc="Your GPA, weighted and unweighted, and which class lifts it most", kind="list", noun="class",
                fields=[F("class", "Class"), F("grade", "Grade", "choice", options=list(GRADES)), F("credits", "Credits", "num", hint="1"), F("level", "Level", "choice", options=list(LEVEL_BONUS))], summary=s_gpa),
    "exams": dict(realm="school", name="Exam countdown", desc="Days left for each test and how many hours a day to study", kind="list", noun="exam",
                  fields=[F("what", "Exam"), F("class", "Class"), F("date", "Date", "date", req=True), F("hours", "Study hours needed", "num")], summary=s_exams),
    "formulas": dict(realm="school", name="Formula sheets", desc="A sheet of formulas for each class", kind="list", scoped=True, noun="formula",
                     fields=[F("what", "Name"), F("formula", "Formula", req=True), F("when", "When to use it")], summary=s_table(["Name", "Formula", "When to use it"], ["what", "formula", "when"], "Formula sheet")),
    "glossary": dict(realm="school", name="Glossary", desc="Words and meanings for each class; one tap turns them into flashcards", kind="list", scoped=True, noun="word",
                     fields=[F("what", "Word"), F("meaning", "Meaning", "long", req=True)], summary=s_table(["Word", "Meaning"], ["what", "meaning"], "Glossary")),
    "outline": dict(realm="school", name="Essay outliner", desc="Thesis and points in, an outline with a word budget out", kind="calc",
                    fields=[F("thesis", "Your thesis", "long"), F("points", "Your points, one per line", "long", req=True), F("words", "Word count", "num", hint="500")], calc=c_outline),
    "timetable": dict(realm="school", name="Timetable", desc="Your class times: what's now and what's next", kind="list", noun="class time",
                      fields=[F("what", "Class"), F("day", "Day", "choice", options=["Every day"] + DAYS), F("start", "Starts", "time", req=True), F("end", "Ends", "time", req=True), F("room", "Room")], summary=s_timetable),
    "reading": dict(realm="school", name="Reading log", desc="Pages a day to finish each book on time", kind="list", noun="book",
                    fields=[F("what", "Book"), F("pages", "Pages in all", "num", req=True), F("at", "Page you're on", "num"), F("by", "Finish by", "date")], summary=s_reading),
    "group": dict(realm="school", name="Group project board", desc="Who does what by when, and what's late", kind="list", scoped=True, noun="task",
                  fields=[F("what", "Task"), F("who", "Who (first name or initials)"), F("due", "Due", "date"), F("status", "Status", "choice", options=["To do", "Doing", "Done"])], summary=s_group),
    "labreport": dict(realm="school", name="Lab report builder", desc="Fill the sections; it flags what's missing and builds the report", kind="calc",
                      fields=[F("question", "Question", "long"), F("hypothesis", "Hypothesis", "long"), F("materials", "Materials", "long"), F("method", "Method", "long"), F("data", "Data", "long"),
                              F("analysis", "Analysis", "long"), F("conclusion", "Conclusion", "long")], calc=c_labreport),
    "sigfig": dict(realm="school", name="Sig figs and units", desc="Round to significant figures and convert units", kind="calc",
                   fields=[F("value", "Number"), F("figs", "Significant figures", "num", hint="3"), _unit_field("from", "From unit"), _unit_field("to", "To unit")], calc=c_sigfig),
    # Research
    "runs": dict(realm="research", name="Experiment runs", desc="Log every trial; get the average, spread and a chart per condition", kind="list", scoped=True, noun="trial",
                 fields=[F("what", "Condition"), F("result", "Result", "num", req=True), F("unit", "Unit"), F("date", "Date", "date"), F("note", "Note")], summary=s_runs),
    "hypotheses": dict(realm="research", name="Hypothesis tracker", desc="Each hypothesis, what you predicted and what the evidence says", kind="list", scoped=True, noun="hypothesis",
                       fields=[F("what", "Hypothesis", "long"), F("prediction", "Prediction", "long"), F("status", "Status", "choice", options=["Untested", "Supported", "Not supported", "Mixed"]), F("evidence", "Evidence", "long")], summary=s_hypotheses),
    "stats": dict(realm="research", name="Stats calculator", desc="Average, spread and a t-test, explained in plain words", kind="calc",
                  fields=[F("a", "Group A numbers", "long"), F("b", "Group B numbers (leave empty for one group)", "long")], calc=c_stats),
    "litmatrix": dict(realm="research", name="Literature matrix", desc="Your papers side by side: question, method, finding, limits", kind="list", scoped=True, noun="paper",
                      fields=[F("what", "Paper"), F("question", "Question it asks"), F("method", "Method"), F("sample", "Sample"), F("finding", "Main finding", "long"), F("limits", "Limits")],
                      summary=s_table(["Paper", "Question", "Method", "Sample", "Finding", "Limits"], ["what", "question", "method", "sample", "finding", "limits"], "Literature matrix")),
    "limits": dict(realm="research", name="Word-limit checker", desc="Words against the limit, and how long it takes to say out loud", kind="calc",
                   fields=[F("text", "Your abstract or speech", "long"), F("limit", "Word limit", "num", hint="250")], calc=c_limits),
    "pitch": dict(realm="research", name="Judge questions", desc="Questions a judge might ask, your answers, and which are still shaky", kind="list", scoped=True, noun="question",
                  fields=[F("what", "Question", "long"), F("answer", "Your answer", "long"), F("confidence", "How sure", "choice", options=["Shaky", "OK", "Solid"])], summary=s_pitch),
    "chart": dict(realm="research", name="Numbers to chart", desc="Paste names and numbers, get a chart you can pin", kind="calc",
                  fields=[F("data", "One name and number per line", "long"), F("title", "Title"), F("unit", "Unit"), F("kind", "Kind", "choice", options=["Bar", "Line"])], calc=c_chart),
    "variables": dict(realm="research", name="Variables and controls", desc="What you change, measure and keep the same; warns about an unfair test", kind="list", scoped=True, noun="variable",
                      fields=[F("what", "Variable"), F("kind", "Kind", "choice", options=["Independent", "Dependent", "Controlled"]), F("how", "How you change, measure or hold it", "long")], summary=s_variables),
    "samplesize": dict(realm="research", name="Trials needed", desc="How many trials you need to spot a real difference", kind="calc",
                       fields=[F("diff", "Smallest difference worth finding", "num"), F("sd", "Spread (SD) of your measurements", "num", req=True)], calc=c_samplesize),
    "milestones": dict(realm="research", name="Milestones", desc="Each step planned backward from its due date", kind="list", scoped=True, noun="milestone",
                       fields=[F("what", "Milestone"), F("due", "Due", "date", req=True), F("days", "Days it takes", "num"), F("done", "Done", "check")], summary=s_milestones),
    # Office
    "stock": dict(realm="office", name="Supply stock", desc="What's on the shelf, how many kits it makes and what runs out first", kind="list", noun="item",
                  fields=[F("what", "Item"), F("have", "How many you have", "num", req=True), F("per_kit", "How many go in one kit", "num"), F("low", "Warn me at", "num"), F("cost", "Cost of one ($)", "num")], summary=s_stock),
    "kitgoal": dict(realm="office", name="Kit goal", desc="What to get, and what it costs, to make a number of kits", kind="calc", fields=[F("kits", "Kits you want to make", "num")], calc=c_kitgoal),
    "events": dict(realm="office", name="Events", desc="Drives and events: date, place, who leads", kind="list", noun="event",
                   fields=[F("what", "Event"), F("date", "Date", "date"), F("place", "Place"), F("lead", "Lead (first name)"), F("status", "Status", "choice", options=["Idea", "Planning", "Confirmed", "Done"])], summary=s_events),
    "meetings": dict(realm="office", name="Meeting notes", desc="What was decided and who does what by when", kind="list", noun="note",
                     fields=[F("what", "Topic"), F("date", "Meeting date", "date"), F("decision", "Decision", "long"), F("action", "Action item"), F("owner", "Owner (first name)"), F("due", "Due", "date"), F("done", "Done", "check")], summary=s_meetings),
    "thanks": dict(realm="office", name="Thank-you tracker", desc="Who needs a thank-you and where each one stands (it never sends)", kind="list", noun="thank-you",
                   fields=[F("what", "Who (organization or first name)"), F("for", "For what"), F("date", "Date received", "date"), F("status", "Status", "choice", options=["To write", "Drafted", "Sent by Hari"])], summary=s_thanks),
    "ledger": dict(realm="office", name="Money ledger", desc="Money in and out, the balance, and where it goes", kind="list", noun="entry",
                   fields=[F("what", "What"), F("amount", "Amount ($, minus for spending)", "num", req=True), F("category", "Category"), F("date", "Date", "date")], summary=s_ledger),
    "grantdocs": dict(realm="office", name="Grant documents", desc="The papers funders ask for: which you have, which are missing or expiring", kind="list", noun="document",
                      fields=[F("what", "Document"), F("have", "We have it", "check"), F("where", "Where it's kept"), F("expires", "Expires", "date")], summary=s_grantdocs),
    "wishlist": dict(realm="office", name="Wish list", desc="What the chapter needs, by priority and where it might come from", kind="list", noun="item",
                     fields=[F("what", "Item"), F("qty", "How many", "num"), F("priority", "Priority", "choice", options=["High", "Medium", "Low"]), F("source", "Where from"), F("status", "Status", "choice", options=["Needed", "Asked", "Pledged", "Received"])], summary=s_wishlist),
    "roles": dict(realm="office", name="Roles and terms", desc="Who holds each role and when terms end", kind="list", noun="role",
                  fields=[F("what", "Role"), F("who", "Who (first name)"), F("since", "Since", "date"), F("ends", "Term ends", "date"), F("duties", "Duties", "long")], summary=s_roles),
    "monthly": dict(realm="office", name="Monthly report", desc="A month's report built only from numbers you entered", kind="calc", fields=[F("month", "Month", "month")], calc=c_monthly),
    # Projects
    "bom": dict(realm="coding", name="Parts list", desc="Every part, its cost, and what's still to buy", kind="list", scoped=True, noun="part",
                fields=[F("what", "Part"), F("qty", "Qty", "num", hint="1"), F("each", "Cost each ($)", "num"), F("have", "I have it", "check"), F("where", "Where to get it")], summary=s_bom),
    "pins": dict(realm="coding", name="Pin map", desc="Which pin goes where; warns when a pin is used twice", kind="list", scoped=True, noun="pin",
                 fields=[F("what", "Pin"), F("to", "Goes to", req=True), F("mode", "Mode", "choice", options=["Out", "In", "PWM", "Analog", "I2C", "SPI", "UART", "Power", "Ground"]), F("note", "Note")], summary=s_pins),
    "bugs": dict(realm="coding", name="Bug list", desc="What's broken, how to make it happen, and what's fixed", kind="list", scoped=True, noun="bug",
                 fields=[F("what", "What goes wrong"), F("steps", "Steps to make it happen", "long"), F("severity", "Severity", "choice", options=["Medium", "High", "Low"]), F("status", "Status", "choice", options=["Open", "Fixing", "Fixed"])], summary=s_bugs),
    "changelog": dict(realm="coding", name="Changelog", desc="What changed in each version, ready to copy", kind="list", scoped=True, noun="change",
                      fields=[F("what", "Version"), F("change", "What changed", req=True), F("kind", "Kind", "choice", options=["Added", "Changed", "Fixed", "Removed"]), F("date", "Date", "date")], summary=s_changelog),
    "buildlog": dict(realm="coding", name="Build log", desc="What you tried, what happened, what to try next", kind="list", scoped=True, noun="try",
                     fields=[F("what", "What you tried", "long"), F("result", "Result", "choice", options=["Worked", "Partly", "Failed"]), F("next", "Next step"), F("date", "Date", "date")], summary=s_buildlog),
    "ohm": dict(realm="coding", name="LED and divider calculator", desc="The right resistor for an LED, and what a voltage divider puts out", kind="calc",
                fields=[F("vs", "Supply voltage (V)", "num"), F("vf", "LED forward voltage (V)", "num", req=False), F("ma", "LED current (mA)", "num", req=False), F("r1", "Divider top resistor (Ω)", "num", req=False), F("r2", "Divider bottom resistor (Ω)", "num", req=False)], calc=c_ohm),
    "battery": dict(realm="coding", name="Battery life", desc="How long a battery lasts, awake and asleep", kind="calc",
                    fields=[F("mah", "Battery capacity (mAh)", "num"), F("active", "Current when awake (mA)", "num", req=True), F("sleep", "Current when asleep (mA)", "num"), F("pct", "Awake share of the time (%)", "num", hint="100")], calc=c_battery),
    "democheck": dict(realm="coding", name="Demo checklist", desc="Everything to check before you show it", kind="list", scoped=True, noun="check",
                      fields=[F("what", "Check"), F("done", "Checked", "check")], summary=s_democheck),
    "spec": dict(realm="coding", name="One-page spec", desc="Problem, must-haves and what you're not doing, on one page", kind="calc",
                 fields=[F("name", "Project name"), F("problem", "The problem", "long"), F("who", "Who it's for"), F("must", "Must-haves, one per line", "long"), F("nots", "Not doing, one per line", "long"), F("done", "Done when", "long")], calc=c_spec),
    "commands": dict(realm="coding", name="Commands sheet", desc="The commands you always forget, per project", kind="list", scoped=True, noun="command",
                     fields=[F("what", "What it's for"), F("command", "Command", req=True), F("where", "Run it in")], summary=s_table(["For", "Command", "Run it in"], ["what", "command", "where"], "Commands")),
}


# ---------------- storage and checks ----------------

def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS kit_rows (id INTEGER PRIMARY KEY, kit TEXT, project TEXT, title TEXT, data TEXT, created REAL)")
    c.execute("CREATE INDEX IF NOT EXISTS kit_rows_kit ON kit_rows (kit, project)")


def clean(kit, data):
    """Check one form against the kit's fields. The first field is always needed; others only with req."""
    if not isinstance(data, dict):
        raise KitError("Nothing to save")
    out = {}
    for i, f in enumerate(kit["fields"]):
        v, t, need = data.get(f["k"]), f["type"], f.get("req", i == 0)
        if t == "check":
            out[f["k"]] = bool(v)
            continue
        blank = v is None or str(v).strip() == ""
        if blank:
            if need:
                raise KitError(f"{f['label']} is needed")
            out[f["k"]] = f["options"][0] if t == "choice" else None if t == "num" else ""
        elif t == "num":
            try:
                n = float(str(v).replace(",", "").replace("$", "").strip())
            except ValueError:
                raise KitError(f"{f['label']} must be a number")
            if not math.isfinite(n) or abs(n) > 1e12:
                raise KitError(f"{f['label']} must be an ordinary number")
            out[f["k"]] = n
        elif t == "date":
            if not _date(v):
                raise KitError(f"{f['label']} must be a date")
            out[f["k"]] = str(v)[:10]
        elif t == "month":
            if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", str(v)[:7]):
                raise KitError(f"{f['label']} must be a month")
            out[f["k"]] = str(v)[:7]
        elif t == "time":
            if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(v)[:5]):
                raise KitError(f"{f['label']} must be a time like 08:30")
            out[f["k"]] = str(v)[:5]
        elif t == "choice":
            if v not in f["options"]:
                raise KitError(f"{f['label']} must be one of the choices")
            out[f["k"]] = v
        else:
            out[f["k"]] = str(v).strip()[:4000 if t == "long" else 200]
    return out


def rows_of(c, kit_id, scope=None):
    sql, args = "SELECT data FROM kit_rows WHERE kit = ?", [kit_id]
    if scope is not None:
        sql, args = sql + " AND project = ?", args + [scope]
    return [json.loads(r[0]) for r in c.execute(sql + " ORDER BY id", args)]


def _ctx(c, now=None):
    now = now or datetime.datetime.now()
    return {"c": c, "today": now.date(), "now": now}


def _set(found):
    """Summary or answer -> a checked block set, or None."""
    return blocks.check(found) if found else None


def summary(c, kit_id, scope="", now=None):
    kit = KITS[kit_id]
    rows = rows_of(c, kit_id, scope if kit.get("scoped") else None)
    return _set(kit["summary"](rows, _ctx(c, now))) if rows else None


def work_out(c, kit_id, data, now=None):
    kit = KITS[kit_id]
    return _set(kit["calc"](clean(kit, data), _ctx(c, now)))


def public(kit_id):
    k = KITS[kit_id]
    return {"id": kit_id, "realm": k["realm"], "name": k["name"], "desc": k["desc"], "kind": k["kind"], "scoped": bool(k.get("scoped")), "noun": k.get("noun", "row"),
            "fields": [{**f, "req": f.get("req", i == 0)} for i, f in enumerate(k["fields"])]}


def setup(app, db):
    def kit_of(request):
        kid = request.match_info["kit"]
        if kid not in KITS:
            raise web.HTTPNotFound(text=json.dumps({"error": "There's no tool called that"}), content_type="application/json")
        return kid

    def scope_of(kid, value):
        return (str(value or "").strip()[:80] or "General") if KITS[kid].get("scoped") else ""

    async def api_all(request):
        return web.json_response({"kits": [public(k) for k in KITS]})

    async def api_one(request):
        kid = kit_of(request)
        if KITS[kid]["kind"] != "list":
            return web.json_response({"kit": public(kid), "rows": [], "summary": None, "scopes": []})
        scope = scope_of(kid, request.query.get("scope"))
        with db() as c:
            rows = [{"id": r["id"], "data": json.loads(r["data"])} for r in c.execute("SELECT id, data FROM kit_rows WHERE kit = ? AND project = ? ORDER BY id DESC LIMIT 300", (kid, scope))]
            scopes = [r[0] for r in c.execute("SELECT DISTINCT project FROM kit_rows WHERE kit = ? AND project != '' ORDER BY project", (kid,))]
            try:
                summ = summary(c, kid, scope)
            except (blocks.BlockError, KitError, ValueError, ZeroDivisionError):
                summ = None
        return web.json_response({"kit": public(kid), "rows": rows, "summary": summ, "scope": scope, "scopes": scopes})

    async def api_save(request):
        kid = kit_of(request)
        b = await request.json()
        if KITS[kid]["kind"] != "list":
            return web.json_response({"error": "This tool doesn't keep rows"}, status=400)
        try:
            data = clean(KITS[kid], b.get("data"))
        except KitError as e:
            return web.json_response({"error": str(e)}, status=400)
        scope, title = scope_of(kid, b.get("scope")), str(data[KITS[kid]["fields"][0]["k"]])[:120]
        with db() as c:
            if b.get("id"):
                n = c.execute("UPDATE kit_rows SET data = ?, title = ? WHERE id = ? AND kit = ?", (json.dumps(data), title, int(b["id"]), kid)).rowcount
                if not n:
                    return web.json_response({"error": "That row is gone"}, status=404)
                rid = int(b["id"])
            else:
                if c.execute("SELECT COUNT(*) FROM kit_rows WHERE kit = ? AND project = ?", (kid, scope)).fetchone()[0] >= 300:
                    return web.json_response({"error": "This list is full (300). Delete some first."}, status=400)
                rid = c.execute("INSERT INTO kit_rows (kit, project, title, data, created) VALUES (?,?,?,?,?)", (kid, scope, title, json.dumps(data), time.time())).lastrowid
        return web.json_response({"id": rid})

    async def api_delete(request):
        kid = kit_of(request)
        with db() as c:
            c.execute("DELETE FROM kit_rows WHERE id = ? AND kit = ?", (int(request.match_info["id"]), kid))   # kept in the recycle bin
        return web.json_response({"ok": True})

    async def api_calc(request):
        kid = kit_of(request)
        if KITS[kid]["kind"] != "calc":
            return web.json_response({"error": "This tool has nothing to work out"}, status=400)
        try:
            with db() as c:
                return web.json_response({"set": work_out(c, kid, (await request.json()).get("data"))})
        except (KitError, blocks.BlockError) as e:
            return web.json_response({"error": str(e)}, status=400)
        except (ValueError, ZeroDivisionError, OverflowError):
            return web.json_response({"error": "Those numbers don't work together. Check them and try again."}, status=400)

    app.add_routes([web.get("/api/kits", api_all), web.get("/api/kits/{kit}", api_one), web.post("/api/kits/{kit}/row", api_save),
                    web.post("/api/kits/{kit}/row/{id}/delete", api_delete), web.post("/api/kits/{kit}/calc", api_calc)])
