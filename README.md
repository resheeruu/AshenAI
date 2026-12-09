# AshenAI

A free Discord AI bot where **every user brings their own API key**. One bot, many providers (OpenAI, Anthropic, Google, Groq, DeepSeek, Mistral and more) — each user pays their own AI provider directly. You never pay for anyone else's usage.

**Stack:** Python (discord.py) + SQLite + optional [Bifrost](https://docs.getbifrost.ai) gateway · Runs on Termux, Docker or any VPS.

## What it does

**Chat**

- **`/setup`** — private key window: pick a provider, paste your key and model. The key is tested before it is saved, then stored encrypted (AES-256-GCM).
- **`/chat`, `/ask`, @mention, reply, DMs** — streaming replies that grow live, remembered per channel, split cleanly across messages (code blocks stay intact).
- **Buttons** — Regenerate, Shorter, Continue, Delete under every answer.
- **`/compare`** — ask two models the same question side by side.
- **`/model` `/provider` `/personality` `/style` `/language` `/reset`** — switch model, switch provider, four personality presets plus your own custom prompt, reply length and reply language.

**People and servers**

- **Characters** — `/character create`, `/character say`, plus `/character publish` and `/character install` to share a character by code; replies appear through a webhook under the character's name and avatar.
- **`/lore` `/channelpersona` `/allowhere` `/autothread` `/serversetup`** — server context the bot always knows, a style for one channel, a channel restriction, auto-created threads and the admin setup wizard.
- **`/catchup`** — summarize recent channel messages, admin only, with an estimate and a Confirm button before anything leaves your key.

**Study, games and fun (no AI cost unless noted)**

- **`/quiz` `/trivia`** — unified five-minute multiple-choice quizzes with A–D buttons, scoring, auto-advance and auto-delete; `/trivia` uses `/quiz`, `/trivia` can omit the topic, and `count` selects **1–5** questions.
- **`ash <action> [@target / text]`** — reaction GIFs from `nekos.best`, case-insensitive; `ash help` lists all **78** actions: every nekos.best GIF category (`hug`, `pat`, `kiss`, `cuddle`, `dance`, `smug`, `cry`, `slap`, `bonk`, `poke`, `happy`, `laugh`, …) plus friendly aliases (`snuggle`, `pats`, `boop`, `greet`, `kill`, `bully`, `insult`, `lewd`, `grin`, `thinking`, …). Example: `ash hug @friend / hi`. Ember replies with a minimal GIF card; webhook persona delivery reuses one webhook per channel with normal reply fallback.
- **`/remind` `/reminders`** — reminders that survive a restart.
- **`/remember` `/notes`** — personal notes, optionally folded into your system prompt.
- **`/arena` `/leaderboard` `/toolbox` `/qotd`** — side-by-side model battles the server votes on, points, one-shot fun prompts and a daily question.

**Code help** — `/explain-error`, `/review`, `/regex`, `/sql` open a modal and answer with the coder personality.

**Usage and money**

- **`/usage` `/insights` `/ownerstats` `/topmodels` `/budget` `/retention`** — daily limits, per-model stats, streaks and tips (counts only, never message text), plus a monthly token budget and a data-retention window.

**Privacy controls** — `/privacy` (see and export what is stored, delete it), `/revoke`, `/deletedata`, `/export`, `/keyguard` (removes messages that look like pasted API keys).

**Right-click actions** — Summarize / Translate any message (only you see the answer).

## Quick start

```bash
git clone https://github.com/resheeruu/AshenAI.git
cd AshenAI
pip install -r requirements.txt

cp .env.example .env
python scripts/gen_master_key.py        # paste the output into .env as MASTER_KEY=
# then fill in DISCORD_TOKEN (and optionally DEV_GUILD_ID, OWNER_ID)

python -m unittest discover -s tests -v # run the tests first — no network needed
python main.py
```

You need a bot application from the [Discord Developer Portal](https://discord.com/developers/applications) with the **Message Content Intent** enabled. Full step-by-step setup (including Bifrost and Termux) is in the complete build guide that ships with this project.

### Bifrost or direct mode?

|           | Bifrost mode                        | Direct mode                         |
| --------- | ----------------------------------- | ----------------------------------- |
| Setting   | `BIFROST_URL=http://127.0.0.1:8080` | `BIFROST_URL=` (empty)              |
| Providers | everything Bifrost supports         | OpenAI-compatible + Claude built in |
| Processes | bot + Bifrost                       | bot only                            |

Try Bifrost first (Phase 1 in the guide). If it will not start on your device, leave `BIFROST_URL` empty — the bot code is identical either way.

## Folder layout

```
ashenai/
├── main.py                 entry point: dependency check, bot, extension loading
├── requirements.txt
├── .env.example            copy to .env and fill in
├── .dockerignore           keeps .env and data/ out of built images
├── run.sh                  auto-restart loop for Termux
├── startup-update.sh       docker entry: pull latest code if git is available, then start the bot
├── Dockerfile
├── bifrost/config.json     enables direct keys
├── bot/
│   ├── chat.py             answer flow, streaming, buttons
│   ├── commands.py         core slash commands, menus, @mention, context menus
│   ├── community.py        characters, lore, channel personas, daily question, setup wizard
│   ├── games.py            legacy trivia, arena model battles, leaderboard
│   ├── reminders.py        /remind and /reminders with a background scheduler
│   └── <feature>.py        thin extension entry point that loads <feature>_cog.py
│                           (quiz, code_helper, notes, style, personality, profiles, privacy)
├── core/
│   ├── config.py           reads .env
│   ├── vault.py            key encryption (AES-256-GCM)
│   ├── db.py               SQLite schema and async wrapper
│   ├── history.py          conversation memory
│   ├── limits.py           daily caps and the monthly token budget
│   ├── personalities.py    system prompts
│   ├── gateway.py          talks to Bifrost or providers
│   ├── sse.py              parses streamed replies
│   ├── splitter.py         code-block-safe message splitting
│   ├── insights.py         usage insights (counts only)
│   ├── charts.py           tiny SVG charts
│   ├── keyguard.py         spots pasted API keys
│   ├── models.py           model catalog behind /model autocomplete
│   └── qotd.py trivia.py toolbox.py
├── scripts/                gen_master_key.py, backup.py
├── tests/                  test_core.py, test_release03.py, test_wiring.py
├── website/                the public site — see below
└── data/                   ashen.db appears here (never committed)
```

**How extensions work.** Each feature ships as a thin module with an `async def setup(bot)` that adds its cog, and the cog itself lives in `<feature>_cog.py`. `main.py` loads them all in `setup_hook`. If you add a feature and forget to load it, `tests/test_wiring.py` fails.

## Website

`website/` holds the public site: landing page, privacy notice, terms, commands list and status page. It is plain HTML and CSS — no build step, no framework, no external requests.

```bash
cd website
python3 -m http.server 8000    # open http://localhost:8000
```

The invite and support links are already filled in; if either changes, edit the href attributes in `index.html` — there is no build step. The same files are mirrored in the [ashenai-website](https://github.com/resheeruu/ashenai-website) repository.

## Tests

```bash
python -m unittest discover -s tests -v
```

260 tests, no Discord and no internet required:

- **`test_core.py`** — encryption round-trips, wrong-user decryption blocked, tampering detected, stream parsers (OpenAI and Anthropic styles), code-block-safe splitting, key-shaped text detection, SVG charts, usage insights, per-user history isolation, daily limits, retention, ciphertext-only database, and the streaming-to-Discord splitter wiring.
- **`test_release03.py`** — system-prompt precedence, toolbox prompts, the daily question, trivia parsing, expiry cleanup.
- **`test_wiring.py`** — every Python file compiles, every extension in `main.py` loads, every command the README promises is registered, every modal opens with its input boxes, and the personality builder saves and lists correctly.

## Security rules (read this)

- **`.env` is gitignored and docker-ignored — never commit it, never bake it into an image.** It holds your bot token and `MASTER_KEY`.
- `MASTER_KEY` encrypts every user's API key. Lose it and all saved keys are unreadable; leak it together with the database and every key is exposed. Back it up in a password manager, separately from database backups.
- The database stores only ciphertext for keys. Keys are decrypted in memory for one request, then dropped.
- Daily caps (50 requests / 100,000 tokens per user per day, configurable) protect users from surprise provider bills.
- The bot never pays for AI usage: every request runs on the asking user's own key.

## Continuous integration

- **`tests.yml`** runs the unit suite on every push and pull request.
- **`docker.yml`** builds the image and pushes it to Docker Hub as `xykel/ashenai` (needs the `DOCKER_HUB_TOKEN` secret).

## Status

Release 0.5 - 306 automated tests pass. The live Discord, Bifrost and provider connection is Phase 1/2 of the build guide and needs a real bot token and API keys.

## Provider guides

AshenAI works with your own API key. These guides walk you through getting a free or low-cost key from popular providers, then connecting it with `/setup`.

| Provider                                     | Quick start                               |
| -------------------------------------------- | ----------------------------------------- |
| [OpenRouter](website/guides/openrouter.html) | One key for many models, free options     |
| [Groq](website/guides/groq.html)             | Fast open models with free daily requests |
| [Gemini](website/guides/gemini.html)         | Google AI Studio keys with a free tier    |
| [Cerebras](website/guides/cerebras.html)     | Fast open models on Cerebras hardware     |
| [Mistral](website/guides/mistral.html)       | Mistral models with a free developer tier |

See the [Provider guides](website/guides/index.html) hub page for the full set.

## Emoji / icon cleanup

- Replaced 🔥 data-URI favicons on `privacy.html`, `terms.html`, `status.html`, `commands.html` with the hexagon/ember brand SVG (`brand/ashenai-icon-512.svg`).
- Replaced the 9 emoji `<h2>` headers in `commands.html` (🔑💬🎭🎲⚔️📊🛡️❓) with plain-text equivalents.
- Dashboard pages now use the brand SVG icon in the sidebar logo and status indicator dots instead of emoji.

## Known gaps, tracked rather than hidden:

- `/profile_cmd` and `/profile_create` are named that way in code; they should become `/profile use`, `/profile list` and `/profile create` before launch.
- Bifrost on Android/Termux is unverified — use direct mode if it does not start.
- The Docker image has no `git` and ships without `.git`, so `startup-update.sh` skips its update check and just starts the bot. Rebuilding the image is how a Docker deployment gets new code; the script remains for hosts where git is present.
- Hosting/domain for og:image absolutization, `#welcome`/#`faq` lines, legal second-person review remain with the user.
