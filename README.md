<p align="center"><img src="docs/img/hero.jpg" alt="Pip's cottage among the hills, with Pip waving at his garden gate and his neighbours waving from their homes" width="900"></p>

<h1 align="center"><img src="docs/img/icon.png" width="44" align="top" alt=""> Pip's Cottage</h1>

<p align="center"><b>A tiny owl with a life of his own.</b><br>
He cooks, gardens, watches TV, sits by the campfire, and remembers you.</p>

<p align="center">
<a href="https://github.com/razzerspark/pip-cottage/releases/latest">⬇ Download for Windows</a> ·
🤖 Made with Claude ·
🔒 Runs on your PC ·
🎨 Art by razzerspark
</p>

<p align="center"><img src="docs/img/pip_walks_to_garden.gif" alt="Pip walking out of his cottage to water the vegetables" width="540"></p>

## 🌤 A day in Pip's life

| | |
|:---:|:---:|
| <img src="docs/img/morning_coffee.jpg" width="420" alt="Pip with a mug of coffee in the kitchen"><br>Morning coffee in the kitchen | <img src="docs/img/tending_veg.jpg" width="420" alt="Pip watering his vegetable beds"><br>Watering the vegetables |
| <img src="docs/img/reading.jpg" width="420" alt="Pip reading by the little table"><br>An afternoon with a good book | <img src="docs/img/cooking.jpg" width="420" alt="Pip at the stove"><br>Cooking something for later |
| <img src="docs/img/campfire.jpg" width="420" alt="Pip sitting by the campfire at night"><br>Evenings by the campfire | <img src="docs/img/tv_night.jpg" width="420" alt="Pip watching TV at night"><br>One more episode before bed |

## ✨ What makes Pip, Pip

- **He has his own life.** Pip gets hungry, tired and bored, and decides for himself what to do about it, in his living room, his kitchen and his garden.
- **Talk to him: he remembers.** Your chats are saved and backed up, and he brings up things you told him weeks ago.
- **Ask him to do things, or just click on them.** "Go to the garden", "put a record on", or click the stove and he'll cook.
- **Every room sounds alive.** Birdsong, a crackling fire, bubbling pots, rain on the window, and his own little records.
- **He asks for things.** A new book, a snack, a plant. Say yes and it appears in his home; he remembers what you said.
- **Seasons.** Blossom in spring, ripe vegetables in summer, leaf piles in autumn, snow and cocoa in winter, following the real calendar. His veg grows over the weeks and he harvests it.
- **A mailbox.** Letters and postcards from his friends arrive a couple of times a week. Read them, and write to Pip yourself: he writes back.
- **His own timeline.** Now and then Pip posts about his day, sometimes with a photo, on a little social page of his own (`Pips Timeline.html`, next to the app).
- **Real weather outside his window**, if you'd like it (optional, approximate, never saved).
- **He asks before going online.** Pip can look things up, but only after you say yes, every time.

## 🏡 Meet the neighbours

| | |
|:---:|---|
| <img src="docs/img/grandma_owl.png" width="72" alt=""> | **Grandma Owl** lives on the next hill. Knits, worries, and always sends too much cake. |
| <img src="docs/img/neighbour_hedgehog.png" width="72" alt=""> | **Mr Bramble**, the hedgehog next door. Grumbles about Pip's weeds, secretly leaves him seeds. |
| <img src="docs/img/cousin_traveller.png" width="72" alt=""> | **Cousin Wren** is always off somewhere, and sends postcards from places Pip has never heard of. |
| <img src="docs/img/penpal_frog.png" width="72" alt=""> | **Fenwick**, Pip's pen pal from far away. Writes long, cheerful letters about absolutely nothing. |

> They write to Pip through his mailbox. Their letters are fiction, part of Pip's story. You can also add a friend of your own to Pip's world (Mail → Add a friend): they're built only from what you type there, and you can change or remove them any time.

## 🎭 Choose Pip's personality

Pick one in **Settings → Pip & you** or when you start a **New game**: Cosy, Cheeky, Dreamy poet, Shy bookworm,
Adventurer, or Grumpy but sweet. Every saved Pip keeps his own.

**Or design your own with any AI.** Paste [this prompt](docs/make-your-own-pip.md) into ChatGPT, Claude or any
AI chat. It asks you a few fun questions and writes Pip's personality, which you paste into Settings (the same
prompt is in the app, with a Copy button).

## ⬇ Get Pip in 3 steps

