"""Threads (A2 step 3): you give Pip something to think about."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.hobbies import Hobbies
from app.inner import InnerLife
from app.memory import Store
from app.threads import MAX_ACTIVE, OWNER_STEPS, PULL_OWNER, Threads, in_his_words, understand


def setup(tmp_path):
    store = Store(Path(tmp_path))
    inner = InnerLife(Path(tmp_path) / "inner.json", store)
    hobbies = Hobbies(Path(tmp_path) / "hobbies.json", store, Path(tmp_path) / "sites")
    return Threads(inner, hobbies), hobbies


@pytest.mark.parametrize("text,want", [
    ("learn to bake", {"kind": "action", "action": "cook"}),
    ("Pip, could you get better at the ukulele?", {"kind": "action", "action": "practise"}),
    ("write some songs of your own", {"kind": "action", "action": "compose"}),
    ("draw more", {"kind": "action", "action": "draw"}),
    ("watch the stars more often", {"kind": "action", "action": "stargaze"}),
    ("make a birdhouse", {"kind": "make", "wish": "birdhouse"}),
    ("learn about koi", {"kind": "hobby", "topic": "koi"}),
    ("look into warhammer", {"kind": "hobby", "topic": "warhammer"}),
])
def test_understands_what_you_mean(text, want):
    assert understand(text, "Pip") == want


@pytest.mark.parametrize("text", ["fly to the moon", "do my taxes", "get some sleep", "eat more"])
def test_things_he_cant_or_shouldnt_plan(text):
    assert understand(text, "Pip") is None      # nothing in his cottage, or things he does anyway (eating, sleeping)


def test_in_his_own_words():
    assert in_his_words("Pip, could you practise your ukulele more for me?", "Pip") == "practise my ukulele more"
    assert in_his_words("please learn to bake!", "Pip") == "learn to bake"


def test_giving_him_one(tmp_path):
    th, _ = setup(tmp_path)
    t, reply = th.give("learn to bake", "Sam", "winter", name="Pip")
    assert t and t["source"] == "owner" and t["what"] == "learn to bake" and "Sam asked me" in t["why"]
    assert t["steps"] == [{"action": "cook", "need": OWNER_STEPS, "done": 0}]
    assert "learn to bake" in reply and th.pull("cook") == PULL_OWNER
    again, reply = th.give("could you learn to bake?", "Sam", "winter", name="Pip")
    assert again is None and "already" in reply                       # no doubles


def test_honest_no_when_he_cant(tmp_path):
    th, _ = setup(tmp_path)
    t, reply = th.give("fly to the moon", "Sam", "summer", name="Pip")
    assert t is None and "not sure how" in reply and th.all() == []


def test_out_of_season_waits(tmp_path):
    th, _ = setup(tmp_path)
    t, reply = th.give("rake the leaves", "Sam", "winter", name="Pip")
    assert t is None and "autumn" in reply
    t, _ = th.give("rake the leaves", "Sam", "autumn", name="Pip")
    assert t and t["steps"][0]["action"] == "rake"


def test_the_brain_can_only_help_with_real_activities(tmp_path):
    th, _ = setup(tmp_path)
    t, _ = th.give("become a better host", "Sam", "winter", name="Pip", picked={"kind": "action", "action": "dine"})
    assert t and t["steps"][0]["action"] == "dine"


def test_a_hobby_you_give_him_is_linked_and_his_to_learn(tmp_path):
    th, hobbies = setup(tmp_path)
    t, reply = th.give("learn about koi", "Sam", "winter", name="Pip")
    i = hobbies.find("koi")
    assert i and i["from"] == "owner" and t["kind"] == "hobby" and t["links"]["hobby"] == i["id"]
    assert th.give("learn more about koi", "Sam", "winter", name="Pip")[0] is None


def test_a_thing_to_make_you_gave_him_is_credited_to_you(tmp_path):
    th, _ = setup(tmp_path)
    t, _ = th.give("make a birdhouse", "Sam", "winter", name="Pip")
    assert th.make_wish() == ("birdhouse", "owner")
    th.on_action("make", {"asked": True})                             # making it because you asked still counts
    assert t["status"] == "done"


def test_a_full_head_means_it_waits(tmp_path):
    th, _ = setup(tmp_path)
    for n in range(MAX_ACTIVE):
        th.start("owner", f"thing {n}", "", [("read", 1)], key=f"k{n}")
    t, reply = th.give("learn to bake", "Sam", "winter", name="Pip")
    assert t["status"] == "paused" and t["paused_why"] == "full" and "full" in reply


def test_only_yours_can_be_taken_back(tmp_path):
    th, _ = setup(tmp_path)
    mine = th.garden("winter", 2026)
    yours, _ = th.give("learn to bake", "Sam", "winter", name="Pip")
    assert not th.remove(mine["id"]) and mine["status"] == "active"
    assert th.remove(yours["id"]) and yours["status"] == "dropped"
    assert not th.remove(yours["id"])


def test_giving_through_the_app():
    from app import main
    with TestClient(main.app) as c:
        inner = main.inner
        saved = json.loads(json.dumps({k: inner.d[k] for k in ("threads", "thread_log", "thread_keys")}))
        try:
            r = c.post("/api/threads", json={"text": "learn to draw better"}).json()
            assert r["ok"] and any(t["what"] == "learn to draw better" for t in r["threads"]["active"])
            assert main.world.c["thought"] == r["reply"]
            assert any("gave me something to think about" in m["text"] for m in main.world.s["memories"][-3:])
            no = c.post("/api/threads", json={"text": "fly to the moon"}).json()
            assert not no["ok"] and "not sure" in no["reply"]           # (no brain in tests, so the honest no)
            tid = next(t["id"] for t in r["threads"]["active"] if t["what"] == "learn to draw better")
            assert c.delete(f"/api/threads/{tid}").json()["ok"]
            mine = main.threads.start("garden", "keep the greenhouse going", "", [("greenhouse", 3)], key="test-own")
            assert c.delete(f"/api/threads/{mine['id']}").status_code == 404   # his own aren't yours to take back
        finally:
            inner.d.update(saved)
