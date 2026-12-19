# AshenAI — Global privacy and legal readiness

**Status: implementation baseline; not legal certification or launch approval.**
**Repository:** resheeruu/AshenAI
**Review baseline:** 19 December 2026

## Changes in this pass
- Expanded the Privacy Notice with operator identity requirements, processing purposes, conditional lawful-basis language, recipient categories, international transfers, retention gaps, rights/request handling, cookies, children and incident response.
- Improved Terms with limited service-delivery rights for user content, AI-output cautions, privacy-rights preservation, consumer-rights carve-outs, fairer change/suspension language and a non-invented governing-law section.
- Kept legal-review notices. Removing them would create unjustified confidence while material facts remain unverified.

## Product facts reflected from current repository documentation
- Discord bot and same-origin authenticated dashboard; Discord OAuth/PKCE; opaque server-side sessions; CSRF-protected mutations.
- Provider credentials and OAuth tokens are documented as encrypted at rest.
- Personal dashboard inference uses the user's saved provider credential.
- Eligible Discord inference may use the operator-managed OpenRouter free-only fallback; dashboard inference does not.
- Dashboard daily usage aggregates are documented as retained up to 90 days; privacy controls include /retention, /reset, /revoke, /mediareset, /export, /privacy and /deletedata.
- Shared templates, characters, marketplace activity, moderation and installation metadata are processed.
- Current public documentation does not identify the operator's legal name/address, dedicated privacy contact, complete verified subprocessor list, per-category retention schedule, age threshold or transfer-mechanism register.

## Mandatory operator decisions before legal sign-off
1. Publish the operator's legal name, country, service address and dedicated privacy contact. Determine whether a DPO or local representative is required.
2. Confirm controller/processor roles for each data flow, including server administrators and shared-content/marketplace functions.
3. Inventory every enabled provider and infrastructure recipient: Discord, Wispbyte/hosting, OpenRouter, personal-key AI providers, image providers, TTS provider, telemetry/security tools, support and backups. Record data categories, countries, purpose, contract, retention, subprocessors and transfer mechanism.
4. Verify database tables, logs, backups, OAuth/session expiry, audit events, analytics and deletion cascade. Publish category-specific retention periods and implement missing expiry/deletion jobs.
5. Confirm cookie names, flags, lifetimes and whether analytics/third-party scripts are active. Gate non-essential tracking on consent where required.
6. Choose and technically enforce an age policy. Assess child-directed/known-child use, parental consent and age-assurance obligations in target markets.
7. Document lawful bases by purpose and jurisdiction; complete legitimate-interest assessments where relied upon; implement consent records and withdrawal where consent is used.
8. Implement and test request intake, identity verification, access/export, correction, deletion, objection/restriction, opt-out and complaint routing as applicable. Set response SLAs per law.
9. Complete cross-border transfer assessments and binding safeguards where required. Generic provider privacy policies are not a transfer mechanism.
10. Create a breach-response runbook with regulator/user notification decision trees and applicable deadlines.
11. Review marketplace IP/content moderation, reporting/appeals, illegal content handling, transparency and recommender/advertising obligations against platform laws, including the EU DSA where in scope.
12. Confirm consumer terms, refunds if monetized, pricing, renewal, suspension, complaint handling, governing law and dispute process before paid features launch.

## Applicability approach
Do not claim every law applies everywhere. Determine territorial scope, establishment, offering/monitoring, thresholds, exemptions and service role first. Assess at minimum:
- Philippines Data Privacy Act and NPC issuances for the operator and covered processing.
- EU GDPR and UK GDPR where territorial scope is met, including Article 3, transparency, lawful bases, rights and Chapter V transfers.
- California CCPA as amended by CPRA only if statutory scope and thresholds are met.
- US COPPA if the service is directed to children under 13 or has actual knowledge it collects their personal information.
- Brazil LGPD, Canada PIPEDA/provincial laws, Singapore PDPA, Australia Privacy Act and other national/state regimes when their scope tests are met.
- EU DSA and AI-specific rules only after assessing service classification, establishment/targeting, role, scale and relevant commencement dates.

## Acceptance criteria
- Public claims match implementation and provider contracts.
- Every processor/subprocessor and international data flow is documented.
- Rights requests are tested end-to-end, including deletion propagation and exceptions.
- Retention periods are enforced, not merely promised.
- Consent and cookie controls are technically enforced where required.
- Operator identity/contact and governing law are completed and counsel-approved.
- Automated tests cover published claims and privacy controls.
- Qualified counsel in the operator's home jurisdiction and key target markets signs off before public launch or monetization.

## Official research starting points
- GDPR Regulation (EU) 2016/679: https://eur-lex.europa.eu/eli/reg/2016/679/oj/eng
- California Attorney General, CCPA: https://oag.ca.gov/privacy/ccpa
- Philippines National Privacy Commission: https://privacy.gov.ph/
- Philippines NPC Advisory 2024-01, model clauses for cross-border transfers: https://privacy.gov.ph/wp-content/uploads/2024/06/Published-NPC-Advisory-No.-2024-01-Contractual-Clauses-for-Cross-Border-Transfers_30May24.pdf
- US FTC COPPA resources: https://www.ftc.gov/business-guidance/privacy-security/childrens-privacy
- UK ICO right to be informed: https://ico.org.uk/for-organisations/uk-gdpr-guidance-and-resources/individual-rights/individual-rights/right-to-be-informed/
- Brazil ANPD: https://www.gov.br/anpd/pt-br
- Canada OPC: https://www.priv.gc.ca/
- Singapore PDPC: https://www.pdpc.gov.sg/
