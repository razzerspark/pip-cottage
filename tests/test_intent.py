import pytest
from app.intent import parse

ASKS = {
    "go to the garden": "visit:garden", "can you go outside?": "visit:garden", "go back inside": "visit:living",
    "pop into the kitchen": "visit:kitchen", "Pip, go to the living room please": "visit:living",
    "go to the kitchen and make a coffee": "coffee", "watch some tv": "watch", "can you watch the bees": "bees",
    "let's look at the stars": "stargaze", "why don't you read a book": "read", "make dinner": "cook",
    "go to bed": "sleep", "put a record on": "listen", "water the plant": "water", "water the plants in the garden": "tend",
    "go rake the leaves": "rake", "make a hot chocolate": "cocoa", "can you plant some seeds": "plant",
}
NOT_ASKS = ["i watched tv today", "what are you watching?", "do you like the garden?", "don't go outside",
            "did you go to the garden?", "can you tell me about the garden", "hello pip", "stop watching tv"]


@pytest.mark.parametrize("text,want", ASKS.items())
def test_spots_requests(text, want):
    assert parse(text, "Pip", view="kitchen") == want


@pytest.mark.parametrize("text", NOT_ASKS)
def test_ignores_normal_chat(text):
    assert parse(text, "Pip", view="kitchen") is None


def test_come_here_uses_the_room_you_are_looking_at():
    assert parse("come here", "Pip", view="garden") == "visit:garden"
