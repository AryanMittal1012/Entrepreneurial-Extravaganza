# Entrepreneurial Extravangza

A full-stack sponsorship operations app for the Bengaluru festival on 4–6 December 2026. A Python WSGI service, a persistent SQLite database and a responsive browser interface support the historical CampusFest benchmark, the invite-only operating team and a separate editable simulation for each reviewer.

[Setup instructions](#setup-instructions) · [Research and data sources](#research-and-data-sources) · [Prioritization framework](#prioritization-framework) · [Detailed calculations](#detailed-calculations) · [Known limitations](#known-limitations)

## Research and data sources

The design follows the festival brief’s central distinction between a sponsor agreeing to a package, a verified signature, and cash available before opening. The historical analysis reconstructs the latest eligible record at the chosen cutoff using stable brand, opportunity, campaign and interaction IDs. The supplied materials support descriptive comparisons. They contain no controlled experiment or observed attendance lift attributable to sponsor outreach.

| Source | What it contributes | Where to inspect it |
|---|---|---|
| [Architecture brief](Entrepreneurial_Extravangza_Architecture.pdf) | Festival dates, commercial workflows, roles, package inventory and decision checkpoints | Team dashboard, Finance, Campaigns & calendar |
| [CampusFest workbook](Sponsor%20Dataset.xlsx) | Synthetic 2025 evidence across 12 worksheets. The final directory includes 180 sponsors, 270 contacts and 58 opportunities. | Past Sponsor Contacts & Deals → Benchmark & sources → Import audit |
| Operational records | Team-entered opportunities, activities, agreements, schedules, receipts, reversals and assignments in the current workspace | Lead register, document generator, Finance and Inbox & tasks |

At the 20 April 2025 historical cutoff, 60 brands were qualified against a target of 55. There were 24 confirmed partnerships and ₹20 lakh in confirmed cash-type value. Collection timing cannot be inferred from that workbook. In live operations, the receipt ledger supplies the missing evidence.

## Planning assumptions

- Dates use India time. The seeded event opens on 4 December 2026. The reviewer starts on 30 November with a fictional portfolio. Live users enter their own sponsors and terms.
- One primary acquisition campaign owns each deal. A payment-timing assist can be recorded separately. The marketing head sees the team portfolio. A secretary’s current commercial analysis uses their assigned organizations.
- Inventory prices bound the value of the available rights. Stage weights are planning assumptions, and signed schedules assume payment on the recorded collectible dates. Neither gives a guaranteed receipt.

## Prioritization framework

Use the dashboard to identify a payment or signature at risk, then open the sponsor to inspect the next action, owner, documents and instalments. Campaign decisions use the observed signals below. D is opening day.

| Campaign and planning budget | Evidence to inspect | Decision |
|---|---|---|
| Headline introductions · ₹10,000 | 12 introductions, five budget-holder meetings and two priced proposals | Investigate the first weak transition. Activate alternate buyers for unsigned major rights at D−14. |
| Prepaid packages · ₹5,000 | Paid bookings following ten offers | Two paid bookings support expansion. One prompts five more prospects. Zero calls for an offer and audience review. Prioritize closing or prepayment at D−7. |
| Procurement · ₹2,000 | Verified finance routes among the first five interested buyers | Seek four verified routes. Request an authorized advance when the payment falls beyond cutoff. |
| Founder sessions · ₹8,000 | Eight tailored offers, three budget conversations and a priced proposal | Review access to a budget owner if conversations lag. At D−28, activate an alternate buyer if no priced proposal exists. |
| Hosted challenge · ₹5,000 | Budget owner, fee, landing-page owner, written commitment and launch date | Check readiness at D−35. At D−28, stop build spending when written commitment or a launch date is missing. |

The campaign screen records the head’s decision separately from the suggested action. [Decision rules](decisions.py)

## Setup instructions

From this directory, use Python 3.11 or newer. On Windows PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python manage.py init
.\.venv\Scripts\python manage.py serve --port 8126
```

On macOS or Linux use `python3 -m venv .venv` and `.venv/bin/python` for the remaining Python commands. Open [the local app](http://127.0.0.1:8126). Select **Open reviewer sandbox**. No credentials are needed for a new isolated reviewer workspace. The local development server binds to loopback. In a second terminal run `python manage.py worker` using the same environment. A manual pass is available in **Campaigns & calendar** or via `python manage.py tick`.

Initialize the first live organizer with `python manage.py create-admin --username organizer`. Enter the initial password at the hidden prompt. Sign in through **Team sign in**, then create individual accounts in **Administration**. Give each sponsorship secretary an individual account. The marketing head can open the team register, select a team member on the dashboard to see their portfolio, and assign organizations using the sponsorship lead selector. New opportunities default to the signed-in team member. The personal register shows only records assigned to that secretary. Live attribution and designated signatories use usernames. Reviewer personas also recognize their role names as assignees. A login or role change takes effect on the next authenticated request.

## Five-minute review

1. On the **Team dashboard**, observe ₹4L actual, ₹4L outstanding and ₹4L signed forecast at the 30 November simulation clock. The signed pitch sponsor has an ₹8L agreement, split between the organizer fee and the winner purse.
2. Open **Workspace settings → Switch reviewer role → Finance**. In **Finance**, revise the unpaid purse instalment from 11 December to 1 December. Forecast becomes ₹8L while actual remains ₹4L.
3. Advance the simulation clock to 1 December. Post ₹4L against the purse with that date. Reload the page. Actual and forecast are ₹8L, outstanding is zero, and the restricted cash received is ₹4L. Export the budget and compare its Summary tab. Use a reversal with a reason for corrections.
4. Switch to event delivery and inspect assigned tasks and the task-only export. Switch to marketing head and open **Past Sponsor Contacts & Deals**. Change the snapshot to 14 March 2025 and then 15 March. Qualified brands move from 53 to 55 and their goal from 40 to 55. Search source records to see the evidence.
5. With a model credential configured, ask which balance is at risk before editing its date, then ask why. Request a finance call, inspect the proposal, and confirm it. A cancelled proposal creates no task. Reset in **Workspace settings** to repeat the exercise. For the late-payment case advance to 12 December and post the purse on 11 December. Pre-opening cash stays ₹4L.

## Operations and access

Select a sponsor in the register, a dashboard payment risk, a Finance row or a document version’s sponsor column. Its profile shows the responsible team member, next action, related tasks, payment schedule and documents available to your role. Use the profile to log a conversation or prepare a deck or MoU with the opportunity already selected. Main workspace pages support bookmarks and browser Back and Forward.

| Role | Authorized work |
|---|---|
| Organizer | Live membership administration, calendars and historical data. Finance posting requires a finance account. |
| Marketing head | Team pipeline, goals, budgets for planning, campaign decisions, commercial review, offers and sharing. |
| Sponsorship secretary | Assigned accounts, negotiations, contact permission, drafts, correspondence, filtered and minimized exports. |
| Finance | Signed deals, ledger, payment dates, reversal reasons, expenses, budget revisions, restricted cash and agreement finance review. |
| Legal / designated signatory | Assigned agreement review and verification of an uploaded, executed PDF. |
| Event delivery | Assigned tasks, deliverables, and an export containing assigned task fields. |
| Sponsor guest | An explicitly shared, expiring single-version PDF link. |

Change roles only in the reviewer sandbox. The service scopes each request using the current membership and workspace. Membership removal invalidates access. Shares expire after 24 hours and may be revoked earlier. Downloaded copies persist independently. Files, approvals and the source workbook are served through authorized endpoints. An administrator who can read the SQLite file or its backups can read private records. Keep both outside public web roots and restrict filesystem access to the service account.

**Pipeline and inventory.** Search, filter, sort, save a view, edit a deal, assign its owner or propose a task. The inventory contains 26 scoped rights across 12 package types. A proposal can compete for a slot. Awarding a slot, recording execution and creating instalments occur in the same write transaction. Cancellation releases the slot and opens a finance review. XLSX imports preview stable-ID changes, reject formulas and stale versions, and provide row-specific errors before applying all rows in a transaction.

**Document locker.** Generate a PowerPoint deck or Word agreement with a matching PDF. An incomplete agreement stays in draft. New unexecuted revisions supersede older ones. Commercial, finance and assigned signatory approvals precede marking an agreement as sent. A designated signatory verifies the executed file before the signed stage. The local template version is defined in `documents.py`. Organization counsel and finance must review the template and proposed terms before live use.

**Inbox and calendar.** Manual logs capture replies, refusals, bounces, out-of-office returns and opt-outs. A later reply cancels the open thread reminder. Simulation uses synthetic contacts and never sends email. The worker checks due tasks and expiring holds and processes explicitly approved and queued live messages. A send whose delivery cannot be established stays in **delivery unverified** for human reconciliation. Calendar exceptions carry source and verification date.

## Detailed calculations

| Measure | Calculation |
|---|---|
| Cash by a past date | Sum signed receipt postings (including negative reversals) and still-unallocated bank intake through the end of the requested local date. Once allocated, the receipt replaces the pending intake. |
| Forecast by a future date | Cash received through the workspace clock plus unpaid collectible instalments expected and available by the requested date. Subtract pending allocations from the same deal’s unpaid balance before adding it. |
| Available unrestricted cash | Pre-opening cash minus restricted receipts, unallocated receipts, paid expenses and remaining commitments. |
| Historical reply rate | Eligible distinct outbound attempts with a linked reply divided by eligible distinct outbound attempts. An empty denominator is unknown. |
| Historical stage conversion | Distinct opportunities reaching the next stage after the starting stage divided by distinct opportunities reaching the starting stage. Use only events eligible by the cutoff. |

**Worked example.** At the initial reviewer clock, Juniper Foundry has an ₹8 lakh signed deal. The organizer received ₹4 lakh on 20 November. A restricted ₹4 lakh winner-purse instalment is due on 11 December. Cumulative cash was ₹0 by 19 November and ₹4 lakh by 20 November. The signed-schedule forecast is ₹4 lakh through 4 December and ₹8 lakh through 11 December if the purse arrives on schedule. The restricted half must fund its designated purpose.

**Pipeline example.** A ₹4 lakh unsigned proposal at the proposal-sent stage contributes ₹2 lakh to weighted pipeline (₹4 lakh × 50%) and ₹0 to signed forecast. See the operating rules below for other weights.

All operational money fields are integer INR paise. Displays and workbooks convert at the boundary. The initial planning cutoff is immediately before midnight entering 4 December in Asia/Kolkata. Organizers can configure an opening instant with a UTC offset. Timestamp inputs preserve the instant. A date-only receipt on opening day is excluded from pre-opening actuals.

- Actual pre-event cash sums posted commercial receipts and reversals through the selected clock date that qualify before opening. Unapplied bank receipts appear in pending allocation. They reserve forecast headroom for the same sponsor and are withheld from unrestricted cash until finance classifies them.
- Signed outstanding sums unpaid instalments. Signed forecast adds eligible collectible unpaid instalments expected before opening to pre-event actuals. Stale overdue and calendar-blocked instalments require finance review.
- Available unrestricted cash subtracts restricted pre-event receipts, paid expenses and outstanding commitments from pre-event cash. Transitioning a commitment to paid removes it from the remaining commitments. CSR and direct grants use separate project records. Direct-to-startup grants generate zero organizer receipts.
- Weighted pipeline uses explicit stage assumptions of 20% interested, 35% decision-maker reached, 50% proposal sent and 75% MoU pending. Other open stages receive zero weight. The ₹109L inventory capacity, including ₹8L restricted prizes, is separate from approved cash goals.
- The five planning campaign budgets total ₹30,000. A deal has one primary acquisition campaign. Historical outreach counts, distinct attempts and linked reply denominators use source IDs.
- The only supplied underlying dataset is the synthetic **Sponsor Dataset.xlsx**. `manage.py init` imports all 12 sheets, stores original bytes, worksheet mapping, SHA-256 hash, row references, diagnostics and UTC-normalized timestamps. Same-ID identical rows collapse. Conflicting payloads are quarantined. Reimporting an identical file is idempotent. `python history.py var/operations.sqlite3` prints the mapping manifest. The head or organizer can download the archived source through Past Sponsor Contacts & Deals.
- `storage.migrate` initializes versioned schema and indexes. Startup applies initialization before serving. `storage.seed` provisions inventory and scenario assumptions. Only reviewer workspaces receive synthetic deals and receipts. The other source-pack titles mentioned in the architecture were absent from the project directory.

**Past Sponsor Contacts & Deals.** Search the CampusFest directory by organization, sector, contact, role, campaign or deal. Each sponsor profile shows its contacts, separate opportunities, recorded values, stage changes and interaction history at the selected cutoff. Shortlist a sponsor or save a dated follow-up note. **My shortlist** and **Follow-ups due** retrieve saved work for the current user, role and workspace. Reviewer account owners and sponsorship heads can start a new opportunity from a profile, with fresh commercial terms and consent. Source data and historical totals remain independent of these actions.

**Deck assistant.** Choose an opportunity and a sponsorship or CSR deck. Answer one question at a time using a suggested answer or your own wording. Existing instalments fill the sponsorship payment schedule automatically. Use Back or edit individual answers on the review screen before generating the editable deck and PDF.

Open the floating analyst button at the bottom right of any workspace page. Choose a suggested question or type your own. Expand View sources to inspect the records behind an answer.

For dated cash questions the chat shows cumulative receipts for a past date or the signed-schedule forecast for a future date. Numeric dates use day/month/year. The forecast includes eligible instalments through the selected date, including post-opening instalments when applicable. Each date in a comparison has its own calculated total.

## Additional operating controls

- Finance can revise campaign budgets, document a separate campaign's payment-timing assistance, post split receipts, reconcile unapplied cash, record in-kind support and close a reconciled period. Closing blocks backdated receipt postings and reversals. Pending allocations must be resolved first.
- Campaign staff record observed buyer outcomes against a specific opportunity. The campaign view distinguishes evidence, suggested action and the head's recorded decision. The worker puts calendar and signature risks into a deduplicated internal queue with acknowledgement and snooze.
- An organizer can set a correspondence retention period. Worker passes redact eligible excerpts and message bodies. Head and account owners can archive closed opportunities. Finance can grant a time-limited task budget to its assignee.
- In an agreement, optional structured instalments accept a JSON array of objects with `amount` in integer paise, an ISO `expected` date or offset-aware timestamp, and a Boolean `restricted`. Totals must reconcile with the negotiated price and restricted amount. Without a structured schedule, execution uses the deal due date and separate fee and prize allocations.

## Tools used

| Layer | Implementation |
|---|---|
| Browser | HTML, CSS and vanilla JavaScript with native dialogs, responsive navigation and role-aware controls |
| Application and storage | Python WSGI, Waitress and SQLite with transactional writes and a separate worker |
| Workbook ingestion and export | openpyxl and XlsxWriter |
| Documents | python-docx and python-pptx for editable files, ReportLab for PDFs and pypdf for PDF handling |
| Analyst | Gemini via a server-side function-calling API, BM25 retrieval over authorized fields, and server-calculated cash checkpoints |
| Deployment and checks | PowerShell local launcher, Docker Compose, Python unittest and Node.js frontend checks |

## Configuration and external services

Use the process environment or a secret manager. The standalone server does not automatically load dotenv files. The Compose setup reads project `.env` values for interpolation. Copy `.env.example` to `.env` for local Compose use and keep it out of version control.

| Setting | Purpose |
|---|---|
| APP_DB | SQLite path, default `var/operations.sqlite3`. Web and worker must share the same local volume. |
| PUBLIC_ORIGIN, COOKIE_SECURE | Set the exact external HTTPS origin and `COOKIE_SECURE=1` when served behind TLS. |
| MODEL_API_KEY, MODEL_BASE_URL, MODEL_NAME | Server-side OpenAI-compatible Chat Completions provider with function calling. Default base is the OpenAI v1 endpoint. Common reports query the workspace directly. Free-form interpretation uses the configured provider. Configure approved provider data handling before enabling it for live business questions. |
| MAIL_ENABLED, SMTP_HOST, SMTP_PORT, SMTP_FROM | Set `MAIL_ENABLED=1`, an authorized sending domain, approved sender and TLS SMTP endpoint (default port 465) to enable explicitly queued live sending. |
| SMTP_USERNAME, SMTP_PASSWORD | Provider credentials if required. Verify sender identity, SPF/DKIM and organizational authorization with the mail administrator. The worker must share the web configuration. |
| OFFICE_CONVERTER | Optional absolute path to LibreOffice soffice. Otherwise the PDF renderer uses the same frozen content as the editable file. |

For the local Windows server, run `./server.ps1 -Provider Gemini -ConfigureKey` for Gemini or `./server.ps1 -Provider OpenAI -ConfigureKey` in PowerShell to set or rotate the model key at a hidden prompt. Then run `./server.ps1 -PythonExecutable ./.venv/Scripts/python.exe -Port 8126`. The launcher decrypts the project-scoped key with Windows user encryption and supplies it to the server process. The encrypted file lives under the ignored var directory. Restart the server after rotating the key.

The MoU editor automatically fills supported fields from the selected deal, inventory, payment schedule, assigned deliverables and accessible agreement versions. It shows the source for each field and puts unresolved terms first. **Fill with AI** sends redacted descriptive clause candidates to the provider for selection. The server accepts only choices from those candidates and preserves manually edited text. Identities, payment amounts, signatures and tax terms stay outside this model request.

When Gemini is configured, the chat runs a multi-step investigation. Small workspaces supply the visible operational evidence in one pass. Larger workspaces supply a dataset catalog and ranked evidence. Gemini can browse additional pages, search individual datasets, compare complete sponsorship portfolios, calculate dated cash checkpoints, and query the CampusFest archive as of a chosen date. It writes its own answer with numbered citations. Relative deadlines use the configured event opening and India time. Follow-ups include the previous two user questions and refreshed source references. The server rechecks evidence after provider calls. Without a configured provider, common operational reports are available locally.

Current evidence includes pipeline, campaign outcomes, payment schedules, receipts, workload, document status, and planning data. Historical retrieval respects the selected cutoff. The provider receives selected facts including sponsor names and amounts. Private notes, raw correspondence, contact addresses, uploaded document contents and secrets are excluded from the retrieval projections. The model can still misinterpret evidence; numbered references let the team check its conclusions. Search runs in-process and needs no additional hosted database. User confirmation is required for a task preview and expires after ten minutes or a relevant record change. A provider cannot issue SQL, post receipts, approve agreements or send correspondence.

## Single-host deployment

```sh
docker compose up --build -d
docker compose exec web python manage.py create-admin --username organizer
docker compose ps
```

Compose initializes the shared persistent volume, starts Waitress and runs the independent worker. It binds the web port to 127.0.0.1:8126. Configure an HTTPS reverse proxy for remote access, request-size limits, and private access logging that omits share URLs, headers and request bodies. Set the public origin and secure-cookie mode before inviting live users. A basic health check is available at `/health`.

For a service-manager deployment, run `python manage.py init` once, then `waitress-serve --listen=127.0.0.1:8126 --threads=4 app:application` and `python manage.py worker` as separate supervised services. Use an encrypted local volume and encrypted backups. Back up a running SQLite database with its backup API or the SQLite CLI `.backup` command. Restore to a separate location and validate the imported manifest and receipt totals before switching the service over. Do not place the WAL database on network storage. Run `python manage.py purge-demo` periodically under your retention policy to remove abandoned reviewer workspaces with no valid session.

## Verification

```sh
python -m unittest discover -v
node --check static/app.js
```

See [the implementation tracker](PLAN.md) for release evidence, integration status and remaining gaps. The tested deployment is a local WSGI app. A remotely hosted instance, live model calls, SMTP delivery, LibreOffice conversion and the container build require verification in the destination environment.

## Known limitations

- Historical partner values measure commitments. The workbook provides no bank ledger, so historical collected cash and incremental campaign lift remain unknown.
- The reviewer clock changes reporting cutoffs. Moving it backwards does not undo edits or recreate earlier versions of every operational field.
- The analyst can misinterpret records. Inspect its citations and the date-specific calculation before making funding decisions. The model receives selected business facts. Private notes, credentials and raw message bodies stay outside the retrieval projections.
- Incoming mail is captured manually. Executed agreements require an authorized PDF upload. OAuth inbox synchronization and external e-signature are separate integrations.
- Deployment targets a single host with local SQLite storage. Large-tenant load testing and production recovery drills remain outstanding. Real Gemini calls have been checked with fictional reviewer data. SMTP delivery, optional LibreOffice conversion and Docker startup still require deployment-environment verification.
