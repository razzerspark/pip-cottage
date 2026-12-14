"""Pip's long-term memory, and keeping it safe.

- chats/YYYY-MM.jsonl   every message ever said, append-only (one JSON object per line)
- notes.json            things Pip has learned and chosen to remember (shown in the app; deletable)
- backups/<file>/...    a copy after every memory write: the last 20, plus one per day for 30 days

All JSON is written atomically (temp file, flush to disk, rename), then backed up. Loading checks
the file parses; if it doesn't, the newest good backup is restored automatically.
"""
import json
import os
import re
import shutil
import time
from datetime import datetime
from pathlib import Path

KEEP_RECENT = 20
KEEP_DAILY_DAYS = 30
STOP = set("""a an the and or but if then so to of in on at for with about from by is are was were be been am i
you he she it we they me my your our their this that these those do does did have has had not no yes
just really very what when where who why how can could would should will shall may might must there here
oh ok okay hi hey hello im i'm its it's dont don't like get got going go""".split())


def words(text):
    return {w for w in re.findall(r"[a-z0-9']+", text.lower()) if len(w) > 2 and w not in STOP}


class Store:
    frozen = False   # set while Pip's data is being wiped: nothing gets written

    def __init__(self, data_dir: Path):
        self.dir = data_dir
        self.backups = data_dir / "backups"
        self.restored = []  # names of files restored from backup this run (Pip mentions it)

    # ---------- safe JSON ----------
    def write_json(self, path: Path, obj, backup=True):
        if Store.frozen:
            return
        tmp = path.with_suffix(path.suffix + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=1, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        if backup:
            self.backup(path)

    def read_json(self, path: Path, default):
        """Read a JSON file; if it's missing return default, if it's damaged restore the newest good backup."""
        if not path.exists():
            return default
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            for b in self.list_backups(path):
                try:
                    obj = json.loads(b.read_text(encoding="utf-8"))
                except Exception:
                    continue
                damaged = path.with_name(f"{path.stem}.damaged-{int(time.time())}{path.suffix}")
                shutil.copy2(path, damaged)  # keep the damaged one too, never silently throw data away
                shutil.copy2(b, path)
                self.restored.append(path.name)
                print(f"[pip] {path.name} was damaged; restored from backup {b.name}", flush=True)
                return obj
            return default

    # ---------- backups ----------
    def backup(self, path: Path):
        d = self.backups / path.name
        d.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        shutil.copy2(path, d / f"{path.stem}-{stamp}{path.suffix}")
        self._prune(d)

    def list_backups(self, path: Path):
        d = self.backups / path.name
        return sorted(d.glob(f"{path.stem}-*{path.suffix}"), reverse=True) if d.exists() else []

    def _prune(self, d: Path):
        files = sorted(d.iterdir(), reverse=True)  # newest first (timestamped names sort by time)
        keep, days = set(files[:KEEP_RECENT]), set()
        cutoff = datetime.now().timestamp() - KEEP_DAILY_DAYS * 86400
        for f in files:
            day = f.stem.rsplit("-", 2)[-2] if f.stem.count("-") >= 2 else ""
            if day and day not in days and f.stat().st_mtime > cutoff:
                days.add(day)
                keep.add(f)
        for f in files:
            if f not in keep:
                f.unlink(missing_ok=True)

    def backup_info(self):
        n = sum(1 for _ in self.backups.rglob("*") if _.is_file()) if self.backups.exists() else 0
        return {"folder": str(self.backups), "files": n}


class ChatLog:
    """Every message, forever. Append-only, so a crash can at worst lose a half-written last line."""

    def __init__(self, store: Store):
        self.store = store
        self.dir = store.dir / "chats"
        self.dir.mkdir(parents=True, exist_ok=True)

    def append(self, who, text):
        if Store.frozen:
            return
        path = self.dir / f"{datetime.now():%Y-%m}.jsonl"
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": time.time(), "who": who, "text": text}, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def backup(self):
        path = self.dir / f"{datetime.now():%Y-%m}.jsonl"
        if path.exists():
            self.store.backup(path)

    def lines(self, months=12):
        out = []
        for path in sorted(self.dir.glob("*.jsonl"))[-months:]:
            for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
                try:
                    out.append(json.loads(raw))
                except Exception:
                    continue  # skip a damaged line, keep the rest
        return out

    def search(self, query, exclude_after=None, k=4):
        """Past exchanges that share words with what's being said now."""
        q = words(query)
        if not q:
            return []
        all_lines = self.lines()
        scored = []
        for i, m in enumerate(all_lines):
            if exclude_after and m["t"] >= exclude_after:
                continue
            overlap = len(q & words(m["text"]))
            if overlap:
                scored.append((overlap, m["t"], i))
        scored.sort(reverse=True)
        picked, used = [], set()
        for _, _, i in scored:
            if i in used:
                continue
            window = all_lines[max(0, i - 1): i + 2]  # the line plus a little context
            used.update(range(max(0, i - 1), i + 2))
            picked.append(window)
            if len(picked) >= k:
                break
        return picked


class Notes:
    """Things Pip has decided to remember. Visible to the person, who can delete any of them."""

    def __init__(self, store: Store):
        self.store = store
        self.path = store.dir / "notes.json"
        self.items = store.read_json(self.path, [])

    def add(self, kind, text):
        text = text.strip()
        if not text or any(words(text) == words(n["text"]) for n in self.items):
            return
        self.items.append({"id": f"{time.time():.0f}{len(self.items)}", "t": time.time(), "kind": kind, "text": text[:300]})
        self.items = self.items[-400:]

    def save(self):
        self.store.write_json(self.path, self.items)  # writes safely, then backs up

    def delete(self, nid):
        self.items = [n for n in self.items if n["id"] != nid]
        self.save()

    def relevant(self, query, k=8):
        """Facts about the person always matter; other notes are picked by topic, then recency."""
        q = words(query)
        about = [n for n in self.items if n["kind"] == "about_owner"][-12:]
        rest = sorted((n for n in self.items if n["kind"] != "about_owner"),
                      key=lambda n: (len(q & words(n["text"])), n["t"]), reverse=True)[:k]
        return about, rest
