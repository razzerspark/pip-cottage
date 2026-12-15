import asyncio
import time
import json

from fastapi.testclient import TestClient

from app import intent
from app.hobbies import render_site
from app.main import app


class FakeBrain:
    connected = True

    def __init__(self, answers):
        self.answers = list(answers)

    async def _call(self, prompt, json_mode=True, max_tokens=300, history=None, system=None):
        return self.answers.pop(0)


def test_he_picks_up_a_hobby_researches_it_and_makes_a_site():
    from app import main
    answers = [
        {"topic": "Warhammer", "new": True, "why": "my friend loves it and the little models look amazing",
         "because_of_owner": True, "question": "warhammer 40k space marines"},
        {"plan": ["what is warhammer 40k", "how to paint miniatures", "the different armies"]},
        {"facts": ["Space Marines are genetically enhanced super-soldiers.", "The game started in 1987."],
         "feeling": "wow", "next": "how people paint the models"},
        {"title": "Pip's Little Warhammer Corner", "tagline": "<script>alert(1)</script> tiny soldiers!", "colour": "#7a2e2e",
         "emoji": "🛡️", "sections": [{"heading": "What is it?", "text": "A tabletop game with painted models."}],
         "favourite": "It started in 1987!", "for_owner": "Thanks for telling me about it!"}]
    with TestClient(app) as c:
        real, main.brain = main.brain, FakeBrain(answers)    # after start-up, which makes the real one
        try:
            async def go():
                await main.do_research()
                i = main.hobbies.find("warhammer")
                i["keen"], i["notes"] = 80, i["notes"] * 2        # it really takes hold
                await main.do_website("warhammer")
            asyncio.run(go())
            h = c.get("/api/hobbies").json()
            w = h["interests"][0]
            assert w["topic"] == "Warhammer" and w["from"] == "owner" and w["notes"][0]["how"] == "knew"   # research off: not checked
            assert w["status"] == "learning" and w["sessions"] == 1 and w["plan"][0]["done"] and not w["plan"][1]["done"]
            assert main.hobbies.current()["topic"] == "Warhammer"          # his project until he's learnt it
            assert "Warhammer" in main.world.context() and "not checked" in main.world.context()
            r = c.get(h["sites"][0]["url"].join(["/", ""]))
            assert r.status_code == 200 and "Little Warhammer Corner" in r.text
            assert "<script>" not in r.text and "sandbox" in r.headers["content-security-policy"]
            assert c.get("/sites/..%2F..%2Fworld.json/").status_code == 404
        finally:
            main.brain = real


def test_asking_him_to_look_into_things():
    assert intent.learn_wish("can you look into warhammer for me?", "pip") == "warhammer"
    assert intent.learn_wish("look out of the window", "pip") is None
    assert intent.learn_wish("could you look into that", "pip") == ""             # he works it out from the chat
    assert intent.learn_wish("I love warhammer, can you look into it for me?", "pip") == "warhammer"
    assert intent.learn_wish("check out my new car", "pip") is None


def test_site_text_is_never_code():
    page = render_site({"title": "x", "sections": [{"heading": "<img src=x onerror=alert(1)>", "text": "hi"}],
                        "colour": "red;}</style><script>"}, {"notes": [], "topic": "t"}, "<b>t</b>")
    assert "<img" not in page and "<script>" not in page and "&lt;b&gt;t&lt;/b&gt;" in page



def test_he_doesnt_give_up_early():
    """An empty learning list after one afternoon isn't 'learnt it': he adds more to find out."""
    from app.hobbies import Hobbies
    from app.memory import Store
    import tempfile, pathlib
    d = pathlib.Path(tempfile.mkdtemp())
    h = Hobbies(d / "h.json", Store(d), d / "sites")
    i = h.adopt("Koi fish", "they live in my pond")
    i["plan"] = [{"q": "koi colours", "done": True}]
    i["sessions"], i["next"] = 2, "koi breeding"
    finished = asyncio.run(h.reflect(FakeBrain([]), i))      # doesn't even ask the brain yet
    assert not finished and i["status"] == "learning" and h.next_question(i) == "more about koi breeding"
    i["sessions"], i["notes"] = 9, [{"fact": f"fact {n}", "how": "web", "source": "", "url": "", "t": 0} for n in range(16)]
    i["plan"] = []
    assert asyncio.run(h.reflect(FakeBrain([{"finished": True, "feeling": "proud"}]), i))
    assert i["status"] == "mastered" and h.current() is None
    h.fade(30)
    assert i["keen"] >= 40                                    # finished hobbies stay fond favourites


def test_calendar_keeps_his_days_and_plans():
    import pathlib, tempfile
    from app.lifecal import LifeCalendar
    from app.memory import Store
    d = pathlib.Path(tempfile.mkdtemp())
    cal = LifeCalendar(d / "c.json", Store(d))
    items = asyncio.run(cal.make_plan(None, "ctx", "Warhammer"))       # no brain: a sensible plan anyway
    assert items[0] == "work on my Warhammer project" and len(items) == 4
    cal.log("spent an hour on my warhammer project, looking into painting")
    assert cal.tick_off("spent an hour on my warhammer project") == "work on my Warhammer project"
    assert "(done!)" in cal.plan_line()
    day = cal.month(time.strftime("%Y-%m"))[time.strftime("%Y-%m-%d")]
    assert day["did"] and day["plan"][0]["done"]
    with TestClient(app) as c:
        assert "days" in c.get("/api/calendar").json()
