"""Pip's timeline: his own little social feed about his day, written from what he actually did.

Posts are saved for good. A page, "Pips Timeline.html", is rewritten after every post so it opens even when
Pip isn't running, and refreshes itself every minute while he is.
"""
import base64
import html
import random
import shutil
import time
import uuid
from pathlib import Path

STATIC = Path(__file__).parent / "static"
FILE_NAME = "Pips Timeline.html"
FILES_DIR = "Pips Timeline files"


class Timeline:
    def __init__(self, path, store, photo_dir):
        self.path, self.store, self.photos = path, store, photo_dir
        self.photos.mkdir(parents=True, exist_ok=True)
        self.d = store.read_json(path, None) or {"posts": [], "events": [], "last_post": 0, "next_try": time.time() + 600}
        self.export_dir = None   # desktop: the folder the .exe is in

    def save(self):
        self.store.write_json(self.path, self.d)

    def event(self, what, detail=""):
        """Something worth posting about happened (a letter, a harvest...)."""
        self.d["events"] = (self.d["events"] + [{"t": time.time(), "what": what, "detail": detail}])[-10:]

    def room_for_post(self, now=None):
        """Extra posts (a dream, a drawing, a tune...) keep to the same pace as his usual ones: one per 20 minutes."""
        return (now or time.time()) - self.d["last_post"] >= 20 * 60

    def due(self, now):
        # at most one post every 20 minutes, and not like clockwork
        return now - self.d["last_post"] >= 20 * 60 and now >= self.d.get("next_try", 0)

    def skip(self, now):
        self.d["next_try"] = now + random.uniform(5, 25) * 60

    def add(self, text, season, room, want_photo):
        p = {"id": uuid.uuid4().hex[:8], "t": time.time(), "text": text.strip()[:280], "season": season,
             "room": room, "photo": None, "want_photo": want_photo}
        self.d["posts"].append(p)
        self.d["last_post"] = p["t"]
        self.d["events"] = []
        self.skip(p["t"])
        self.save()
        self.export()
        return p

    def add_picture(self, text, season, room, png_bytes, credit=None, credit_url=None, kind="art"):
        """A post with a picture he made, or one he found (always credited, and never passed off as his)."""
        p = self.add(text, season, room, want_photo=False)
        name = f"{p['id']}.png"
        (self.photos / name).write_bytes(png_bytes)
        p.update(photo=name, kind=kind, credit=(credit or "")[:200], credit_url=(credit_url or "")[:300])
        self.save()
        self.export()
        return p

    def add_media(self, text, season, room, data, ext, kind="tune"):
        """A post with a sound file (a tune he wrote)."""
        p = self.add(text, season, room, want_photo=False)
        name = f"{p['id']}.{ext}"
        (self.photos / name).write_bytes(data)
        p.update(media=name, kind=kind)
        self.save()
        self.export()
        return p

    def add_photo(self, pid, jpg_bytes):
        p = next((x for x in self.d["posts"] if x["id"] == pid), None)
        if not p or not p.get("want_photo"):
            return False
        (self.photos / f"{pid}.jpg").write_bytes(jpg_bytes)
        p["photo"], p["want_photo"] = f"{pid}.jpg", False
        self.save()
        self.export()
        return True

    def wanting_photo(self):
        p = self.d["posts"][-1] if self.d["posts"] else None
        if p and p.get("want_photo") and time.time() - p["t"] < 180:
            return {"id": p["id"], "room": p["room"]}
        return None

    # ---- the page ----
    def page(self, photo_url, name, offline):
        def img64(rel, mime):
            try:
                return f"data:{mime};base64," + base64.b64encode((STATIC / rel).read_bytes()).decode()
            except Exception:
                return ""
        banner, avatar = img64("art/pip_banner.webp", "image/webp"), img64("art/pip_avatar.png", "image/png")
        posts = []
        for p in reversed(self.d["posts"][-400:]):
            when = time.strftime("%a %d %b %Y · %H:%M", time.localtime(p["t"]))
            photo = f'<img class="photo" src="{html.escape(photo_url(p["photo"]))}" alt="">' if p.get("photo") else ""
            if p.get("media"):
                photo += f'<audio controls preload="none" src="{html.escape(photo_url(p["media"]))}"></audio><div class="credit">🎵 Written by {html.escape(name)}</div>'
            if p.get("credit"):
                link = (f'<a href="{html.escape(p["credit_url"])}" target="_blank" rel="noopener">{html.escape(p["credit"])}</a>'
                        if p.get("credit_url", "").startswith("https://") else html.escape(p["credit"]))
                photo += f'<div class="credit">📷 Not {html.escape(name)}\'s picture: {link}</div>'
            elif p.get("kind") == "art":
                photo += f'<div class="credit">🎨 Drawn by {html.escape(name)}</div>'
            posts.append(f'<article><img class="av" src="{avatar}" alt=""><div class="body"><div class="head"><b>{html.escape(name)}</b> '
                         f'<span>@{html.escape(name.lower())}_the_owl · {when}</span></div>'
                         f'<p>{html.escape(p["text"])}</p>{photo}'
                         f'<div class="meta">{html.escape(p.get("season") or "")} · {html.escape(p.get("room") or "")}</div></div></article>')
        empty = f'<p class="empty">{html.escape(name)} hasn\'t posted yet. He writes about his day now and then while he\'s running.</p>'
        note = ("This page refreshes itself every minute while Pip is running." if offline else "")
        return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><meta http-equiv="refresh" content="60">
