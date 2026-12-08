"""Pure helpers that decide WHERE a request goes. No network code, so they are unit-tested.

Ported from the AshenAI v2 Public Launch Plan (source zip `ashenai (1).zip`).

Three routes for an OpenAI-style call:
  starter  -> the operator's own starter backend (STARTER_URL), using the operator's key
  bifrost  -> the local Bifrost gateway, with the user's own key sent per request
  direct   -> the provider itself, with the user's own key
"""

import re
from urllib.parse import unquote


class RouteError(Exception):
    """The message is safe to show to users."""


def target(provider, model, api_key, *, bifrost_url, compat, starter_url):
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    if provider == "starter":
        if not starter_url:
            raise RouteError(
                "The starter service is not set up. Add your own key with /setup."
            )
        return f"{starter_url}/v1/chat/completions", model, headers
    if bifrost_url:
        headers["x-bf-direct-key"] = "true"
        return f"{bifrost_url}/v1/chat/completions", f"{provider}/{model}", headers
    base = compat.get(provider)
    if not base:
        raise RouteError(
            "This provider needs the Bifrost gateway. Set BIFROST_URL or use another provider."
        )
    return f"{base}/chat/completions", model, headers


_SAFE = re.compile(r"[^A-Za-z0-9._:/\- ]")


def clean_via(value, limit=60):
    """Make the 'served by' header safe to show: decode, strip odd characters, shorten."""
    text = _SAFE.sub("", unquote(str(value or ""))).strip()
    return text[:limit]
