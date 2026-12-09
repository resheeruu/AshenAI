"""Generate AshenAI Discord bot + slash-command invite links."""

from __future__ import annotations

import os
from urllib.parse import quote, urlencode

DISCORD_OAUTH_AUTHORIZE_URL = "https://discord.com/oauth2/authorize"
DISCORD_APPLICATION_ID = "1579022649714155532"
DISCORD_INVITE_PERMISSIONS = 8
DISCORD_INVITE_SCOPE = "applications.commands bot"
DISCORD_INTEGRATION_TYPE = 0


def discord_invite_url(
    client_id: str | None = None,
    *,
    permissions: int = DISCORD_INVITE_PERMISSIONS,
    scope: str = DISCORD_INVITE_SCOPE,
    integration_type: int = DISCORD_INTEGRATION_TYPE,
) -> str:
    """Return a Discord authorize URL; app ID can come from environment."""
    selected_client_id = (
        client_id
        or os.getenv("DISCORD_APPLICATION_ID")
        or os.getenv("DISCORD_CLIENT_ID")
        or os.getenv("CLIENT_ID")
        or DISCORD_APPLICATION_ID
    )
    query = urlencode(
        {
            "client_id": selected_client_id,
            "permissions": permissions,
            "integration_type": integration_type,
            "scope": scope,
        },
        quote_via=quote,
    )
    return f"{DISCORD_OAUTH_AUTHORIZE_URL}?{query}"


def discord_invite_html_url(**kwargs) -> str:
    """Return `discord_invite_url`, HTML-escaped for href attributes."""
    return discord_invite_url(**kwargs).replace("&", "&amp;")
