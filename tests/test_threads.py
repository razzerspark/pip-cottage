"""Threads (A2 step 1): the things on Pip's mind, from the garden, things he made and his hobby."""
import asyncio
import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.hobbies import Hobbies
from app.inner import InnerLife
from app.memory import Store
from app.threads import DROP_AFTER, MAX_ACTIVE, PAUSE_AFTER, PULL_OWN, PULL_OWNER, Threads


class Dice:
    """A predictable 'random' for tests."""
    def __init__(self, value):
        self.value = value

    def random(self):
        return self.value


def setup(tmp_path, dice=0.0):
    store = Store(Path(tmp_path))
    inner = InnerLife(Path(tmp_path) / "inner.json", store)
    hobbies = Hobbies(Path(tmp_path) / "hobbies.json", store, Path(tmp_path) / "sites")
    th = Threads(inner, hobbies, rng=Dice(dice))
    inner.listeners.append(th.on_event)
    return inner, hobbies, th


def test_old_saves_load_and_threads_survive_a_reload(tmp_path):
    (Path(tmp_path) / "inner.json").write_text(json.dumps({"events": [], "feel": {}}), encoding="utf-8")
    inner, hobbies, th = setup(tmp_path)
    assert th.all() == [] and th.active() == []
    th.garden("summer", 2026)
    inner.save()
    again = InnerLife(Path(tmp_path) / "inner.json", Store(Path(tmp_path)))
    assert [t["what"] for t in again.d["threads"]] == ["look after the vegetable beds this summer"]


def test_a_garden_goal_once_per_season_and_finishing_it(tmp_path):
    inner, _, th = setup(tmp_path)
    done = []
    th.on_done = done.append
    th.tick("summer", 2026)
    th.tick("summer", 2026)
    g = [t for t in th.active() if t["kind"] == "garden"]
    assert len(g) == 1 and g[0]["steps"] == [{"action": "tend", "need": 4, "done": 0}]
    for _ in range(3):
        assert th.on_action("tend") == []
    assert th.progress(g[0]) == (3, 4) and not done
    assert th.on_action("read") == []                  # other things don't count
    assert th.on_action("tend") == [g[0]]
    assert g[0]["status"] == "done" and done == [g[0]]
    assert any("done:" in l["text"] for l in th.d["thread_log"])


def test_the_garden_goal_ends_with_its_season(tmp_path):
    _, _, th = setup(tmp_path)
    th.tick("summer", 2026)
    th.tick("autumn", 2026)
    kinds = {(t["links"]["season"], t["status"]) for t in th.all()}
    assert kinds == {("2026-summer", "dropped"), ("2026-autumn", "active")}


def test_threads_pull_him_towards_what_moves_them_on(tmp_path):
    _, _, th = setup(tmp_path)
    th.tick("spring", 2026)
    assert th.pull("plant") == PULL_OWN and th.pull("tend") == PULL_OWN and th.pull("read") == 1.0
    th.start("owner", "learn to bake", "you asked me to", [("cook", 3)], key="owner-bake", source="owner")
    assert th.pull("cook") == PULL_OWNER
    th.on_action("plant"); th.on_action("plant")
    assert th.pull("plant") == 1.0 and th.pull("tend") == PULL_OWN   # that step's done; the rest still pulls


def test_making_something_can_start_a_better_one(tmp_path):
    inner, _, th = setup(tmp_path, dice=0.0)
    inner.emit("made_thing", "made Little boat", name="Little boat")
    m = [t for t in th.active() if t["kind"] == "make"]
    assert len(m) == 1 and th.make_wish() == ("an even better little boat", "own")
    inner.emit("made_thing", "made Little boat", name="Little boat")
    assert len([t for t in th.all() if t["kind"] == "make"]) == 1          # one per thing
    th.on_action("make", {"asked": True})                                   # making what you asked for doesn't count
    assert m[0]["status"] == "active"
    th.on_action("make", {"asked": False})
    assert m[0]["status"] == "done" and th.make_wish() == (None, None)
    inner.emit("made_thing", "made An even better little boat", name="An even better little boat")
    assert len([t for t in th.all() if t["kind"] == "make"]) == 1          # no endless "better better"


def test_not_every_thing_he_makes_starts_a_thread(tmp_path):
    inner, _, th = setup(tmp_path, dice=0.9)
    inner.emit("made_thing", "made Pinecone owl", name="Pinecone owl")
    assert th.all() == []


