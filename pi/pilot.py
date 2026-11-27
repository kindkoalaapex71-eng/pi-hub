# Pilot: the assistant runs the hub.
#
# Three things, each with its own switch (Lookout, the Assistant tab):
#   1. Does it itself. Changes the assistant used to show as a card to tap (a deadline, a study plan, filing an
#      inbox item) now just happen. config: assistant_auto (on by default).
#   2. The whole hub as tools. Any instant command, any app on screen, rules, goals, watched pages, macros, alerts
#      and a few settings. So "set me up for finals week" can become several real changes in one go.
#   3. Autopilot. A few times a day, with nobody asking, it looks at the picture and does up to three things
#      that help: a reminder, a study plan, a to-do, a rule. config: autopilot_on (on by default).
#
# Limits that stay, whatever the switches say:
#   - Only two tools reach outside the hub: send_turnin (a Canvas turn-in you typed and scheduled yourself, sent
#     early) and wake_pc. They run when your own message asks for exactly that. Autopilot can't use them, and a
#     rule autopilot writes can't contain them.
#   - It never writes graded work, and never emails, posts or messages anyone.
#   - Autopilot never deletes, never marks work as done and never changes settings.
#   - Everything it does is in the activity log, with Undo for whatever it added.

import re

from assistant import _S, _fn

SETTINGS = {"bedtime": r"(1[7-9]|2[0-3]):[0-5]\d", "night_at": r"0?[0-6]:[0-5]\d", "night_on": bool, "lookout_on": bool, "lookout_brain": bool, "patterns_on": bool, "autopilot_on": bool}

TOOLS = [
    _fn("run_command", "Run one of the hub's instant commands and get its answer. This is how you start a timer or a focus session, plan tonight, add a to-do or a note, "
        "run a macro, set a reminder, quiz, check habits, and so on. Examples: 'timer 25', 'focus on essay draft', 'plan tonight', 'todo: buy poster board', 'run homework start', 'quiz me calculus'.",
        {"text": _S}, ["text"]),
    _fn("open_app", "Open one of the hub's apps on the screen right now. name is a few words from the app's name.", {"name": _S}, ["name"]),
    _fn("show_screen", "Go to a place on the screen right now. realm is home, school, research, office or coding (coding is the realm shown as Projects: software and hardware builds); project is a class or project name.", {"realm": _S, "project": _S}, ["realm"]),
    _fn("make_rule", "Make a rule that runs by itself: when something happens, do steps. when_kind: time (when_arg 'HH:MM daily|weekdays|weekends'), deadline (a new deadline appears), "
        "grade (a grade changes), page (a watched page changes), due_in (when_arg = hours before something is due), alert (when_arg = any). "
        "Each step is an instant command, or 'show: words', 'phone: words', 'ask: question', 'buzz'. {title} {class} {when} stand for what set it off.",
        {"name": _S, "when_kind": _S, "when_arg": _S, "steps": {"type": "array", "items": _S}}, ["name", "when_kind", "steps"]),
    _fn("list_rules", "The rules that exist, with whether each is on."),
    _fn("change_rule", "Turn a rule on or off, or remove it. words are a few words from its name. to is on, off or remove.", {"words": _S, "to": {"type": "string", "enum": ["on", "off", "remove"]}}, ["words", "to"]),
    _fn("set_goal", "Set a goal with a date and dated steps. when is plain words or a date. steps are 3 to 8 concrete steps in order.", {"goal": _S, "when": _S, "steps": {"type": "array", "items": _S}}, ["goal", "when"]),
    _fn("tick_goal_step", "Mark a goal's step as done. words are a few words from the step.", {"words": _S}, ["words"]),
    _fn("watch_page", "Watch a public web page and flag it when its words change. every_minutes is 15, 60, 360 or 1440.", {"url": _S, "title": _S, "every_minutes": {"type": "integer"}}, ["url"]),
    _fn("lookout_alerts", "What the lookout has flagged right now."),
    _fn("settle_alert", "Mark a flagged alert as dealt with, or put it off. words are a few words from its title. to is done or later.", {"words": _S, "to": {"type": "string", "enum": ["done", "later"]}}, ["words", "to"]),
    _fn("save_macro", "Save a macro: one named button that runs several instant commands in order.", {"name": _S, "steps": {"type": "array", "items": _S}}, ["name", "steps"]),
    _fn("change_setting", "Change one of the hub's settings. key is one of: " + ", ".join(SETTINGS) + ". Times are 24 hour HH:MM; switches are true or false.", {"key": _S, "value": _S}, ["key", "value"]),
    _fn("recent_activity", "What the hub and you did recently, newest first."),
    _fn("send_turnin", "Send, right now, a Canvas turn-in the user already typed and scheduled. Only when the user's message asks you to send or turn it in. words are a few words from the assignment.", {"words": _S}),
    _fn("wake_pc", "Send the wake signal to the user's PC. Only when the user's message asks for it."),
]
NAMES = {t["function"]["name"] for t in TOOLS}
OUTWARD = {"send_turnin", "wake_pc"}

