# AshenAI end-to-end implementation roadmap

**Updated:** 19 December 2026  
**Repository:** `resheeruu/AshenAI`  
**Production:** Wispbyte single-host deployment only  
**Current main:** `d3af6b68fca285686b167ee2613df4b516e2f012`

This is the current architecture and delivery roadmap. For the only active task list, see [`tasks/plan.md`](../tasks/plan.md). Dated audit reports and engineering changelogs preserve historical snapshots; older test counts and status statements in those reports must not be treated as current.

## Product and architecture boundaries

- AshenAI is a Python `discord.py` bot with SQLite, an authenticated website/dashboard and an in-process AI gateway.
- Provider requests are made through native adapters from the Wispbyte-hosted Python process. The active runtime does not require Bifrost, Render, LocalAI, a sidecar or a second gateway host.
- Discord requests use the caller's personal credentials unless a feature's explicit policy permits a capped operator-global free route. Dashboard Playground and Template Studio use only the signed-in user's saved credentials.
- Provider discovery is informational. Discovery metadata never grants routing or free-tier eligibility by itself; native adapter support and manual billing evidence are required.
- Image generation is in scope. TTS is one fixed masculine Great Sage voice: Deepgram Flux Cliff (`flux-cliff-en`) at speed `0.65`, expressivity `0`, with loudness normalization. Video generation and voice selection are out of scope.
- Wispbyte is the only production host. Website, dashboard API, Discord OAuth and OpenRouter OAuth are served from the same host.

## Current source map

| Area | Source of truth |
|---|---|
| Discord bot and commands | `main.py`, `bot/` |
| Provider routing, credentials and media | `core/gateway.py`, `core/providers/`, `core/credentials.py`, `core/media.py` |
| SQLite, encryption and privacy lifecycle | `core/db.py`, `core/vault.py`, `bot/privacy.py`, `bot/privacy_cog.py` |
| Same-host dashboard and OAuth API | `bot/api.py`, `bot/dashboard_auth.py`, `bot/openrouter_oauth.py`, `bot/provider_api.py`, `bot/template_api.py`, `bot/server_api.py` |
| Website and dashboard frontend | `website/` |
| Local website staging | `core/site_runtime.py` |
| CI and supply-chain checks | `.github/workflows/`, `.github/dependabot.yml` |
| Active engineering checklist | `tasks/plan.md` |

### Retained legacy components

`worker_gateway.ts`, `wrangler.toml`, `.github/workflows/deploy-worker.yml`, `gateway_oauth.py` and `migrations/20261207_oauth_credentials.sql` describe an older Cloudflare OAuth Worker path. They are not part of the active Wispbyte runtime. Earlier read-only audits confirmed deployed legacy Workers and D1/KV bindings still exist, so these files must not be deleted until callback traffic, external consumers, stored credentials and migration/revocation paths are reviewed and explicitly retired.

`website/ashenai-assets.zip` is not an obsolete website export: Docker, CI and `main.py` use it to extract Discord emoji assets. The redundant website bundle ZIP exports are removed by PR #67. The same PR corrected `.dockerignore`: the real website source is now included in the Docker context while prototypes/docs and non-runtime archives stay excluded; the Docker build asserts the required public pages exist.

## Delivery status

- PRs #58–#64 and #67–#68 are merged. PR #67 consolidated stale planning docs, excluded prototype/reference content from public website staging, and corrected the Docker build context so the single-host image includes its required website source. They cover Usage Insights accessibility/analytics, My Servers rendering, the QOTD channel selector, static image accessibility, Great Sage pacing/loudness, roadmap reconciliation and the real seven-day bot-request metric.
- PR #64 exact-head validation passed 724 Python tests, TypeScript typecheck/tests, Docker build and CodeQL.
- PR #67 exact-head Tests and Docker image build passed; the subsequent `main` push repeated both successfully. CodeQL on the latest push was still running at the last check.
- Wispbyte deployment metadata now confirms `d3af6b6` deployed successfully; pull and restart completed. The server status is running. This is deployment metadata only; it does not prove authenticated user flows or live media provider acceptance.
- No live media, authenticated dashboard, OAuth mutation, restart-persistence or backup/restore acceptance is claimed from offline CI.

## Priority order

1. Complete owner-controlled Discord media smoke tests: verify the actual `/imagine` image attachment and listen to `/speak` audio.
2. Integrate the uploaded website-fixes ZIP carefully against current main, retaining PR #73's fal.ai guide and reconciling overlapping SEO/accessibility tests.
3. Complete authenticated Discord OAuth and dashboard account-isolation, CSRF, provider-key, Playground, Template Studio, Marketplace, My Servers and server-settings journeys.
4. Diagnose the failed scheduled provider-intelligence snapshot PR-creation step; do not promote discovery metadata to routable or free status without independent evidence.
5. Verify restart persistence and backup/restore using an isolated database copy only.
6. Review pre-existing CodeQL findings and obtain an independent security scan when access is restored.
7. Retire the old Cloudflare Worker/D1/KV path only after callback and data migration evidence, explicit owner approval and a verified Wispbyte-only flow.
8. Complete owner legal review of privacy/terms placeholders and final product claims.

## Branch review and consistency

