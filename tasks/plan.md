# AshenAI — active engineering and release checklist

**Snapshot:** 19 December 2026  
**Repository:** `resheeruu/AshenAI`  
**Production host:** Wispbyte only  
**Current main:** `d3af6b68fca285686b167ee2613df4b516e2f012`

This is the single active checklist. Historical phase plans, old test totals and prior release snapshots remain in Git history and dated audit reports; they are not current acceptance evidence.

## Completed and merged

- [x] PR #58 — Usage Insights summary, metric normalization, accessible quota progress and responsive provider table.
- [x] PR #59 — safe My Servers rendering, trusted Discord CDN icons, defensive member counts and sanitized states.
- [x] PR #60 — permission-checked Question of the Day text-channel selector and saved-selection restore.
- [x] PR #61 — static website image accessibility contracts.
- [x] PR #62 — fixed Great Sage Deepgram Flux Cliff voice, speed `0.65`, expressivity `0` and loudness normalization.
- [x] PR #63 — release checkpoint and roadmap reconciliation.
- [x] PR #64 — real seven-day Discord bot request metric; bot analytics and dashboard Playground/Template Studio analytics are explicitly distinguished.
- [x] PR #67 — repository hygiene, website public-staging allowlist, and single-host Docker website packaging correction.
- [x] PR #68 — documentation-only checkpoint synchronization after PR #67.
- [x] Current implementation uses the in-process Python provider gateway; no Bifrost/Render sidecar is required for the active Wispbyte path.
- [x] Website and dashboard source are bundled in this repository and staged locally by `core/site_runtime.py`.
- [x] Video generation is out of scope. Great Sage remains one fixed masculine voice; no voice picker.

## Verification evidence

- PR #64 exact-head checks: 724 Python tests, TypeScript typecheck/tests, Docker build and CodeQL passed.
- PR #67 exact-head and subsequent `main` push: Tests, Docker image build and CodeQL passed. PR #68 was documentation-only and merged at `0435696cd9a3a8b9b38fc764ef5f078c0411d2f5`.
- The latest completed `main` push evidence is recorded in PR #69's consistency checkpoint; do not reuse older run totals as evidence for the current feature branch.
- A Vercel preview status has failed due to external preview infrastructure/rate limits. Vercel is not a production target and this is not evidence of Wispbyte deployment failure.
- Wispbyte read-only deployment history showed `07370ba` queued. Do not describe it as live until the deployed SHA and success status match.

## Branch review and consistency

- Guide-route and writable-site-runtime branches are superseded by current source.
- The media-reset branch is superseded by current implementation and regression tests.
- Provider-intelligence snapshots remain informational and must not grant Free eligibility or routing.
- PRs #69, #70 and #71 were closed as superseded after PR #73 merged.
- Branch deletion requires a separate cleanup action after unique commits and deployed dependencies are reviewed.

## Current implementation checkpoint

- PR #73 is merged as `d3af6b68fca285686b167ee2613df4b516e2f012`; it consolidates the native LLM adapter registry, service-aware provider discovery, fal.ai FLUX Schnell image adapter, Great Sage speech normalization, exact-input media test tickets, rate limits, dashboard API timeout handling and Docker login-action v4.
- Exact-main push CI: Tests, single-host Docker build and CodeQL passed. The provider-intelligence refresh generated and validated its snapshot but failed when GitHub Actions attempted to open a PR: repository policy does not permit the workflow's `GITHUB_TOKEN` to create pull requests. The generated branch is `automation/provider-intelligence-20261219013154` at `37022549ea2f630a21801b4bf3d3d7dbf6d5bb05`; its catalog changes remain informational and unverified.
- Wispbyte confirms the deployed commit is `d3af6b6`, deployment status success, and the server is running. No console output was accessed.
- PRs #69, #70 and #71 were closed as superseded after confirming their work was consolidated into #73.
- The uploaded website-fixes ZIP remains to be integrated. It contains 34 SEO/accessibility tests (current main has 28), 13 existing HTML/CSS files and a new visual-baseline script. All existing ZIP files differ from current main, so integrate by diff/reconciliation, not wholesale replacement. Preserve the fal.ai guide link in `website/guides/index.html`.
- The ZIP visual-baseline script passes `node --check`; full test integration remains outstanding.

## Active acceptance gates

- [x] Confirm Wispbyte deployed commit `d3af6b6` and successful deployment status; server reports running.
- [ ] Integrate the website-fixes ZIP into current main without losing PR #73's fal.ai guide or newer source changes; merge the six additional SEO/accessibility tests and run the full repository suite.
- [ ] Diagnose/fix the provider-intelligence automation's GitHub Actions permission failure and validate the generated metadata-only PR.
- [ ] Run an owner-controlled `/speak` test and listen to the actual Discord audio attachment for clarity, pace and audible output.
- [ ] Run an owner-controlled `/imagine` test and inspect the actual Discord image attachment and returned file type.
- [ ] Complete authenticated Discord OAuth and dashboard journeys: provider-key add/test/remove, Playground, Usage Insights, Template Studio, Marketplace, My Servers and server settings.
- [ ] Verify session expiry, CSRF rejection, account isolation and permission-denied guild actions with owner-controlled test accounts.
- [ ] Verify reminders, credentials, profiles, notes and website staging survive restart; perform backup/restore only against an isolated database copy.
- [ ] Review legal date placeholders and privacy/terms language with the owner; do not invent legal dates or publish unapproved claims.
- [ ] Review pre-existing default-branch CodeQL alerts and run an independent security scan when Daybreak access is available.
- [ ] Review provider-intelligence snapshots manually. Discovery metadata is informational only; no unverified provider may become routable or be described as free without evidence.

## Legacy infrastructure retirement — do not delete yet

- [ ] Inventory the deployed legacy Cloudflare Workers, callback traffic, D1/KV records and any external consumers.
- [ ] Confirm all OAuth users and credentials have a safe migration/revocation path before retiring the Worker or its D1/KV resources.
- [ ] Only after owner-approved migration and a verified Wispbyte-only callback path, remove the legacy Worker deployment workflow/configuration and then retire the Cloudflare resources.
- [ ] `worker_gateway.ts`, `wrangler.toml`, `gateway_oauth.py` and the D1 migration are intentionally retained pending that review; they are not part of the active Wispbyte runtime.

## Repository hygiene

- [x] Remove unused website ZIP exports while retaining `website/ashenai-assets.zip`, which is required by Docker, CI and Discord emoji extraction.
- [x] Keep the bundled website source in the Docker context because `SINGLE_HOST_MODE=1` requires it; exclude design drafts/docs and assert the required pages during image build.
- [x] Add tests that prevent README/reference/prototype pages from entering the public site staging allowlist.
- [x] Align Great Sage voice configuration, docs and speech normalization at `0.65`.
- [x] Replace duplicated/stale task snapshots with this active checklist.
- [ ] Prune merged and superseded Git branches after verifying their PR merge state; retain `main` and any genuinely unmerged work until reviewed.
- [ ] Review old root-level historical audit reports and keep their historical/superseded labels intact.

## Production safety rules

- Wispbyte is the only production host. Do not deploy to Vercel, Cloudflare Pages/Workers, Render or another host.
- Merging a release-ready PR triggers Wispbyte's configured automatic deployment/restart. Do not separately invoke manual deploy/restart without explicit approval.
- Never alter the production database path or data, rotate `MASTER_KEY`, or expose secrets.
- Do not inspect or share Wispbyte console output.
- Do not claim live provider behavior from offline tests or public HTTP 200 checks.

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
