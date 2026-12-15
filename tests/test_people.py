from pathlib import Path

from app.memory import Store
from app.people import PeopleBook


def book(tmp_path):
    return PeopleBook(Store(Path(tmp_path)))


def test_notices_people_straight_away(tmp_path):
    b = book(tmp_path)
    b.notice("my sister Amy came round and my dog's called Bear. My friend, Sam is great")
    names = {p["name"]: p["who"] for p in b.people}
    assert names == {"Amy": "your sister", "Bear": "your dog", "Sam": "your friend"}
    b.notice("my sister is tired")          # no name, nothing added
    assert len(b.people) == 3


def test_people_are_never_pushed_out_by_newer_facts(tmp_path):
    b = book(tmp_path)
    b.learn("Amy", "your sister", ["is a nurse"])
    for i in range(50):
        b.learn(f"Person{i}", "a friend", [f"fact {i}"])
    b.learn("amy", "", ["has a cat called Mo", "is a nurse"])   # same person, different case; no duplicate facts
    amy = b.find("Amy")
    assert amy["facts"] == ["is a nurse", "has a cat called Mo"]
    assert "Amy: their sister" in b.roster(limit=100)
    assert "has a cat called Mo" in b.details("how's Amy doing?")
    assert b.details("how's the weather?") == ""


def test_brain_merge_skips_you_and_pip_and_keeps_your_edits(tmp_path):
    b = book(tmp_path)
    b.merge([{"name": "George", "who": "you"}, {"name": "Pip"}, {"name": "Bear", "who": "their golden retriever",
             "facts": ["loves the beach"]}, "junk"], owner="George")
    assert [p["name"] for p in b.people] == ["Bear"]
    p = b.edit(b.people[0]["id"], who="my dog")
    b.merge([{"name": "Bear", "who": "a big fluffy dog that belongs to them"}], owner="George")
    assert b.find("Bear")["who"] == "my dog"     # what you wrote wins
    b.save()
    again = book(tmp_path)
    assert again.find("bear")["facts"] == ["loves the beach"]


def test_people_book_endpoints_and_prompt(tmp_path, monkeypatch):
    import app.main as m
    from fastapi.testclient import TestClient
    monkeypatch.setattr(m, "people", book(tmp_path))
    with TestClient(m.app) as c:
        r = c.post("/api/people", json={"name": "Amy", "who": "my sister", "facts": ["nurse in Leeds"]}).json()
        pid = r["person"]["id"]
        assert c.get("/api/people").json()["people"][0]["name"] == "Amy"
        c.put(f"/api/people/{pid}", json={"name": "Amy", "who": "my older sister", "facts": ["nurse"]})
        assert m.people.find("Amy")["who"] == "my older sister"
        m.brain.owner_people = m.people.roster
        assert "Amy: their older sister" in m.brain.people_block()
        assert "nurse" in m.memory_for("I saw Amy today", [], 1e12)
        assert c.delete(f"/api/people/{pid}").json()["ok"]
        assert m.people.people == []
