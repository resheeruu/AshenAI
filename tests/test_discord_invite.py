"""Discord bot + slash-command invite generation."""

import os
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from core.discord_invite import discord_invite_html_url, discord_invite_url

ROOT = Path(__file__).parent.parent


class DiscordInviteTests(unittest.TestCase):
    def test_generates_bot_applications_commands_admin_invite(self):
        url = discord_invite_url("1579022649714155532")
        parts = urlsplit(url)
        query = parse_qs(parts.query)

        self.assertEqual(parts.scheme, "https")
        self.assertEqual(parts.netloc, "discord.com")
        self.assertEqual(parts.path, "/oauth2/authorize")
        self.assertEqual(query["client_id"], ["1579022649714155532"])
        self.assertEqual(query["permissions"], ["8"])
        self.assertEqual(query["integration_type"], ["0"])
        self.assertEqual(query["scope"], ["applications.commands bot"])
        self.assertIn("scope=applications.commands%20bot", url)
        self.assertNotIn("scope=applications.commands+bot", url)

    def test_client_id_environment_and_html_escaping(self):
        with patch.dict(os.environ, {"DISCORD_APPLICATION_ID": "12345"}, clear=False):
            url = discord_invite_url()
            html_url = discord_invite_html_url()

        self.assertEqual(parse_qs(urlsplit(url).query)["client_id"], ["12345"])
        self.assertIn("&amp;", html_url)
        self.assertNotIn("&amp;amp;", html_url)
        self.assertEqual(html_url.replace("&amp;", "&"), url)

    def test_repo_discord_invites_match_generated_link(self):
        html_invite = discord_invite_html_url(client_id="1579022649714155532")
        raw_invite = discord_invite_url(client_id="1579022649714155532")

        for path in (
            ROOT / "website" / "index.html",
            ROOT / "website" / "revision" / "index-byok-only.html",
        ):
            source = path.read_text()
            self.assertEqual(source.count(html_invite), 3, path)
            self.assertNotIn("permissions=275414862848", source, path)
            self.assertNotIn("scope=bot+applications.commands", source, path)
            self.assertNotIn("scope=applications.commands+bot", source, path)

        readme = (ROOT / "website" / "README.txt").read_text()
        self.assertIn(raw_invite, readme)
        self.assertNotIn("permissions=275414862848", readme)


if __name__ == "__main__":
    unittest.main()
