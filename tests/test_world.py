from pathlib import Path

from app.memory import Store
from app.world import World, ACTIONS


def fresh(tmp_path):
    w = World(Path(tmp_path) / "world.json", Store(Path(tmp_path)))
    w.load()
    return w


def test_asking_always_works_and_chat_does_not_cancel_it(tmp_path):
    w = fresh(tmp_path)
    assert w.command("visit:garden")
    assert w.c["action"]["type"] == "visit" and w.c["room"] == "garden" and w.c["action"]["asked"]
    w.start_chatting()                      # saying "thanks!" afterwards
    assert w.c["action"]["type"] == "visit"


def test_every_activity_can_be_asked_for(tmp_path):
    w = fresh(tmp_path)
    for a in ACTIONS:
        if a in ("wander", "think", "chat", "visit", "play", "admire"):
            continue
        assert w.command(a) is not None, a


def test_seasons_and_vegetables(tmp_path):
    w = fresh(tmp_path)
    for name, veg in [("spring", 2), ("summer", 4), ("autumn", 4), ("winter", 0)]:
        w.season_override = name
        assert w.season()[0] == name and w.veg_stage() == veg
    w.season_override = "winter"
    assert not w.available("bees") and not w.available("tend")


def test_saving_and_loading_the_world(tmp_path):
    w = fresh(tmp_path)
    w.remember("planted a sunflower")
    w.save(force_backup=True)
    w2 = fresh(tmp_path)
    assert any("sunflower" in m["text"] for m in w2.s["memories"])


def test_pip_knows_his_home(tmp_path):
    ctx = fresh(tmp_path).context()
    for thing in ("KITCHEN", "GARDEN", "fridge", "pond", "campfire", "greenhouse", "mailbox", "rug"):
        assert thing in ctx
    assert "Bed" not in ctx and "Desk" not in ctx   # the art has a rug and a side table


def test_table_activities_follow_their_own_rules(tmp_path):
    """Composing needs practice first; research and websites need a brain (they're at the side table, like drawing)."""
    w = fresh(tmp_path)
    w.brain_on, w.site_ready = False, False
    ids = {o["id"].split(":")[0] for o in w.options()}
    assert not ids & {"compose", "research", "website"}
    w.s["meta"]["music_skill"] = 40
    w.brain_on = True
    ids = {o["id"].split(":")[0] for o in w.options()}
    from app.config import now_local
    if 9 <= now_local().hour < 21:
        assert "compose" in ids and "research" in ids and "website" not in ids
