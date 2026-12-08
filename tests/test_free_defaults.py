"""Free-model defaults and automatic fallback when a free model runs out."""

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from bot import chat
from core import gateway, models


class FakeContent:
    def __init__(self, lines):
        self._lines = lines

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        for line in self._lines:
            yield line.encode()


class FakeResponse:
    def __init__(self, status, lines=None, body=""):
        self.status = status
        self.content = FakeContent(lines or [])
        self._body = body

    async def text(self):
        return self._body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.payloads = []

    def post(self, url, json=None, headers=None, timeout=None):
        self.payloads.append(json)
        return self.responses.pop(0)


def sse(text):
    return [
        f'data: {{"choices":[{{"delta":{{"content":"{text}"}}}}]}}\n',
        "data: [DONE]\n",
    ]


class FreeModelCatalogTests(unittest.TestCase):
    def test_providers_with_free_tiers_have_defaults(self):
        self.assertEqual(models.default_free_model("openrouter"), "openrouter/free")
        self.assertEqual(models.default_free_model("gemini"), "gemini-2.0-flash-lite")
        self.assertEqual(models.default_free_model("groq"), "llama-3.1-8b-instant")
        self.assertEqual(models.default_free_model("cerebras"), "llama3.1-8b")
        self.assertEqual(models.default_free_model("mistral"), "open-mistral-7b")

    def test_paid_only_providers_have_no_free_default(self):
        for provider in ("openai", "anthropic", "deepseek", "together"):
            self.assertIsNone(models.default_free_model(provider), provider)

    def test_candidates_keep_current_first_then_free_models(self):
        candidates = models.free_candidates("groq", "llama-3.1-8b-instant")
        self.assertEqual(candidates[0], "llama-3.1-8b-instant")
        self.assertIn("llama-3.3-70b-versatile", candidates)
        self.assertEqual(len(candidates), len(set(candidates)))

    def test_is_free_model(self):
        self.assertTrue(models.is_free_model("openrouter", "openrouter/free"))
        self.assertTrue(models.is_free_model("openrouter", "vendor/model:free"))
        self.assertTrue(models.is_free_model("gemini", "gemini-2.0-flash"))
        self.assertFalse(models.is_free_model("openrouter", "openai/gpt-4o"))
        self.assertFalse(models.is_free_model("openai", "gpt-4o-mini"))


class ResolveProviderFreeDefaultTests(unittest.TestCase):
    def _resolve(self, row):
        with patch.object(gateway.db, "fetchone", AsyncMock(return_value=row)):
            return asyncio.run(gateway.resolve_provider(42))

    def test_provider_without_model_uses_its_free_default(self):
        self.assertEqual(
            self._resolve({"provider": "gemini", "model": None}),
            ("gemini", "gemini-2.0-flash-lite"),
        )

    def test_paid_only_provider_without_model_uses_global_free(self):
        self.assertEqual(
            self._resolve({"provider": "openai", "model": None}),
            ("openrouter", "openrouter/free"),
        )

    def test_explicit_model_is_respected(self):
        self.assertEqual(
            self._resolve({"provider": "groq", "model": "custom-model"}),
            ("groq", "custom-model"),
        )

    def test_paid_openrouter_model_is_normalized_to_free(self):
        self.assertEqual(
            self._resolve({"provider": "openrouter", "model": "openai/gpt-4o"}),
            ("openrouter", "openrouter/free"),
        )


class GatewayFreeFallbackTests(unittest.TestCase):
    def test_quota_error_switches_to_next_free_model(self):
        session = FakeSession(
            [
                FakeResponse(429, body="quota reached"),
                FakeResponse(200, lines=sse("hello from fallback")),
            ]
        )
        with patch.object(gateway.config, "BIFROST_URL", ""):
            events = asyncio.run(
                self._collect(session, "groq", "llama-3.1-8b-instant", "test-key")
            )
        self.assertEqual(
            [p["model"] for p in session.payloads],
            ["llama-3.1-8b-instant", "llama-3.3-70b-versatile"],
        )
        self.assertIn(("delta", "hello from fallback"), events)

    def test_openrouter_paid_model_auto_switches_to_free(self):
        session = FakeSession([FakeResponse(200, lines=sse("free hello"))])
        with (
            patch.object(gateway.config, "BIFROST_URL", ""),
            patch.object(gateway.config, "OPENROUTER_FREE_ONLY", True),
        ):
            events = asyncio.run(
                self._collect(session, "openrouter", "openai/gpt-4o", "test-key")
            )
        self.assertEqual(session.payloads[0]["model"], "openrouter/free")
        self.assertIn(("delta", "free hello"), events)

    @staticmethod
    async def _collect(session, provider, model, key):
        return [
            event
            async for event in gateway.stream_chat(
                session,
                provider,
                model,
                key,
                [{"role": "user", "content": "hi"}],
            )
        ]


