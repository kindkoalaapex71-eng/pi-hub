# Coco's small brain helper for the learning features (dreams.py, ideatourney.py).
#
# Asks a subscription brain on the PC (Claude Code, Gemini CLI, Codex) through the hub, skipping brains that
# brainhealth.py knows are out (usage limit, not signed in) and standing in with the next one. A Budget caps how
# many calls one job may make, so a nightly run can never burn through a plan. writer_and_judge() picks two
# different brains when two are free, so a brain never grades its own work unless it's the only one left.
# Nothing here decides what is private: callers only pass text that may go to an online brain.

import brainhealth


class NoBrain(Exception):
    """No brain could answer (none free, all out, or the PC is off)."""


class Budget:
    def __init__(self, calls):
        self.left = max(0, int(calls))
        self.used = 0

    def take(self):
        if self.left <= 0:
            raise NoBrain("Out of brain calls for this run")
        self.left -= 1
        self.used += 1


def free(c, now=None):
    """The subscription brains that aren't known to be out, in the usual order."""
    brainhealth.init(c)
    return [e for e in brainhealth.settings(c, "General")["order"] if not brainhealth.out(c, e, now)]


def writer_and_judge(c, now=None):
    """-> (writer, judge, same). same=True when only one brain is free and it has to judge too."""
    got = free(c, now)
    if not got:
        return None, None, False
    if len(got) == 1:
        return got[0], got[0], True
    return got[0], got[1], False


async def ask(app, engine, prompt, budget=None, avoid=(), timeout=300):
    """Ask one brain; if it's out, the next free one that isn't in avoid. -> (text, engine that answered)."""
    tried = list(avoid)
    used = engine
    while used:
        if budget:
            budget.take()
        try:
            r = await app["hub_call"](app, "POST", "/api/brains/ask", {"brain": used, "prompt": prompt}, timeout=timeout)
            text = (r.get("text") or "").strip()
            if not text:
                raise NoBrain(r.get("error") or "It came back empty")
            with app["db"]() as c:
                brainhealth.mark_ok(c, used)
            return text, used
        except Exception as e:
            err = str(e)[:300] or "It couldn't answer"
        tried.append(used)
        with app["db"]() as c:
            if not brainhealth.mark_bad(c, used, err):
                raise NoBrain(err)
            used = brainhealth.next_engine(c, "General", tried)
    raise NoBrain("No brain is free right now")
