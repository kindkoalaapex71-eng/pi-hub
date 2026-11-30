"""Loop guard: stop a brain that keeps asking for the same thing and getting the same answer.

Idea from jarvis's loopguard (no code copied). Wherever a brain runs tools in a loop, the hub remembers each call
(tool name + its arguments) and a hash of what it returned. The third time the same call comes in, and the last two
answers to it were the same, the hub refuses it and stops the loop with a plain message. It never stops quietly.

Used by:
  - assistant.run       (the assistant, and autopilot's own turns, which go through it)
  - app.run_agent       (the Organizer's tool loop)
  - factory.step_checking (a ticket whose check fails with the same output two rounds running isn't built a third time)
"""
import hashlib
import json
import re

LIMIT = 3          # the call that gets refused: the third one in a row with nothing new


def _canon(value):
    try:
        return json.dumps(value, sort_keys=True, default=str, separators=(",", ":"))
    except (TypeError, ValueError):
        return str(value)


def call_key(name, args):
    return f"{name}:{_canon(args or {})}"


# times, durations and memory addresses change between runs of the same thing; they don't count as a new answer
_NOISE = re.compile(r"\b\d{1,2}:\d{2}(:\d{2})?(\.\d+)?\b|\b\d+(\.\d+)?\s?(ms|s|sec|secs|seconds|minutes|min)\b|0x[0-9a-fA-F]+", re.I)


def digest(result):
    text = result if isinstance(result, str) else _canon(result)
    return hashlib.sha256(_NOISE.sub("#", text).encode("utf-8", "replace")).hexdigest()[:16]


class Guard:
    """One per loop. history is a list of [key, digest] pairs, so it can be saved as JSON and picked up later."""

    def __init__(self, history=None, limit=LIMIT):
        self.history = [list(x) for x in (history or []) if isinstance(x, (list, tuple)) and len(x) == 2]
        self.limit = max(2, int(limit))
        self.stopped = ""

    def _seen(self, key):
        return [d for k, d in self.history if k == key]

    def blocked(self, name, args=None, words=""):
        """'' if this call may run; otherwise the message saying why the loop stops."""
        seen = self._seen(call_key(name, args))
        last = seen[-(self.limit - 1):]
        if len(last) == self.limit - 1 and len(set(last)) == 1:
            what = words or str(name)
            self.stopped = (f"I stopped there: the brain asked for the same thing ({what}) a {ordinal(self.limit)} time, "
                            f"and the last {self.limit - 1} answers were exactly the same, so it was going round in circles.")
            return self.stopped
        return ""

    def saw(self, name, args, result):
        self.history.append([call_key(name, args), digest(result)])
        del self.history[:-200]                     # a loop never needs more than this


def ordinal(n):
    return {2: "second", 3: "third", 4: "fourth", 5: "fifth"}.get(n, f"{n}th")
