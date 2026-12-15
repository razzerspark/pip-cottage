"""Pip's music: he practises his little ukulele, slowly gets better, and writes tunes of his own.

He starts with old folk tunes everyone knows (all long out of copyright), then once he's got the hang of it he
composes his own melodies. A tune is a short list of notes; the game plays it as he practises (with wrong notes
while he's still learning), and each new tune of his is saved as a real sound file in Pip's Things.
"""
import io
import math
import random
import struct
import wave

from .crafts import as_dict

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
SCALES = {"major": [0, 2, 4, 5, 7, 9, 11], "minor": [0, 2, 3, 5, 7, 8, 10], "pentatonic": [0, 2, 4, 7, 9]}

# folk tunes from the 1700s-1800s: public domain everywhere
STARTERS = [
    {"title": "Twinkle, Twinkle, Little Star", "tempo": 100, "by": "traditional",
     "notes": [["C4", 1], ["C4", 1], ["G4", 1], ["G4", 1], ["A4", 1], ["A4", 1], ["G4", 2],
               ["F4", 1], ["F4", 1], ["E4", 1], ["E4", 1], ["D4", 1], ["D4", 1], ["C4", 2]]},
    {"title": "Frère Jacques", "tempo": 110, "by": "traditional",
     "notes": [["C4", 1], ["D4", 1], ["E4", 1], ["C4", 1], ["C4", 1], ["D4", 1], ["E4", 1], ["C4", 1],
               ["E4", 1], ["F4", 1], ["G4", 2], ["E4", 1], ["F4", 1], ["G4", 2]]},
    {"title": "Ode to Joy", "tempo": 105, "by": "Beethoven (1824)",
     "notes": [["E4", 1], ["E4", 1], ["F4", 1], ["G4", 1], ["G4", 1], ["F4", 1], ["E4", 1], ["D4", 1],
               ["C4", 1], ["C4", 1], ["D4", 1], ["E4", 1], ["E4", 1.5], ["D4", 0.5], ["D4", 2]]},
]


def midi(name):
    """'C#4' -> 61."""
    n, octave = name[:-1], int(name[-1])
    return 12 * (octave + 1) + NOTE_NAMES.index(n)


def freq(name):
    return 440.0 * 2 ** ((midi(name) - 69) / 12)


def valid(notes, max_len=64):
    out = []
    for n in notes[:max_len]:
        try:
            p, b = str(n[0]).strip().upper().replace("♯", "#"), float(n[1])
            if p[:-1] in NOTE_NAMES and 3 <= int(p[-1]) <= 6 and 0.25 <= b <= 4:
                out.append([p, b])
        except Exception:
            continue
    return out


def generate(skill, mood="happy", seed=None):
    """A tune made by Pip with no brain: a little walk around a scale that gets longer and bolder with skill."""
    r = random.Random(seed)
    scale = SCALES["minor" if mood in ("sad", "dreamy", "spooky") else r.choice(["major", "pentatonic"])]
    root, length = 60 + r.choice([0, 2, 5, 7]), 8 + int(skill / 100 * 24)
    deg, notes = 0, []
    for k in range(length):
        deg = max(-2, min(9, deg + r.choice([-2, -1, -1, 0, 1, 1, 2] + ([3, -3] if skill > 50 else []))))
        if k == length - 1:
            deg = 0
        octave, d = divmod(deg, len(scale))
        m = root + 12 * octave + scale[d]
        beats = 2 if k == length - 1 else r.choice([1, 1, 1, 0.5, 2] if skill > 30 else [1, 1, 2])
        notes.append([f"{NOTE_NAMES[m % 12]}{m // 12 - 1}", beats])
    return {"title": r.choice(["Pottering Song", "Fern Waltz", "Rainy Window", "Teacup Tune", "Moon Hum", "Little Walk"]),
            "tempo": r.choice([84, 96, 108, 120]), "notes": notes, "by": "Pip"}


async def compose(brain, context, skill, hobby=None):
    """Pip writes an original tune. Returns a tune dict (always: falls back to his own little generator)."""
    if brain is not None and getattr(brain, "connected", False):
        n = 8 + int(skill / 100 * 24)
        prompt = (f"{context}\n\nYou've been learning your little ukulele (skill {int(skill)}/100) and you want to write a "
                  f"tune of your own. Make it ORIGINAL: never copy an existing song. Let it be about something in your "
                  f"life right now{' (maybe your ' + hobby + ' project)' if hobby else ''}. Around {n} notes, between "
                  f"C4 and C6, each with a length in beats (0.5, 1, 1.5 or 2).\n"
                  f'Reply with JSON only: {{"title": "<the name>", "about": "<what it\'s about, one line>", "tempo": '
                  f'<60-140>, "notes": [["C4", 1], ["E4", 0.5], ...]}}')
        try:
            d = as_dict(await brain._call(prompt, json_mode=True, max_tokens=700))
            notes = valid(d.get("notes") or [])
            if len(notes) >= 6:
                return {"title": str(d.get("title") or "Untitled")[:50], "about": str(d.get("about", ""))[:120],
                        "tempo": max(60, min(140, int(d.get("tempo") or 100))), "notes": notes, "by": "Pip"}
        except Exception:
            pass
    return generate(skill)


def wav(tune, rate=22050):
    """The tune as a real sound file: a soft plucked string, the same sound as in the game."""
    beat = 60.0 / tune.get("tempo", 100)
    total = sum(b for _, b in tune["notes"]) * beat + 1.2
    buf = [0.0] * int(total * rate)
    pos = 0.0
    for name, b in tune["notes"]:
        f, start, dur = freq(name), int(pos * rate), b * beat
        for k in range(int(min(dur + 0.9, 2.5) * rate)):
            t = k / rate
            env = math.exp(-3.2 * t) * min(1.0, t * 200)
            v = env * (0.6 * math.sin(2 * math.pi * f * t) + 0.25 * math.sin(4 * math.pi * f * t)
                       + 0.1 * math.sin(6 * math.pi * f * t))
            if start + k < len(buf):
                buf[start + k] += v
        pos += dur
    peak = max(1e-6, max(abs(x) for x in buf))
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(x / peak * 0.8 * 32767)) for x in buf))
    return out.getvalue()


def practise(skill):
    """Practice helps a lot at first, then less and less (but never nothing)."""
    return min(100.0, skill + max(0.6, 4.0 * (1 - skill / 100)))
