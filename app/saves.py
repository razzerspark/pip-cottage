"""Save slots: every Pip is kept. Starting a new game or loading another Pip first saves the current one.

A Pip's life is his world, memories, chats, letters, timeline and personality (soul.md). Settings and the brain
are shared by every Pip on this computer.
"""
import json
import shutil
import time
from pathlib import Path

LIFE_FILES = ["world.json", "notes.json", "mail.json", "timeline.json", "soul.md", "hobbies.json", "calendar.json", "showcase.json", "scrapbook.json", "inner.json", "people.json"]   # each Pip keeps his own personality
LIFE_DIRS = ["chats", "timeline_photos", "backups", "things", "sites", "drawings", "Pip's Things", "scrapbook"]   # each Pip keeps his own backups


class Saves:
    def __init__(self, data_dir: Path):
        self.data = data_dir
        self.dir = data_dir / "saves"
        self.dir.mkdir(parents=True, exist_ok=True)

    def _slot(self, pid):
        if not pid or not all(c.isalnum() or c == "-" for c in pid):
            raise ValueError("bad save id")
        return self.dir / pid

    def archive(self, pid, meta, snapshot=None):
        """Copy the current Pip's life into his own slot (replacing his older save)."""
        slot = self._slot(pid)
        tmp = self.dir / f".{pid}.tmp"
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir()
        for f in LIFE_FILES:
            if (self.data / f).exists():
                shutil.copy2(self.data / f, tmp / f)
        for d in LIFE_DIRS:
            if (self.data / d).exists():
                shutil.copytree(self.data / d, tmp / d)
        if snapshot:
            (tmp / "snapshot.jpg").write_bytes(snapshot)
        elif (slot / "snapshot.jpg").exists():
            shutil.copy2(slot / "snapshot.jpg", tmp / "snapshot.jpg")
        (tmp / "meta.json").write_text(json.dumps({**meta, "id": pid, "saved_at": time.time()}, indent=1), encoding="utf-8")
        shutil.rmtree(slot, ignore_errors=True)
        tmp.rename(slot)          # swapped in whole, so a crash never leaves a half-written save

    def clear_active(self):
        for f in LIFE_FILES:
            (self.data / f).unlink(missing_ok=True)
        for d in LIFE_DIRS:
            shutil.rmtree(self.data / d, ignore_errors=True)

    def restore(self, pid):
        slot = self._slot(pid)
        if not (slot / "meta.json").exists():
            raise FileNotFoundError(pid)
        self.clear_active()
        for f in LIFE_FILES:
            if (slot / f).exists():
                shutil.copy2(slot / f, self.data / f)
        for d in LIFE_DIRS:
            if (slot / d).exists():
                shutil.copytree(slot / d, self.data / d)

    def list(self):
        out = []
        for m in self.dir.glob("*/meta.json"):
            try:
                d = json.loads(m.read_text(encoding="utf-8"))
                d["snapshot"] = (m.parent / "snapshot.jpg").exists()
                out.append(d)
            except Exception:
                pass
        return sorted(out, key=lambda d: d.get("saved_at", 0), reverse=True)

    def snapshot_path(self, pid):
        return self._slot(pid) / "snapshot.jpg"
