"""Pip's Things: a folder on the person's computer with everything Pip has made (drawings, tunes, websites...),
plus the moments when he can't wait to show you something new.

The folder sits inside Pip's own data folder, so it survives updates and goes if Pip is deleted. Nothing leaves
it unless you click "Save to my Downloads" on something he shows you.
"""
import re
import shutil
import time
import uuid
from pathlib import Path


def nice_name(s):
    s = re.sub(r"[^\w .\-]", "", s, flags=re.UNICODE).strip()
    return re.sub(r"\s+", " ", s)[:60] or "something"


class Showcase:
    def __init__(self, data_dir, store):
        self.dir = Path(data_dir) / "Pip's Things"
        self.path = Path(data_dir) / "showcase.json"
        self.store = store
        self.d = store.read_json(self.path, None) or {"items": []}

    def save(self):
        self.store.write_json(self.path, self.d, backup=False)

    def add(self, kind, title, ext, data=None, src=None, text="", show=True):
        """Keep a copy of something he made, nicely named, and (usually) ask to show it to you."""
        self.dir.mkdir(parents=True, exist_ok=True)
        base = f"{time.strftime('%Y-%m-%d')} {nice_name(title)}"
        f, n = self.dir / f"{base}.{ext}", 2
        while f.exists():
            f, n = self.dir / f"{base} ({n}).{ext}", n + 1
        if data is not None:
            f.write_bytes(data)
        elif src is not None and Path(src).is_dir():
            shutil.copytree(src, f.with_suffix(""))
            f = f.with_suffix("")
        elif src is not None:
            shutil.copyfile(src, f)
        item = {"id": uuid.uuid4().hex[:8], "t": time.time(), "kind": kind, "title": title[:80], "file": f.name,
                "text": text[:300], "shown": not show, "reaction": ""}
        self.d["items"].append(item)
        self.d["items"] = self.d["items"][-500:]
        self.save()
        return item

    def waiting(self):
        """The next thing he's bursting to show you (one at a time, and only fairly recent ones)."""
        return next((i for i in self.d["items"] if not i["shown"] and time.time() - i["t"] < 3 * 86400), None)

    def get(self, iid):
        return next((i for i in self.d["items"] if i["id"] == iid), None)

    def path_of(self, item):
        p = self.dir / item["file"]
        return p if p.exists() else None

    def seen(self, iid, reaction=""):
        i = self.get(iid)
        if i:
            i["shown"], i["reaction"] = True, reaction[:40]
            self.save()
        return i

    def to_downloads(self, iid):
        """Copy one thing into the person's Downloads folder (only when they click the button)."""
        i, downloads = self.get(iid), Path.home() / "Downloads"
        p = self.path_of(i) if i else None
        if not p or not downloads.exists():
            return None
        dest, n = downloads / p.name, 2
        while dest.exists():
            dest, n = downloads / f"{p.stem} ({n}){p.suffix}", n + 1
        shutil.copytree(p, dest) if p.is_dir() else shutil.copyfile(p, dest)
        return dest
