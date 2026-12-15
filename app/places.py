"""What Pip's home is actually like, so he never has to make it up.

The rooms are described from the art the player sees. Anything that changes (seasons, the vegetables, food,
gifts, things he has made, the post) is filled in live, so what he says always matches the screen.
"""

# Fixed furniture, as painted. Keep this in step with the room art.
ROOMS = {
    "living": (
        "THE LIVING ROOM: purple leaf-pattern wallpaper above dark wooden panelling, like the kitchen; fairy lights "
        "along the top of the wall; a hanging plant in the corner; a framed painting of hills at sunset; a bunch of "
        "dried lavender; a low TV cabinet with a lace doily, the TV, a few books and a brass lantern; a big window "
        "with a view of trees; the fern on a little plant stand; a bookshelf with a trailing plant on top; the record "
        "player on a cabinet in the corner; a big pink rug in the middle with your round floor cushion on it, where "
        "you curl up to sleep; your food bowl on the floor; a little round side table with a candle and your heart "
        "mug, where you sit to draw, with a pile of books beside it. The round front door to the garden is at the "
        "bottom, and the open doorway to the kitchen is on the right."
    ),
    "kitchen": (
        "THE KITCHEN: a fridge covered in notes, the sink, wooden cupboards and shelves of jars and plates, the "
        "stove with a pot on it and a hood above, a coffee machine, a bowl of apples, a window, two lanterns, "
        "hanging plants, a little bookshelf, a framed photo of you and Cousin Wren with 'Pip' and a heart on it, and a wooden table with two "
        "chairs on a rug in the middle where you eat proper meals."
    ),
    "garden": (
        "THE GARDEN (outside your front door): a big old tree; a woodshed full of logs with a potting bench; a "
        "campfire ring with a wooden chair, a log bench and string lights; a pond with a little waterfall, lily "
        "pads, koi fish and a wooden dock; a greenhouse; a water barrel; raised vegetable beds; sunflowers; a "
        "beehive; lavender and flower beds; your mailbox; a stone path down to a gate under an arch of flowers, "
        "with a wooden fence all round. Mr Bramble's house is next door, over the fence."
    ),
}

SEASON_GARDEN = {
    "spring": "Blossom is out, the beds have fresh seedlings, the bees are busy.",
    "summer": "Everything's green and full, the sunflowers are tall, the koi are lazy in the warm water.",
    "autumn": "The tree has gone orange and red, leaves are piling up on the grass, the sunflowers are drooping.",
    "winter": "Snow covers the garden and the roof; the pond is frozen over (the koi are asleep under the ice); "
              "the bees are tucked up in the hive; the beds are bare under the snow.",
}
VEG = {0: "the vegetable beds are empty for winter", 1: "the vegetable beds are freshly dug soil",
       2: "little green sprouts are coming up in the beds", 3: "the vegetables are growing nicely",
       4: "the vegetables are ripe and ready to pick"}

# old save files still call these "Bed" and "Desk"; the art has a rug and a side table
DISPLAY = {"bed": "your floor cushion on the rug", "desk": "the side table where you draw"}


def thing_name(o):
    return DISPLAY.get(o["kind"], o["name"])


SHORT = {
    "living": "LIVING ROOM: TV cabinet with books and a lantern; big window; the fern on its stand; bookshelf; record "
              "player; pink rug with your floor cushion (you sleep there); food bowl; side table where you draw and make "
              "things; front door to the garden, kitchen doorway on the right.",
    "kitchen": "KITCHEN: fridge, sink, stove, coffee machine, jars, family photo, table with two chairs.",
    "garden": "GARDEN: big tree, woodshed, campfire, koi pond with a dock, greenhouse, vegetable beds, sunflowers, beehive, "
              "flowers, mailbox, gate; Mr Bramble lives next door.",
}


def describe(world, compact=False):
    """The whole home, as it is right now."""
    season = world.season()[0]
    rooms = SHORT if compact else ROOMS
    lines = [rooms["living"], rooms["kitchen"], rooms["garden"],
             f"Right now in the garden: {SEASON_GARDEN[season]} {VEG[world.veg_stage()].capitalize()}."]
    extras = []
    for o in world.s["objects"]:
        k, m = o["kind"], o["meta"]
        if k == "food_bowl":
            n = m.get("food", 0)
            extras.append("your food bowl is empty" if n <= 0 else f"your food bowl has {n} snacks in it")
        elif k == "plant" and o["name"] == "Little fern":
            extras.append("the fern needs water" if m.get("water", 50) < 30 else "the fern is happy")
        elif k == "bookshelf":
            books = [b["title"] for b in m.get("books", [])]
            if books:
                extras.append("your books: " + ", ".join(f"'{b}'" for b in books[:12]))
    gifts = [o for o in world.s["objects"] if o["kind"] not in ("bed", "window", "bookshelf", "tv", "radio", "desk", "food_bowl")
             and not (o["kind"] == "plant" and o["name"] == "Little fern")]
    if gifts:
        # the room has a set number of places for each kind (as in the game); the rest are put away
        room_for, used, shown = {"toy": 4, "plant": 4, "lamp": 3, "decoration": 4}, {}, set()
        for o in gifts:
            k = o["kind"] if o["kind"] in room_for else "decoration"
            used[k] = used.get(k, 0) + 1
            if used[k] <= room_for[k]:
                shown.add(o["id"])

        def where(o):
            if o["id"] not in shown:
                return "the cupboard, put away (no room out)"
            return "the garden" if o["meta"].get("room") == "garden" else "the kitchen" if o["meta"].get("room") == "kitchen" else "the living room"
        made = [f"{o['name']} (in {where(o)}, you made it yourself)" for o in gifts if o["meta"].get("made_by") == "pip"]
        given = [f"{o['name']} (in {where(o)})" for o in gifts if o["meta"].get("made_by") != "pip"]
        if given:
            extras.append("presents you've been given: " + "; ".join(given))
        if made:
            extras.append("things you've made: " + "; ".join(made))
    drawings = [d for o in world.objs("desk") for d in o["meta"].get("drawings", [])][-5:]
    if drawings:
        extras.append("your recent drawings: " + "; ".join(d if isinstance(d, str) else d.get("title", "") for d in drawings))
    if extras:
        lines.append("Also: " + "; ".join(extras) + ".")
    return "\n".join(lines)


def here(world):
    """Where he is and what he's up to, in one line."""
    from .world import ROOM_NAMES, ACTIONS
    act = world.c["action"]
    doing = ACTIONS[act["type"]]["label"] if act else "nothing in particular"
    return f"You're in the {ROOM_NAMES[world.c.get('room', 'living')]}, {doing}."
