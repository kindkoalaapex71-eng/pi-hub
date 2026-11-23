# Research Hub - My stuff: load the files gathered on the PC (mystuff.json) into this Pi's memory.
#
# hub/mystuff.py on the PC reads your own files and writes mystuff.json next to this file. When the Pi app starts it
# calls load(): every class or project in there is created if it's missing, and every file becomes a note in it, so
# it shows on the map and Ask can use it. Loading twice changes nothing. A note you delete here stays deleted.
# Nothing is sent anywhere and no AI is asked anything.

import hashlib
import json
import time
from pathlib import Path

KINDS = {"school": "school", "research": "research", "office": "general"}     # the office's memory sits in a general project


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS mystuff (key TEXT PRIMARY KEY, project TEXT, note_id INTEGER, type TEXT, place TEXT, hash TEXT, added REAL)")


def load(c, path):
    """-> {"added": n, "updated": n, "projects": [names touched]}. Quietly does nothing when there is no file."""
    init(c)
    try:
        places = json.loads(Path(path).read_text(encoding="utf-8")).get("places") or []
    except (OSError, ValueError):
        return {"added": 0, "updated": 0, "projects": []}
    out = {"added": 0, "updated": 0, "projects": []}
    for p in places:
        name, place = str(p.get("name") or "").strip(), p.get("kind")
        if not name or place not in KINDS:
            continue
        have = c.execute("SELECT name FROM projects WHERE lower(name) = lower(?)", (name,)).fetchone()
        if have:
            name = have["name"]                           # your own class or project with this name: the files join it
        elif p.get("files"):
            c.execute("INSERT INTO projects (name, kind) VALUES (?, ?)", (name, KINDS[place]))
        touched = False
        for f in p.get("files") or []:
            key, title, text = str(f.get("key") or ""), str(f.get("title") or "Untitled"), str(f.get("text") or "")
            if not key or not text.strip():
                continue
            kind = str(f.get("type") or "File")
            body = f"{title}\n{kind} from your PC\n\n{text}"
            digest = hashlib.sha1(body.encode("utf-8")).hexdigest()
            row = c.execute("SELECT note_id, hash FROM mystuff WHERE key = ?", (key,)).fetchone()
            if row and row["hash"] == digest:
                continue
            if row:                                       # the file changed on the PC: swap the note, unless you deleted it here
                if not c.execute("SELECT 1 FROM notes WHERE id = ?", (row["note_id"],)).fetchone():
                    continue
                c.execute("DELETE FROM notes WHERE id = ?", (row["note_id"],))
            note = c.execute("INSERT INTO notes (project, kind, text, created) VALUES (?, 'source', ?, ?)", (name, body, float(f.get("when") or time.time()))).lastrowid
            c.execute("INSERT OR REPLACE INTO mystuff (key, project, note_id, type, place, hash, added) VALUES (?,?,?,?,?,?,?)", (key, name, note, kind, place, digest, time.time()))
            out["updated" if row else "added"] += 1
            touched = True
        if touched:
            out["projects"].append(name)
    return out
