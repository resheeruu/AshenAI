# Provider logo source

The provider PNGs in this directory are derived from **[LobeHub Icons](https://lobehub.com/icons)**, source repository [`lobehub/lobe-icons`](https://github.com/lobehub/lobe-icons).

- Source page: `https://lobehub.com/icons`
- Bundled output: transparent **256×256 PNG**, square-padded and centered; source artwork is scaled to fit 82% of the canvas.
- Monochrome icons use LobeHub’s dark-background variants; other providers use color variants where available.
- Current icons: OpenAI, Anthropic, Groq, DeepSeek, OpenRouter, Mistral, Together, Cerebras, Gemini.
- Discord cache version: `v4-lobehub-recreate` (`_EMOJI_ASSET_VERSION` in `bot/commands.py`).
- These are provider icons only; the AshenAI application logo is separate.

When `_EMOJI_ASSET_VERSION` changes, `_sync_provider_emojis` re-creates existing Discord application emojis because Discord’s Modify Application Emoji API can rename but cannot replace image data. It reuses cached emoji IDs when the version is current.

LobeHub’s repository is licensed under MIT; see `LICENSE-lobehub.txt`. Brand names and artwork remain the property of their respective owners.
