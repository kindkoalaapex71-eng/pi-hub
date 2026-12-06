# Rich answers on the hub: the part of the assistant's briefing that teaches the brain the office's UI language, and the
# helper that takes a UI script back out of an answer before it is read aloud.
#
# The language itself (components, rules, examples) comes from ui/vendor/uilang/uilang_spec.json, a copy of the office's
# uilang_spec.json kept identical by tools/sync_uilang.py (tests/test_uilang.py fails when they drift). The touchscreen draws
# a script with ui/vendor/uilang/uilang.js, loaded only when an answer has one (ui/hub-uilang.js). A script never runs
# anything: buttons and forms come back to the assistant as the next message, so every tool and every tap-to-confirm
# still applies.

import json
import re
from pathlib import Path

SPEC_PATH = Path(__file__).resolve().parent / "ui" / "vendor" / "uilang" / "uilang_spec.json"
_spec = None

# On the hub a script goes in a ```ui block so a short spoken line can sit before it (and the voice tools on the PC can
# drop the same block). This replaces the spec's "no code fences, no prose" line for this screen only.
HUB_NOTE = (
    "\n\nRICH ANSWERS: the 'plain text only' rule above is for text answers. When a table, a chart, a short form or a card "
    "clearly helps on this 800x480 touchscreen, add a UI script. Write one short plain sentence first (it is what gets read "
    "aloud), then the script inside a fenced block that starts with ```ui and ends with ```. Nothing after the block. "
    "This replaces the 'no code fences, no prose' line below. Most answers stay plain text: use a script only when it is "
    "clearly easier to read or tap than a sentence.\n"
    "On this hub: FollowUps and @ToAssistant buttons send their text as the user's next message. A Form's values also come "
    "back to you as the next message, and you act on them only with your normal tools, so every change still waits for the "
    "user's tap where it always does. Never use a form to skip that. @Open does nothing here; don't use it. Keep charts to "
    "about 12 labels and tables to about 8 rows. Use only numbers the tools gave you.\n\n"
)


def spec():
    global _spec
    if _spec is None:
        _spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
    return _spec


# ---- the prompt (a line-for-line mirror of the office's uilang.prompt_for / UiLang.promptFor; tests/test_uilang.py checks it)
def _type_text(p):
    if p.get("type") == "enum" and p.get("values"):
        return "|".join(f'"{v}"' for v in p["values"])
    return p.get("type", "any")


def signature(c):
    return c["name"] + "(" + ", ".join(f"{p['name']}{'' if p.get('required') else '?'}: {_type_text(p)}" for p in c.get("props", [])) + ")"


def prompt_for(style="chat"):
    P = spec()["prompt"]
    L = P["intro"] + [""] + ["SYNTAX:"] + P["syntax"] + [""]
    L.append("COMPONENTS (positional arguments in this order; ? marks optional):")
    for c in spec()["components"]:
        L.append("- " + signature(c) + (": " + c["description"] if c.get("description") else ""))
    L += ["", "ACTIONS:"] + P["actions"]
    L += ["", "RULES:"] + P["rules"]
    st = P["styles"].get(style) or []
    if st:
        L += [""] + st
    L += ["", "EXAMPLE:"] + (P["examples"].get(style) or P["examples"]["chat"])
    return "\n".join(L)


def system_part():
    """What gets added to the assistant's briefing. 'compact' is the spec's small-screen style."""
    return HUB_NOTE + prompt_for("compact")


def wanted(cfg, brain):
    """Rich answers are offered to an online or PC brain, not to the Pi's own small model (it can't write the language well
    and the extra briefing slows it down), unless uilang_local is turned on. uilang: false turns them off everywhere."""
    if cfg.get("uilang") is False:
        return False
    return not brain.get("own") or bool(cfg.get("uilang_local"))


# ---- taking a script back out of an answer
_FENCE = re.compile(r"```[ \t]*(?:ui|uilang)[ \t]*\n.*?(?:\n[ \t]*```|\Z)", re.S | re.I)
_STMT = re.compile(r"^[A-Za-z_]\w*\s*=(?!=)")


def looks_like_ui(text):
    """The whole answer is a bare script (first line is name = ..., some line is root = ...). Same test as UiLang.isUiLang."""
    lines = [ln.strip() for ln in str(text or "").replace("\r\n", "\n").split("\n")]
    lines = [ln for ln in lines if ln and not ln.startswith("```")]
    return bool(lines) and bool(_STMT.match(lines[0])) and any(re.match(r"^root\s*=(?!=)", ln) for ln in lines)


def plain(text):
    """The answer without any UI script: what to read aloud, copy or save as a note."""
    text = str(text or "")
    if looks_like_ui(text):
        return ""
    return re.sub(r"\n{3,}", "\n\n", _FENCE.sub("", text)).strip()
