"""Pip makes his own things: he invents an object, then it gets its own pixel art.

Where the art comes from, best first:
1. An image AI the user has set up in Settings (anything with an OpenAI-style images API, or a local Stable Diffusion
   web UI). The picture is cleaned up into a small pixel sprite to match the game.
2. Pip draws it himself: the brain lays out a tiny pixel grid. Works with any model, even small local ones,
   and looks hand-made, which suits him.
3. The user can always ask for a ready-made prompt, paste it into any image AI (ChatGPT, Gemini...), and upload
   the picture. It's cleaned up the same way.

Everything stays on this computer, apart from the call to an image AI the user chose to set up.
"""
import base64
import io
import json
import re

import httpx
from PIL import Image

from .config import CFG

KINDS = ("toy", "plant", "lamp", "decoration")
STYLE = ("cosy pixel art for a small video game: warm palette, soft lighting, chunky pixels, dark brown outlines, "
         "seen slightly from above, a single object on its own, centred, on a plain flat white background, "
         "no text, no shadow on the background, no characters")


def art_prompt(item):
    """A prompt the user can paste into any image AI."""
    return (f"Draw one item for my cosy pixel-art game \"Pip's Cottage\": {item['name']} - {item.get('description', '')}. "
            f"Style: {STYLE}. Square image, the item filling about two-thirds of it. Please give me a transparent "
            f"background if you can.")


async def invent(brain, context, wish=None, own=False):
    """Pip comes up with the thing he's making. Returns {name, kind, description} or None.
    own: the wish is his own idea (a thread), not something the owner asked for."""
    ask = (f"You've been wanting to make {wish}, your own idea. Make it now." if wish and own else
           f"{CFG.OWNER_NAME} asked you to make: {wish}. Make your own version of that." if wish else
           "You feel like making something with your own wings for your cottage. Think of ONE small thing that fits "
           "your home and your life right now (something to play with, a plant to pot up, a lamp, or something for "
           "the wall), made from things you'd have around: wood, yarn, paper, clay, pinecones, buttons...")
    prompt = (f"{context}\n\n{ask}\nReply with JSON only: "
              f'{{"name": "<short name, 2-5 words>", "kind": "<toy|plant|lamp|decoration>", '
              f'"description": "<one sentence: what it looks like, colours and materials>", '
              f'"said": "<what you say when it\'s finished, under 15 words>"}}')
    try:
        d = as_dict(await brain._call(prompt, json_mode=True, max_tokens=220))
    except Exception:
        return None
    name = str(d.get("name", "")).strip().strip('"')[:40]
    if not name:
        return None
    kind = d.get("kind") if d.get("kind") in KINDS else "decoration"
    return {"name": name, "kind": kind, "description": str(d.get("description", ""))[:200],
            "said": str(d.get("said", ""))[:120]}


# ---------- 2. Pip's own pixel art ----------

def grid_to_png(palette, rows, scale=1):
    size = len(rows)
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    for y, row in enumerate(rows):
        for x, ch in enumerate(row[:size]):
            col = palette.get(ch)
            if col:
                im.putpixel((x, y), tuple(int(col[i:i + 2], 16) for i in (1, 3, 5)) + (255,))
    return add_outline(im)


def add_outline(im):
    """A dark brown outline round the shape, like the rest of the game's art."""
    a = im.getchannel("A")
    w, h = im.size
    out = im.copy()
    px, ap = out.load(), a.load()
    for y in range(h):
        for x in range(w):
            if ap[x, y]:
                continue
            if any(0 <= x + dx < w and 0 <= y + dy < h and ap[x + dx, y + dy]
                   for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                px[x, y] = (58, 34, 22, 255)
    return out


def as_dict(v):
    """The brain hands back JSON already parsed; anything else (a test, an odd model) may give text."""
    return v if isinstance(v, dict) else json.loads(v)


def parse_grid(text, size=16):
    d = as_dict(text)
    pal = {str(k)[:1]: v for k, v in (d.get("palette") or {}).items()
           if isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v)}
    rows = [str(r) for r in (d.get("rows") or [])]
    if len(pal) < 2 or len(rows) < size - 2:
        raise ValueError("not a picture")
    rows = [(r + "." * size)[:size] for r in rows[:size]] + ["." * size] * max(0, size - len(rows))
    filled = sum(ch in pal for r in rows for ch in r)
    if filled < size * size * 0.12:
        raise ValueError("almost empty")
    return pal, rows