- Guide-route and writable-site-runtime branches are superseded by current source.
- The media-reset branch is superseded by current media-reset implementation and regression tests.
- Provider-intelligence snapshots are informational only; they do not grant billing or routing approval.
- Do not force-merge stale branches. Branch deletion requires a separate cleanup action.

## Release and safety policy

- The user has authorized squash-merging PRs once exact-head tests, security analysis, build checks and review are clean.
- Merging to `main` triggers Wispbyte's configured automatic pull/deploy/restart. Do not separately invoke manual deploy or restart without explicit approval.
- Never change production DB location/data or `MASTER_KEY`; never expose tokens, provider keys, OAuth credentials or Wispbyte console output.
- Do not deploy to Vercel, Cloudflare Pages/Workers, Render or any other host.
- Keep offline test results, source-level checks, public website checks and live authenticated/provider acceptance clearly distinguished.

## Current main checkpoint — 19 December 2026

- Current `main`: `d3af6b68fca285686b167ee2613df4b516e2f012`; PR #73 is merged.
- Exact-main push workflows: Tests, single-host Docker build and CodeQL succeeded. The provider-intelligence refresh workflow failed only at its final “Open discovery update pull request” step; snapshot generation and validation succeeded.
- Failure cause: the workflow's `GITHUB_TOKEN` is not permitted to create pull requests. It did successfully push the metadata-only branch `automation/provider-intelligence-20261219013154` at `37022549ea2f630a21801b4bf3d3d7dbf6d5bb05`. A separate draft PR is being opened through the authorized GitHub connection.
- Wispbyte deployment metadata confirms commit `d3af6b6` completed successfully (pull and restart completed); the server status is running. This does not substitute for authenticated or provider-backed acceptance tests.
- Superseded PRs #69, #70 and #71 were closed after confirming their stated work was consolidated into PR #73.
- The supplied `ashenai-website-fixes-changed-files.zip` contains 14 existing text files plus `website/scripts/capture_visual_baseline.js`. Its snapshot differs from current main in every existing file checked. Current main already contains a 28-test `tests/test_website_seo_contracts.py`; the ZIP version contains 34 tests, including six additional accessibility/responsive/reduced-motion contracts. Merge the six new tests and reconcile the 13 page/style changes rather than overwriting current main. In particular, preserve the current fal.ai guide link in `website/guides/index.html`.
- The ZIP's visual-baseline JavaScript passes `node --check`. Full ZIP test integration and complete repository validation remain outstanding; the earlier ZIP-only test run was not a valid full-suite result because the archive omits unchanged repository fixtures.
- Production media acceptance, authenticated dashboard/OAuth journeys, isolated backup/restore, legacy Worker retirement and legal review remain owner-gated.



## Follow-up engineering pass — 19 December 2026

- Draft PR [#76](https://github.com/resheeruu/AshenAI/pull/76) integrates the first reconciled slice of the supplied website ZIP: six additional SEO/accessibility tests (the suite now contains 34), reduced-motion-aware scrolling, light-theme contrast, visible form focus, status-page landmark, provider-guide heading hierarchy, accessible Template Studio labels, narrow-screen hero sizing and the visual-baseline capture script. Exact-head Tests and Docker checks passed; CodeQL was still running at the latest check.
- Eight other website files from the ZIP remain to be diffed and reconciled: `website/commands.html`, five individual provider guides, `website/privacy.html` and `website/terms.html`. Do not overwrite current main wholesale.
- Draft PR [#75](https://github.com/resheeruu/AshenAI/pull/75) publishes the scheduled provider-intelligence snapshot. Exact-head Tests, Docker and CodeQL passed. All newly discovered providers/models remain unverified, non-routable and not Free-eligible.
- Draft PR [#77](https://github.com/resheeruu/AshenAI/pull/77) makes the scheduled discovery workflow handle repositories that block PR creation by the Actions token: it will preserve the pushed branch, report a compare link and continue validation dispatch rather than fail the whole job. Exact-head CI was queued at the latest check.
- Draft PR [#74](https://github.com/resheeruu/AshenAI/pull/74) documentation synchronization passed exact-head Tests, Docker and CodeQL.
- Firecrawl live checks of the homepage, command reference, status, guides, privacy and terms confirmed public reachability and copy describing the disabled starter backend, capped Discord-only OpenRouter fallback and explicit Free/Paid behavior. The status page explicitly says it does not probe image generation or Great Sage voice delivery.
- Owner-controlled Discord media and authenticated dashboard acceptance remain outstanding. No PR was merged and no manual deployment/restart or production data/settings change was made.


## Exact-head CI refresh — 19 December 2026

- PR #75 provider-intelligence snapshot: Tests, Docker and CodeQL all passed on `37022549ea2f630a21801b4bf3d3d7dbf6d5bb05`.
- PR #76 website accessibility/mobile slice: Tests, Docker and CodeQL all passed on `b251408c8e0f448b67f8e83cf14048312a6e5973`. The Python unit job ran 775 tests successfully; TypeScript tests reported 32 passed.
- PR #77 provider-intelligence workflow fallback: Tests and Docker passed; CodeQL was still running at this checkpoint.
- PR #74 documentation checkpoint: Tests and Docker passed on `0821c305681d33d577ae190d8407730773b1a667`; CodeQL was still running at this checkpoint.
- All four PRs remain drafts and unmerged. No release action was taken.
