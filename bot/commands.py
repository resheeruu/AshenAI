"""All slash commands, context-menu actions and the @mention listener."""

import asyncio
import base64
import io
import json
import logging
import time
from pathlib import Path
from typing import Optional

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

from bot import chat
from core import (
    config,
    db,
    emoji_upload,
    gateway,
    history,
    icons,
    insights,
    keyguard,
    limits,
    models,
    personalities,
    provider_branding,
    starter,
    vault,
)

log = logging.getLogger("ashen.commands")
EMBER = 0xE8590C

PROVIDER_CHOICES = [app_commands.Choice(name=p, value=p) for p in gateway.PROVIDERS]


_PROVIDER_FALLBACK_EMOJI = provider_branding.PROVIDER_FALLBACK_EMOJI


_RUNTIME_EMOJI_FILE = Path("provider_emojis.json")
_EMOJI_ASSET_VERSION = "v4-lobehub-recreate"


def _load_runtime_provider_emojis() -> dict[str, str]:
    """Emoji IDs created at runtime by _sync_provider_emojis (if any)."""
    return provider_branding.load_runtime_emojis(_RUNTIME_EMOJI_FILE)


def _provider_emoji(provider: str):
    """Custom Discord emoji for a provider when configured, else a visible icon.

    Set `emoji_id` in core/provider_branding.py once a provider logo has been
    uploaded as a Discord application/server emoji; that custom emoji then
    replaces the fallback icon automatically.
    """
    emoji_id = provider_branding.get_provider_info(provider).get("emoji_id")
    if not emoji_id:
        emoji_id = _load_runtime_provider_emojis().get(provider)
    if emoji_id:
        try:
            numeric_id = int(emoji_id)
            if numeric_id <= 0:
                raise ValueError
            return discord.PartialEmoji(name=provider, id=numeric_id)
        except (TypeError, ValueError, OverflowError):
            log.warning("invalid cached provider emoji id provider=%s", provider)
    return _PROVIDER_FALLBACK_EMOJI.get(provider)


def _failure_hint(status: int | None, provider: str | None) -> str:
    """Concise next step for the most common recent failure status."""
    who = provider_branding.provider_label(provider) if provider else "The provider"
    if status == 503:
        return f"{who} is overloaded (503). Try `/model` for a free model or wait a moment."
    if status == 429:
        return f"{who} rate limit/quota (429). Switch to a free model with `/model`."
    if status == 402:
        return f"{who} has no credit (402). Switch to a free model with `/model`."
    if status in (401, 403):
        return "Your API key was rejected. Run `/setup` to reconnect it."
    if status == 404:
        return "That model was not found. Pick another with `/model`."
    if status in (502, 504):
        return f"The {who} gateway is unavailable ({status}). Try again shortly."
    return "Check your key with `/setup` and your model with `/model`."


PERSONA_CHOICES = [
    app_commands.Choice(name=k, value=k) for k in personalities.PRESETS
] + [app_commands.Choice(name="custom", value="custom")]
RETENTION_CHOICES = [
    app_commands.Choice(name="7 days", value=7),
    app_commands.Choice(name="30 days", value=30),
    app_commands.Choice(name="90 days", value=90),
    app_commands.Choice(name="forever", value=0),
]


def scope_for(channel_id: int) -> str:
    return f"ch:{channel_id}"


# ---------------- /setup ----------------


class SetupModal(discord.ui.Modal):
    def __init__(self, bot, provider: str, model: str | None = None):
        """__init__ command."""
        super().__init__(title=f"AshenAI setup: {provider}"[:45])
        self.bot, self.provider = bot, provider
        self.api_key = discord.ui.TextInput(
            label="API key",
            placeholder="Paste your key (only you can see this window)",
            min_length=8,
            max_length=300,
        )
        self.model = discord.ui.TextInput(
            label="Model name",
            default=model or models.default_free_model(provider) or "",
            placeholder="Exactly as written in your provider's docs",
            min_length=1,
            max_length=100,
        )
        self.add_item(self.api_key)
        self.add_item(self.model)

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        uid, provider = interaction.user.id, self.provider
        key, model = self.api_key.value.strip(), self.model.value.strip()
        test = [{"role": "user", "content": "Reply with the single word OK."}]
        try:
            _, usage = await gateway.complete(
                self.bot.http_session, provider, model, key, test
            )
        except gateway.GatewayError as e:
            await interaction.followup.send(
                icons.custom("x_circle", "❌")
                + f" Test failed, nothing was saved.\n{e.user_message}",
                ephemeral=True,
            )
            return
        ct, nonce = vault.encrypt(key, uid, provider)
        now = int(time.time())
        await db.execute(
            "INSERT INTO users(user_id, provider, model, created_at) VALUES(?,?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET provider=excluded.provider, model=excluded.model",
            (uid, provider, model, now),
        )
        await db.execute(
            "INSERT INTO user_keys(user_id, provider, ciphertext, nonce, key_version, created_at) "
            "VALUES(?,?,?,?,?,?) ON CONFLICT(user_id, provider) DO UPDATE SET "
            "ciphertext=excluded.ciphertext, nonce=excluded.nonce, "
            "key_version=excluded.key_version, created_at=excluded.created_at",
            (uid, provider, ct, nonce, vault.KEY_VERSION, now),
        )
        await chat.record_usage(uid, provider, model, usage, "success")
        await insights.record_event(uid, "setup_completed")
        await interaction.followup.send(
            icons.custom("check_circle", "✅")
            + f" Key tested and saved (encrypted). You're set to **{provider_branding.provider_label(provider)} / {model}**.\n"
            "The test used a few tokens on your provider account. Try `/chat` now.",
            ephemeral=True,
        )

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        log.error("setup modal failed: %s", type(error).__name__)
        msg = "Something went wrong. Nothing was saved."
        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)


class SetupModelSelectView(discord.ui.View):
    """Model dropdown shown during /setup before the API-key modal.

    Discord modals cannot contain dropdowns or autocomplete, so /setup first
    asks the user to pick from this list; the key modal then opens with the
    chosen model prefilled (and still editable for custom model names).
    """

    def __init__(
        self,
        bot,
        provider: str,
        owner_id: int,
        selected_model: str | None = None,
    ):
        super().__init__(timeout=180)
        self.bot = bot
        self.provider = provider
        self.owner_id = owner_id
        self.selected_model = selected_model or models.default_free_model(provider)
        self.select = discord.ui.Select(
            placeholder="Choose a model",
            options=self.model_options(provider, self.selected_model),
        )
        self.select.callback = self.on_select
        self.add_item(self.select)

    @staticmethod
    def model_options(
        provider: str, selected_model: str | None = None
    ) -> list[discord.SelectOption]:
        ordered: list[str] = []
        for model in models.free_models(provider) + models.catalog(provider):
            if model not in ordered:
                ordered.append(model)
        default = selected_model or models.default_free_model(provider)
        return [
            discord.SelectOption(
                label=model[:100],
                value=model[:100],
                description="Free" if models.is_free_model(provider, model) else None,
                default=model == default,
            )
            for model in ordered[:25]
        ]

    async def on_select(self, interaction: discord.Interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                "Please use your own `/setup` menu.", ephemeral=True
            )
            return
        selected = self.select.values[0] if self.select.values else self.selected_model
        await interaction.response.send_modal(
            SetupModal(self.bot, self.provider, model=selected)
        )


class ProviderPicker(discord.ui.View):
    def __init__(self, bot):
        """__init__ command."""
        super().__init__(timeout=180)
        self.bot = bot
        self.select = discord.ui.Select(
            placeholder="Choose your AI provider",
            options=[
                discord.SelectOption(label=p, value=p, emoji=_provider_emoji(p))
                for p in gateway.PROVIDERS
            ],
        )
        self.select.callback = self.on_select
        self.add_item(self.select)

    async def on_error(
        self, interaction: discord.Interaction, error: Exception, item
    ) -> None:
        log.exception("provider picker failed error=%s", type(error).__name__)
        message = "Something went wrong. Try `/setup` again in a moment."
        try:
            if interaction.response.is_done():
                await interaction.followup.send(message, ephemeral=True)
            else:
                await interaction.response.send_message(message, ephemeral=True)
        except discord.HTTPException:
            log.exception("provider picker error reply failed")

    async def on_select(self, interaction: discord.Interaction):
        provider = self.select.values[0]
        if provider == "openrouter":
            # OpenRouter can be connected with a pasted API key or through the
            # OAuth gateway, so ask which one rather than opening the key modal.
            # OAuth state lives in `meta` and decides whether Disconnect shows.
            await interaction.response.defer(ephemeral=True)
            row = await db.fetchone(
                "SELECT 1 FROM meta WHERE key=?",
                (f"openrouter_oauth:{interaction.user.id}",),
            )
            await interaction.followup.send(
                "How do you want to connect "
                f"**{provider_branding.provider_label('openrouter')}**?",
                view=OpenRouterPicker(self.bot, connected=bool(row)),
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            f"Choose a model for **{provider_branding.provider_label(provider)}**. "
            "You can edit it in the next window if needed.",
            view=SetupModelSelectView(self.bot, provider, interaction.user.id),
            ephemeral=True,
        )


