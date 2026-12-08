# Implementation Plan: AshenAI v2 source documents → live bot

Source specs:

- `/sdcard/Download/ashenai v2/AshenAI_Complete_Build_Guide.docx`
- `/sdcard/Download/ashenai v2/AshenAI_Public_Launch_Plan.docx`
- `/sdcard/Download/ashenai v2/AshenAI_Website_Visual_Guide (1).docx`
- Obsidian notes: `/sdcard/Documents/Obsidian-xykell/Xykell/ashenai-v2-source-study.md`

## Overview

The owner asked to follow the downloaded v2 documents sequentially and continuously on the live bot. Live repo `/root/AshenAI` is already ahead of the Dec 5–7 code snapshots (OAuth PKCE gateway, D1/KV, 140 tests, Wispbyte deploy). This plan ports only what is missing or conflicts, in small verifiable slices.

## Architecture decisions

- **Brand wins**: documented ember-orange forge theme (`#121212`, `#1E1E22`, `#E9ECEF`, `#E8590C`, dark text on orange) replaces the violet callback page. No emoji in v2 — inline SVG hexagon/flame instead.
- **Starter stays OFF**: port `core/starter.py` + `core/routing.py` from `ashenai (1).zip` but keep `STARTER_ENABLED=0`; the Launch Plan puts backend choice behind an owner decision (pooled free-tier keys likely violate provider terms).
- **Vertical slices**: each task leaves tests green and the bot deployable; Wispbyte auto-deploys on push to main.

## Task list (details in `tasks/todo.md`)

### Phase 1: Brand + UI (first, per owner)

- [ ] Task 1: Ember theme + no-emoji callback page in `worker_gateway.ts`; update TS tests.

### Checkpoint: Phase 1

- [ ] Python 140/140, helper checks, commit + push, live HTML check.

### Phase 2: Starter allowance (disabled)

- [ ] Task 2: Port starter/routing modules + config flags, tests, default OFF.
- [ ] Task 3: Wire optional starter route into `/chat` behind kill switch.

### Checkpoint: Phase 2

- [ ] Tests pass, starter disabled by default, no public free-tier exposure.

### Phase 3: Group A quick wins

- [ ] Tasks 4–8: splitter, persistent buttons, model autocomplete, try-another-model, export chat, feedback/status, stop button.

### Checkpoint: Phase 3

- [ ] Tests pass after every 2 tasks; Wispbyte bot online.

### Phase 4: Website/legal (later)

- [ ] Task 9: Integrate 45.8 KB landing page + brand pack into repo `website/`.
- [ ] Task 10: Fill legal page placeholders only with owner approval.

## Risks and mitigations

| Risk                                   | Impact | Mitigation                                             |
| -------------------------------------- | ------ | ------------------------------------------------------ |
| Starter backend legal terms            | High   | Keep disabled; no pooled keys until owner decides      |
| Brand change breaks current UX tests   | Medium | Update tests with the HTML, verify live page           |
| Large feature library destabilizes bot | Medium | One vertical slice per commit, run 140 tests each time |

## Open questions

- Exact starter backend (owner decision; currently left OFF).
- Whether to replace the repo `website/` with the 45.8 KB landing page verbatim.

_Tasks tracked in `tasks/todo.md` (default checklist target)._
