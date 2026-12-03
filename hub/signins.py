"""Saved sign-ins for "keep me signed in" (Chrome extension 0.5.0).

You type a site's username and password once in the extension's Coco bubble. They are kept here, on the PC, locked
with Windows' own lock for your account (DPAPI): only your Windows account on this PC can unlock them, and the file
on its own is useless anywhere else. The Pi never gets them. The extension asks for one only to fill the sign-in page
of that exact site, in this PC's Chrome.

File: hub/signins.json (gitignored). Each entry is {host: {"user", "pass" (both locked, base64), "saved"}}.
"""
import base64
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
FILE = HERE / "signins.json"
MAX_SITES = 20


class SigninError(Exception):
    pass


# ---------------- Windows' lock (DPAPI) ----------------

def _dpapi(data, unlock):
    if sys.platform != "win32":
        raise SigninError("Saved sign-ins only work on Windows")
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(data, len(data))
    inp, out = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), Blob()
    fn = ctypes.windll.crypt32.CryptUnprotectData if unlock else ctypes.windll.crypt32.CryptProtectData
    if not fn(ctypes.byref(inp), None, None, None, None, 0x1, ctypes.byref(out)):     # 0x1: never show a Windows prompt
        raise SigninError("Windows couldn't " + ("unlock" if unlock else "lock") + " that sign-in")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def lock(text):
    return base64.b64encode(_dpapi(str(text).encode("utf-8"), False)).decode("ascii")


def unlock(box):
    return _dpapi(base64.b64decode(box), True).decode("utf-8")


# ---------------- the list ----------------

def clean_host(host):
    host = str(host or "").strip().lower().rstrip(".")
    if not host or "/" in host or ":" in host or " " in host or "." not in host:
        raise SigninError("That isn't a site name")
    return host


def _read(path=None):
    path = path or FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(data, path=None):
    path = path or FILE
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    tmp.replace(path)


def hosts(path=None):
    """The sites with a saved sign-in (names only, nothing secret)."""
    return sorted(_read(path))


def save(host, user, password, path=None):
    host = clean_host(host)
    user, password = str(user or "").strip(), str(password or "")
    if not user or not password:
        raise SigninError("Type both the username and the password")
    if len(user) > 200 or len(password) > 500:
        raise SigninError("That's too long to be a sign-in")
    data = _read(path)
    if host not in data and len(data) >= MAX_SITES:
        raise SigninError("That's the most sign-ins it keeps. Forget one first.")
    data[host] = {"user": lock(user), "pass": lock(password), "saved": time.time()}
    _write(data, path)
    return hosts(path)


def get(host, path=None):
    """(user, password) for exactly this site, or None."""
    entry = _read(path).get(clean_host(host))
    if not entry:
        return None
    return unlock(entry["user"]), unlock(entry["pass"])


def forget(host, path=None):
    data = _read(path)
    data.pop(clean_host(host), None)
    _write(data, path)
    return hosts(path)
