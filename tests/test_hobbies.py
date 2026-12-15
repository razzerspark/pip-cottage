import asyncio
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
