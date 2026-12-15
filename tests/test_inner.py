import asyncio
import pathlib
import tempfile
import time

from fastapi.testclient import TestClient

from app.inner import InnerLife, night, template_dream
from app.main import app
from app.memory import Store


def fresh():
    d = pathlib.Path(tempfile.mkdtemp())
    return InnerLife(d / "inner.json", Store(d))


def test_feelings_rise_last_and_fade_at_their_own_pace():
    i = fresh()
    i.emit("project_finished", "finished my Warhammer project", topic="Warhammer")
    assert dict(i.feelings())["pride"] >= 45
    i.emit("request_denied", "they said no to the drum kit")
    i.tick({"energy": 50, "hunger": 50, "fun": 50, "social": 50}, hours=6)
    f = i.d["feel"]
    assert f["pride"] > 35                           # pride lasts about a day...
    assert f.get("disappointment", 0) < 11            # ...disappointment fades within hours
    assert "proud" in i.mood_line()
    assert i.pull("admire") > 1.3 and i.pull("cook") == 1.0   # pride draws him to admire his things


def test_firsts_are_life_events_kept_for_good():
    i = fresh()
    i.owner = "George"
    i.emit("made_thing", "made a pinecone owl", name="Pinecone owl")
    i.emit("made_thing", "made a yarn pompom", name="Yarn pompom")
    firsts = [m for m in i.d["milestones"] if m["type"] == "life_event"]
    assert len(firsts) == 1 and "Pinecone owl" in firsts[0]["text"]
    i.emit("gift", "George gave me a kite", item="a kite")
    assert any("first present from George: a kite" in m["text"] for m in i.d["milestones"])
    i.check_dates(time.time() - 8 * 86400)
    assert any("first week" in m["text"] for m in i.d["milestones"])
    i.check_dates(time.time() - 8 * 86400)          # only once
    assert sum("first week" in m["text"] for m in i.d["milestones"]) == 1
    assert i.to_remember() is None                    # not something that only just happened...
    for m in i.d["milestones"]:
        m["t"] -= 3 * 3600
    assert i.to_remember()["recalled"] == 1           # ...but a few hours later, yes


def test_favourites_grow_from_what_he_really_does():
    i = fresh()
    for _ in range(3):
        i.emit("cooked", "cooked pancakes", name="pancakes", season="winter")
    i.emit("cooked", "cooked porridge", name="porridge", season="winter")
    assert i.favourites()["food"][0] == "pancakes"
    assert "favourite food: pancakes" in i.block()
    assert i.month_counts(time.strftime("%Y-%m"))["counts"]["cooked"] == 4     # real counts for reviews


def test_no_guilt_trips_and_dreams_are_labelled():
    i = fresh()
    i.feel({"loneliness": 80}, why="quiet day")
    assert "never guilt-trip" in i.block()
    d = asyncio.run(night(i, None, "", "astronomy")) or asyncio.run(night(i, None, "", "astronomy")) \
        or asyncio.run(night(i, None, "", "astronomy")) or asyncio.run(night(i, None, "", "astronomy"))
    assert d and d["dream"] and not d["told"]
    assert "a dream, not something that happened" in i.block()
    assert template_dream("music")


class Brainy:
    connected = True
    def spare(self, share=0.6): return True
    async def _call(self, prompt, **k):
        if "who you're becoming" in prompt:
            return {"humour": "puns about tea", "loves": ["winter evenings", "the ukulele"], "dislikes": ["slugs"],
                    "quirks": ["hums while cooking"], "comforts": ["cocoa before bed"], "dream_for_the_future": "write an album"}
        return {"mattered": "Grandma's letter", "thought": "I like my little life.", "dream": "I flew over the pond.", "title": "Flying"}


def test_night_reflection_and_who_he_becomes():
    i = fresh()
    d = asyncio.run(night(i, Brainy(), "read a letter from Grandma", None))
    assert d["title"] == "Flying" and i.d["reflections"][0]["text"] == "I like my little life."
    assert any(m["text"] == "Grandma's letter" for m in i.d["milestones"])
    assert asyncio.run(i.write_up(Brainy(), "gentle and curious", "")) is True
    assert "puns about tea" in i.block() and "hums while cooking" in i.block()
    assert asyncio.run(i.write_up(Brainy(), "gentle and curious", "")) is False    # weekly, not every night


def test_a_mind_of_his_own_is_optional_and_he_keeps_his_word():
    from app import main
    with TestClient(app) as c:
        w = main.world
        c.post("/api/settings", json={"own_mind": False})
        w.c["action"] = None
        assert w.command("research")[:2] != "oo" and w.c["action"]["type"] == "research"   # default: straight away
        c.post("/api/settings", json={"own_mind": True})
        w.c["action"]["phase"], w.c["action"]["ends_at"] = "do", time.time() + 3000
        reply = w.command("practise")
        assert "my research" in reply and "after" in reply and w.c["action"]["type"] == "research"   # asks to finish first
        assert w.s["meta"]["later"][-1]["what"] == "practise"
        w.c["action"] = None
        w.c["needs"].update(energy=95, hunger=90)          # (it may be night when the tests run)
        w._choose()
        assert w.c["action"]["type"] == "practise" and not w.s["meta"]["later"]     # ...and then does it
        w.c["needs"]["hunger"] = 10
        w.c["action"]["phase"], w.c["action"]["ends_at"] = "do", time.time() + 3000
        assert w.command("eat") and w.c["action"]["type"] == "eat"                   # never puts off eating
        c.post("/api/settings", json={"own_mind": False})
        assert "feelings" in c.get("/api/inner").json()


def test_catch_up_is_small_and_labelled():
    from app import main
    with TestClient(app) as c:
        n = len(main.mailbox.unread_for_pip())
        main.catch_up(5 * 86400)
        away = c.get("/api/state").json()["away"]
        assert away and away["days"] == 5.0 and 1 <= len(away["lines"]) <= 4
        assert len(main.mailbox.unread_for_pip()) - n <= 2                          # not a flood of letters
        assert "simulated" in main.world.s["memories"][-1]["text"]
        c.post("/api/away/seen")
        assert c.get("/api/state").json()["away"] is None


def test_catch_up_happens_after_a_long_time_closed():
    """Start-up after three days closed: the world knows how long it was away (it used to forget while loading)."""
    import json
    from app import main
    main.world.save()
    d = json.loads(main.world.path.read_text())
    d["meta"]["last_tick"] = time.time() - 3 * 86400
    main.world.path.write_text(json.dumps(d))
    main.inner.d["away"] = None
    with TestClient(app) as c:
        away = c.get("/api/state").json()["away"]
        assert away and away["days"] == 3.0


def test_a_long_life_still_fits_a_small_brains_window():
    """A Pip with lots going on gets a shortened (not cut-off) picture of his life in chat."""
    from app import main
    with TestClient(app):
        for k in range(40):
            main.inner.keep(f"a lovely moment number {k} with a long description of what happened that day", "sentimental", 60)
        full, compact = main.world.context(), main.world.context(compact=True)
        assert len(compact) < len(full) * 0.8
        assert "KITCHEN" in compact and "GARDEN" in compact         # still knows his whole home
        assert len(main.brain._surroundings()) <= max(6500, len(compact))


def test_friends_hear_his_news_but_not_yours():
    from app import main
    with TestClient(app):
        main.world.remember(f"{main.CFG.OWNER_NAME} showed me a picture for my scrapbook: my cat Pickle")
        main.inner.keep("the very first tune I wrote, \"Moon Hum\"", "life_event", 80)
        news = main.pip_news_for_friends()
        assert "Moon Hum" in news and "Pickle" not in news