# ---------------- /setup: OpenRouter connection options ----------------


class OpenRouterPicker(discord.ui.View):
    """Second step of /setup once OpenRouter is picked.

    OpenRouter is the one provider that can be connected two ways: by pasting
    an API key, or by letting the OAuth gateway obtain one for the user. The
    disconnect action only appears once OAuth state exists, so a first-time
    user sees exactly two choices.
    """

    def __init__(self, bot, connected: bool):
        super().__init__(timeout=180)
        self.bot = bot

        paste = discord.ui.Button(
            label="Paste API key",
            style=discord.ButtonStyle.primary,
            emoji=icons.emoji("key", "🔑"),
        )
        paste.callback = self.on_paste_key
        self.add_item(paste)

        oauth = discord.ui.Button(
            label="Connect with OAuth",
            style=discord.ButtonStyle.success,
            emoji=icons.emoji("link", "🔗"),
        )
        oauth.callback = self.on_oauth
        self.add_item(oauth)

        if connected:
            disconnect = discord.ui.Button(
                label="Disconnect OAuth",
                style=discord.ButtonStyle.danger,
                emoji=icons.emoji("trash", "🗑️"),
            )
            disconnect.callback = self.on_disconnect
            self.add_item(disconnect)

    async def on_paste_key(self, interaction: discord.Interaction):
        await interaction.response.send_message(
            "Choose a model for "
            f"**{provider_branding.provider_label('openrouter')}**. "
            "You can edit it in the next window if needed.",
            view=SetupModelSelectView(self.bot, "openrouter", interaction.user.id),
            ephemeral=True,
        )

    async def on_oauth(self, interaction: discord.Interaction):
        """Ask the gateway for a signed ticket, then hand the user its auth link.

        The gateway issues the ticket and the PKCE pair; the bot only relays
        them. It never builds the authorization URL itself, so the OAuth state
        that reaches OpenRouter is always a gateway-signed ticket rather than a
        raw Discord user ID.
        """
        await interaction.response.defer(ephemeral=True, thinking=True)

        gateway_url = (config.OPENROUTER_OAUTH_GATEWAY_URL or "").rstrip("/")
        if not gateway_url:
            await interaction.followup.send(
                icons.custom_prefix("x_circle", "❌")
                + "The OAuth gateway isn't configured yet, so OAuth is unavailable.\n"
                "Set `OPENROUTER_OAUTH_GATEWAY_URL` and redeploy the worker, or "
                "choose **Paste API key** instead.",
                ephemeral=True,
            )
            return

        uid = interaction.user.id
        try:
            async with self.bot.http_session.get(
                f"{gateway_url}/oauth/start",
                params={"userId": str(uid)},
                headers=chat.gateway_headers(),
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                if resp.status != 200:
                    body = (await resp.text())[:300]
                    raise RuntimeError(f"gateway returned {resp.status}: {body}")
                data = await resp.json()
        except Exception as exc:  # noqa: BLE001 - any failure is user-facing here
            # Include the gateway status/body so a failing Worker is diagnosable
            # from the console (it contains no secrets).
            log.warning("oauth start failed for user %s: %s", uid, exc)
            await interaction.followup.send(
                icons.custom_prefix("x_circle", "❌")
                + "Couldn't reach the OAuth gateway. Try again in a moment, or "
                "choose **Paste API key**.",
                ephemeral=True,
            )
            return

        auth_url = data.get("authUrl")
        if not auth_url or not str(auth_url).startswith("https://"):
            await interaction.followup.send(
                icons.custom_prefix("x_circle", "❌")
                + "The gateway didn't return a usable authorization link. "
                "Choose **Paste API key** instead.",
                ephemeral=True,
            )
            return

        # Mark OAuth connected and auto-select OpenRouter free mode so the
        # user's own key is actually used on the next /ask or /chat.
        await chat.mark_oauth_connected(uid)

        embed = discord.Embed(
            title="Connect your OpenRouter account",
            description=(
                "1. Click **Sign in with OpenRouter**\n"
                "2. Authorize AshenAI on the OpenRouter site\n"
                "3. You'll be sent back to the gateway automatically\n\n"
                "Your key is stored encrypted and is never shown in chat."
            ),
            color=EMBER,
        )
        view = discord.ui.View(timeout=300)
        view.add_item(
            discord.ui.Button(
                label="Sign in with OpenRouter",
                style=discord.ButtonStyle.url,
                url=auth_url,
            )
        )
        await interaction.followup.send(embed=embed, view=view, ephemeral=True)

    async def on_disconnect(self, interaction: discord.Interaction):
        """Clear this user's local OAuth state (the key itself lives in the gateway)."""
        uid = interaction.user.id
        # Scoped to this user. The old /disconnect-openrouter used a bare
        # LIKE 'openrouter_pkce_%', which wiped every user's state at once.
        cleared = await db.execute(
            "DELETE FROM meta WHERE key=?", (f"openrouter_oauth:{uid}",)
        )
        for legacy in (
            f"openrouter_pkce_verifier:{uid}",
            f"openrouter_pkce_challenge:{uid}",
            f"openrouter_auth:{uid}",
        ):
            await db.execute("DELETE FROM meta WHERE key=?", (legacy,))

        if cleared:
            msg = (
                icons.custom_prefix("lock", "🔓")
                + "OpenRouter OAuth disconnected. Your saved key, if any, is "
                "untouched "
                + icons.custom("bullet", "—")
                + " remove it with `/revoke`."
            )
        else:
            msg = "You don't have an OpenRouter OAuth connection to disconnect."
        await interaction.response.send_message(msg, ephemeral=True)


# ---------------- /feedback ----------------


class StarterView(discord.ui.View):
    """Consent / fallback buttons for the disabled-by-default starter route."""

    def __init__(self, bot):
        super().__init__(timeout=180)
        self.bot = bot

    @discord.ui.button(
        label="Continue with starter",
        style=discord.ButtonStyle.primary,
        emoji=icons.emoji("check_circle", "✅"),
    )
    async def consent(self, interaction: discord.Interaction, _button):
        await starter.set_consent(interaction.user.id)
        await interaction.response.send_message(
            "Starter enabled for you. You can now use `/chat` with the daily allowance.",
            ephemeral=True,
        )

    @discord.ui.button(
        label="Use my own key",
        style=discord.ButtonStyle.secondary,
        emoji=icons.emoji("key", "🔑"),
    )
    async def own_key(self, interaction: discord.Interaction, _button):
        await interaction.response.send_message(
            "Choose a model for "
            f"**{provider_branding.provider_label('openrouter')}**. "
            "You can edit it in the next window if needed.",
            view=SetupModelSelectView(self.bot, "openrouter", interaction.user.id),
            ephemeral=True,
        )


class FeedbackModal(discord.ui.Modal):
    def __init__(self):
        """__init__ command."""
        super().__init__(title="Feedback (never paste API keys)")
        self.text = discord.ui.TextInput(
            label="Suggestion or bug report",
            style=discord.TextStyle.paragraph,
            placeholder="What worked, what broke, what you wish it did"
            + icons.custom("dots", "…"),
            min_length=3,
            max_length=1000,
        )
        self.add_item(self.text)

    async def on_submit(self, interaction: discord.Interaction):
        uid = interaction.user.id
        today = await db.fetchone(
            "SELECT COUNT(*) AS n FROM feedback WHERE user_id=? AND created_at>=?",
            (uid, limits.day_start()),
        )
        if today["n"] >= 5:
            await interaction.response.send_message(
                "You've sent 5 feedback messages today. Thanks! More tomorrow.",
                ephemeral=True,
            )
            return
        text = self.text.value.strip()
        await db.execute(
            "INSERT INTO feedback(user_id, text, created_at) VALUES(?,?,?)",
            (uid, text, int(time.time())),
        )
        await insights.record_event(uid, "feedback_given")
        if config.OWNER_ID:
            try:
                owner = interaction.client.get_user(config.OWNER_ID)
                if owner:
                    await owner.send(
                        icons.custom("chat", "💬")
                        + f" Feedback from {interaction.user} (`{uid}`):\n{text[:800]}"
                    )
            except discord.HTTPException:
                pass  # owner has DMs closed; the row is saved either way
        await interaction.response.send_message(
            icons.custom_prefix("check_circle", "✅")
            + "Thank you! Saved and sent to the bot owner.",
            ephemeral=True,
        )

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        log.error("feedback modal failed: %s", type(error).__name__)
        msg = "Something went wrong and nothing was saved."
        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)


# ---------------- the cog ----------------