def test_his_hobby_is_linked_not_copied(tmp_path):
    inner, hobbies, th = setup(tmp_path)
    i = hobbies.adopt("koi", "the fish in my pond")
    i["plan"] = [{"q": "what do koi eat?", "done": False}, {"q": "how old do they get?", "done": False}]
    inner.emit("project_started", "got into Koi", topic="Koi")
    h = [t for t in th.active() if t["kind"] == "hobby"]
    assert len(h) == 1 and th.progress(h[0]) == (0, 2) and th.pull("research") == PULL_OWN
    th.on_action("research")
    assert th.progress(h[0]) == (0, 2)                                       # progress only comes from the hobby
    hobbies.session(i, "what do koi eat?", 1.0)
    assert th.progress(h[0]) == (1, 2)
    i["status"] = "mastered"
    th.tick("winter", 2026)
    assert h[0]["status"] == "done"


def test_a_pip_who_already_had_a_hobby_gets_its_thread(tmp_path):
    _, hobbies, th = setup(tmp_path)
    hobbies.adopt("birds", "they visit the garden")
    th.tick("winter", 2026)
    assert any(t["kind"] == "hobby" for t in th.active())


def test_five_at_most_and_the_next_one_waits_its_turn(tmp_path):
    _, _, th = setup(tmp_path)
    for n in range(MAX_ACTIVE + 1):
        th.start("owner", f"thing {n}", "", [("read", 1)], key=f"k{n}")
    assert len(th.active()) == MAX_ACTIVE and [t["what"] for t in th.paused()] == [f"thing {MAX_ACTIVE}"]
    th.on_action("read")                                                     # finishes every active "read" thread
    th.tick("winter", 2026)
    assert [t["what"] for t in th.active() if t["what"].startswith("thing")] == [f"thing {MAX_ACTIVE}"]


def test_quiet_threads_are_put_aside_then_let_go(tmp_path):
    _, _, th = setup(tmp_path)
    now = time.time()
    t = th.start("make", "make an even better kite", "", [("make", 1)], key="make-kite", now=now)
    th.tick("winter", 2026, now=now)
    for x in th.active():
        if x is not t:
            x["last"] = now + PAUSE_AFTER   # (the winter garden goal is busy, so only the kite goes quiet)
    th.tick("winter", 2026, now=now + PAUSE_AFTER + 60)
    assert t["status"] == "paused" and any("put aside" in l["text"] for l in th.d["thread_log"])
    th.tick("winter", 2026, now=now + PAUSE_AFTER + 120)
    assert t["status"] == "paused"                              # there's room, but he put it aside: it stays aside
    th.tick("winter", 2026, now=now + PAUSE_AFTER + DROP_AFTER + 120)
    assert t["status"] == "dropped"


def test_on_his_mind_goes_into_his_head(tmp_path):
    _, _, th = setup(tmp_path)
    assert th.block() == ""
    th.tick("summer", 2026)
    assert "ON YOUR MIND" in th.block() and "look after the vegetable beds this summer" in th.block()
    assert "(0 of 4 done)" in th.block()


def test_the_app_wires_threads_in():
    from app import main
    with TestClient(main.app) as c:
        th, inner = main.threads, main.inner
        saved = json.loads(json.dumps({k: inner.d[k] for k in ("threads", "thread_log", "thread_keys")}))
        try:
            th.start("garden", "look after the beds", "growing", [("tend", 2)], key="test-garden")
            r = c.get("/api/threads").json()
            assert any(t["what"] == "look after the beds" for t in r["active"]) and r["log"]
            # the console under the game reads them from the state the page polls every second
            s = c.get("/api/state").json()["threads"]
            row = next(t for t in s["active"] if t["what"] == "look after the beds")
            assert (row["done"], row["need"], row["source"]) == (0, 2, "own") and "paused" in s and "log" in s
            assert 'id="mind"' in c.get("/").text
            assert "look after the beds" in main.life_news()
            assert main.world.weight_hook("tend") >= PULL_OWN
            main.finished("tend", {"season": "summer", "asked": False})
            main.finished("tend", {"season": "summer", "asked": False})
            assert any("finished something I'd been working on" in m["text"] for m in main.world.s["memories"][-5:])
            assert any(e["kind"] == "thread_done" for e in inner.d["events"][-5:])
            # a thread's "better one" is his own idea, never credited to you
            asyncio.run(main.make_thing("an even better kite", own=True))
            made = main.world.s["objects"][-1]
            assert "wish" not in made["meta"]
            assert not any("asked" in m["text"] and "kite" in m["text"].lower() for m in main.world.s["memories"][-3:])
            main.world.s["objects"].remove(made)
        finally:
            inner.d.update(saved)