1. Download **PipCottage.exe** from the [latest release](https://github.com/razzerspark/pip-cottage/releases/latest).
2. Windows may say *"Windows protected your PC"*. That's because the app isn't code-signed (certificates cost money every year). Click **More info → Run anyway**, or [check the download first](#checking-the-download).
3. Choose a brain for Pip. **Nothing is downloaded until you choose**, and the screen tells you exactly what, how big, and from where:
   - **Let Pip download his own** (easiest): a small AI model sized for your PC, 0.5–2.7 GB, using your graphics card if you have one.
   - **Use [Ollama](https://ollama.com)** (best replies): if you have it, Pip finds it; if it has no models, Pip can download one through it for you.
   - **No brain for now:** Pip lives on simple instincts.

Stuck? The app has a **Help** page and a **Check my setup** button that tells you what's working and how to fix what isn't.

## 🤖 Made with AI, openly

Pip's Cottage was designed by **razzerspark** and built with **[Claude](https://www.anthropic.com/claude)** (Anthropic), which wrote most of the code; commits by "Claude" are exactly that. A human directs it, tests it and decides what ships. The art was designed by razzerspark, with help from AI image tools. Pip himself is an AI character, and he'll tell you so if you ask.

Everything is open source, so you can read what it does before you run it. See [PRIVACY.md](PRIVACY.md) for everything the app connects to and stores.

---

## Checking the download

- Each release lists the SHA256 fingerprint of `PipCottage.exe`. In PowerShell: `Get-FileHash .\PipCottage.exe` and compare.
- The .exe is built by GitHub Actions straight from this source code, and GitHub signs a record of that build. Anyone can verify it with the GitHub CLI:
  `gh attestation verify PipCottage.exe --repo razzerspark/pip-cottage`
- Everything Pip downloads for his brain is checked against the SHA256 fingerprint published by its source, and refused if it doesn't match.

## Running Pip 24/7 on a home server

Pip can also live on a Docker host (Unraid, a NAS, a Raspberry Pi 5) and you visit him from any browser, including your phone.

```bash
docker build -t pip-cottage https://github.com/razzerspark/pip-cottage.git
docker rm -f pip-cottage
docker run -d --name pip-cottage --restart unless-stopped -p 8787:8787 \
  -v /mnt/user/appdata/pip-cottage:/data -e TZ=<your/Timezone> \
  -e LLM_BASE_URL=http://<your-ollama-pc>:11434/v1 -e LLM_MODEL=qwen3:8b pip-cottage
```

Brain settings can also go in `/mnt/user/appdata/pip-cottage/settings.json` (e.g. `{"LLM_MODEL": "qwen3:8b"}`), which overrides the env vars after a restart.

**Updates:** the container pulls the latest code from this repo every time it starts, and checks GitHub every 5 minutes (`UPDATE_CHECK_MINUTES`). When `main` has new commits, Pip saves, exits, and Docker's restart policy brings him back on the new code. Pip's life (memories, diary, `soul.md`) lives in the mounted `/data` folder and is never in this repo.

### Making it yours

- **Personality:** edit `soul.md` in the data folder (or Settings → Pip & you in the app).
- **Names:** `CREATURE_NAME` / `OWNER_NAME`, or Settings → Pip & you.
- **Smarter brain:** any OpenAI-compatible API works. Set `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL`.
- **Weather:** by default a rough location (about 10 km) from your internet connection, kept in memory only. Set `WEATHER_LAT` / `WEATHER_LON` to pick a place, or `WEATHER=off`.
- **Testing:** `TIME_SCALE=30` makes him live 30x faster.
- **Reset his life:** stop the container and delete `world.json` in the data folder.

## How it works

| File | Role |
|---|---|
| `app/world.py` | The rules: rooms, objects, needs, actions, requests, memories. Ticks every second. |
| `app/brain.py` | The mind: the LLM picks actions, chats, invents requests, writes the diary. Every call has a fallback. |
| `app/intent.py` | Spots when you ask Pip to go somewhere or do something, so he always does it. |
| `app/main.py` | The life loop and the API. Saves safely, with backups, every 20 s. |
| `app/static/index.html` | The cottage: rooms, walking, lighting, sounds, chat, menu and settings. |
| `desktop.py` | The Windows app: window, tray, splash, built-in brain and updates. |
| `Start Pip's Cottage.bat` | Double-click to run the game from the code on Windows (sets itself up the first time; needs Python 3.12). |

The LLM never edits the world directly. It only picks from options the world offers, so it can't break things. If the brain is offline, Pip runs on simple instincts.
