"""Pip's Scrapbook: photos and pictures you show him, with what he thought and what you told him.

You can show him something two ways: the "Show Pip" button, or by dropping a picture into the "Show Pip" folder
(inside his folder). Your file is left exactly where it is; he keeps a smaller copy in his scrapbook. You can
take any picture out of his scrapbook again whenever you like.

If his brain can see pictures (some online brains, or a vision model), he looks at it. If it can't, he says so
honestly and asks you about it instead.
"""
import io
import time
import uuid
from pathlib import Path

from PIL import Image, ImageOps

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}


class Scrapbook:
    def __init__(self, data_dir, store):
        self.dir = Path(data_dir) / "scrapbook"
        self.inbox = Path(data_dir) / "Show Pip"
        self.path = Path(data_dir) / "scrapbook.json"
        self.store = store
        self.d = store.read_json(self.path, None) or {"pages": [], "seen_files": []}

    def save(self):
        self.store.write_json(self.path, self.d)

    def add(self, data, caption="", source="upload"):
        im = Image.open(io.BytesIO(data))
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((1024, 1024))
        self.dir.mkdir(parents=True, exist_ok=True)
        pid = uuid.uuid4().hex[:8]
        im.save(self.dir / f"{pid}.jpg", "JPEG", quality=85)
        page = {"id": pid, "t": time.time(), "caption": caption.strip()[:200], "source": source, "saw": "",
                "said": "", "could_see": False}
        self.d["pages"].append(page)
        self.save()
        return page

    def jpeg(self, page):
        return (self.dir / f"{page['id']}.jpg").read_bytes()

    def get(self, pid):
        return next((p for p in self.d["pages"] if p["id"] == pid), None)

    def remove(self, pid):
        p = self.get(pid)
        if not p:
            return False
        self.d["pages"].remove(p)
        (self.dir / f"{pid}.jpg").unlink(missing_ok=True)
        self.save()
        return True

    def new_in_inbox(self):
        """Pictures dropped in the Show Pip folder that he hasn't seen yet (the files themselves are left alone)."""
        self.inbox.mkdir(parents=True, exist_ok=True)
        out = []
        for f in sorted(self.inbox.iterdir()):
            if f.suffix.lower() not in IMAGE_EXT or not f.is_file():
                continue
            key = f"{f.name}|{f.stat().st_size}|{int(f.stat().st_mtime)}"
            if key in self.d["seen_files"]:
                continue
            self.d["seen_files"] = (self.d["seen_files"] + [key])[-2000:]
            out.append(f)
        if out:
            self.save()
        return out

    def block(self, owner):
        pages = self.d["pages"][-6:]
        if not pages:
            return ""
        lines = [f"YOUR SCRAPBOOK (pictures {owner} has shown you):"]
        for p in pages:
            what = p["saw"] or "you couldn't see it clearly"
            lines.append(f"- {time.strftime('%d %b', time.localtime(p['t']))}: {p['caption'] or 'no caption'} ({what})")
        return "\n".join(lines) + "\n"