class ProviderAndSetupFreeDefaultTests(unittest.TestCase):
    def _interaction(self):
        send = AsyncMock()
        return (
            SimpleNamespace(
                user=SimpleNamespace(id=42),
                response=SimpleNamespace(defer=AsyncMock(), send_message=AsyncMock()),
                followup=SimpleNamespace(send=send),
            ),
            send,
        )

    def test_setup_modal_prefills_free_default_model(self):
        from bot.commands import SetupModal

        modal = SetupModal(None, "gemini")
        self.assertEqual(modal.model.value, "gemini-2.0-flash-lite")

    def test_provider_command_sets_free_default_for_groq_key(self):
        from bot.commands import AshenCog

        interaction, send = self._interaction()
        cog = object.__new__(AshenCog)
        with (
            patch("bot.commands.db.execute", AsyncMock()) as execute,
            patch("bot.commands.db.fetchone", AsyncMock(return_value={"1": 1})),
        ):
            asyncio.run(
                AshenCog.provider_cmd.callback(
                    cog, interaction, SimpleNamespace(value="groq")
                )
            )
        message = send.await_args.args[0]
        self.assertIn("llama-3.1-8b-instant", message)
        inserted = execute.await_args.args[1]
        self.assertIn("llama-3.1-8b-instant", inserted)

    def test_provider_without_free_model_defaults_to_openrouter_free(self):
        from bot.commands import AshenCog

        interaction, send = self._interaction()
        cog = object.__new__(AshenCog)
        with (
            patch("bot.commands.db.execute", AsyncMock()) as execute,
            patch("bot.commands.db.fetchone", AsyncMock(return_value=None)),
        ):
            asyncio.run(
                AshenCog.provider_cmd.callback(
                    cog, interaction, SimpleNamespace(value="openai")
                )
            )
        message = send.await_args.args[0]
        self.assertIn("openrouter/free", message)
        inserted = execute.await_args.args[1]
        self.assertEqual(inserted[1:3], ("openrouter", "openrouter/free"))


class ModelsCommandTests(unittest.TestCase):
    def _interaction(self):
        defer = AsyncMock()
        send = AsyncMock()
        return (
            SimpleNamespace(
                user=SimpleNamespace(id=42),
                response=SimpleNamespace(defer=defer, send_message=AsyncMock()),
                followup=SimpleNamespace(send=send),
            ),
            defer,
            send,
        )

    def test_models_defers_then_shows_effective_free_selection(self):
        from bot.commands import AshenCog

        interaction, defer, send = self._interaction()
        cog = object.__new__(AshenCog)
        with patch(
            "bot.commands.gateway.resolve_provider",
            AsyncMock(return_value=("openrouter", "openrouter/free")),
        ):
            asyncio.run(AshenCog.model_cmd.callback(cog, interaction, None))

        defer.assert_awaited_once()
        message = send.await_args.args[0]
        self.assertIn("openrouter", message)
        self.assertIn("openrouter/free", message)

    def test_models_reports_lookup_failure_after_defer(self):
        from bot.commands import AshenCog

        interaction, defer, send = self._interaction()
        cog = object.__new__(AshenCog)
        with patch(
            "bot.commands.gateway.resolve_provider",
            AsyncMock(side_effect=RuntimeError("db busy")),
        ):
            asyncio.run(AshenCog.model_cmd.callback(cog, interaction, None))

        defer.assert_awaited_once()
        self.assertIn("Couldn't load", send.await_args.args[0])

    def test_model_without_argument_is_the_only_model_command(self):
        from bot.commands import AshenCog

        self.assertFalse(hasattr(AshenCog, "models_cmd"))
        self.assertFalse(hasattr(AshenCog, "set_model_cmd"))
        self.assertTrue(hasattr(AshenCog, "model_cmd"))

    def test_model_sets_requested_model_after_defer(self):
        from bot.commands import AshenCog

        interaction, defer, send = self._interaction()
        cog = object.__new__(AshenCog)
        with (
            patch("bot.commands.db.execute", AsyncMock()) as execute,
            patch(
                "bot.commands.db.fetchone",
                AsyncMock(return_value={"provider": "groq"}),
            ),
        ):
            asyncio.run(
                AshenCog.model_cmd.callback(cog, interaction, "llama-3.3-70b-versatile")
            )

        defer.assert_awaited_once()
        self.assertIn("llama-3.3-70b-versatile", send.await_args.args[0])
        self.assertIn("llama-3.3-70b-versatile", execute.await_args.args[1])

    def test_model_normalizes_paid_openrouter_choice_to_free(self):
        from bot.commands import AshenCog

        interaction, _, send = self._interaction()
        cog = object.__new__(AshenCog)
        with (
            patch("bot.commands.db.execute", AsyncMock()) as execute,
            patch(
                "bot.commands.db.fetchone",
                AsyncMock(return_value={"provider": "openrouter"}),
            ),
        ):
            asyncio.run(AshenCog.model_cmd.callback(cog, interaction, "openai/gpt-4o"))

        message = send.await_args.args[0]
        self.assertIn("openrouter/free", message)
        self.assertIn("openrouter/free", execute.await_args.args[1])


