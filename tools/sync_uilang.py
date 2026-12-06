# Keep the Pi's copy of the office's UI language identical to the office's own files.
#   hub\.venv\Scripts\python tools\sync_uilang.py           copy the office files over the Pi's copies
#   hub\.venv\Scripts\python tools\sync_uilang.py --check   only report: exit 1 when a copy differs (tests/test_uilang.py does the same)
# The originals live in the office (detceti/kindkoala/kindkoala); the Pi is a separate machine, so it carries its own copy
# in pi/ui/vendor/uilang/. Never edit the copies by hand: change the office files, then run this.
# Set UILANG_OFFICE to point at a different office folder.

import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
COPY = HERE / "pi" / "ui" / "vendor" / "uilang"
OFFICE = Path(os.environ.get("UILANG_OFFICE") or HERE.parent / "detceti" / "kindkoala" / "kindkoala")
FILES = {"uilang.js": "web/uilang.js", "uilang.css": "web/uilang.css", "uilang_spec.json": "uilang_spec.json"}   # copy name -> office path


def norm(b):
    return b.replace(b"\r\n", b"\n")      # git may check either copy out with Windows line endings


def drift(office=OFFICE, copy=COPY):
    """Names of the copies that differ from (or are missing next to) the office originals. None if the office isn't here."""
    if not all((office / src).is_file() for src in FILES.values()):
        return None
    return [name for name, src in FILES.items() if not (copy / name).is_file() or norm((copy / name).read_bytes()) != norm((office / src).read_bytes())]


def main(argv):
    bad = drift()
    if bad is None:
        print(f"The office files aren't at {OFFICE}. Set UILANG_OFFICE to the folder that holds uilang_spec.json.")
        return 2
    if "--check" in argv:
        print("Copies match the office." if not bad else "Out of date: " + ", ".join(bad) + ". Run tools/sync_uilang.py to copy them.")
        return 1 if bad else 0
    COPY.mkdir(parents=True, exist_ok=True)
    for name, src in FILES.items():
        shutil.copyfile(OFFICE / src, COPY / name)
    print(f"Copied {len(FILES)} files from {OFFICE} to {COPY.relative_to(HERE)}" + (f" (changed: {', '.join(bad)})" if bad else " (no changes)"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