async def pip_draws(brain, item, size=16):
    """Pip lays out his own little pixel picture. Returns PNG bytes or None."""
    prompt = (f"Draw '{item['name']}' ({item.get('description', '')}) as tiny {size}x{size} pixel art, seen from the "
              f"front, filling most of the grid, standing on the bottom rows. It's your own original picture: never copy an "
              f"existing character, logo or artwork. Use '.' for empty (transparent) pixels "
              f"and single letters for colours. Use 3 to 7 warm, cosy colours with a darker shade for the bottom "
              f"and a lighter one for highlights. Reply with JSON only: "
              f'{{"palette": {{"a": "#rrggbb", "b": "#rrggbb"}}, "rows": [<{size} strings, each exactly {size} characters>]}}')
    for _ in range(2):
        try:
            pal, rows = parse_grid(await brain._call(prompt, json_mode=True, max_tokens=900), size)
            buf = io.BytesIO()
            grid_to_png(pal, rows).save(buf, "PNG")
            return buf.getvalue()
        except Exception:
            continue
    return None


def on_paper(png, px=16):
    """A tiny drawing scaled up crisp and laid on a sheet of cream paper, for his timeline."""
    im = Image.open(io.BytesIO(png)).convert("RGBA")
    big = im.resize((im.width * px, im.height * px), Image.NEAREST)
    pad = 3 * px
    sheet = Image.new("RGBA", (big.width + 2 * pad, big.height + 2 * pad), (246, 236, 214, 255))
    sheet.paste(big, (pad, pad), big)
    buf = io.BytesIO()
    sheet.convert("RGB").save(buf, "PNG")
    return buf.getvalue()


def as_png(data):
    buf = io.BytesIO()
    Image.open(io.BytesIO(data)).convert("RGB").save(buf, "PNG")
    return buf.getvalue()


# ---------- 1 and 3. pictures from an image AI, cleaned into sprites ----------

def to_sprite(data, size=32):
    """Any picture -> a small pixel sprite with a clear background and crisp edges."""
    im = Image.open(io.BytesIO(data)).convert("RGBA")
    im.thumbnail((512, 512))
    if im.getchannel("A").getextrema()[0] > 200:         # no transparency: take the background away
        im = drop_background(im)
    box = im.getchannel("A").point(lambda v: 255 if v > 128 else 0).getbbox()
    if box:
        im = im.crop(box)
    w, h = im.size
    s = size / max(w, h)
    im = im.resize((max(1, round(w * s)), max(1, round(h * s))), Image.LANCZOS)
    rgb = im.convert("RGB").quantize(colors=20, method=Image.MEDIANCUT).convert("RGB")
    a = im.getchannel("A").point(lambda v: 255 if v > 128 else 0)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    piece = rgb.convert("RGBA")
    piece.putalpha(a)
    out.paste(piece, ((size - piece.width) // 2, size - piece.height), piece)
    buf = io.BytesIO()
    out.save(buf, "PNG")
    return buf.getvalue()


def drop_background(im, tol=38):
    """Flood away the background colour from the corners."""
    w, h = im.size
    px = im.load()
    seen = set()
    stack = [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]
    ref = [px[p][:3] for p in stack]
    while stack:
        x, y = stack.pop()
        if (x, y) in seen or not (0 <= x < w and 0 <= y < h):
            continue
        seen.add((x, y))
        c = px[x, y][:3]
        if min(sum(abs(c[i] - r[i]) for i in range(3)) for r in ref) > tol * 3:
            continue
        px[x, y] = (0, 0, 0, 0)
        stack += [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
    return im


async def engine_art(prefs, item):
    """Ask the image AI the user set up. Returns PNG bytes (already a sprite) or None."""
    kind, url, key = prefs.get("image_engine", "off"), (prefs.get("image_url") or "").rstrip("/"), prefs.get("image_key") or ""
    prompt = f"{item['name']}: {item.get('description', '')}. {STYLE}"
    try:
        async with httpx.AsyncClient(timeout=180) as c:
            if kind == "openai":
                r = await c.post(f"{url or 'https://api.openai.com/v1'}/images/generations",
                                 headers={"Authorization": f"Bearer {key}"} if key else {},
                                 json={"model": prefs.get("image_model") or "gpt-image-1", "prompt": prompt,
                                       "size": "1024x1024", "n": 1})
                r.raise_for_status()
                d = r.json()["data"][0]
                raw = base64.b64decode(d["b64_json"]) if d.get("b64_json") else (await c.get(d["url"])).content
            elif kind == "sdwebui":
                r = await c.post(f"{url or 'http://127.0.0.1:7860'}/sdapi/v1/txt2img",
                                 json={"prompt": "pixel art, " + prompt, "negative_prompt": "text, watermark, people",
                                       "width": 512, "height": 512, "steps": 24})
                r.raise_for_status()
                raw = base64.b64decode(r.json()["images"][0])
            else:
                return None
        return to_sprite(raw)
    except Exception:
        return None
