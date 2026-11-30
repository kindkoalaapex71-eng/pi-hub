"""Secret-looking text never goes into the hub's memory.

Idea from jarvis's memoryFacts / SECRETISH check (no code copied). Before the hub keeps a fact it learned from a chat
(the assistant's "remember", "remember that ..." typed on Home, the night shift's "worth remembering?", notebook
findings, Dreams lessons) it asks why_secret(text). If the text looks like one of these, it is not saved:
  - a card number: 13 to 19 digits (spaces or dashes allowed) that pass the Luhn check
  - a password: "password is ...", "my pin: ...", "passcode = ..."
  - an API key or token: sk-..., ghp_..., xoxb-..., AKIA..., AIza..., a JWT, "api key is ...", or a long run of hex
    or base64-looking characters
  - a US social security number: 123-45-6789, or "SSN 123456789"
Normal facts ("Mr. Lee wants MLA format", "the bio test is on chapter 4", "my locker is 1123") still save.
"""
import re

CARD = re.compile(r"(?<![\d-])\d(?:[ -]?\d){12,18}(?![\d-])")
# a password/PIN told outright. The word after it must look like a value, not ordinary English ("password is required").
PASSWORD = re.compile(r"\b(?:pass ?word|passwd|pwd|passcode|pass ?phrase|pin(?: code| number)?)\b\s*(?:is|was|=|:|-)\s*[\"'“]?(?P<v>[^\s\"'”]{3,})", re.I)
NOT_A_VALUE = {"the", "a", "an", "my", "your", "his", "her", "our", "their", "same", "required", "needed", "wrong", "right", "correct",
               "incorrect", "changed", "reset", "expired", "saved", "stored", "written", "hidden", "short", "long", "weak", "strong",
               "not", "also", "still", "in", "on", "at", "for", "from", "with", "taped", "kept", "case", "sensitive", "different",
               "easy", "hard", "secret", "private", "unknown", "forgotten", "lost", "set", "new", "old", "below", "above", "there", "here"}
NAMED_KEY = re.compile(r"\b(?:api[ _-]?key|access[ _-]?key|secret(?:[ _-]?key)?|auth[ _-]?token|access[ _-]?token|bearer|token|private[ _-]?key)\b"
                       r"\s*(?:is|was|=|:)?\s*[\"']?(?P<v>[A-Za-z0-9_\-./+=]{12,})", re.I)
PREFIXED = re.compile(
    r"\b(?:sk-(?:proj-|ant-)?[A-Za-z0-9_\-]{16,}|sk_(?:live|test)_[A-Za-z0-9]{12,}|[pr]k_(?:live|test)_[A-Za-z0-9]{12,}"
    r"|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|glpat-[A-Za-z0-9_\-]{16,}|xox[abprs]-[A-Za-z0-9\-]{10,}"
    r"|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_\-]{30,}|gsk_[A-Za-z0-9]{20,}|hf_[A-Za-z0-9]{20,}|npm_[A-Za-z0-9]{20,}"
    r"|eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,})")
HEX = re.compile(r"(?<![A-Za-z0-9])[0-9a-fA-F]{32,}(?![A-Za-z0-9])")
LONG = re.compile(r"(?<![A-Za-z0-9+_\-/.])[A-Za-z0-9+_\-]{32,}={0,2}(?![A-Za-z0-9+_\-/.])")
URL = re.compile(r"\bhttps?://\S+", re.I)
SSN = re.compile(r"(?<![\d-])(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4}(?![\d-])")
SSN_NAMED = re.compile(r"\b(?:ssn|social security(?: number| no\.?| #)?)\b\D{0,12}\d{3}[ -]?\d{2}[ -]?\d{4}(?!\d)", re.I)


def luhn(digits):
    total, odd = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if odd:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        odd = not odd
    return total % 10 == 0


def _keyish(token):
    """A long run that's a key, not a word: it mixes letters and digits (most keys and tokens do)."""
    return bool(re.search(r"\d", token)) and bool(re.search(r"[A-Za-z]", token)) and len(set(token)) >= 10


def _random_run(token):
    """A long run with no label: only counted when it looks random (upper, lower and digits all mixed in, or lots of digits)."""
    digits = sum(ch.isdigit() for ch in token)
    mixed = digits >= 2 and re.search(r"[a-z]", token) and re.search(r"[A-Z]", token)
    return bool(mixed or (digits >= len(token) // 4 and re.search(r"[A-Za-z]", token))) and len(set(token)) >= 12


def why_secret(text):
    """'' when the text is fine to keep; otherwise what it looks like ('a card number', 'a password', ...)."""
    s = str(text or "")
    if not s.strip():
        return ""
    for m in CARD.finditer(s):
        digits = re.sub(r"\D", "", m.group())
        if 13 <= len(digits) <= 19 and luhn(digits) and len(set(digits)) > 1:
            return "a card number"
    if SSN.search(s) or SSN_NAMED.search(s):
        return "a social security number"
    for m in PASSWORD.finditer(s):
        if m.group("v").lower().strip(".,;!?") not in NOT_A_VALUE:
            return "a password"
    if PREFIXED.search(s):
        return "an API key or token"
    for m in NAMED_KEY.finditer(s):
        if _keyish(m.group("v")):
            return "an API key or token"
    bare = URL.sub(" ", s)                      # a long id inside a link (a Google Doc, a video) is an address, not a key
    if HEX.search(bare):
        return "an API key or token"
    if any(_random_run(m.group()) for m in LONG.finditer(bare)):
        return "an API key or token"
    return ""


def refusal(what):
    return f"That looks like {what}, so I didn't save it. Secrets don't go in the hub's memory; keep them in a password manager."
