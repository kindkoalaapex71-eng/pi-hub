# Build the zip to put on the Raspberry Pi 5.
#   hub\.venv\Scripts\python pack_pi.py
# Makes dist/pi-hub-pi-<date>.zip with the Pi app's code and pages (plus ui/mystuff.json, the words of your own files, if you gathered them), never
# config.json, memory.db, brain/, backups/ or models/. Line endings are turned
# into Linux ones (Windows ones break the .sh scripts on the Pi).

import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PI = HERE / "pi"
CODE = {".py", ".html", ".sh", ".md", ".css", ".js"}
ART = {".webp", ".jpg", ".png"}     # the touchscreen's pictures (ui/art-*): copied byte for byte
NEVER = {"config.json", "memory.db", "memory.db-wal", "memory.db-shm"}


def main():
    out = HERE / "dist" / f"pi-hub-pi-{time.strftime('%Y%m%d-%H%M')}.zip"
    out.parent.mkdir(exist_ok=True)
    files = sorted(f for d in (PI, PI / "ui") for f in d.iterdir() if f.is_file() and (f.suffix in CODE or (f.suffix in ART and f.name.startswith("art-"))) and f.name not in NEVER)   # ui/ = the touchscreen
    files += sorted(f for f in (PI / "ui" / "vendor").rglob("*") if f.is_file())     # KaTeX and diff2html, byte for byte
    files += [f for f in [PI / "ui" / "mystuff.json"] if f.is_file()]               # the words of your own files, gathered by hub/mystuff.py
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files + [HERE / "README.md"]:
            data = f.read_bytes() if f.suffix in ART or "vendor" in f.parts else f.read_bytes().replace(b"\r\n", b"\n")
            name = f"pi-hub/{f.relative_to(HERE).as_posix()}"
            info = zipfile.ZipInfo(name, time.localtime()[:6])
            info.external_attr = (0o755 if f.suffix == ".sh" else 0o644) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)
    print(f"Made {out.relative_to(HERE)} ({out.stat().st_size // 1024} KB, {len(files) + 1} files)")
    print("Put it on the Pi, then:  unzip pi-hub-pi-*.zip -d ~ && bash ~/pi-hub/pi/install.sh")
    print("Already installed?      bash ~/pi-hub/pi/update.sh pi-hub-pi-*.zip")


if __name__ == "__main__":
    main()