class SetupModelListTests(unittest.TestCase):
    def test_model_options_put_free_models_first_and_dedupe(self):
        from bot.commands import SetupModelSelectView

        options = SetupModelSelectView.model_options("openrouter")
        values = [o.value for o in options]
        self.assertEqual(values[0], "openrouter/free")
        self.assertIn("openai/gpt-4o", values)
        self.assertEqual(len(values), len(set(values)))
        self.assertLessEqual(len(options), 25)

    def test_provider_picker_shows_model_list_before_key_modal(self):
        from bot.commands import ProviderPicker, SetupModelSelectView

        send_message = AsyncMock()
        send_modal = AsyncMock()
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=42),
            response=SimpleNamespace(send_message=send_message, send_modal=send_modal),
        )
        picker = ProviderPicker(None)
        picker.select._values = ["groq"]

        asyncio.run(picker.on_select(interaction))

        send_modal.assert_not_awaited()
        view = send_message.await_args.kwargs["view"]
        self.assertIsInstance(view, SetupModelSelectView)

    def test_model_selection_opens_setup_modal_with_chosen_model(self):
        from bot.commands import SetupModelSelectView

        send_modal = AsyncMock()
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=42),
            response=SimpleNamespace(send_modal=send_modal),
        )
        view = SetupModelSelectView(None, "groq", owner_id=42)
        view.select._values = ["llama-3.3-70b-versatile"]

        asyncio.run(view.on_select(interaction))

        modal = send_modal.await_args.args[0]
        self.assertEqual(modal.provider, "groq")
        self.assertEqual(modal.model.value, "llama-3.3-70b-versatile")

    def test_provider_picker_shows_provider_emoji_and_custom_id_overrides(self):
        from bot.commands import ProviderPicker
        from core import provider_branding

        picker = ProviderPicker(None)
        by_value = {option.value: option for option in picker.select.options}
        # Visible fallback icons for every provider (custom IDs override these).
        self.assertTrue(all(option.emoji for option in picker.select.options))
        self.assertEqual(by_value["gemini"].emoji.name, "✨")
        self.assertEqual(by_value["deepseek"].emoji.name, "🐋")

        original = provider_branding.PROVIDER_BRANDING["openai"]["emoji_id"]
        provider_branding.PROVIDER_BRANDING["openai"]["emoji_id"] = 123456789
        try:
            picker = ProviderPicker(None)
        finally:
            provider_branding.PROVIDER_BRANDING["openai"]["emoji_id"] = original
        emoji = {option.value: option for option in picker.select.options}[
            "openai"
        ].emoji
        self.assertIsNotNone(emoji)
        self.assertEqual(emoji.id, 123456789)
        self.assertEqual(emoji.name, "openai")

    def test_provider_logo_assets_are_square_pngs(self):
        import struct
        from pathlib import Path

        from core import gateway as gateway_mod

        assets = Path(__file__).parent.parent / "bot" / "assets" / "provider_logos"
        for provider in gateway_mod.PROVIDERS:
            path = assets / f"{provider}.png"
            self.assertTrue(path.exists(), f"missing logo asset for {provider}")
            data = path.read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n", provider)
            width, height = struct.unpack(">II", data[16:24])
            self.assertEqual(width, height, f"{provider} logo is not square")
            self.assertLess(len(data), 256 * 1024, provider)

    def test_provider_emoji_uses_runtime_created_emoji_ids(self):
        from bot.commands import _provider_emoji

        with patch(
            "bot.commands._load_runtime_provider_emojis",
            return_value={"openai": "987654321"},
        ):
            emoji = _provider_emoji("openai")
        self.assertEqual(emoji.id, 987654321)
        self.assertEqual(emoji.name, "openai")

    def test_invalid_cached_provider_emoji_id_uses_fallback(self):
        from bot.commands import _PROVIDER_FALLBACK_EMOJI, _provider_emoji

        with patch(
            "bot.commands._load_runtime_provider_emojis",
            return_value={"openai": "not-a-discord-id"},
        ):
            emoji = _provider_emoji("openai")
        self.assertEqual(emoji, _PROVIDER_FALLBACK_EMOJI["openai"])

    def test_provider_label_uses_custom_id_then_fallback_icon(self):
        from core import provider_branding

        self.assertTrue(provider_branding.provider_label("gemini").startswith("✨ "))
        original = provider_branding.PROVIDER_BRANDING["openai"]["emoji_id"]
        provider_branding.PROVIDER_BRANDING["openai"]["emoji_id"] = 123456789
        try:
            self.assertEqual(
                provider_branding.provider_label("openai"),
                "<:openai:123456789> openai",
            )
        finally:
            provider_branding.PROVIDER_BRANDING["openai"]["emoji_id"] = original

    def test_setup_command_defers_before_recording_event(self):
        from bot.commands import AshenCog

        defer = AsyncMock()
        send = AsyncMock()
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=42),
            response=SimpleNamespace(defer=defer),
            followup=SimpleNamespace(send=send),
        )
        cog = object.__new__(AshenCog)
        cog.bot = object()
        with patch("bot.commands.insights.record_event", AsyncMock()) as record_event:
            asyncio.run(AshenCog.setup_cmd.callback(cog, interaction))

        defer.assert_awaited_once()
        record_event.assert_awaited_once()
        self.assertIn("Pick your provider", send.await_args.args[0])

    def test_openrouter_picker_defers_before_db_lookup(self):
        from bot.commands import ProviderPicker

        defer = AsyncMock()
        send = AsyncMock()
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=42),
            response=SimpleNamespace(defer=defer, send_message=AsyncMock()),
            followup=SimpleNamespace(send=send),
        )
        picker = ProviderPicker(None)
        picker.select._values = ["openrouter"]
        with patch("bot.commands.db.fetchone", AsyncMock(return_value={"1": 1})):
            asyncio.run(picker.on_select(interaction))

        defer.assert_awaited_once()
        self.assertIn("openrouter", send.await_args.args[0].lower())


