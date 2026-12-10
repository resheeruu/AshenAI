"""Isolated `/localai` command backed by a local SmolLM2 GGUF model.

The model runtime (`llama_cpp`) is imported lazily, only when a user actually
invokes `/localai`. Bot startup never loads the model, ordinary commands never
touch this cog, and every local-AI failure is contained to this command's
reply. The model runs entirely on this server (no external inference API).

Production requirements (deployment is a separate, approved step):
- Portable llama-cpp-python 0.3.38 wheel installed (see docs/localai.md).
- GGUF model at /home/container/models/SmolLM2-135M-Instruct-Q4_K_M.gguf
  (override with LOCALAI_MODEL_PATH).
- Disable anytime with LOCALAI_DISABLED=1.

Measured on Wispbyte Free (Xeon E5-2697 v2, 35% CPU, 1 thread): model load
~1.3s, ~177 MB post-load RSS, ~0.4-0.7 tokens/sec generation. Replies are
slow by design of the hardware; the command says so instead of promising
instant answers.
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
import time

import discord
from discord import app_commands
from discord.ext import commands

log = logging.getLogger("ashen.localai")

DEFAULT_MODEL_PATHS = (
    "/home/container/models/SmolLM2-135M-Instruct-Q4_K_M.gguf",
    "models/SmolLM2-135M-Instruct-Q4_K_M.gguf",
)
MAX_PROMPT_CHARS = 1200
MAX_OUTPUT_CHARS = 1800
INFERENCE_TIMEOUT_S = 240
MEMORY_GUARD_MB = 460  # server RAM limit is 512 MiB (see docs/localai.md)
LOAD_HEADROOM_MB = 200  # require current RSS + this < guard before first load

_llm = None
_load_error: str | None = None
_load_lock = threading.Lock()
_infer_lock = threading.Lock()


class LocalAiUnavailable(Exception):
    """Local inference cannot run; `cache` marks permanent load failures."""

    def __init__(self, message: str, *, cache: bool = False):
        super().__init__(message)
        self.cache = cache


def _model_path() -> str:
    env_path = os.getenv("LOCALAI_MODEL_PATH", "").strip()
    if env_path:
        return env_path
    for candidate in DEFAULT_MODEL_PATHS:
        if os.path.exists(candidate):
            return candidate
    return DEFAULT_MODEL_PATHS[0]


def _current_rss_mb() -> float:
    """Current RSS from /proc/self/status VmRSS; -1 when unavailable."""
    try:
        with open("/proc/self/status", encoding="utf-8") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024.0
    except (OSError, ValueError, IndexError):
        return -1.0
    return -1.0


def _import_llama_cpp():
    """Lazy import seam (patched in tests). Never called at import time."""
    import llama_cpp

    return llama_cpp.Llama


def _ensure_loaded():
    """Load the single shared model instance on first use."""
    global _llm, _load_error
    if _llm is not None:
        return _llm
    if _load_error is not None:
        raise LocalAiUnavailable(_load_error, cache=True)
    path = _model_path()
    if not os.path.exists(path):
        raise LocalAiUnavailable(
            f"Local model file not found (looked for: {path}). "
            "Set LOCALAI_MODEL_PATH if the model lives elsewhere."
        )
    with _load_lock:
        if _llm is not None:
            return _llm
        if _load_error is not None:
            raise LocalAiUnavailable(_load_error, cache=True)
        rss = _current_rss_mb()
        if rss >= 0 and rss + LOAD_HEADROOM_MB > MEMORY_GUARD_MB:
            raise LocalAiUnavailable(
                "Not enough memory headroom to load the local model safely "
                f"(current RSS {rss:.0f} MiB). Try again later."
            )
        try:
            llama_cls = _import_llama_cpp()
        except Exception as exc:
            _load_error = (
                "Local AI runtime is not available on this server "
                f"(import failed: {type(exc).__name__})."
            )
            raise LocalAiUnavailable(_load_error, cache=True) from exc
        try:
            started = time.time()
            llm = llama_cls(
                model_path=path, n_ctx=512, n_threads=1, n_gpu_layers=0, verbose=False
            )
            log.info(
                "localai model loaded init_s=%.2f rss_mb=%.1f",
                time.time() - started,
                _current_rss_mb(),
            )
            _llm = llm
            return llm
        except Exception as exc:
            _load_error = f"Local model failed to load ({type(exc).__name__})."
            raise LocalAiUnavailable(_load_error, cache=True) from exc


def _generate_locked(prompt: str) -> tuple[str, int]:
    """Run one generation in the worker thread. Releases the inference lock."""
    try:
        rss = _current_rss_mb()
        if rss > MEMORY_GUARD_MB:
            raise LocalAiUnavailable(
                f"Memory guard: current RSS {rss:.0f} MiB is too close to the "
                f"{MEMORY_GUARD_MB} MiB safety limit; refusing to generate."
            )
        llm = _ensure_loaded()
        out = llm.create_chat_completion(
            messages=[{"role": "user", "content": prompt}],
            max_tokens=64,
            temperature=0.0,
        )
        text = out["choices"][0]["message"]["content"].strip()
        tokens = int((out.get("usage") or {}).get("completion_tokens") or 0)
        return text, tokens
    finally:
        _infer_lock.release()


class LocalAiCog(commands.Cog):
    """Single-turn local SmolLM2 replies via `/localai`."""

    @app_commands.command(
        name="localai",
        description="Ask the local SmolLM2 model running on this server (slow, offline)",
    )
    @app_commands.describe(prompt="What do you want to ask the local model?")
    async def localai_cmd(
        self,
        interaction: discord.Interaction,
        prompt: app_commands.Range[str, 1, 2000],
    ):
        await interaction.response.defer(ephemeral=True)
        text_prompt = (prompt or "").strip()
        if not text_prompt:
            await interaction.followup.send(
                "Please give me something to respond to.", ephemeral=True
            )
            return
        if len(text_prompt) > MAX_PROMPT_CHARS:
            await interaction.followup.send(
                f"That prompt is too long for the small local model "
                f"(max {MAX_PROMPT_CHARS} characters). Please shorten it.",
                ephemeral=True,
            )
            return

        pending = await interaction.followup.send(
            "⏳ Generating locally with SmolLM2 on this server "
            "(about 0.4–0.7 tokens/sec — a reply can take a minute or two)…",
            ephemeral=True,
        )

        if not _infer_lock.acquire(blocking=False):
            await pending.edit(
                content="⏳ The local model is already generating a reply for "
                "someone. Please wait for it to finish, then try again."
            )
            return

        started = time.time()
        try:
            reply, tokens = await asyncio.wait_for(
                asyncio.to_thread(_generate_locked, text_prompt),
                timeout=INFERENCE_TIMEOUT_S,
            )
        except TimeoutError:
            # The worker thread keeps running to completion (native inference
            # cannot be cancelled reliably) and releases the lock when done;
            # new requests stay rejected as busy until then.
            log.warning(
                "localai inference timeout prompt_chars=%d timeout_s=%d",
                len(text_prompt),
                INFERENCE_TIMEOUT_S,
            )
            await pending.edit(
                content="⏰ Local generation timed out after "
                f"{INFERENCE_TIMEOUT_S} seconds. The small on-server model may "
                "still be finishing in the background — try again shortly."
            )
            return
        except LocalAiUnavailable as exc:
            log.warning("localai unavailable: %s", exc)
            await pending.edit(content=f"❌ {exc}")
            return
        except Exception as exc:  # noqa: BLE001 - never crash the bot from this command
            log.warning("localai inference failed: %s", type(exc).__name__)
            await pending.edit(
                content="❌ The local model hit an error and produced no reply. "
                "Other AshenAI commands are unaffected."
            )
            return

        elapsed = time.time() - started
        log.info(
            "localai inference done prompt_chars=%d tokens=%d elapsed_s=%.1f rss_mb=%.1f",
            len(text_prompt),
            tokens,
            elapsed,
            _current_rss_mb(),
        )
        body = reply[:MAX_OUTPUT_CHARS]
        await pending.edit(
            content=(
                "🤖 **Local SmolLM2** (running entirely on this server, "
                "no external AI):\n\n" + body
            )[:2000]
        )


async def setup(bot):
    if os.getenv("LOCALAI_DISABLED", "0") == "1":
        log.info("localai disabled via LOCALAI_DISABLED=1; /localai not loaded")
        return
    await bot.add_cog(LocalAiCog(bot))
