import asyncio
import base64
import io
import json

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app import crafts, intent
from app.main import app


class FakeBrain:
    """Stands in for the LLM: answers like a decent small model would."""
    connected = True

    def __init__(self, answers):
        self.answers = list(answers)

    async def _call(self, prompt, json_mode=True, max_tokens=300, history=None, system=None):
        a = self.answers.pop(0)
        try:
            return json.loads(a) if json_mode else a      # like the real brain: JSON comes back parsed
        except ValueError:
            raise ValueError("no JSON in reply")


BOAT = {"palette": {"a": "#8b5a2b", "b": "#f2e6c9", "c": "#c0392b"},
        "rows": ["." * 16] * 3 + ["......cc........"] * 2 + [".......b........", "......bbb.......", ".....bbbbb......",
                 "....bbbbbbb.....", ".......a........", "..aaaaaaaaaaaa..", "...aaaaaaaaaa...", "....aaaaaaaa...."]
        + ["." * 16] * 3}


def test_pip_invents_and_draws_a_thing():
    b = FakeBrain([json.dumps({"name": "Little sailing boat", "kind": "toy", "description": "a wooden boat with a cream sail",
                               "said": "she floats! probably."}), json.dumps(BOAT)])
    item = asyncio.run(crafts.invent(b, "context", "little boat"))
    assert item["name"] == "Little sailing boat" and item["kind"] == "toy"
    png = asyncio.run(crafts.pip_draws(b, item))
    im = Image.open(io.BytesIO(png))
    assert im.size == (16, 16) and im.getchannel("A").getextrema() == (0, 255)


def test_nonsense_art_is_refused_not_crashed():
    b = FakeBrain(["not json at all", json.dumps({"palette": {"a": "#000000"}, "rows": []})])
    assert asyncio.run(crafts.pip_draws(b, {"name": "x"})) is None


def test_any_uploaded_picture_becomes_a_sprite():
    im = Image.new("RGB", (600, 600), "white")
    ImageDraw.Draw(im).ellipse((150, 150, 450, 450), fill=(200, 80, 40))
    buf = io.BytesIO(); im.save(buf, "PNG")
    sp = Image.open(io.BytesIO(crafts.to_sprite(buf.getvalue())))
    assert sp.size == (32, 32)
    assert sp.getpixel((0, 0))[3] == 0 and sp.getpixel((16, 20))[3] == 255   # background gone, the thing kept


def test_asking_him_to_make_things():
    assert intent.make_wish("could you make me a little wooden boat?", "pip") == "little wooden boat"
    assert intent.make_wish("make something", "pip") == ""
    assert intent.make_wish("make me a coffee", "pip") is None      # that's the coffee machine
    assert intent.make_wish("make sure you eat", "pip") is None


def test_make_flow_end_to_end():
    from app import main
    with TestClient(app) as c:
        c.post("/api/things/make", json={"wish": "paper boat"})
        assert main.world.c["action"]["type"] == "make" and main.world.c["action"]["wish"] == "paper boat"
        asyncio.run(main.make_thing("paper boat"))           # no brain in tests: the simple fallback
        things = c.get("/api/things").json()["things"]
        boat = next(t for t in things if t["name"] == "Paper boat")
        assert boat["made_by"] == "pip" and "pixel" in boat["prompt"]
        assert "Paper boat" in main.world.context()              # he knows he made it
        img = Image.new("RGB", (300, 300), "white"); ImageDraw.Draw(img).rectangle((80, 120, 220, 220), fill="tan")
        buf = io.BytesIO(); img.save(buf, "PNG")
        data = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
        assert c.post(f"/api/things/{boat['id']}/art", json={"image": data}).json()["ok"]
        assert c.get(f"/api/things/{boat['id']}.png").status_code == 200
        assert c.post(f"/api/things/{boat['id']}/art", json={"image": "bm9wZQ=="}).status_code == 400
        # the image AI key is never sent back to the page
        c.post("/api/settings", json={"image_engine": "openai", "image_key": "sk-test"})
        s = c.get("/api/settings").json()
        assert s["image_key"] == "" and s["image_key_set"]
        c.post("/api/settings", json={"forget_image_key": True, "image_engine": "off"})
        assert not c.get("/api/settings").json()["image_key_set"]


def test_online_brain_keeps_to_its_budget():
    from app.brain import Brain
    b = Brain()
    b.use("https://example.invalid/v1", "m", "test", key="k", budget=10)
    assert b.online and b.spare()
    b._today()["n"] = 6
    assert not b.spare()                     # his own ideas stop at 60%...
    assert b.thinking_left() == 4            # ...so chatting with you still has some left
    import time as _t
    b._today()["n"] = 0; b.rest_until = _t.time() + 60
    assert not b.spare()                     # a service said "slow down"
    with __import__("pytest").raises(RuntimeError):
        asyncio.run(b._post("https://example.invalid/v1", {"messages": []}, False, chat=True))