class CrossProviderFallbackTests(unittest.TestCase):
    def test_openrouter_exhaustion_is_not_a_cross_provider_fallback(self):
        setup = asyncio.run(chat.fallback_free_setup(42, "openrouter"))
        self.assertIsNone(setup)

    def test_paid_provider_falls_back_to_oauth_free_key(self):
        with (
            patch.object(chat, "has_oauth_marker", AsyncMock(return_value=True)),
            patch.object(chat, "load_oauth_key", AsyncMock(return_value="sk-or-oauth")),
        ):
            setup = asyncio.run(chat.fallback_free_setup(42, "openai"))
        self.assertEqual(setup["provider"], "openrouter")
        self.assertEqual(setup["model"], "openrouter/free")
        self.assertEqual(setup["key"], "sk-or-oauth")

    def test_provider_falls_back_to_local_openrouter_key(self):
        with (
            patch.object(chat, "has_oauth_marker", AsyncMock(return_value=False)),
            patch.object(
                chat, "load_key", AsyncMock(return_value="sk-or-local")
            ) as load_key,
        ):
            setup = asyncio.run(chat.fallback_free_setup(42, "gemini"))
        load_key.assert_awaited_once_with(42, "openrouter")
        self.assertEqual(setup["key"], "sk-or-local")

    def test_provider_falls_back_to_global_key(self):
        async def no_local_key(user_id, provider):
            raise chat.UserError("missing")

        with (
            patch.object(chat, "has_oauth_marker", AsyncMock(return_value=False)),
            patch.object(chat, "load_key", AsyncMock(side_effect=no_local_key)),
            patch.object(chat.config, "OPENROUTER_API_KEY", "sk-or-global"),
            patch.dict("os.environ", {"OPENROUTER_API_KEY": "sk-or-global"}),
        ):
            setup = asyncio.run(chat.fallback_free_setup(42, "groq"))
        self.assertEqual(setup["key"], "sk-or-global")
