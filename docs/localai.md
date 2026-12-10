# Local SmolLM2 (`/localai`)

`/localai <prompt>` runs a single-turn chat completion entirely on the
Wispbyte server with a local GGUF model. It never calls an external AI
provider, has no conversation memory, and does not affect any other command.

## Requirements (provisioned at deploy time, not by pip requirements)

- Portable `llama-cpp-python` 0.3.38 wheel (Ivy Bridge-safe build):
  <https://github.com/resheeruu/AshenAI/releases/download/llama-wheel-v0.3.38-portable1/llama_cpp_python-0.3.38-py3-none-manylinux2014_x86_64.manylinux_2_17_x86_64.whl>
  (SHA-256 `b7cc70d64d4757e99a0ffaad878a7b542c34d638ca50698b5c4c32749c5cb929`).
  The standard PyPI wheel SIGILLs on this host (Xeon E5-2697 v2 lacks
  AVX2/FMA/BMI2) — do not substitute it.
- Model: `SmolLM2-135M-Instruct-Q4_K_M.gguf` (105,454,144 bytes) at
  `/home/container/models/` (override with `LOCALAI_MODEL_PATH`).
- `llama-cpp-python` is intentionally **not** in `requirements.txt`;
  startup never imports it.

## Behavior and measured limits (Wispbyte Free)

- Inference is lazy: first `/localai` call loads the model once
  (~1.3 s measured), later calls reuse the single instance.
- Generation: `n_ctx=512`, `n_threads=1`, `n_gpu_layers=0`, `max_tokens=64`,
  `temperature=0.0`, embedded GGUF chat template.
- Measured on real hardware (Phase 4): ~0.4–0.7 tokens/sec under the 35% CPU
  cap, post-load RSS ~177 MB, peak ~186 MB (server limit 512 MiB; in-code
  guard refuses generation above 460 MiB RSS).
- One inference at a time; concurrent calls get a "busy" reply.
- A 240 s wait timeout bounds the Discord reply; the native worker thread
  may keep finishing in the background after a timeout (busy until it does).
- Prompts over 1200 characters are rejected; replies are truncated to
  Discord's message limit and labeled as locally generated.

## Disable

Set `LOCALAI_DISABLED=1` in `.env` (or remove the `bot.localai_cog` line from
`main.py`'s `setup_hook`) and restart. The cog then does not load and
`/localai` disappears; nothing else changes.

## Troubleshooting

- _"Local model file not found"_ — check `LOCALAI_MODEL_PATH` /
  `/home/container/models/SmolLM2-135M-Instruct-Q4_K_M.gguf`.
- _"runtime is not available (import failed: …)"_ — the portable wheel is not
  installed in `.local`; reinstall it from the release URL above.
- _SIGILL / exit 132 in logs_ — the standard (non-portable) wheel got
  installed; reinstall the portable release wheel with `--force-reinstall`.
- _"already generating"_ — another user is using the single inference slot.
- _Timeouts_ — expected at this speed for long replies; keep prompts short.
