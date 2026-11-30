# Research Hub - keeping Frenemies honest (anti-sycophancy). Pure functions, no AI; flows.py calls them.
# Written from scratch for Pi Hub (the idea of forced disagreement and rubber-stamp checks comes from
# public debate tools; no code was copied).
#
#   check_challenge(text, need)   did the challenger list at least `need` concrete flaws, or say "No flaw found,
#                                 because ..."? Flags a rubber stamp ("I agree, great answer") so it is pushed back once.
#   key_claims(text)              the answer's sentences that make a point, normalised for comparing
#   overlap(a, b)                 how much two answers say the same things, 0 to 1
#   revised(text)                 the "## Revised answer" part of a reply (the whole text if there is none)
#   what_changed(old, new)        claims added, dropped and kept between A's first and revised answers

import re

CONVERGED = 0.8          # A's revised answer is at least this much the same as before = they have converged
SAME_CLAIM = 0.6         # two sentences sharing this share of their words count as the same claim

_AGREE = re.compile(r"\b(i (fully |completely |totally |entirely )?agree|great answer|excellent answer|good answer|nothing (much )?to add|"
                    r"well (said|put|done)|spot[- ]on|no (real |major |significant )?(flaws?|objections?|issues?|problems?)\b|"
                    r"i have no (major )?(objection|criticism)s?|couldn'?t have said it better|this is (correct|right|accurate))", re.I)
_NO_FLAW = re.compile(r"no flaws? found,?\s*because\b\s*(.*)", re.I | re.S)
_ITEM = re.compile(r"^\s*(?:\d+[.)]|[-*•])\s+(\S.*)$")
_WORD = re.compile(r"[a-z0-9]+")
_STOP = set("a an the and or but if of to in on at for with by from as is are was were be been being it its this that these those "
            "there their they them we you your i he she his her not no so than then too very can could should would will may might "
            "do does did has have had about into over under more most less also just only such which who whom what when where why how".split())


def _section(text, name):
    m = re.search(r"^#+\s*" + name + r"\s*:?\s*$(.*?)(?=^#+\s|\Z)", text or "", re.I | re.M | re.S)
    return m.group(1) if m else None


def check_challenge(text, need=2):
    """{"flaws", "needed", "no_flaw", "reason", "rubber", "unsure", "why"} for a challenger's reply."""
    text = text or ""
    need = max(1, int(need or 1))
    nf = _NO_FLAW.search(text)
    reason = " ".join(nf.group(1).split())[:300] if nf else ""
    no_flaw = bool(nf) and len(reason) >= 20                     # a real "because", not just the words
    part = _section(text, r"flaws?")
    lines = (part if part is not None else text).splitlines()
    flaws = sum(1 for ln in lines if (m := _ITEM.match(ln)) and len(m.group(1).split()) >= 4)
    agree = bool(_AGREE.search(text))
    rubber = flaws < need and not no_flaw
    unsure = not rubber and agree and not no_flaw and flaws < need + 2      # agreeable words beside a thin list: ask a brain
    if rubber and nf and not no_flaw:
        why = "It said no flaw found but didn't give a real reason."
    elif rubber:
        why = f"It listed {flaws} concrete flaw{'s' if flaws != 1 else ''}; {need} {'were' if need != 1 else 'was'} required."
    elif no_flaw:
        why = "It found no flaw and said why."
    else:
        why = f"It listed {flaws} concrete flaw{'s' if flaws != 1 else ''}."
    return {"flaws": flaws, "needed": need, "no_flaw": no_flaw, "reason": reason, "rubber": rubber, "unsure": unsure, "agreeable": agree, "why": why}


def _plain(s):
    s = re.sub(r"`{1,3}[^`]*`{1,3}", " ", s)
    s = re.sub(r"[*_>#\[\]()|]", " ", s)
    return " ".join(s.split())


def key_claims(text, limit=60):
    """Sentences of five or more words (headings and list markers stripped), in order."""
    out = []
    for ln in (text or "").splitlines():
        ln = ln.strip()
        if not ln or re.match(r"^#+\s", ln):
            continue
        ln = re.sub(r"^\s*(?:\d+[.)]|[-*•])\s+", "", ln)
        for s in re.split(r"(?<=[.!?])\s+", _plain(ln)):
            if len(s.split()) >= 5:
                out.append(s.strip())
    return out[:limit]


def _words(s):
    return {w for w in _WORD.findall(s.lower()) if w not in _STOP}


def _same(a, b):
    wa, wb = _words(a), _words(b)
    if not wa or not wb:
        return False
    return len(wa & wb) / len(wa | wb) >= SAME_CLAIM


def _match(old, new):
    """Pairs each new claim with an old one it repeats; returns (kept new, added new, dropped old)."""
    used, kept, added = set(), [], []
    for n in new:
        hit = next((i for i, o in enumerate(old) if i not in used and _same(o, n)), None)
        if hit is None:
            added.append(n)
        else:
            used.add(hit)
            kept.append(n)
    dropped = [o for i, o in enumerate(old) if i not in used]
    return kept, added, dropped


def overlap(a, b):
    """0 to 1: the share of claims the two texts have in common (1 = the same points)."""
    ca, cb = key_claims(a), key_claims(b)
    if not ca and not cb:
        return 1.0
    if not ca or not cb:
        return 0.0
    kept, _, _ = _match(ca, cb)
    return round(len(kept) / max(len(ca), len(cb)), 4)


def revised(text):
    part = _section(text, r"revised (?:full )?answer")
    return (part or text or "").strip()


def what_changed(old, new, limit=12):
    """A's first answer vs its revised answer: {"added", "dropped", "kept", "same"} (same = share kept, 0 to 1)."""
    old_c, new_c = key_claims(old), key_claims(revised(new))
    kept, added, dropped = _match(old_c, new_c)
    same = round(len(kept) / max(len(old_c), len(new_c)), 4) if (old_c or new_c) else 1.0
    return {"added": [s[:300] for s in added[:limit]], "dropped": [s[:300] for s in dropped[:limit]], "kept": len(kept), "same": same}
