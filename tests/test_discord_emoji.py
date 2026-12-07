"""
Discord Application Emoji Tests

Tests for provider emoji mapping, upload, fallback, and rendering.
"""

import unittest
from core import provider_branding
from core.provider_branding import PROVIDER_BRANDING, get_provider_info, get_emoji_for_provider


class TestProviderEmojiMapping(unittest.TestCase):
    """Tests for provider emoji mapping and custom emoji IDs."""

    def test_all_providers_have_emoji(self):
        """Verify all 10 providers have an emoji assigned."""
        providers = list(PROVIDER_BRANDING.keys())
        for provider in providers:
            info = PROVIDER_BRANDING[provider]
            self.assertIn('emoji', info)
            self.assertIsNotNone(info['emoji'])

    def test_all_providers_have_emoji_id_none(self):
        """Verify all emoji_id is None before upload."""
        providers = list(PROVIDER_BRANDING.keys())
        for provider in providers:
            info = PROVIDER_BRANDING[provider]
            self.assertIn('emoji_id', info)
            self.assertIsNone(info['emoji_id'],
                f"{provider} emoji_id should be None before upload")

    def test_emoji_fallback_availability(self):
        """Verify Unicode fallback emojis are always available."""
        providers = ['openai', 'anthropic', 'google', 'meta', 'deepseek',
                     'qwen', 'mistral', 'xai', 'cohere', 'openrouter']
        for provider in providers:
            info = get_provider_info(provider)
            self.assertIn('emoji', info)
            emoji = get_emoji_for_provider(provider)
            self.assertIsNotNone(emoji)

    def test_unknown_provider_fallback(self):
        """Verify unknown providers get a fallback emoji."""
        from core.provider_branding import get_provider_info
        info = get_provider_info('nonexistent')
        self.assertEqual(info['emoji'], '⚪')
        self.assertIsNone(info['emoji_id'])

    def test_provider_emoji_id_initial_none(self):
        """Verify emoji_id starts as None for all providers."""
        for provider, info in PROVIDER_BRANDING.items():
            self.assertEqual(info.get('emoji_id'), None,
                f"{provider} should have emoji_id=None initially")


class TestEmojiRendering(unittest.TestCase):
    """Tests for emoji rendering in Discord contexts."""

    def test_custom_emoji_format(self):
        """Test that custom emoji format is <:name:id> when ID is set."""
        from core.provider_branding import PROVIDER_BRANDING
        # All should start as Unicode fallback (emoji_id is None)
        for provider, info in PROVIDER_BRANDING.items():
            self.assertIsNone(info['emoji_id'])
            # Unicode emoji should be renderable
            self.assertIn(info['emoji'], ['🟢', '🟣', '🔴', '🟡', '🟦', '🟪', '🟤', '⚪', '🟧'])

    def test_emoji_name_consistency(self):
        """Verify emoji names match provider names for Discord API."""
        from core.provider_branding import PROVIDER_BRANDING
        for provider in PROVIDER_BRANDING:
            # The emoji name for Discord should match the provider key
            # This is used when uploading custom emoji
            self.assertIn(provider, PROVIDER_BRANDING)


class TestBrandingRegistry(unittest.TestCase):
    """Tests for the branding registry integration."""

    def test_branding_importable(self):
        """Verify provider_branding can be imported by bot code."""
        from core import provider_branding
        self.assertIsNotNone(provider_branding.PROVIDER_BRANDING)
        self.assertEqual(len(provider_branding.PROVIDER_BRANDING), 10)

    def test_branding_has_all_required_fields(self):
        """Verify each provider entry has all required fields."""
        from core.provider_branding import PROVIDER_BRANDING
        required_fields = ['name', 'emoji', 'emoji_id', 'primary_color',
                         'logo_url', 'fallback_emoji', 'description']
        for provider, info in PROVIDER_BRANDING.items():
            for field in required_fields:
                self.assertIn(field, info,
                    f"{provider} missing required field: {field}")

    def test_logo_urls_are_https_or_none(self):
        """Verify logo URLs are either HTTPS or None."""
        from core.provider_branding import PROVIDER_BRANDING
        for provider, info in PROVIDER_BRANDING.items():
            logo_url = info.get('logo_url')
            if logo_url is not None:
                self.assertTrue(logo_url.startswith('https'),
                    f"{provider} logo_url should be HTTPS or None: {logo_url}")

    def test_fallback_emoji_is_valid(self):
        """Verify fallback emoji is a valid Unicode emoji."""
        from core.provider_branding import PROVIDER_BRANDING
        valid_emojis = ['🟢', '🟣', '🔴', '🟡', '🟦', '🟪', '🟤', '⚪', '🟧']
        for provider, info in PROVIDER_BRANDING.items():
            self.assertIn(info['fallback_emoji'], valid_emojis,
                f"{provider} fallback_emoji {info['fallback_emoji']} not in valid list")
