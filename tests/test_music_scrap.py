import asyncio
import base64
import io
import wave

from fastapi.testclient import TestClient
from PIL import Image

from app import music
from app.main import app


def test_tunes_and_sound_files():
    t = music.generate(10, seed=1)
    assert 8 <= len(t["notes"]) <= 12 and t["notes"][-1][1] == 2     # a beginner's tune is short and ends on a long note
    assert len(music.generate(90, seed=1)["notes"]) > 25
    w = wave.open(io.BytesIO(music.wav(music.STARTERS[0])))
    assert w.getframerate() == 22050 and w.getnframes() > 22050 * 5
    assert music.valid([["C4", 1], ["H9", 1], ["G#5", 0.5], ["C4", 99]]) == [["C4", 1.0], ["G#5", 0.5]]
    assert music.practise(0) > music.practise(80) - 80                # practice helps most at the start
    tune = asyncio.run(music.compose(None, "", 40))                     # no brain: he still writes something
    assert tune["by"] == "Pip" and tune["notes"]


def _png():
    buf = io.BytesIO(); Image.new("RGB", (400, 300), (200, 120, 60)).save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def test_scrapbook_and_showing_things():
    from app import main
    with TestClient(app) as c:
        page = c.post("/api/scrapbook", json={"image": _png(), "caption": "my dog Biscuit"}).json()
        import time
        for _ in range(40):                                               # he has a look (no brain here: he asks about it)
            pages = c.get("/api/scrapbook").json()["pages"]
            if pages[0]["said"]:
                break
            time.sleep(0.05)
        assert pages[0]["caption"] == "my dog Biscuit" and "Biscuit" in pages[0]["said"]
        assert c.get(f"/api/scrapbook/{page['id']}.jpg").status_code == 200
        assert "Biscuit" in main.world.context()                          # he remembers it
        assert c.post("/api/scrapbook", json={"image": "bm9wZQ==", "caption": ""}).status_code == 400
        # a picture dropped in his Show Pip folder: seen once, and the person's file is left alone
        f = main.scrapbook.inbox / "garden_snail.png"
        main.scrapbook.inbox.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (50, 50)).save(f)
        assert [x.name for x in main.scrapbook.new_in_inbox()] == ["garden_snail.png"]
        assert main.scrapbook.new_in_inbox() == [] and f.exists()
        assert c.delete(f"/api/scrapbook/{page['id']}").json()["ok"]
        # he writes a tune: it's in Pip's Things, on his timeline, and he wants to show you
        for i in main.showcase.d["items"]:                                # (earlier tests left things to show)
            i["shown"] = True
        main.timeline.d["last_post"] = 0                                  # (his last post was a while ago)
        asyncio.run(main.do_compose())
        s = c.get("/api/state").json()
        assert s["show"]["kind"] == "tune" and c.get(s["show"]["url"]).status_code == 200
        assert any(e["kind"] == "notes" for e in s["fx"])
        assert c.post(f"/api/show/{s['show']['id']}", json={"reaction": "I love it!"}).json()["ok"]
        assert c.get("/api/state").json()["show"] is None
        assert c.post(f"/api/show/{s['show']['id']}/download").json()["url"]   # server: the browser downloads it
        assert any(i["kind"] == "tune" for i in c.get("/api/pipthings").json()["items"])
        assert "<audio" in c.get("/timeline").text



def test_extra_posts_keep_his_usual_pace():
    from app import main
    with TestClient(app):
        main.timeline.d["last_post"] = __import__("time").time()          # he's just posted
        n = len(main.timeline.d["posts"])
        asyncio.run(main.do_compose())
        assert len(main.timeline.d["posts"]) == n                            # the tune waits for his next regular post
        assert any("wrote a tune" in e["what"] for e in main.timeline.d["events"])
