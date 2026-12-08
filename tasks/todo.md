# AshenAI v2 implementation — task checklist

Source: see `tasks/plan.md` and the Obsidian note `ashenai-v2-source-study.md`.

## Phase 1 — Brand + UI

### Task 1: Ember callback page, no emoji — DONE (`8c3aa3c`)

**Description:** Replace the violet callback HTML in `worker_gateway.ts` with the documented near-black/ember-orange forge theme; remove the 🔗/🕯️ emoji and use an inline hexagon/flame SVG; keep `Content-Type: text/html; charset=utf-8`, the exact `<title>AshenAI · OpenRouter</title>`, success/error copy, and duplicate-load idempotency.
**Acceptance criteria:**

- [x] Palette uses `#121212`, `#1E1E22`, `#E9ECEF`, `#E8590C`; dark text on orange.
- [x] No emoji glyphs; inline SVG hexagon+flame mark present.
- [x] Title, headers, success copy, escaped error reason and `/setup` prompt unchanged in behaviour.
      **Verification:**
- [x] Python 140/140 tests pass.
- [x] TS helper check: title, headers, no emoji, escaping.
- [x] Live: `/oauth/callback?code=x&state=bad` returns HTML 400 with title + ember theme.
      **Dependencies:** None.
      **Files:** `worker_gateway.ts`, `tests/worker_gateway.test.ts`.
      **Scope:** S.

## Checkpoint: Phase 1

- [x] Tests green, commit pushed, live page verified.

## Phase 2 — Starter allowance (disabled by default)

### Task 2: Port starter modules — DONE

**Description:** Extract `core/starter.py` and `core/routing.py` from `ashenai (1).zip` into the repo, adapt imports to current `core/config.py`/`core/db.py`, add config flags (`STARTER_ENABLED=0`, caps, kill switch) and unit tests. No public free-tier backend is enabled.
**Acceptance criteria:**

- [x] Modules import cleanly with current codebase; 148/148 tests pass.
- [x] Starter is OFF by default; no provider calls when disabled.
      **Verification:** Python suite; manual `STARTER_ENABLED=0` check.
      **Dependencies:** Task 1 (checkpoint).
      **Files:** `core/starter.py`, `core/routing.py`, `core/config.py`, tests.
      **Scope:** M.

### Task 3: Wire optional starter route — DONE (off by default)

**Description:** Add the starter route into `/chat` behind the kill switch, with consent, caps, circuit breaker, and "Add my own key" fallback; leave disabled.
**Acceptance criteria:**

- [x] BYOK path unchanged; no starter messages when disabled.
- [x] Consent view + `/starter` + `/mode` commands added; caps and shorter history applied on the starter route.
      **Verification:** Python suite 154/154; Wispbyte deploy check.
      **Dependencies:** Task 2.
      **Scope:** M.

## Checkpoint: Phase 2

- [x] Starter code present but inert; owner decision recorded before enabling.

## Phase 3 — Group A quick wins (one task per slice)

### Task 4: Code-block-safe splitter wiring — DONE (pre-existing)

- [x] `core/splitter.py` used by `bot/chat.py:336`; covered by `tests/test_core.py`.

### Task 5: Buttons that survive restarts (persistent views) — DONE (pre-existing)

- [x] Result view uses `persistent=True` (`bot/chat.py:795`); dynamic items registered in `main.py`.

### Task 6: Model autocomplete for `/model` — DONE (pre-existing)

- [x] `commands.py:463` autocomplete + `core/models.py` catalog + tests.

### Task 7: Try-another-model button + export chat — DONE (pre-existing)

- [x] Regenerate button + `/model` autocomplete for switching; `/export` command present.

### Task 8: /status, /feedback, stop button — DONE (pre-existing)

- [x] `/status` (`commands.py:1176`), `/feedback` (`1218`), `StopBtn` (`chat.py:745`).

Each task: acceptance criteria, tests, and verification to be written before implementation (per planning skill). No task may exceed ~5 files.

## Checkpoint: Phase 3

- [x] Tests green (154/154); bot online on Wispbyte.

## Phase 4 — Website/legal

### Task 9: Integrate landing page + brand pack into `website/` — DONE

- [x] Added `website/landing-v2-source.html` (45.8 KB reference variant) and `website/brand/` (8 official assets). Live `index.html` preserved; README documents both.

### Task 10: Legal placeholders — BLOCKED (owner approval required)

- [ ] `[date]` placeholders in privacy/terms need the owner's real dates and legal review; deliberately not filled.

## Checkpoint: Complete

- [ ] All tasks checked; owner review done.