# what autopilot may use when nobody asked: looking, and adding small helpful things. Nothing outward, nothing deleted, nothing marked done.
SELF_TOOLS = {"whats_due", "grades", "study_status", "list_tasks", "class_overview", "list_reminders", "lookout_alerts", "list_rules", "recent_activity",
              "set_reminder", "study_plan", "add_task", "make_rule"}

# tools that change something without adding a row, so they're logged by name
ACTS = {"finish_deadline", "finish_task", "habits", "forget", "change_rule", "tick_goal_step", "settle_alert", "change_setting", "send_turnin", "wake_pc", "file_inbox", "create_project", "save_note"}

AUTO_NOTE = (
    " You run this hub for the user. When they ask for something, do it with the tools right away, every step of it, without asking permission first: "
    "what you do is logged and they can undo it. Nothing waits for a tap any more. If a request needs several changes (a rule, a goal, reminders, a plan), make all of them. "
    "After acting, say in one or two lines what you did. Ask a question only when you truly can't tell what they want. "
    "Two tools reach outside the hub, send_turnin and wake_pc: use them only when this message asks for exactly that. "
    "You still never write graded work for them to hand in, and you never email, post or message anyone."
)

SELF_SYSTEM = (
    "You are the assistant that runs a high school student's home hub. Nobody asked you anything: this is your own turn to help. "
    "Look at the picture, then do up to 3 things that would clearly help him right now, using the tools. Good moves: a study plan for a test nobody has planned for, "
    "a reminder to start something early enough to finish it, a to-do for a step that is easy to forget, a rule that would save him doing the same thing every day. "
    "Do not repeat what already exists: check reminders, to-dos and rules first. Do nothing rather than something pointless; doing nothing is a fine result. "
    "You cannot delete, mark things done, change settings, or reach anything outside the hub. "
    "Finish with two plain sentences: what you did and why. If you did nothing, say so in one sentence. Plain text only."
)


def step_words(name, args):
    a = args or {}
    words = {"run_command": f"ran: {a.get('text')}", "open_app": f"opened {a.get('name')}", "show_screen": f"went to {a.get('project') or a.get('realm')}", "make_rule": f"made a rule: {a.get('name')}",
             "change_rule": f"turned a rule {a.get('to')}: {a.get('words')}" if a.get("to") != "remove" else f"removed a rule: {a.get('words')}", "set_goal": f"set a goal: {a.get('goal')}",
             "tick_goal_step": f"ticked a goal step: {a.get('words')}", "watch_page": f"started watching {a.get('title') or a.get('url')}", "settle_alert": f"marked an alert {a.get('to')}: {a.get('words')}",
             "save_macro": f"saved a macro: {a.get('name')}", "change_setting": f"set {a.get('key')} to {a.get('value')}", "send_turnin": f"sent a turn-in{': ' + a['words'] if a.get('words') else ''}", "wake_pc": "sent the wake signal to your PC",
             "set_reminder": f"set a reminder: {a.get('text')} ({a.get('when')})", "add_task": f"added a to-do: {a.get('title')}", "study_plan": f"planned study sessions for {a.get('deadline') or a.get('title')}",
             "add_deadline": f"added a deadline: {a.get('title')}", "finish_deadline": f"marked done: {a.get('words') or a.get('title')}", "finish_task": f"ticked off: {a.get('words')}", "remember": f"remembered: {a.get('text')}",
             "forget": f"forgot: {a.get('words')}", "habits": f"ticked a habit: {a.get('tick')}", "create_project": f"made a project: {a.get('name')}", "file_inbox": f"filed an inbox item in {a.get('project')}",
             "save_note": f"saved a note in {a.get('project') or 'General'}"}
    return " ".join(str(words.get(name) or name).split())[:200]


def setting(key, value):
    """A setting the assistant may change, checked. -> (key, clean value)"""
    rule = SETTINGS.get(str(key))
    if rule is None:
        raise ValueError("That isn't a setting I can change. The ones I can: " + ", ".join(SETTINGS))
    if rule is bool:
        v = str(value).strip().lower()
        if v not in ("true", "false", "on", "off", "yes", "no"):
            raise ValueError("Say true or false")
        return key, v in ("true", "on", "yes")
    v = str(value).strip()
    if not re.fullmatch(rule, v):
        raise ValueError("Bedtime is between 17:00 and 23:59, and the night shift between 0:00 and 6:59, written like 22:30")
    return key, v


def inward_steps(steps):
    """True when none of a rule's steps reach outside the hub (for rules autopilot writes by itself)."""
    return not any(re.match(r"\s*(send turn-?in|wake pc)", str(s), re.I) for s in steps or [])
