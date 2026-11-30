# Implementation plan and progress

The input pack contained the 13-page architecture brief and the 12-sheet synthetic workbook. The implementation follows the brief's dependency order. This tracker records the delivered modules, checks and deployment boundaries.

| Step | Implementation and dependency | Verification | Status |
|---|---|---|---|
| 1. Audit and ingestion | Inspect workbook types, headers, IDs and foreign keys. Archive source bytes, mapping manifest and SHA-256. Build IST end-of-day historical snapshots before adding operational data. | Golden snapshots for 14/15 March and 11/20 April, Beardo, distinct attempts, stage totals, conflicts and idempotent import | Verified |
| 2. Storage and identity | Initialize SQLite schema, indexes, authorized-deal view, receipt integrity trigger, session membership and role-aware projections. Provision each reviewer in a new space. | Live login, revoked membership, direct API denial, cross-space edits, CSRF and reviewer-only role switching | Verified |
| 3. CRM and commercial inventory | Attach deals and contacts to organizations. Implement register filters, editable records, XLSX import preview, scoped exports, tentative holds and exclusive award checks. | Filtered template round-trip, literal formula-like text, stale records, duplicate submission and competing title signatures | Verified |
| 4. Finance | Store schedules, receipt allocations, pending cash and reversals. Track expenses, commitments, restricted funds, CSR, in-kind and direct grants. Derive dashboard, budget XLSX and analyst values from the same read model. | ₹4L–₹8L cash path, late receipts, refunds, period close, timestamp cutoff, zero organizer cash for direct grants and budget totals | Verified |
| 5. Documents | Build package catalog, revisioned deck and agreement renderers, previews, role-specific approval sequence, expiring shares, revocation and executed-file verification. | Opened every slot's editable presentation and PDF. Checked pitch split, CSR, agreement revisions, approval invalidation and single-winner signing | Verified locally |
| 6. Operations and automations | Add campaign evidence and decisions, receipt timing assistance, working calendars, closure provenance, inbox matching, separate email review stages, task lifecycle, snooze, escalations and durable worker scans. | Reply cancellation, deduplication, opt-out, calendar shift, final-week alert, catch-up, isolated simulated send and retention checks | Verified locally |
| 7. Analyst | Constrain model output to a typed query schema. Query current authorized records. Bind task confirmation to user, role, workspace, deal, instalments and expiry. | Historical follow-up, missing-key setup, permission rejection, confirmation, cancellation, expiry and retry tests using a controlled planner | Adapter implemented; real-provider acceptance pending configuration |
| 8. Interface and release | Connect responsive navigation, settings, forms, evidence views and authorized downloads. Provide WSGI entry point, worker, environment example, Docker Compose and operations guide. | Browser navigation and final dashboard inspection, actual Waitress startup, JavaScript syntax and Compose configuration validation | Local deployment verified |

## Verification record

- **24 automated tests passed.** Five cover the historical benchmark, four cover document generation and fifteen exercise application workflows. The tests use temporary databases, synthetic contacts and no network delivery.
- The supplied workbook SHA-256 is `12e3db14a56dacb3741b2bc67eeff3e74aff7c9fac0fcf7194800d195608b080`. Identical retries collapse 953 interactions to 950, 434 qualification versions to 433 and 230 opportunity versions to 228.
- Two simultaneous executed title agreements produced one transaction success and one conflict. Changing a negotiated fee superseded the previous commercial approval.
- The browser displayed the initial ₹4L actual, ₹4L forecast and ₹4L outstanding. Main navigation was exercised in the reviewer sandbox. The final local dashboard displayed the worker-generated finance alert.
- Dependency installation succeeded from the project requirements and the full suite passed using the newly installed libraries. JavaScript syntax, Python undefined-name checks and Compose configuration validation passed.
- The reviewer is running locally under Waitress at port 8130. Fresh local and Compose installs default to port 8126.

## Deployment boundaries and assumptions

The delivered backend uses Python and SQLite on one host. SQLite's authorized deal view and server-side field projections enforce application access. Direct database access belongs only to the service operator. Database encryption, backups, remote hosting, TLS termination, organization-approved legal terms and live identities require deployment-owner configuration.

The historical view reconstructs end-of-day source state. The reviewer clock controls payment eligibility, milestones and reminder simulation. Rewinding it does not undo subsequent operational edits. The register's UI works from the authorized workspace snapshot; a paginated `/api/leads` interface is available for larger clients. Large-tenant load testing remains outstanding.

Real SMTP and model-provider calls require credentials. Inbound email uses manual capture with provider-ID deduplication and an ambiguous-match queue. Optional OAuth inbox synchronization and third-party e-signature are outside this implementation. Executed documents use authorized PDF upload. The optional LibreOffice conversion path was not exercised. The Docker Desktop engine was unavailable for image startup; the native WSGI deployment was run and checked instead.

Agreement autofill tests cover record provenance, prior draft reuse, constrained AI selection and role isolation. The local key was accepted by OpenAI’s model metadata endpoint. Live generation with workspace-derived content was not exercised during setup.

The sponsor directory test verifies 180 sponsors, 270 contacts and 58 opportunities, as-of filtering, distinct Beardo deals, persistent follow-ups, stale edits and role isolation.

The guided deck builder replaced the long deck form. Sponsorship and CSR walkthrough checks passed for clickable answers, back navigation, deferred fields, review edits, project selection and document-generation payloads.

Completed the workspace navigation and floating analyst update. Overview shortcuts open the opportunity, document and correspondence workflows. Verified the chat launcher and cited deal count in the running reviewer workspace. All 26 Python tests passed. Gemini accepted a function-calling test using an example question without workspace records.

Completed the team and personal dashboard and register views. Added membership-backed assignment choices, personal follow-ups and a team portfolio drill-down. Verified live ownership isolation with two secretary accounts and a marketing head, including self-owned head leads and invalid assignments. All 27 automated tests passed.

Implemented scoped retrieval and cited model synthesis with role and cutoff tests, historical and operational evidence, campaign aggregates and linked deal records. Verified Gemini planning and citation handling with a fictional week-over-week campaign comparison.

Replaced the configured analyst's fixed report routing with a Gemini-led investigative loop, scoped dataset browsing, portfolio aggregation, cutoff calculations and conversational follow-ups. Verified the two-week deadline and follow-up prioritization through the application with real Gemini and an isolated fictional workspace. Regression coverage includes past and future deadlines, omitted cutoff evidence, grouped citations and secretary isolation.

Corrected dated sponsorship cash analysis. Absolute dates, dated follow-ups, and multi-date comparisons bind to individual India-time ledger cutoffs. Forecasts through and after opening use collectible scheduled balances. Tested with Gemini using isolated reviewer records across November and December.

Connected dashboard payment risks, finance rows and document versions to sponsor profiles. Verified sponsor actions, payment schedules, related tasks, register reload and browser Back in the running workspace. Checked escaped bold, nested delimiters, lists, inline code and HTML escaping. All 31 Python tests passed. Expanded README research, sources, assumptions, calculations, prioritization, setup, tools and limitations.
