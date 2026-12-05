# AshenAI

A free Discord AI bot where **every user brings their own API key**. One bot, many providers (OpenAI, Anthropic, Google, Groq, DeepSeek, Mistral and more) — each user pays their own AI provider directly. You never pay for anyone else's usage.

**Stack:** Python (discord.py) + SQLite + optional [Bifrost](https://docs.getbifrost.ai) gateway · Runs on Termux, Docker or any VPS.

## What it does

- **`/setup`** — private key window: pick a provider, paste your key and model. The key is tested before it is saved, then stored encrypted (AES-256-GCM).
- **`/chat`, `/ask`, @mention, reply, DMs** — streaming replies that grow live, remembered per channel, split cleanly across messages (code blocks stay intact).
- **Buttons** — Regenerate, Shorter, Continue, Delete under every answer.
- **`/compare`** — ask two models the same question side by side.
- **Characters** — `/character create` then `/character say`; replies appear through a webhook under the character's name and avatar.
- **`/provider` `/model` `/personality` `/reset`** — four personality presets plus your own custom prompt.
- **`/usage` `/insights` `/ownerstats`** — daily limits, per-model stats, streaks and tips (counts only, never message text).
- **Privacy controls** — `/revoke`, `/deletedata`, per-server channel restriction (`/allowhere`), and `/keyguard` that removes messages that look like pasted API keys.
- **Right-click actions** — Summarize / Translate any message (only you see the answer).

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

| | Bifrost mode | Direct mode |
|---|---|---|
| Setting | `BIFROST_URL=http://127.0.0.1:8080` | `BIFROST_URL=` (empty) |
| Providers | everything Bifrost supports | OpenAI-compatible + Claude built in |
| Processes | bot + Bifrost | bot only |

Try Bifrost first (Phase 1 in the guide). If it will not start on your device, leave `BIFROST_URL` empty — the bot code is identical either way.

## Folder layout

```
ashenai/
├── main.py                 entry point
├── requirements.txt
├── .env.example            copy to .env and fill in
├── run.sh                  auto-restart loop for Termux
├── Dockerfile
├── bifrost/config.json     enables direct keys
├── bot/
│   ├── chat.py             answer flow, streaming, buttons
│   └── commands.py         every slash command, menus, @mention
├── core/
│   ├── config.py           reads .env
│   ├── vault.py            key encryption (AES-256-GCM)
│   ├── db.py               SQLite
│   ├── history.py          conversation memory
│   ├── limits.py           daily caps
│   ├── personalities.py    system prompts
│   ├── gateway.py          talks to Bifrost or providers
│   ├── sse.py              parses streamed replies
│   ├── splitter.py         code-block-safe message splitting
│   ├── insights.py         usage insights (counts only)
│   ├── charts.py           tiny SVG charts
│   └── keyguard.py         spots pasted API keys
├── scripts/                gen_master_key.py, backup.py
├── tests/test_core.py      automated tests
└── data/                   ashen.db appears here (never committed)
```

## Tests

```bash
python -m unittest discover -s tests -v
```

39 tests, no Discord and no internet required: encryption round-trips, wrong-user decryption blocked, tampering detected, stream parsers (OpenAI and Anthropic styles), code-block-safe splitting, key-shaped text detection, SVG charts, usage insights, per-user history isolation, daily limits, ciphertext-only database, and the streaming-to-Discord splitter wiring.

## Security rules (read this)

- **`.env` is gitignored — never commit it.** It holds your bot token and `MASTER_KEY`.
- `MASTER_KEY` encrypts every user's API key. Lose it and all saved keys are unreadable; leak it together with the database and every key is exposed. Back it up in a password manager, separately from database backups.
- The database stores only ciphertext for keys. Keys are decrypted in memory for one request, then dropped.
- Daily caps (50 requests / 100,000 tokens per user per day, configurable) protect users from surprise provider bills.
- The bot never pays for AI usage: every request runs on the asking user's own key.

## Status

Release 0.1 — all automated tests pass. The live Discord/Bifrost/provider connection is Phase 1/2 of the build guide and needs a real bot token and API keys.
