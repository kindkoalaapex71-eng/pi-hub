# Research Hub - My stuff: put the files you already have on this PC into the hub's memory.
#
#   hub\.venv\Scripts\python hub\mystuff.py            read the files and write pi/ui/mystuff.json
#   hub\.venv\Scripts\python hub\mystuff.py --peek X   show the first lines of one file (to see what it is)
#
# mystuff_list.json (next to this file, never in git) says which files go to which class or project. This reads the
# words out of each one (markdown, text, web pages, Word files, PDFs, notebooks) and writes pi/ui/mystuff.json. The Pi
# app loads that file when it starts: each class or project becomes a place on the map, each file a note in its
# memory. Only the words are copied, not the files themselves. Nothing here talks to the internet or to any AI.

import glob
import html
import json
import re
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIST = HERE / "mystuff_list.json"
OUT = HERE.parent / "pi" / "ui" / "mystuff.json"      # in ui/ because the Pi's updater copies that whole folder
CAP = 9000                 # characters kept from one file: enough to search and ask about, small enough for the Pi
TYPES = {".md": "Write-up", ".txt": "Text", ".html": "Web page", ".docx": "Word file", ".pdf": "PDF", ".ipynb": "Notebook", ".py": "Code"}
SECRET = re.compile(r"(?i)\b(api[_ -]?key|secret|password|passwd|token|bearer)\b\s*[:=]\s*\S+|\bsk-[A-Za-z0-9_-]{16,}|\bgh[pousr]_[A-Za-z0-9]{20,}|\bAIza[0-9A-Za-z_-]{30,}")


def _tidy(text):
    text = SECRET.sub("[hidden]", text.replace("\r", "").replace("\x00", ""))
    text = re.sub(r"[ \t]{2,}", " ", re.sub(r"[ \t]+\n", "\n", text))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _html(raw):
    raw = re.sub(r"(?is)<(script|style|svg|head)\b.*?</\1>", " ", raw)
    raw = re.sub(r"(?i)<(br|/p|/div|/h[1-6]|/li|/tr)\s*/?>", "\n", raw)
    return html.unescape(re.sub(r"<[^>]+>", " ", raw))


def _docx(path):
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", "replace")
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<w:tab/>", "\t", xml)
    return html.unescape(re.sub(r"<[^>]+>", "", xml))


def _pdf(path):
    from pypdf import PdfReader
    out, size = [], 0
    for page in PdfReader(str(path)).pages[:40]:
        t = page.extract_text() or ""
        lines = [l.strip() for l in t.splitlines() if l.strip()]
        if len(lines) > 30 and sum(len(l) for l in lines) / len(lines) < 9:      # one word per line: put the sentences back
            t = " ".join(lines)
        out.append(t)
        size += len(t)
        if size > CAP * 2:
            break
    return "\n".join(out)


def _ipynb(path):
    nb = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    parts = []
    for cell in nb.get("cells", []):
        src = "".join(cell.get("source") or [])
        if cell.get("cell_type") == "markdown":
            parts.append(src)
        elif src.strip():
            parts.append("```\n" + src[:1500] + "\n```")
    return "\n\n".join(parts)


def read(path):
    """The words in one file, or '' when it has none we can get (a scanned page, say)."""
    ext = path.suffix.lower()
    try:
        if ext == ".docx":
            text = _docx(path)
        elif ext == ".pdf":
            text = _pdf(path)
        elif ext == ".ipynb":
            text = _ipynb(path)
        elif ext in (".html", ".htm"):
            text = _html(path.read_text(encoding="utf-8", errors="replace"))
        else:
            text = path.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        print(f"  can't read {path.name}: {type(e).__name__}")
        return ""
    return _tidy(text)


def _title(path):
    name = re.sub(r"\s*\(\d+\)", "", path.stem)
    name = re.sub(r"\.(pptx|pdf|docx)$", "", name, flags=re.I)
    return re.sub(r"[_\s]+", " ", name).strip()


def gather():
    plan = json.loads(LIST.read_text(encoding="utf-8"))
    out, skipped = [], []
    for p in plan["places"]:
        files, seen = [], set()
        for pattern in p["files"]:
            hits = sorted(glob.glob(str(Path(pattern).expanduser())))
            if not hits:
                skipped.append(f"{p['name']}: nothing matches {pattern}")
            for hit in hits:
                path = Path(hit)
                title = _title(path)
                if not path.is_file() or title.lower() in seen:
                    continue
                text = read(path)
                if len(text) < 80:                      # a scan or a picture: no words to keep
                    skipped.append(f"{p['name']}: no words in {path.name}")
                    continue
                seen.add(title.lower())
                more = len(text) > CAP
                files.append({"key": f"{p['name']}/{title}".lower(), "title": title, "type": TYPES.get(path.suffix.lower(), "File"), "when": path.stat().st_mtime,
                              "text": text[:CAP] + ("\n\n[The rest is in the file on your PC: " + path.name + "]" if more else "")})
        out.append({"name": p["name"], "kind": p["kind"], "files": files})
        print(f"{p['name']:<28} {p['kind']:<9} {len(files)} files")
    OUT.write_text(json.dumps({"places": out}, ensure_ascii=False), encoding="utf-8")
    print(f"\nWrote {OUT.name}: {sum(len(p['files']) for p in out)} files in {len(out)} places, {OUT.stat().st_size // 1024} KB")
    for s in skipped:
        print("  skipped -", s)


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--peek":
        for hit in sorted(glob.glob(sys.argv[2])):
            print("=====", Path(hit).name, "\n" + read(Path(hit))[:int(sys.argv[3]) if len(sys.argv) > 3 else 300].replace("\n", " | "))
    else:
        gather()
