# Pip's cottage

> **Made with AI, openly.** Pip is an AI character, and this app was built with
> [Claude](https://www.anthropic.com/claude), Anthropic's AI, which wrote most of the code
> (commits by "Claude" are exactly that). A human directs it, tests it and decides what ships.
> Everything is open source so you can read what it does before you run it.

A small creature that lives on its own in a little home (a living room, a kitchen and a garden), on your
PC or 24/7 on a home server. He cooks, reads, watches TV, tends his vegetables, sits by the campfire, and
talks with you, remembering what you tell him.
Ask him to do things in the chat ("go to the garden", "make a coffee") or just click something in a room and he
goes and does it. Every room has its own sounds (birds, the fire, the stove, the record player, the doors), made
by the app as it plays, with a mute button (or press M).
It has needs (energy, fullness, fun, company), a routine and memories. It decides what to do
with an LLM, keeps a diary and asks you for things. You can watch it, chat with it and approve
or deny its requests from any browser, including your phone.

## Run Pip on Windows (.exe)

1. Download **PipCottage.exe** from the [latest release](https://github.com/razzerspark/pip-cottage/releases/latest).
2. Double-click it. The first time, Pip shows a welcome screen that says exactly what it would
   like to download, how big it is and where from, and **nothing is downloaded until you choose**:
   - a brain sized for your PC (Qwen3.5 4B, 2B or 0.8B from Hugging Face, 0.5–2.7 GB), plus the
     llama.cpp engine (about 25–40 MB from its official GitHub releases). It runs on your graphics
     card if you have one, or on the processor if not;
   - or **no brain**: Pip lives on simple instincts and nothing is downloaded.
   If you already run [Ollama](https://ollama.com), Pip uses that and downloads nothing.
3. Everything Pip downloads is checked against the SHA256 fingerprint published by its source,
   and refused if it doesn't match.

### "Windows protected your PC"?
The .exe isn't code-signed yet (certificates cost money), so Windows warns about any unsigned
download. Click **More info → Run anyway** if you trust it, or check it first:
- Each release lists the SHA256 fingerprint of `PipCottage.exe`. In PowerShell:
  `Get-FileHash .\PipCottage.exe` and compare.
- The .exe is built by GitHub Actions straight from this source code, and GitHub signs a record of
  that build. Anyone can verify it with the GitHub CLI:
  `gh attestation verify PipCottage.exe --repo razzerspark/pip-cottage`

See [PRIVACY.md](PRIVACY.md) for everything the app connects to and stores.

## Running it on a server (24/7)

### How updates work

The container pulls the latest code from this repo every time it starts, and while running it
checks GitHub every 5 minutes (`UPDATE_CHECK_MINUTES`). When `main` has new commits, Pip saves,
exits, and Docker's restart policy brings it back on the new code. So updating Pip is just:
push to `main`. Pip's life (memories, diary, `soul.md`)
lives in the mounted `/data` folder on your server and is never in this repo.

### Install on a Docker host (e.g. Unraid)

```bash
docker build -t pip-cottage https://github.com/razzerspark/pip-cottage.git
docker rm -f pip-cottage
docker run -d --name pip-cottage --restart unless-stopped -p 8787:8787 \
  -v /mnt/user/appdata/pip-cottage:/data -e TZ=<your/Timezone> \
  -e LLM_BASE_URL=http://<your-ollama-pc>:11434/v1 -e LLM_MODEL=qwen3:8b pip-cottage
```

Brain settings can also go in `/mnt/user/appdata/pip-cottage/settings.json`
(e.g. `{"LLM_MODEL": "qwen3:8b"}`), which overrides the env vars after a restart.

## Making it yours

- **Personality:** edit `/mnt/user/appdata/pip-cottage/soul.md`, then restart the container.
- **Name:** `CREATURE_NAME` / `OWNER_NAME` env vars.
- **Smarter brain:** any OpenAI-compatible API works. For Claude through Nous Portal or OpenRouter,
  set `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL` to that provider's values. One call happens
  roughly every 3 minutes while it's awake (`LLM_DECIDE_EVERY`), plus chats, requests and diaries.
- **Weather:** Pip's window shows the real weather outside. By default it finds a rough location
  (about 10 km) from your internet connection; this is kept in memory only, never saved or displayed.
  Set `WEATHER_LAT` / `WEATHER_LON` to pick a place yourself, or `WEATHER=off` to turn it off.
- **Testing:** `TIME_SCALE=30` makes it live 30x faster.
- **Reset its life:** stop the container and delete `world.json` in the data folder.

## How it works

| File | Role |
|---|---|
| `app/world.py` | The rules: room, objects, needs, actions, requests, memories. Ticks every second. |
| `app/brain.py` | The mind: LLM picks actions, chats, invents requests, writes the diary. Each call has a fallback. |
| `app/main.py` | Runs the life loop, the API and the Discord webhook. Saves to `/data/world.json` every 20s. |
| `app/static/index.html` | The pixel-art window: canvas room, chat, requests, diary, life log, gifts. |

The LLM never edits the world directly. It only picks from options the world offers, so it can't
break things. If the model is offline, Pip runs on simple instincts and its chat replies say so.

Requests come from real wants: an empty food bowl, having read every book twice, or a random wish
every few hours. Approved items appear in the room. Pip remembers what you said yes or no to.

## Ideas for v2
- Discord bot (not just a webhook) so you can chat and approve requests from Discord
- Godot desktop .exe client that reads the same `/api/state`
- More rooms and a garden, seasons
- Friends: a second creature (or a friend's creature on their server) that visits