<title>{html.escape(name)}'s timeline</title><style>
body{{margin:0;background:#15111c;color:#eee6d8;font:15px/1.45 system-ui,Segoe UI,sans-serif}}
.wrap{{max-width:620px;margin:0 auto;border-left:1px solid #2e2638;border-right:1px solid #2e2638;min-height:100vh;background:#1b1624}}
.banner{{height:180px;background:#2a3b2a url({banner}) center/cover;image-rendering:pixelated}}
.prof{{padding:0 18px 14px;border-bottom:1px solid #2e2638}}
.prof img{{width:96px;height:96px;border-radius:50%;border:4px solid #1b1624;background:#7aa7e0;margin-top:-48px;image-rendering:pixelated}}
.prof h1{{margin:6px 0 0;font-size:22px}} .prof .at{{color:#a99fb8}} .prof p{{margin:8px 0 0}}
.note{{font-size:12px;color:#a99fb8;padding:8px 18px;border-bottom:1px solid #2e2638}}
article{{display:flex;gap:12px;padding:14px 18px;border-bottom:1px solid #2e2638}}
.av{{width:44px;height:44px;border-radius:50%;background:#7aa7e0;flex:none;image-rendering:pixelated}}
.body{{flex:1;min-width:0}} .head span{{color:#a99fb8;font-size:13px}} .body p{{margin:4px 0 8px;white-space:pre-wrap}}
.photo{{width:100%;border-radius:12px;border:1px solid #2e2638;image-rendering:pixelated;display:block}}
audio{{width:100%;margin-top:4px}} .credit{{font-size:12px;color:#a99fb8;margin-top:4px}} .credit a{{color:#c9b6e8}}
.meta{{font-size:12px;color:#7d7390;margin-top:6px;text-transform:capitalize}} .empty{{padding:30px 18px;color:#a99fb8}}
</style></head><body><div class="wrap"><div class="banner"></div><div class="prof"><img src="{avatar}" alt="">
<h1>{html.escape(name)}</h1><div class="at">@{html.escape(name.lower())}_the_owl</div>
<p>A tiny owl with a life of his own. Cottage, garden, far too many books. 🌱</p></div>
<div class="note">{html.escape(name)} is a character in Pip's Cottage, and every post is written by him (an AI character) about his day in the game. {note}</div>
{''.join(posts) or empty}</div></body></html>"""

    def export(self, name="Pip"):
        """Rewrite the page next to the .exe (desktop), with its photos in a folder beside it."""
        if not self.export_dir:
            return
        try:
            d = Path(self.export_dir)
            files = d / FILES_DIR
            files.mkdir(exist_ok=True)
            for p in self.d["posts"]:
                for f in (p.get("photo"), p.get("media")):
                    if f and not (files / f).exists() and (self.photos / f).exists():
                        shutil.copyfile(self.photos / f, files / f)
            out = self.page(lambda f: f"{FILES_DIR}/{f}", self.name or name, offline=True)
            (d / FILE_NAME).write_text(out, encoding="utf-8")
        except Exception as e:
            print("couldn't write the timeline page:", repr(e))

    name = None


def fallback_post(memories):
    """No brain: turn the latest thing Pip did into a little post."""
    if not memories:
        return random.choice(["Quiet day at the cottage. Just me, a cup of something warm, and the birds.",
                              "Pottered about the garden today. Everything's growing, slowly."])
    m = memories[-1]["text"].strip()
    m = m[0].upper() + m[1:]
    if m[-1] not in ".!?":
        m += "."
    return m + " " + random.choice(["A good day.", "Simple pleasures.", "Cottage life!", "More tomorrow."])