class AshenCog(commands.Cog):
    def __init__(self, bot):
        """__init__ command."""
        self.bot = bot

    async def cog_load(self):
        self.ctx_summary = app_commands.ContextMenu(
            name="Summarize with AshenAI", callback=self.summarize_ctx
        )
        self.ctx_translate = app_commands.ContextMenu(
            name="Translate to English", callback=self.translate_ctx
        )
        self.bot.tree.add_command(self.ctx_summary)
        self.bot.tree.add_command(self.ctx_translate)
        asyncio.create_task(self._sync_emoji_assets())

    async def _sync_emoji_assets(self) -> None:
        """Provider logos first, then the one-shot ai_* upload when no map exists."""
        await self._sync_provider_emojis()
        await self._sync_app_emojis()

    async def _sync_app_emojis(self) -> None:
        """Upload the bundled ai_* emoji and activate the map immediately.

        Runs only when `data/emoji_map.json` is missing, so it happens once per
        deployment; existing application emoji are reused. Failures log status
        codes or exception types only and leave the Unicode fallbacks in place.
        """
        try:
            await self.bot.wait_until_ready()
            session = getattr(self.bot, "http_session", None)
            app_id = getattr(self.bot, "application_id", None)
            if session is None or not app_id or not config.DISCORD_TOKEN:
                return
            await emoji_upload.sync(
                session=session,
                app_id=str(app_id),
                token=config.DISCORD_TOKEN,
            )
        except Exception as exc:  # noqa: BLE001 - cosmetic sync must not crash bot
            log.warning("app emoji sync failed: %s", type(exc).__name__)

    async def _sync_provider_emojis(self) -> None:
        """Create or refresh provider-logo application emojis from bundled PNGs.

        Runs in the background after login. When `_EMOJI_ASSET_VERSION` changes,
        existing application emojis are re-created because Discord's Modify
        Application Emoji endpoint can rename an emoji but cannot replace its
        image. Their new IDs are stored in provider_emojis.json. Current caches
        are reused. Any failure leaves the fallback icons in place and is logged
        only by exception type/status.
        """
        try:
            await self.bot.wait_until_ready()
            app_id = getattr(self.bot, "application_id", None)
            token = config.DISCORD_TOKEN
            session = getattr(self.bot, "http_session", None)
            if not app_id or not token or session is None:
                return
            headers = {"Authorization": f"Bot {token}"}
            base = f"https://discord.com/api/v10/applications/{app_id}/emojis"
            ids: dict[str, str] = dict(_load_runtime_provider_emojis())
            if ids.get("_version") == _EMOJI_ASSET_VERSION and all(
                provider in ids for provider in gateway.PROVIDERS
            ):
                return
            async with session.get(base, headers=headers) as resp:
                if resp.status != 200:
                    log.warning("provider emoji list failed status=%s", resp.status)
                    return
                payload = await resp.json()
                emoji_items = (
                    payload.get("items", []) if isinstance(payload, dict) else payload
                )
                if isinstance(emoji_items, list):
                    for emoji in emoji_items:
                        if (
                            isinstance(emoji, dict)
                            and emoji.get("name")
                            and emoji.get("id")
                        ):
                            ids[str(emoji["name"])] = str(emoji["id"])
            assets = Path(__file__).parent / "assets" / "provider_logos"
            all_updated = True
            for provider in gateway.PROVIDERS:
                path = assets / f"{provider}.png"
                if not path.exists():
                    all_updated = False
                    continue
                image = (
                    "data:image/png;base64,"
                    + base64.b64encode(path.read_bytes()).decode()
                )
                existing_id = ids.get(provider)
                if existing_id:
                    async with session.delete(
                        f"{base}/{existing_id}", headers=headers
                    ) as resp:
                        if resp.status not in (200, 204, 404):
                            all_updated = False
                            log.warning(
                                "provider emoji update failed provider=%s status=%s",
                                provider,
                                resp.status,
                            )
                            continue
                    ids.pop(provider, None)
                async with session.post(
                    base,
                    json={"name": provider, "image": image},
                    headers=headers,
                ) as resp:
                    if resp.status in (200, 201):
                        created = await resp.json()
                        if created.get("id"):
                            ids[provider] = str(created["id"])
                        else:
                            all_updated = False
                    else:
                        all_updated = False
                        log.warning(
                            "provider emoji create failed provider=%s status=%s",
                            provider,
                            resp.status,
                        )
            if all_updated and all(provider in ids for provider in gateway.PROVIDERS):
                ids["_version"] = _EMOJI_ASSET_VERSION
            else:
                ids.pop("_version", None)
            if ids:
                _RUNTIME_EMOJI_FILE.write_text(
                    json.dumps(ids, indent=2, sort_keys=True)
                )
        except Exception as exc:  # noqa: BLE001 - cosmetic sync must not crash bot
            log.warning("provider emoji sync failed: %s", type(exc).__name__)

    async def cog_unload(self):
        self.bot.tree.remove_command(
            "Summarize with AshenAI", type=discord.AppCommandType.message
        )
        self.bot.tree.remove_command(
            "Translate to English", type=discord.AppCommandType.message
        )

    async def allowed_here(self, interaction: discord.Interaction) -> bool:
        ch = interaction.channel
        cid = ch.parent_id if isinstance(ch, discord.Thread) else interaction.channel_id
        if await chat.channel_allowed(interaction.guild_id, cid):
            return True
        await interaction.response.send_message(
            "I'm restricted to a different channel on this server.", ephemeral=True
        )
        return False

    # ----- setup & account -----

    @app_commands.command(
        name="setup", description="Choose a provider, add your API key and pick a model"
    )
    async def setup_cmd(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            await insights.record_event(interaction.user.id, "setup_started")
        except Exception as exc:  # noqa: BLE001 - analytics must not block setup
            log.warning("setup event record failed: %s", type(exc).__name__)
        await interaction.followup.send(
            "Pick your provider. Your key is typed in a private window, tested, then stored encrypted.",
            view=ProviderPicker(self.bot),
            ephemeral=True,
        )

    @app_commands.command(
        name="provider", description="Switch to a provider you already added a key for"
    )
    @app_commands.choices(name=PROVIDER_CHOICES)
    async def provider_cmd(
        self, interaction: discord.Interaction, name: app_commands.Choice[str]
    ):
        await interaction.response.defer(ephemeral=True)
        uid = interaction.user.id
        chosen = name.value
        free_default = models.default_free_model(chosen)
        has_key = await db.fetchone(
            "SELECT 1 FROM user_keys WHERE user_id=? AND provider=?", (uid, chosen)
        )

        oauth_key = None
        oauth_error: str | None = None
        if not has_key and chosen == "openrouter":
            # OAuth credentials live in the gateway, not in local user_keys.
            try:
                oauth_key = await chat.load_oauth_key(uid)
            except chat.UserError as exc:
                oauth_error = str(exc)

        if has_key:
            effective_provider = chosen
            effective_model = free_default
            if free_default:
                extra = (
                    f"Free model set to **{free_default}**. "
                    "You can change it anytime with `/model`."
                )
            else:
                extra = "Now set a model with `/model`."
        elif chosen == "openrouter":
            effective_provider = "openrouter"
            effective_model = free_default or "openrouter/free"
            if oauth_error:
                extra = f"OAuth gateway check failed: {oauth_error}"
            elif oauth_key:
                extra = (
                    "Your connected OAuth key is ready. "
                    "Model set to **openrouter/free**."
                )
            else:
                extra = "You have no key for it yet: run `/setup`."
        elif free_default:
            effective_provider = chosen
            effective_model = free_default
            extra = (
                "You have no key for it yet: run `/setup`. "
                f"Free model default: **{free_default}**."
            )
        else:
            effective_provider = "openrouter"
            effective_model = "openrouter/free"
            extra = (
                "No free model is available on "
                f"**{provider_branding.provider_label(chosen)}**, so "
                "**openrouter/free** is your default. Run `/setup` to add a key "
                "for that provider or connect OpenRouter OAuth."
            )

        await db.execute(
            "INSERT INTO users(user_id, provider, model, created_at) VALUES(?,?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET provider=excluded.provider, model=excluded.model",
            (uid, effective_provider, effective_model, int(time.time())),
        )
        await interaction.followup.send(
            f"Provider set to **{provider_branding.provider_label(effective_provider)}**. {extra}",
            ephemeral=True,
        )

    @app_commands.command(name="model", description="View or set your current model")
    @app_commands.describe(
        name="Optional: model name exactly as in your provider's docs"
    )
    async def model_cmd(
        self,
        interaction: discord.Interaction,
        name: Optional[app_commands.Range[str, 1, 100]] = None,
    ):
        # Acknowledge first: Discord's initial-response deadline is ~3s, and a
        # DB/network lookup before responding can show up as
        # "application did not respond".
        await interaction.response.defer(ephemeral=True)
        try:
            if name is None:
                provider, model = await gateway.resolve_provider(interaction.user.id)
                if provider != "openrouter":
                    oauth_key = await chat.maybe_migrate_existing_oauth(
                        interaction.user.id
                    )
                    if oauth_key:
                        provider, model = "openrouter", "openrouter/free"
                await interaction.followup.send(
                    f"Current provider: {provider_branding.provider_label(provider)}\nCurrent model: {model}",
                    ephemeral=True,
                )
                return

            clean = name.strip()
            if not clean:
                await interaction.followup.send(
                    "Give me a model name, or run `/model` with no argument to view yours.",
                    ephemeral=True,
                )
                return

            row = await db.fetchone(
                "SELECT provider FROM users WHERE user_id=?",
                (interaction.user.id,),
            )
            provider = row["provider"] if row and row["provider"] else None
            note = ""
            if (
                provider == "openrouter"
                and config.OPENROUTER_FREE_ONLY
                and not models.is_free_model(provider, clean)
            ):
                clean = models.default_free_model(provider) or "openrouter/free"
                note = " Free-only mode is on, so I set the free model instead."

            await db.execute(
                "INSERT INTO users(user_id, model, created_at) VALUES(?,?,?) "
                "ON CONFLICT(user_id) DO UPDATE SET model=excluded.model",
                (interaction.user.id, clean, int(time.time())),
            )
            await interaction.followup.send(
                f"Model set to **{clean}** on {provider_branding.provider_label(provider) if provider else 'your provider'}.{note}",
                ephemeral=True,
            )
        except Exception as exc:  # noqa: BLE001 - user-facing lookup failure
            log.warning(
                "model lookup/update failed for user %s: %s",
                interaction.user.id,
                type(exc).__name__,
            )
            await interaction.followup.send(
                "Couldn't load or update your current model selection. Try again in a moment.",
                ephemeral=True,
            )

    @model_cmd.autocomplete("name")
    async def model_autocomplete(self, interaction: discord.Interaction, current: str):
        """Real model names for your current provider; favorites first (guide A4)."""
        uid = interaction.user.id
        row = await db.fetchone("SELECT provider FROM users WHERE user_id=?", (uid,))
        provider = row["provider"] if row and row["provider"] else None
        if not provider:
            # Informational only: chat still requires /setup before anything works.
            return [
                app_commands.Choice(
                    name="Run /setup first to pick a provider",
                    value=(current or "gpt-4o-mini")[:100],
                )
            ]
        favs = await models.favorites(uid, provider)
        names = models.search(provider, current, favs)
        # An empty list lets the user type any name -- new models appear before
        # the catalog does, and typed names are always accepted by /model.
        return [app_commands.Choice(name=n[:100], value=n[:100]) for n in names[:25]]

    @app_commands.command(name="revoke", description="Delete a saved API key")
    @app_commands.choices(provider=PROVIDER_CHOICES)
    async def revoke_cmd(
        self, interaction: discord.Interaction, provider: app_commands.Choice[str]
    ):
        n = await db.execute(
            "DELETE FROM user_keys WHERE user_id=? AND provider=?",
            (interaction.user.id, provider.value),
        )
        label = provider_branding.provider_label(provider.value)
        msg = (
            icons.custom("trash", "🗑️") + f" Your **{label}** key was deleted."
            if n
            else f"You had no **{label}** key saved."
        )
        await interaction.response.send_message(msg, ephemeral=True)

    @app_commands.command(
        name="deletedata",
        description="Delete ALL your keys, history, usage and characters",
    )
    @app_commands.describe(confirm="Type DELETE (capitals) to confirm")
    async def deletedata_cmd(self, interaction: discord.Interaction, confirm: str):
        if confirm.strip() != "DELETE":
            await interaction.response.send_message(
                "Nothing deleted. Type DELETE exactly to confirm.", ephemeral=True
            )
            return
        uid = interaction.user.id
        for sql in (
            "DELETE FROM user_keys WHERE user_id=?",
            "DELETE FROM messages WHERE user_id=?",
            "DELETE FROM usage WHERE user_id=?",
            "DELETE FROM characters WHERE owner_id=?",
            "DELETE FROM events WHERE user_id=?",
            "DELETE FROM ratings WHERE user_id=?",
            "DELETE FROM feedback WHERE user_id=?",
            "DELETE FROM favorite_models WHERE user_id=?",
            "DELETE FROM answer_meta WHERE user_id=?",
            "DELETE FROM users WHERE user_id=?",
        ):
            await db.execute(sql, (uid,))
        await interaction.response.send_message(
            icons.custom_prefix("check_circle", "✅")
            + "Everything about you was deleted.",
            ephemeral=True,
        )

    @app_commands.command(
        name="personality", description="Change how the AI talks to you"
    )
    @app_commands.choices(preset=PERSONA_CHOICES)
    @app_commands.describe(
        preset="A style",
        custom_text="Only for 'custom': your own instructions (max 1000 chars)",
    )
    async def personality_cmd(
        self,
        interaction: discord.Interaction,
        preset: app_commands.Choice[str],
        custom_text: Optional[app_commands.Range[str, 1, 1000]] = None,
    ):
        if preset.value == "custom" and not custom_text:
            await interaction.response.send_message(
                "For 'custom' also fill in `custom_text`.", ephemeral=True
            )
            return
        await db.execute(
            "INSERT INTO users(user_id, personality, custom_prompt, personality_custom, created_at) "
            "VALUES(?,?,?,1,?) ON CONFLICT(user_id) DO UPDATE SET "
            "personality=excluded.personality, custom_prompt=excluded.custom_prompt, "
            "personality_custom=1",
            (interaction.user.id, preset.value, custom_text, int(time.time())),
        )
        await interaction.response.send_message(
            f"Personality set to **{preset.value}**. This overrides any server default personality.",
            ephemeral=True,
        )

    @app_commands.command(
        name="retention",
        description="How long to keep your chat history (auto-deleted daily)",
    )
    @app_commands.choices(days=RETENTION_CHOICES)
    async def retention_cmd(
        self, interaction: discord.Interaction, days: app_commands.Choice[int]
    ):
        uid = interaction.user.id
        await db.execute(
            "INSERT INTO users(user_id, retention_days, created_at) VALUES(?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET retention_days=excluded.retention_days",
            (uid, days.value, int(time.time())),
        )
        if days.value == 0:
            await interaction.response.send_message(
                icons.custom("doc", "🗄️")
                + " Your chat history is now kept forever (until you delete it with `/deletedata`).",
                ephemeral=True,
            )
            return
        removed = await history.purge_user(uid)
        await interaction.response.send_message(
            icons.custom("doc", "🗄️")
            + f" History kept for **{days.value} days**, older messages deleted automatically every day. "
            f"Removed {removed} old message(s) now.",
            ephemeral=True,
        )

    @app_commands.command(
        name="budget",
        description="Monthly token budget (an estimate) that stops runaway spending",
    )
    @app_commands.describe(
        tokens="Tokens per month, e.g. 500000. Leave empty to only show status.",
        clear="Remove your budget",
    )
    async def budget_cmd(
        self,
        interaction: discord.Interaction,
        tokens: Optional[app_commands.Range[int, 1, 1_000_000_000]] = None,
        clear: Optional[bool] = None,
    ):
        uid = interaction.user.id
        if clear:
            await db.execute(
                "INSERT INTO users(user_id, monthly_token_budget, created_at) VALUES(?,NULL,?) "
                "ON CONFLICT(user_id) DO UPDATE SET monthly_token_budget=NULL",
                (uid, int(time.time())),
            )
            await interaction.response.send_message(
                "Budget removed; only the daily caps apply.", ephemeral=True
            )
            return
        if tokens:
            await db.execute(
                "INSERT INTO users(user_id, monthly_token_budget, created_at) VALUES(?,?,?) "
                "ON CONFLICT(user_id) DO UPDATE SET monthly_token_budget=excluded.monthly_token_budget",
                (uid, int(tokens), int(time.time())),
            )
            await interaction.response.send_message(
                icons.custom("check_circle", "✅")
                + f" Monthly budget set to **{int(tokens):,} tokens** (estimate). I warn at 80% and stop at 100%. "
                "Real cost is on your provider's dashboard.",
                ephemeral=True,
            )
            return
        row = await db.fetchone(
            "SELECT monthly_token_budget FROM users WHERE user_id=?", (uid,)
        )
        budget = (
            int(row["monthly_token_budget"])
            if row and row["monthly_token_budget"]
            else 0
        )
        used = await limits.month_tokens(uid)
        if budget:
            await interaction.response.send_message(
                f"**Budget:** {used:,} of ~{budget:,} estimated tokens used this month. "
                "Use `/budget clear=True` to remove it.",
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                f"No monthly budget set. This month so far: **{used:,}** estimated tokens. "
                "Use `/budget tokens=500000` to set one.",
                ephemeral=True,
            )

    # ----- chatting -----

    @app_commands.command(name="ask", description="One-shot question (no memory)")
    async def ask_cmd(
        self,
        interaction: discord.Interaction,
        question: app_commands.Range[str, 1, 4000],
    ):
        if not await self.allowed_here(interaction):
            return
        await interaction.response.defer()
        await chat.answer(
            self.bot,
            interaction.user.id,
            "",
            chat.followup_sender(interaction),
            user_text=question,
            one_shot=True,
        )

    @app_commands.command(
        name="chat", description="Chat with memory (remembered per channel)"
    )
    async def chat_cmd(
        self,
        interaction: discord.Interaction,
        message: app_commands.Range[str, 1, 4000],
    ):
        if not await self.allowed_here(interaction):
            return
        await interaction.response.defer()
        send = chat.followup_sender(interaction)
        scope = scope_for(interaction.channel_id)
        thinking = None
        ch = interaction.channel
        # A1: in a normal channel with the switch on, continue the chat in a thread.
        if (
            interaction.guild_id
            and isinstance(ch, discord.TextChannel)
            and await self.auto_thread_on(interaction.guild_id)
        ):
            try:
                thinking = await interaction.followup.send(
                    icons.custom("dots", "💭")
                    + " Thinking"
                    + icons.custom("dots", "…"),
                    wait=True,
                )
                thread = await thinking.create_thread(
                    name=message[:50], auto_archive_duration=1440
                )
                scope = scope_for(thread.id)

                async def send(content, ephemeral=False, **kw):  # noqa: F811 - thread wrapper
                    return await thread.send(content)
            except discord.HTTPException:
                # Missing permissions or archived: fall back to the channel, never fail the request.
                log.info(
                    "auto-thread failed in guild %s; replying in channel",
                    interaction.guild_id,
                )
        await chat.answer(
            self.bot,
            interaction.user.id,
            scope,
            send,
            user_text=message,
            thinking=thinking,
        )

    async def auto_thread_on(self, guild_id: int) -> bool:
        row = await db.fetchone(
            "SELECT auto_thread FROM guild_settings WHERE guild_id=?", (guild_id,)
        )
        return bool(row and row["auto_thread"])

    @app_commands.command(
        name="autothread",
        description="Admins: open a thread for each /chat so channels stay tidy",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.choices(
        mode=[
            app_commands.Choice(name="on", value=1),
            app_commands.Choice(name="off", value=0),
        ]
    )
    async def autothread_cmd(
        self, interaction: discord.Interaction, mode: app_commands.Choice[int]
    ):
        if not interaction.user.guild_permissions.manage_guild:
            await interaction.response.send_message(
                "You need the Manage Server permission.", ephemeral=True
            )
            return
        await db.execute(
            "INSERT INTO guild_settings(guild_id, auto_thread) VALUES(?,?) "
            "ON CONFLICT(guild_id) DO UPDATE SET auto_thread=excluded.auto_thread",
            (interaction.guild_id, mode.value),
        )
        note = (
            icons.custom_prefix("check_circle", "✅")
            + "Each `/chat` in a normal channel now opens a thread named after your message. "
            "I need the Create Public Threads permission."
            if mode.value
            else "Threads are off; `/chat` answers directly in the channel."
        )
        await interaction.response.send_message(note, ephemeral=True)

    @app_commands.command(
        name="reset", description="Forget the conversation in this channel"
    )
    async def reset_cmd(self, interaction: discord.Interaction):
        await history.clear(interaction.user.id, scope_for(interaction.channel_id))
        await interaction.response.send_message(
            icons.custom("trash", "🧹") + " Conversation cleared for this channel.",
            ephemeral=True,
        )

    @app_commands.command(
        name="compare", description="Ask two models the same question"
    )
    @app_commands.choices(other_provider=PROVIDER_CHOICES)
    @app_commands.describe(
        other_model="Second model to compare against your current one",
        other_provider="Provider of the second model (default: your current provider)",
    )
    async def compare_cmd(
        self,
        interaction: discord.Interaction,
        question: app_commands.Range[str, 1, 2000],
        other_model: app_commands.Range[str, 1, 100],
        other_provider: Optional[app_commands.Choice[str]] = None,
    ):
        if not await self.allowed_here(interaction):
            return
        await interaction.response.defer()
        uid = interaction.user.id
        try:
            blocked = await limits.check(uid)
            if blocked:
                raise chat.UserError(blocked)
            a = await chat.load_setup(uid)
            prov_b = other_provider.value if other_provider else a["provider"]
            key_b = (
                a["key"]
                if prov_b == a["provider"]
                else await chat.load_key(uid, prov_b)
            )
        except chat.UserError as e:
            await interaction.followup.send(
                icons.custom("warn", "⚠️") + f" {e}", ephemeral=True
            )
            return
        msgs = [
            {"role": "system", "content": a["system"]},
            {"role": "user", "content": question},
        ]

        async def run(provider, model, key):
            try:
                async with self.bot.sem:
                    text, usage = await gateway.complete(
                        self.bot.http_session, provider, model, key, msgs
                    )
                await chat.record_usage(uid, provider, model, usage, "success")
                return text.strip() or "(empty reply)"
            except gateway.GatewayError as e:
                await chat.record_usage(
                    uid, provider, model, None, "failed", error_status=e.status
                )
                return icons.custom("x_circle", "❌") + f" {e.user_message}"

        ta, tb = await asyncio.gather(
            run(a["provider"], a["model"], a["key"]),
            run(prov_b, other_model.strip(), key_b),
        )
        embeds = [
            discord.Embed(
                title=f"{provider_branding.provider_label(a['provider'])} / {a['model']}"[
                    :250
                ],
                description=ta[:2800],
                color=EMBER,
            ),
            discord.Embed(
                title=f"{provider_branding.provider_label(prov_b)} / {other_model.strip()}"[
                    :250
                ],
                description=tb[:2800],
                color=0x495057,
            ),
        ]
        await interaction.followup.send(
            content=f"**Q:** {question[:300]}", embeds=embeds
        )

    @app_commands.command(name="usage", description="See your usage and daily limits")
    async def usage_cmd(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        uid = interaction.user.id
        n, t = await limits.today(uid)
        week = int(time.time()) - 7 * 86400
        rows = await db.fetchall(
            "SELECT provider, model, COUNT(*) AS n, SUM(input_tokens) AS i, SUM(output_tokens) AS o "
            "FROM usage WHERE user_id=? AND created_at>=? AND status='success' GROUP BY provider, model "
            "ORDER BY n DESC LIMIT 10",
            (uid, week),
        )
        rated = await db.fetchall(
            "SELECT provider, model, AVG(rating) AS avg, COUNT(*) AS n FROM ratings "
            "WHERE user_id=? GROUP BY provider, model ORDER BY avg DESC, n DESC LIMIT 5",
            (uid,),
        )
        lines = [
            f"**Today:** {n}/{config.DAILY_REQUEST_CAP} requests, {t:,}/{config.DAILY_TOKEN_CAP:,} tokens",
            "",
        ]
        if starter.enabled():
            st = await starter.status(uid)
            lines += [
                (
                    f"**Starter today:** {st['user_used']}/{st['user_limit']} used, "
                    f"{st['user_left']} left (shared {st['global_used']}/{st['global_limit']})"
                ),
                "",
            ]
        for r in rows:
            tok = (
                "n/a"
                if r["i"] is None and r["o"] is None
                else f"{(r['i'] or 0) + (r['o'] or 0):,}"
            )
            lines.append(
                f"{provider_branding.provider_label(str(r['provider']))} / {r['model']}: "
                f"{r['n']} requests, {tok} tokens (7 days)"
            )
        if not rows:
            lines.append("No successful requests in the last 7 days.")
        if rated:
            lines.append("")
            lines.append("**Your ratings** (private to you):")
            for r in rated:
                face = (
                    icons.custom("check", "👍")
                    if r["avg"] > 0
                    else icons.custom("x", "👎")
                )
                lines.append(
                    f"-# {face} {provider_branding.provider_label(str(r['provider']))} / {r['model']}: "
                    f"{r['avg']:+.1f} from {r['n']} rating(s)"
                )
        lines += [
            "",
            "-# Tokens are shown only when your provider reports them. Your real bill is on your provider's dashboard.",
        ]
        await interaction.followup.send("\n".join(lines), ephemeral=True)

    @app_commands.command(
        name="export",
        description="Get a Markdown file of your conversation in this channel",
    )
    async def export_cmd(self, interaction: discord.Interaction):
        uid = interaction.user.id
        scope = scope_for(interaction.channel_id)
        text = await history.export_markdown(uid, scope)
        if not text:
            await interaction.response.send_message(
                "Nothing to export yet in this channel. Start with `/chat`.",
                ephemeral=True,
            )
            return
        data = text.encode("utf-8")
        if len(data) > 7_500_000:  # stay well under Discord's upload cap
            text = text[:7_000_000] + "\n\n(truncated: too large for one file)"
            data = text.encode("utf-8")
        await interaction.response.send_message(
            icons.custom("doc", "📄") + " Your conversation, yours to keep:",
            file=discord.File(io.BytesIO(data), filename="ashenai-chat.md"),
            ephemeral=True,
        )

    # ----- server settings -----

    @app_commands.command(
        name="allowhere", description="Admins: only answer in this channel"
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    async def allowhere_cmd(self, interaction: discord.Interaction):
        if not interaction.user.guild_permissions.manage_guild:
            await interaction.response.send_message(
                "You need the Manage Server permission.", ephemeral=True
            )
            return
        await db.execute(
            "INSERT INTO guild_settings(guild_id, allowed_channel_id) VALUES(?,?) "
            "ON CONFLICT(guild_id) DO UPDATE SET allowed_channel_id=excluded.allowed_channel_id",
            (interaction.guild_id, interaction.channel_id),
        )
        await interaction.response.send_message(
            icons.custom("check_circle", "✅")
            + " I will only answer in this channel (and its threads).",
            ephemeral=True,
        )

    @app_commands.command(
        name="allowanywhere", description="Admins: answer in every channel again"
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    async def allowanywhere_cmd(self, interaction: discord.Interaction):
        if not interaction.user.guild_permissions.manage_guild:
            await interaction.response.send_message(
                "You need the Manage Server permission.", ephemeral=True
            )
            return
        await db.execute(
            "UPDATE guild_settings SET allowed_channel_id=NULL WHERE guild_id=?",
            (interaction.guild_id,),
        )
        await interaction.response.send_message(
            icons.custom("check_circle", "✅") + " Channel restriction removed.",
            ephemeral=True,
        )

    @app_commands.command(
        name="keyguard",
        description="Admins: remove messages that look like secret API keys",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.choices(
        mode=[
            app_commands.Choice(name="on", value=1),
            app_commands.Choice(name="off", value=0),
        ]
    )
    async def keyguard_cmd(
        self, interaction: discord.Interaction, mode: app_commands.Choice[int]
    ):
        if not interaction.user.guild_permissions.manage_guild:
            await interaction.response.send_message(
                "You need the Manage Server permission.", ephemeral=True
            )
            return
        await db.execute(
            "INSERT INTO guild_settings(guild_id, keyguard) VALUES(?,?) "
            "ON CONFLICT(guild_id) DO UPDATE SET keyguard=excluded.keyguard",
            (interaction.guild_id, mode.value),
        )
        note = (
            "I will delete messages that look like API keys or bot tokens (needs the Manage Messages "
            "permission) and warn the sender. I only pattern-check; nothing is stored."
            if mode.value
            else "Key guard is off."
        )
        await interaction.response.send_message(
            icons.custom("lock", "🔒") + f" {note}", ephemeral=True
        )

    # ----- insights -----

    @app_commands.command(
        name="topmodels",
        description="Your top models by request count and success rate",
    )
    async def topmodels_cmd(self, interaction: discord.Interaction):
        uid = interaction.user.id
        rows = await db.fetchall(
            "SELECT provider, model, COUNT(*) AS n, SUM(CASE WHEN status='success' THEN 1 ELSE 0 END) AS s, "
            "COALESCE(SUM(CASE WHEN status='success' THEN input_tokens + output_tokens ELSE 0 END),0) AS t "
            "FROM usage WHERE user_id=? AND status='success' GROUP BY provider, model ORDER BY n DESC LIMIT 10",
            (uid,),
        )
        lines = [f"**Top {len(rows)} models:**"]
        for r in rows:
            success_pct = f"{(r['s'] / r['n'] * 100):.0f}% " if r["n"] > 0 else ""
            tok = "n/a" if r["t"] is None else f"{(r['t'] or 0):,}"
            lines.append(
                f"-# {provider_branding.provider_label(str(r['provider']))} / {r['model']}: "
                f"{r['n']} requests, {success_pct}{tok} tokens"
            )
        if not rows:
            lines.append("No successful requests yet. Use `/setup` to get started.")
        await interaction.response.send_message("\n".join(lines), ephemeral=True)

    @app_commands.command(
        name="insights",
        description="Your usage insights (counts only, never your messages)",
    )
    async def insights_cmd(self, interaction: discord.Interaction):
        uid = interaction.user.id
        s = await insights.user_summary(uid)
        series = await insights.daily_counts(uid, 14)
        spark = insights.sparkline([n for _, n, _ in series])
        hour = "n/a" if s["busiest_hour"] is None else f"{s['busiest_hour']:02d}:00 UTC"
        rate = "n/a" if s["success_rate"] is None else f"{s['success_rate']}%"
        lines = [
            f"**Last 30 days:** {s['requests']} requests, {rate} succeeded",
            f"**Last 14 days:** `{spark}`",
            f"**Most used:** {s['top_model'] or 'n/a'}",
            f"**Busiest hour:** {hour}",
            f"**Reported tokens:** {s['tokens']:,}",
            f"**Active-day streak:** {s['streak']}",
        ]
        for m in s["models"][:5]:
            ms = "n/a" if m["avg_ms"] is None else f"{m['avg_ms'] / 1000:.1f}s"
            lines.append(
                f"-# {provider_branding.provider_label(str(m['provider']))} / {m['model']}: "
                f"{m['n']} requests, {m['failed']} failed, avg {ms}"
            )
        tip_list = insights.tips(s)
        if tip_list:
            bullet = icons.custom("bullet", "•")
            lines += ["", "**Tips**"] + [f"{bullet} {t}" for t in tip_list]
        lines += [
            "",
            "-# Tokens appear only when your provider reports them. Your real bill is on your provider's dashboard.",
        ]
        await interaction.response.send_message("\n".join(lines), ephemeral=True)

    @app_commands.command(
        name="ownerstats", description="Owner only: bot health and growth (counts only)"
    )
    async def ownerstats_cmd(self, interaction: discord.Interaction):
        if not config.OWNER_ID or interaction.user.id != config.OWNER_ID:
            await interaction.response.send_message(
                "This command is for the bot owner.", ephemeral=True
            )
            return
        s = await insights.owner_summary(7)
        f = s["funnel"]
        p50 = "n/a" if s["p50_ms"] is None else f"{s['p50_ms'] / 1000:.1f}s"
        p95 = "n/a" if s["p95_ms"] is None else f"{s['p95_ms'] / 1000:.1f}s"
        err = "n/a" if s["error_rate"] is None else f"{s['error_rate']}%"
        mem = insights.memory_mb()
        lines = [
            "**Last 7 days**",
            f"Active users: {s['active_users']}  |  Requests: {s['requests']}  |  Error rate: {err}",
            f"Speed (successful replies): median {p50}, slowest 5% {p95}",
            "Funnel: started setup "
            + str(f["setup_started"])
            + " "
            + icons.custom("arrow_right", "→")
            + " finished "
            + str(f["setup_completed"])
            + " "
            + icons.custom("arrow_right", "→")
            + " chatted "
            + str(f["chatted"])
            + " "
            + icons.custom("arrow_right", "→")
            + " came back on another day "
            + str(f["returned"]),
            f"Memory in use by the bot: {mem if mem is not None else 'n/a'} MB",
        ]
        if starter.enabled():
            st = await starter.owner_stats()
            lines.append(
                f"Starter today: {st['requests']} requests, {st['failures']} failed, "
                f"{st['people']} people; limit hits {st['user_hits']} person / "
                f"{st['global_hits']} shared; converted {st['converted']}"
            )
        lines.append("")
        for p in s["by_provider"][:6]:
            lines.append(f"-# {p['provider']}: {p['n']} requests, {p['failed']} failed")
        await interaction.response.send_message("\n".join(lines), ephemeral=True)

    # ----- global provider controls (owner only) -----

    @app_commands.command(
        name="global_status",
        description="View bot and global OpenRouter status (owner only)",
    )
    async def global_status_cmd(self, interaction: discord.Interaction):
        if config.OWNER_ID is None or interaction.user.id != config.OWNER_ID:
            await interaction.response.send_message(
                "This command is for the bot owner.", ephemeral=True
            )
            return
        await self._send_status(interaction)

    @app_commands.command(
        name="set_global_request_limit",
        description="Set global daily request limit (owner only)",
    )
    @app_commands.describe(limit="New global daily request limit")
    async def set_global_request_limit_cmd(
        self, interaction: discord.Interaction, limit: int
    ):
        if config.OWNER_ID is None or interaction.user.id != config.OWNER_ID:
            await interaction.response.send_message(
                "This command is for the bot owner.", ephemeral=True
            )
            return
        await interaction.response.send_message(
            f"Global request limit is currently {config.OPENROUTER_GLOBAL_REQUEST_CAP} per day. "
            "To change it, modify the OPENROUTER_GLOBAL_REQUEST_CAP value in the .env file "
            "and restart the bot.",
            ephemeral=True,
        )

    @app_commands.command(
        name="set_global_token_limit",
        description="Set global daily token budget (owner only)",
    )
    @app_commands.describe(limit="New global daily token budget")
    async def set_global_token_limit_cmd(
        self, interaction: discord.Interaction, limit: int
    ):
        if config.OWNER_ID is None or interaction.user.id != config.OWNER_ID:
            await interaction.response.send_message(
                "This command is for the bot owner.", ephemeral=True
            )
            return
        await interaction.response.send_message(
            f"Global token budget is currently {config.OPENROUTER_GLOBAL_TOKEN_CAP} per day. "
            "To change it, modify the OPENROUTER_GLOBAL_TOKEN_CAP value in the .env file "
            "and restart the bot.",
            ephemeral=True,
        )

    @app_commands.command(
        name="toggle_free_mode",
        description="Enable/disable free-only mode (owner only)",
    )
    async def toggle_free_mode_cmd(
        self, interaction: discord.Interaction, enabled: bool
    ):
        if config.OWNER_ID is None or interaction.user.id != config.OWNER_ID:
            await interaction.response.send_message(
                "This command is for the bot owner.", ephemeral=True
            )
            return
        await interaction.response.send_message(
            f"Free-only mode is currently {config.OPENROUTER_FREE_ONLY}. "
            "To toggle it, modify the OPENROUTER_FREE_ONLY value in the .env file "
            "and restart the bot.",
            ephemeral=True,
        )

    @commands.Cog.listener()
    async def on_guild_remove(self, guild: discord.Guild):
        await db.execute("DELETE FROM guild_settings WHERE guild_id=?", (guild.id,))

    # ----- health & feedback (A8) -----

    @app_commands.command(
        name="status", description="Bot, gateway, and owner-global status"
    )
    async def status_cmd(self, interaction: discord.Interaction):
        await self._send_status(interaction)

    async def _send_status(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        started = getattr(interaction.client, "started_at", time.time())
        secs = max(0, int(time.time() - started))
        days, rem = divmod(secs, 86400)
        hours, rem = divmod(rem, 3600)
        mins = divmod(rem, 60)[0]
        uptime = f"{days}d {hours}h {mins}m" if days else f"{hours}h {mins}m"
        today = await db.fetchone(
            "SELECT COUNT(*) AS n, SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) AS f "
            "FROM usage WHERE created_at>=?",
            (limits.day_start(),),
        )
        try:
            top_failure = await db.fetchone(
                "SELECT error_status, provider, COUNT(*) AS n FROM usage "
                "WHERE status='failed' AND created_at>=? "
                "GROUP BY error_status, provider ORDER BY n DESC LIMIT 1",
                (limits.day_start(),),
            )
        except Exception:  # noqa: BLE001 - hint is best-effort on old DBs
            top_failure = None
        try:
            my_provider, my_model = await gateway.resolve_provider(interaction.user.id)
        except Exception:  # noqa: BLE001 - status must still answer
            my_provider, my_model = None, None
        busy = len(getattr(interaction.client, "busy", ()))
        if config.BIFROST_URL:
            try:
                timeout = aiohttp.ClientTimeout(total=3)
                async with interaction.client.http_session.get(
                    config.BIFROST_URL + "/v1/models", timeout=timeout
                ) as resp:
                    gw = f"Bifrost answering (HTTP {resp.status})"
            except Exception:
                gw = (
                    icons.custom("warn", "⚠️")
                    + " Bifrost is NOT answering. Check it is running, or set "
                    "BIFROST_URL empty in .env for direct mode."
                )
        else:
            gw = "direct mode (no Bifrost configured)"
        failed = int(today["f"] or 0)
        lines = [
            f"**Uptime:** {uptime}",
            f"**Requests today:** {today['n']} ({failed} failed)",
            f"**Replies in flight:** {busy}",
            f"**Gateway:** {gw}",
        ]
        if my_provider:
            lines.append(
                "**Your provider:** "
                + provider_branding.provider_label(my_provider)
                + " "
                + icons.custom("bullet", "·")
                + " "
                + str(my_model)
            )
        if failed:
            top_status = top_failure["error_status"] if top_failure else None
            top_provider = top_failure["provider"] if top_failure else None
            hint = _failure_hint(top_status, top_provider)
            detail = (
                " Top failure: HTTP "
                f"{top_status} on "
                f"{provider_branding.provider_label(top_provider) if top_provider else 'unknown'}."
                if top_status
                else ""
            )
            lines += ["", f"**Hint:**{detail} {hint}"]
        if config.OWNER_ID is not None and interaction.user.id == config.OWNER_ID:
            lines += [
                "",
                "**Global OpenRouter Configuration:**",
                f"- Provider: {config.OPENROUTER_DEFAULT_PROVIDER}",
                f"- Model: {config.OPENROUTER_DEFAULT_MODEL}",
                f"- Free-only mode: {config.OPENROUTER_FREE_ONLY}",
                f"- Global request cap: {config.OPENROUTER_GLOBAL_REQUEST_CAP} per day",
                f"- Global token cap: {config.OPENROUTER_GLOBAL_TOKEN_CAP} per day",
                f"- Global concurrent limit: {config.OPENROUTER_GLOBAL_CONCURRENT}",
                "",
                "-# Users without personal providers use the global free option.",
                "-# Users with personal providers configured use their own keys.",
            ]
        await interaction.followup.send("\n".join(lines), ephemeral=True)

    @app_commands.command(
        name="feedback", description="Send a suggestion or bug report to the bot owner"
    )
    async def feedback_cmd(self, interaction: discord.Interaction):
        await interaction.response.send_modal(FeedbackModal())

    @app_commands.command(name="help", description="What AshenAI can do")
    async def help_cmd(self, interaction: discord.Interaction):
        e = discord.Embed(
            title="AshenAI",
            color=EMBER,
            description=(
                "Free bot. Every user brings their own API key. One bot, many "
                "providers. Each user pays their own AI provider directly."
            ),
        )
        e.add_field(
            name="Start",
            value=(
                "`/setup`\n"
                "`/starter` and `/mode` for the daily allowance\n"
                "No key? Global free `openrouter/free`."
            ),
            inline=False,
        )
        e.add_field(
            name="Talk",
            value="`/chat`\n`/ask`\n@mention me\nIn DMs just type",
            inline=False,
        )
        e.add_field(
            name="Fun",
            value="`/trivia`\n`/quiz`\n`/arena`\n`/compare`\n`/character`\n`ash hug`",
            inline=False,
        )
        e.add_field(
            name="Tune",
            value="`/provider`\n`/model`\n`/personality`\n`/reset`\n`/budget`",
            inline=False,
        )
        e.add_field(
            name="Account",
            value="`/usage`\n`/status`\n`/export`\n`/revoke`\n`/deletedata`",
            inline=False,
        )
        e.add_field(
            name="Apps",
            value="Right-click a message:\nSummarize\nTranslate",
            inline=False,
        )
        e.add_field(
            name="Privacy",
            value=icons.custom("lock", "🔒")
            + " Private key window.\nEncrypted; never shown again.\nServer admins cannot see it.",
            inline=False,
        )
        e.set_footer(
            text="Global free AI (openrouter/free) is available without a personal key. Shared limits apply."
        )
        await interaction.response.send_message(embed=e, ephemeral=True)

    # ----- starter allowance (disabled by default) -----

    @app_commands.command(
        name="starter", description="Check your daily starter allowance"
    )
    async def starter_cmd(self, interaction: discord.Interaction):
        s = await starter.status(interaction.user.id)
        embed = discord.Embed(title="Starter allowance", color=EMBER)
        if not s["enabled"]:
            embed.description = (
                "The starter is currently **off**. Use `/setup` with your own API key, "
                "or the shared global free option, to keep chatting."
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return
        embed.description = (
            f"**{s['user_left']} of {s['user_limit']}** starter messages left today.\n"
            f"Shared capacity: **{s['global_left']}/{s['global_limit']}** left.\n"
            "Resets at 00:00 UTC. Starter messages go to services chosen by the bot owner "
            + icons.custom("bullet", "—")
            + " do not share private information."
        )
        if s["consent"]:
            await interaction.response.send_message(embed=embed, ephemeral=True)
        else:
            await interaction.response.send_message(
                embed=embed, ephemeral=True, view=StarterView(self.bot)
            )

    @app_commands.command(
        name="mode", description="See whether you use starter or your own key"
    )
    async def mode_cmd(self, interaction: discord.Interaction):
        s = await starter.status(interaction.user.id)
        mode = (
            "starter allowance"
            if (s["enabled"] and s["consent"])
            else "your own key / global free"
        )
        embed = discord.Embed(
            title="AshenAI mode",
            color=EMBER,
            description=(
                f"Your current route: **{mode}**.\n"
                "Use the buttons below to accept the starter terms or add your own key."
            ),
        )
        await interaction.response.send_message(
            embed=embed, ephemeral=True, view=StarterView(self.bot)
        )

    # ----- context menus -----

    async def _ctx_run(
        self,
        interaction: discord.Interaction,
        message: discord.Message,
        instruction: str,
    ):
        text = (message.content or "").strip()
        if not text:
            await interaction.response.send_message(
                "That message has no text I can read.", ephemeral=True
            )
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        prompt = f"{instruction}\n\n---\n{text[: config.MAX_INPUT_CHARS]}"
        await chat.answer(
            self.bot,
            interaction.user.id,
            "",
            chat.followup_sender(interaction, ephemeral=True),
            user_text=prompt,
            one_shot=True,
        )

    async def summarize_ctx(
        self, interaction: discord.Interaction, message: discord.Message
    ):
        await self._ctx_run(
            interaction,
            message,
            "Summarize the following message in a few short bullet points.",
        )

    async def translate_ctx(
        self, interaction: discord.Interaction, message: discord.Message
    ):
        await self._ctx_run(
            interaction,
            message,
            "Translate the following message into English. Reply with only the translation.",
        )

    # ----- @mention / reply / DM chat -----

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not self.bot.user:
            return
        if (
            message.guild
            and keyguard.looks_like_secret(message.content)
            and await chat.keyguard_enabled(message.guild.id)
        ):
            deleted = False
            try:
                await message.delete()
                deleted = True
            except discord.HTTPException:
                pass
            removed = " and I removed it" if deleted else ""
            try:
                await message.channel.send(
                    icons.custom("lock", "🔒")
                    + f" {message.author.mention}, that looked like a secret key{removed}. If it was real, "
                    "**delete it at your provider now** and make a new one. Use `/setup` to give me a key privately.",
                    allowed_mentions=discord.AllowedMentions(users=[message.author]),
                )
            except discord.HTTPException:
                pass
            return
        is_dm = isinstance(message.channel, discord.DMChannel)
        mentioned = self.bot.user in message.mentions
        replied = False
        ref = message.reference.resolved if message.reference else None
        if isinstance(ref, discord.Message) and ref.author.id == self.bot.user.id:
            replied = True
        if not (is_dm or mentioned or replied):
            return
        if message.guild:
            ch = message.channel
            cid = ch.parent_id if isinstance(ch, discord.Thread) else ch.id
            if not await chat.channel_allowed(message.guild.id, cid):
                return
        text = message.content
        for tag in (f"<@{self.bot.user.id}>", f"<@!{self.bot.user.id}>"):
            text = text.replace(tag, "")
        text = text.strip()
        if not text:
            return
        if len(text) > config.MAX_INPUT_CHARS:
            await message.reply(
                f"That's too long (max {config.MAX_INPUT_CHARS} characters).",
                mention_author=False,
            )
            return
        await chat.answer(
            self.bot,
            message.author.id,
            scope_for(message.channel.id),
            chat.reply_sender(message),
            user_text=text,
        )


class CatchupView(discord.ui.View):
    """View for /catchup estimate confirmation."""

    def __init__(self, channel_id: int, count: int, estimated_chars: int):
        """__init__ command."""
        super().__init__(timeout=60)
        self.channel_id = channel_id
        self.count = count
        self.estimated_chars = estimated_chars
        self.confirmed = False

    @discord.ui.button(label="Confirm", style=discord.ButtonStyle.primary)
    async def confirm(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        self.confirmed = True
        # Read the actual messages
        messages = []
        async for msg in interaction.channel.history(limit=self.count):
            if msg.author.bot:
                continue
            # Format as "name: text"
            name = msg.author.display_name
            text = (msg.content or "").strip().replace("\n", " ")
            if text:
                messages.append(f"{name}: {text[:500]}")
        # Budget check
        total_chars = sum(
            len(m.split(": ", 1)[1] if ": " in m else m)
            for m in messages
            if ": " in m or m
        )
        # Build summary
        summary_lines = messages[:20]  # show first 20
        summary = "\n".join(summary_lines)
        if len(messages) > 20:
            summary += f"\n... and {len(messages) - 20} more messages."
        # Send summary
        try:
            await interaction.response.edit_message(
                content=(
                    icons.custom("doc", "📜")
                    + f" **Catch-up summary** (of {total_chars} chars)\n\n"
                    f"{summary}\n\n"
                    f"_Summarized from {self.count} messages (excluding bots)._"
                ),
                view=None,
            )
        except discord.HTTPException:
            # If edit failed (e.g., already deleted), try followup
            try:
                await interaction.followup.send(
                    icons.custom("doc", "📜")
                    + f" **Catch-up summary** (of {total_chars} chars)\n\n{summary}",
                    ephemeral=True,
                )
            except discord.HTTPException:
                pass
        self.stop()

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(
            content=icons.custom("x_circle", "❌") + " Catch-up summary cancelled.",
            view=None,
        )
        self.stop()


# --- Model Selector View ---


class ModelSelectorView(discord.ui.View):
    """Interactive model selector with provider branding emojis."""

    def __init__(self, catalog, current_model, user_id):
        super().__init__(timeout=300)
        self.catalog = catalog
        self.current_model = current_model
        self.user_id = user_id
        self.page = 0
        self.per_page = 10
        self.options = self._build_options()

    def _provider_emoji(self, provider):
        return _provider_emoji(provider.lower())

    def _model_desc(self, provider, m_id):
        descs = {
            "openrouter/auto": "Automatic selection",
            "openai/gpt-4o-mini": "GPT-4o Mini (OpenAI)",
            "openai/gpt-4o": "GPT-4o (OpenAI)",
            "openai/gpt-4.1": "GPT-4.1 (OpenAI)",
            "anthropic/claude-sonnet-4.5": "Claude Sonnet 4.5 (Anthropic)",
            "meta-llama/llama-3.3-70b-instruct": "Llama 3.3 70B (Meta)",
            "deepseek/deepseek-chat": "DeepSeek Chat",
        }
        return descs.get(f"{provider} {m_id}", f"{provider} model")[:40]

    def _build_options(self):
        all_models = []
        for provider, models in self.catalog.items():
            for m_id in models:
                all_models.append((provider, m_id))
        all_models.sort(key=lambda x: x[1])
        all_models = all_models[: self.per_page]
        options = []
        for provider, m_id in all_models:
            label = f"{provider} {m_id}"
            value = m_id
            options.append(
                discord.SelectOption(
                    label=label[:90],
                    value=value,
                    emoji=self._provider_emoji(provider),
                    description=self._model_desc(provider, m_id)[:50],
                    default=m_id == self.current_model,
                )
            )
        return options

    async def on_select(self, interaction):
        selected_value = self.children[0].values[0]
        from core import db

        await db.execute(
            "INSERT INTO users(user_id, model, created_at) VALUES(?,?,?)"
            "ON CONFLICT(user_id) DO UPDATE SET model=excluded.model",
            (self.user_id, selected_value, int(time.time())),
        )
        self.current_model = selected_value
        self.options = self._build_options()
        self.children[0].options = self.options
        embed = discord.Embed(
            title=icons.custom("check_circle", "✅") + " Model Selected",
            description=f"Your model is now set to **{selected_value}**",
            color=EMBER,
        )
        await interaction.response.edit_message(embed=embed, view=self)

    async def on_previous(self, interaction):
        if self.page > 0:
            self.page -= 1
            self.options = self._build_options()
            self.children[0].options = self.options
        embed = discord.Embed(
            title=icons.custom("doc", "📚") + " Model Catalog",
            description=f"Page {self.page + 1} - Browse models",
            color=EMBER,
        )
        self.children[
            0
        ].placeholder = f"Select model (page {self.page + 1})"  # , view=self
        await interaction.response.edit_message(embed=embed, view=self)

    async def on_next(self, interaction):
        total_models = sum(len(models) for models in self.catalog.values())
        max_pages = max(1, (total_models // self.per_page) + 1)
        if self.page < max_pages - 1:
            self.page += 1
            self.options = self._build_options()
            self.children[0].options = self.options
        embed = discord.Embed(
            title=icons.custom("doc", "📚") + " Model Catalog",
            description=f"Page {self.page + 1} - Browse models",
            color=EMBER,
        )
        self.children[
            0
        ].placeholder = f"Select model (page {self.page + 1})"  # , view=self
        await interaction.response.edit_message(embed=embed, view=self)

    async def on_refresh(self, interaction):
        from core import gateway

        self.catalog = await gateway.fetch_model_catalog()
        self.options = self._build_options()
        self.children[0].options = self.options
        embed = discord.Embed(
            title=icons.custom("doc", "📚") + " Model Catalog",
            description="Live catalog refreshed",
            color=EMBER,
        )
        self.children[0].placeholder = "Select model"
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(
        label="Prev",
        emoji=icons.emoji("arrow_left", "◀"),
        style=discord.ButtonStyle.secondary,
    )
    async def previous_button(self, interaction, button):
        await self.on_previous(interaction)

    @discord.ui.button(
        label="Next",
        emoji=icons.emoji("arrow_right", "▶"),
        style=discord.ButtonStyle.secondary,
    )
    async def next_button(self, interaction, button):
        await self.on_next(interaction)

    @discord.ui.button(
        label="Refresh",
        emoji=icons.emoji("refresh", "🔄"),
        style=discord.ButtonStyle.success,
    )
    async def refresh_button(self, interaction, button):
        await self.on_refresh(interaction)

    @discord.ui.button(
        label="Set Model",
        emoji=icons.emoji("check_circle", "✅"),
        style=discord.ButtonStyle.primary,
    )
    async def set_model_button(self, interaction, button):
        select = self.children[0]
        if select.values:
            selected = select.values[0]
            await self.on_select(interaction)
        else:
            await interaction.response.send_message(
                "No model selected.", ephemeral=True
            )


async def setup(bot):
    await bot.add_cog(AshenCog(bot))
