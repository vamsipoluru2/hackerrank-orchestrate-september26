# Buy or Wait? Architecture and financial engine audit

Scope covers the Windows worktree on November 28, 2026. This is a local Git snapshot and code audit with offline evaluations. The application, schema, configuration, and existing fixtures were read-only during the audit. Temporary CSV outputs were generated separately from the saved predictions.

## 1. Executive summary

Buy or Wait? has two implemented entry points. The hackathon CLI derives a 90-day forecast from supplied CSVs and files. The local website collects confirmed financial facts, stores them in PostgreSQL through Java, and sends a versioned JSON snapshot to Python. Both call the same Python decision core. The command line supports multiple payment strategies. The site's structured contract currently supports full-payment timing.

The current code reproduced 250 predictions and 25 public sample predictions offline. The independent daily replay checked all 250 safe-to-pay amounts and the minimum reserve for all 190 proposed schedules, using forecast cash flows supplied by the engine. **The major financial gap is the forecast itself.** Seventeen public sample amounts remain too high. Normalized absolute error improved from **12.43% to 7.43%**, while six-field matches stayed at **4/25**. Three of the 190 schedules recommend waiting beyond the requested deadline, an observable conflict with a strict reading of the specification. Payment timing, forecast assumptions, and scoring should be addressed before expanding the product.

The offline planner chose the labeled option in 36/36 narrow synthetic cases. Qwen achieved 12/36 and SmolLM2 achieved 0/36. Live Claude performance is unmeasured. The local preview is implemented, including password sign-in, refresh, account-scoped facts, and the interactive landing page. Production deployment, live provider validation, and independently labeled forecast accuracy remain open. [Sample scorer](../../code/evaluation/tools/compare_samples.py#L18) · [Decision core](../../code/decision_core.py#L328) · [Planner results](../../code/evaluation/tools/PLANNER_MODEL_COMPARISON.md#L16)

## 2. Repository architecture and original challenge

### Git state and provenance

| Local ref or commit | Meaning |
|---|---|
| `vamsi-build` at `ebdbfd2` | November 5, 2026 commit labeled “updated problem statement.” One commit ahead of local tracking ref `origin/vamsi-build` at `d8f4d9b`. |
| `d8f4d9b` | November 5 website and engine integration. |
| `fe6399f` | September 21 merge from the upstream challenge repository. |
| `896a1cb` and `f51686c` | September 13 output reproducibility and initial submission. |
| `4ccc64c` and `1aa55d6` | September salary lifecycle, resumed income, and ledger/projection deduplication work. |
| `5b33b25` and `ca50451` | September fixed-interval recurrence threshold and forecast deduplication. |

The pre-audit working tree has 40 modified tracked paths and 21 untracked paths. Edits span CSV calculations and outputs, Python service and planner, Java controllers and migrations, and the React landing page and tests. This report describes that worktree, including uncommitted files. The ahead count refers to the local remote-tracking ref. GitHub and the submission portal were outside this local verification.

At `896a1cb`, the challenge layout already contained the root instructions, `code/`, `dataset/`, and `output.csv`. The later `product/` tree contains the React/Three.js site, Java API, Compose, launchers, and product notes. The original engine directory now also contains the structured adapter, HTTP service, and purchase planner. `docs/archive/java-learning/PurchaseChecker.java` is a standalone learning file outside the runtime. [Repository layout](../../README.md#repository-map) · [Product and engine integration notes](../../product/docs/engine-integration.md)

### Runtime entry points and versions

| Surface | Entry point and reproducible commands | Dependencies and declared versions |
|---|---|---|
| Batch engine | `python code/main.py --dataset-dir dataset --requests requests.csv --output <path>`. For samples use `--requests sample_requests.csv`. | Python standard library, CSV, Decimal, dated FX, optional evidence transport via stdlib HTTPS. |
| Private engine | `python -m pip install -r code/requirements-service.txt`, then `python code/engine_service.py` with its service credential in the environment. | Python service lock notes CPython 3.14.5. Flask 3.1.3, Waitress 3.0.2, Werkzeug 3.1.9, Jinja2 3.1.6, Click 8.5.0, Blinker 1.9.0, ItsDangerous 2.2.0 and MarkupSafe 3.0.4. |
| Java API | `product/backend/mvnw.cmd spring-boot:run` from the backend directory. Use `mvnw.cmd test` or `mvnw.cmd --batch-mode verify`. Launchers are `start-local.ps1` and `start-engine-local.ps1`. | Java 21, Spring Boot 3.5.3, wrapper Maven 3.9.11. Web, Security, OAuth2, Mail, Validation, JPA, Actuator, Spring Session JDBC, PostgreSQL driver, Flyway, Springdoc 2.8.9, Nimbus via Spring dependencies, and Spring Boot/Security test libraries. |
| React website | `npm ci`, `npm run dev`, `npm test`, `npm run build`, `npm run test:browser` from `product/frontend`. | Locked React and React DOM 19.3.1, Vite 6.4.4, React plugin 4.7.0, TypeScript 5.7.3, Three.js 0.187.0, Lucide React 0.468.0, and Playwright Core 1.65.1. |
| PostgreSQL and routing | `docker compose -f product/compose.yaml -f product/compose.local.yaml up -d db` for host-side Java. The base Compose file also builds Java and the Nginx-hosted website. | PostgreSQL image `16-alpine` with a named data volume. Local override binds PostgreSQL to loopback. Base Compose has no Python service, so forecasts require separate engine startup and Java configuration. |

The Java entry class is `com.buyorwait.BuyOrWaitApplication.main`. The browser entry is `src/main.tsx`, which mounts `App`. Vite sends `/api` to local Java on 8080. The production frontend image routes API requests through Nginx to the Compose `api` service. The loopback preview uses Spring's `local-preview` profile and can enable the Python engine. [Runbook](../../product/backend/README.md#L253) · [Maven manifest](../../product/backend/pom.xml) · [Frontend lock](../../product/frontend/package-lock.json) · [Python requirements](../../code/requirements-service.txt) · [Compose](../../product/compose.yaml) · [Vite](../../product/frontend/vite.config.ts) · [Nginx](../../product/frontend/nginx.conf)

### Application directory map

| Path | Contents |
|---|---|
| Root | Original challenge documentation, agent instructions, generated submission prediction snapshot, local launch documentation, and CI workflow. |
| `dataset/` | Participant-facing CSVs and 16 PNG evidence files under `media/images/`. |
| `code/` | Python data loader, evidence cache/extractors, financial calculation, adapter, HTTP server and model transport. `tests/` covers core and CSV behavior, `service_tests/` covers transport, and `evaluation/` contains benchmark tools, results, and synthetic cases. |
| `product/backend/` | Maven and Docker entry points, user/finance/engine/security Java packages, Flyway migrations and profile config, tests and verification scripts. |
| `product/frontend/` | React app, financial facts and historical forecast UI, Three.js landing example, API helper, Vite/Nginx, and Node/browser tests. |
| `product/docs/` and `java-learning/` | Integration notes and a separate Java practice program. |

The complete source and fixture inventory is in the appendix.

### What HackerRank supplied

| Provided input | Dataset rows | Purpose |
|---|---:|---|
| `requests.csv` | 250 | Requests to predict. Includes request ID, user, date, type, requested amount, deadline, partial-payment flag, and request text. |
| `sample_requests.csv` | 25 | Public examples with completed expected output fields. These request and user IDs are disjoint from the evaluation set in this checkout. |
| `financial_profiles.csv` | 275 | Home currency, opening balance, reserve, priorities, protected categories, flexible categories, and allowed methods/term. |
| `financial_events.csv` | 25,342 | Dated historical and future events with amount, direction, status, currency, category, flexibility, and links to prior lifecycle events. |
| `exchange_rates.csv` | 134 | Fixed dated FX. The specification calls for the settlement-date rate and stated pair direction. |
| `request_payment_options.csv` | 790 | Options with amount, term, first date, interval, fee, and total. |
| `messages.csv` | 215 | Supplemental evidence linked to the user and sometimes a request or an exact event. |
| `images.csv` plus PNGs | 16 | Evidence mapped by image ID. Resolve linked missing amounts from image facts. |
| `output.csv` inside `dataset/` | 250 | Organizer template. The root `output.csv` is the generated prediction artifact. |

The submission implemented the batch entry point, cash-flow and payment logic, local evidence caches and extractors, and CSV writing. Required output order is `request_id`, `amount_safe_to_pay`, `affordability_status`, `recommended_payment_method`, `payment_plan`, `earliest_date_for_full_payment`, `spending_changes_needed`, `decision_explanation`. Supported strategies are full payment, a two-payment partial schedule, supplied installments, waiting for a full payment, and recommending against proceeding. Spending changes may stop or reduce eligible flexible recurring expenses, at most three, while preserving protected categories. The cap is the request amount, and the baseline calculation excludes optional spending changes. Every accepted projected payment must preserve the reserve over the 90-day window. [Dataset and schema](../../problem_statement.md#L27) · [Output contract](../../problem_statement.md#L80) · [Payment rules](../../problem_statement.md#L115) · [Safety and ranking](../../problem_statement.md#L176)

The specification describes hidden ground truth and lists expected scoring dimensions, including usefulness and consistency of explanation. It supplies no formula, official tolerances, weights, or accessible labels for the 250 requests. Required submission artifacts also include the runnable code, chat transcript and token/cost report. The local six-field score below uses a repository comparator. [Evaluation criteria](../../problem_statement.md#L211) · [Submission requirements](../../problem_statement.md#L225)

## 3. Financial engine data flow

### Trace of public request 10

The input requests INR 266,700 and supplies an INR 750,155 opening balance and INR 225,400 reserve. The loader joins the request, profile, events and cached message evidence by identifier. The historical ledger includes paid platform earnings, and the cached message record identifies future income as unconfirmed. The current recurrence filter excludes inferred future platform payouts. The detected regular debits and an INR 10,470.90 weekly protected groceries allowance enter the forecast. Transport has seven eligible transactions in the last eight weeks so it does not qualify for the allowance. The lowest projected balance is INR 240,235.47 on March 6, 2025. Subtracting the reserve yields INR 14,835.47. The user accepts partial payment and installments. No eligible validated option funds the full amount, so the recommendation is `not_recommended`. The label is INR 12,700, leaving an unexplained INR 2,135.47 difference. [Public samples](../../dataset/sample_requests.csv) · [Batch orchestration](../../code/main.py#L108) · [History and allowance](../../code/events.py#L520) · [Saved sample prediction](../../code/evaluation/sample_output.csv)

### Implementation by step

| Component | Actual algorithm |
|---|---|
| CSV parsing and normalization | `load_dataset` reads UTF-8 CSVs and builds indexes by user, request, event and link. Typed `Profile`, `Event`, `Request`, `PaymentOption`, `Message`, `ImageRef` validate core fields. `parse_decimal`, `parse_date` and the individual loaders normalize input. `run` resolves blank image-backed amounts first and writes one ordered row per requested ID. [Loader](../../code/data_loader.py#L35) · [Joined loader](../../code/data_loader.py#L391) · [CLI](../../code/main.py#L161) |
| Historical cash and direction | `build_user_financials` uses the supplied opening balance. `normalize_event` converts debits to negative and credits to positive amounts and records settlement dates. `build_future_flows` admits flows strictly after the request through day 90. Historical settled flows inform recurrence and weekly estimates. They are already reflected in the opening balance. [Normalization](../../code/events.py#L257) · [Cash flow preparation](../../code/main.py#L73) |
| Income and expenses | `normalize_event` excludes failed, cancelled, unrealized/noncash and pending credit rows, while keeping scheduled and pending debits. Explicit scheduled credits enter on their dates. The recurrence scan excludes refund/investment-sale/windfall income and descriptions indicating bonus, commission, gig and similar payouts. This is a description rule over tagged records. [Income and recurrence filter](../../code/events.py#L327) |
| Essential and discretionary spending | The profile supplies protected categories and categories permitted for cuts. Expense direction and category come from the ledger. The base forecast includes ordinary recognized obligations. `_candidate_change_actions` uses allowed categories, event flexibility, recurring identification and minimum amounts. Protection overrides optional savings. [Profile fields](../../code/data_loader.py#L111) · [Eligibility](../../code/plans.py#L193) |
| Recurring income and expenses | `_detect_regular_series` groups by category and exact description. It requires three settled observations known as of the request. A monthly pattern uses equal days of the month and 25–31 day gaps. The fallback uses the median of fixed day gaps and a 35% deviation bound. It uses maximum historical debit amount and minimum credit amount. `project_recurring_cashflows` rolls the cadence forward through the horizon. [Detector](../../code/events.py#L315) · [Projection](../../code/events.py#L592) |
| Irregular expenses | `build_user_financials` takes settled spending in the last 56 days for protected groceries, transport, dining, shopping and entertainment outside detected debit series. It requires at least eight transactions over four active weeks. `project_protected_spending` reserves at the beginning of the week, subtracts qualifying known ledger debits in that bucket, rounds the estimated allowance up to cents, and prorates the final partial week. [Allowance eligibility](../../code/events.py#L561) · [Weekly projection](../../code/events.py#L640) |
| Salary lifecycle and evidence | `_lifecycle_cap_date` caps/pivots the dominant employment stream using later descriptions and surrounding amounts/dates. `get_message_facts` loads cached/rule-extracted facts, and `apply_facts_to_flows` applies the confirmed conflict winners, such as salary changes, endings, confirmed income, and event amendments. `resolve_blank_amounts` applies validated image facts to linked events. [Salary lifecycle](../../code/events.py#L416) · [Message facts](../../code/message_extraction.py) · [Conflict handling](../../code/facts.py#L145) · [Evidence application](../../code/facts.py#L215) · [Images](../../code/main.py#L80) |
| Scheduled duplicates | `deduplicate_recurring_projections` retains the real ledger rows and suppresses projections with the same date, category and direction. It ignores series identity and amount. One ledger key can remove several projections. [Deduplication](../../code/events.py#L667) |
| Refunds and transfers | Status, direction and cash state matter. Pending refunds are excluded and settled historical movements are not replayed. Linked event IDs are retained. `refund_status`, `transfer_wash`, and `investment_non_cash` are generally informational under `ACTIONABLE_FACT_TYPES`. The code does not infer a general exact transfer reconciliation from the links. [Cash normalization](../../code/events.py#L257) · [Actionable fact set](../../code/facts.py#L108) |
| Currency | `FxConverter.convert` multiplies `Decimal` amounts using the requested settlement date. Graph routing uses shortest paths, inverse rates and the latest on-or-before quote. When a pair has no quote yet, the code uses its first later quote. This is a fallback beyond the strict dated-pair rule. [FX converter](../../code/fx.py) |
| Cash checkpoints and today's safe amount | `build_timeline` sorts future flows. `Timeline.checkpoints` checks before and after credits on each date with debit-first enabled. `amount_safe_to_pay` subtracts the reserve from the minimum balance, floors at zero and caps at request amount. `fmt_amount_safe_to_pay` rounds down when serializing the safe amount. [Simulator](../../code/simulate.py#L54) · [Amount and formatting](../../code/simulate.py#L106) · [Rounding](../../code/decision_core.py#L71) |
| Earliest full payment | `earliest_date_for_full_payment` first rejects a baseline reserve breach. In debit-first mode it tests checkpoint dates for a full payment. With netting, it uses suffix minima. `is_payment_schedule_safe` carries payments forward and checks their effect at payment dates and cash checkpoints. It rejects payments outside the horizon. [Date search and schedule safety](../../code/simulate.py#L116) |
| Payment options and spending changes | `generate_candidate_plans` checks customer preferences. Full payment is today or a later safe full payment. Partial payment is exactly today’s safe amount then the remainder on the base earliest full-payment date by the deadline. Installments use supplied first date, amount, count and spacing, subject to horizon and term limits. `find_minimal_spending_changes` tries combinations of up to three actions and replays revised cash flows. `choose_best_plan` sorts by deadline, no changes, cost, start date, count and option ID. [Plan generation](../../code/plans.py#L308) · [Savings search](../../code/plans.py#L225) · [Ranking](../../code/plans.py#L119) |
| Validation and explanation | `calculate_decision` builds timeline, computes base fields, generates and ranks plans, renders text through `generate_explanation`, then `validate_row` checks shape, bounds, eligibility, amounts, dates and spending-change references. On the website the adapter rechecks the schedule and Java validates the transport contract and its invariants. [Decision core](../../code/decision_core.py#L328) · [CSV row validation](../../code/decision_core.py#L131) · [Explanation templates](../../code/explain.py#L43) |

The base arithmetic is:

```text
balance[0] = supplied_opening_cash
for day in next_90_days:
    debit_floor[day] = previous_balance - obligations_due_today
    balance[day]    = debit_floor[day] + eligible_credits_today
lowest = min(opening_cash, all debit_floor values, all balance values)
safe_today = round_down_to_cents(max(0, min(request_amount, lowest - reserve)))
```

A candidate purchase adds its payments against the same timeline. Later credits can fund a purchase only after the pre-credit reserve checkpoint survives. The website permits explicit daily netting as a separate user-confirmed assumption. Raw cash preparation differs across the two adapters, so sharing the simulator does not guarantee identical decisions for equivalent-looking data. [Timeline](../../code/simulate.py#L148) · [Structured ordering](../../code/structured_adapter.py#L196)

The largest coupling is between CSV data provenance and forecasts. `apply_facts_to_flows` handles several materially different facts in one long branch chain. The adapter's `_evaluate` combines envelope validation, event normalization, forecast inputs, planner selection and response shape. Java rechecks the transport geometry in a long validator. Keep such checks at boundaries and extract only pure helpers with demonstrated tests. The plan search repeatedly rebuilds timelines as eligible combinations grow. A worst-case performance benchmark would establish whether the three-action limit is sufficient. [Facts](../../code/facts.py#L215) · [Structured adapter](../../code/structured_adapter.py#L138) · [Engine response validator](../../product/backend/src/main/java/com/buyorwait/engine/EngineResponseValidator.java)

## 4. Java backend responsibilities and API

Spring Boot owns the browser API, user authentication, authorization, input validation, database transactions, snapshot construction, and historical decision storage. Controllers use constructor-injected services and repositories. The verified purchase path delegates affordability to Python. The old Java purchase-check endpoint returns HTTP 410, while its historical read endpoint remains reachable for the owner. [Boot application](../../product/backend/src/main/java/com/buyorwait/BuyOrWaitApplication.java#L8) · [Legacy controller](../../product/backend/src/main/java/com/buyorwait/finance/FinanceController.java#L81) · [Verified orchestration](../../product/backend/src/main/java/com/buyorwait/engine/EngineDecisionService.java#L32)

### REST endpoints

Browser API bodies are JSON and generally use camelCase. The private engine wire format uses snake_case. The structured contract represents money as decimal strings backed by Java `BigDecimal`. The legacy endpoints use numeric `BigDecimal` DTOs. Client writes use the CSRF header obtained from the public CSRF endpoint.

| Method and path | Request and response |
|---|---|
| GET `/api/auth/csrf` | Returns the CSRF token and its header/parameter metadata. |
| GET `/api/auth/options` | Returns provider availability, OTP pending state and whether email codes are enabled. |
| POST `/api/auth/register` | Email, password and display name. Local preview returns 201 and tells the user to sign in. Email-enabled registration returns 202 with the verification flow. Duplicate account and invalid credentials surface fixed errors. |
| POST `/api/auth/login` | Email and password. Returns a safe account view and session credentials on successful local-preview sign-in. In the email-enabled flow, returns 202 for email verification or a login OTP challenge. |
| POST `/api/auth/login/otp` | Six-digit login code for the pending session. On success returns account view and starts the authenticated session. |
| POST `/api/auth/verify-email`, `/api/auth/verify-email/otp`, `/api/auth/resend-verification` | Respectively a verification link token, email and six-digit code, or email. Return message/outcome. Requires email-enabled mode. |
| GET `/api/auth/me` | Current authenticated account view with ID, email, display name and role. |
| POST `/api/auth/refresh`, `/api/auth/logout` | Rotate the refresh credential and issue new access credentials, or revoke and clear the authenticated session. Refresh success returns 204. Logout returns status. |
| GET `/api/oauth2/authorization/google`, GET `/api/login/oauth2/code/google` | Spring Security OAuth redirect and callback when Google OIDC credentials are configured. |
| GET, PUT `/api/profile` | Legacy profile view and update of home currency, balance and reserve. |
| GET, POST `/api/records`, DELETE `/api/records/{id}` | Owner-scoped legacy record list/create/delete. Create accepts kind, label, amount, due date, status, flexible and protected flags. Create and delete invalidate expense coverage. |
| POST `/api/decisions/check`, GET `/api/decisions` | Retired calculation returns 410. Legacy history returns up to 30 rows for the current owner. |
| GET, PUT `/api/v1/financial-facts/profile` | Profile observation including supported currency, balance, reserve, balance date and basis. Response includes observation and coverage status. Changes invalidate previous facts that depended on the old observation. |
| PUT `/api/v1/financial-facts/coverage` | 90-day coverage confirmation, through date and optional weekly allowance. Returns the updated profile view. |
| GET `/api/v1/financial-facts/records`, PUT `/api/v1/financial-facts/records/{id}` | Lists owner records or sets date, currency, cash state, confirmation, income kind and opening-balance inclusion. Response indicates whether inclusion refers to the current observation. |
| POST `/api/v1/financial-facts/snapshots` | Takes item name, decimal-string amount, request date, desired date, optional ordering and goal. Returns 200 with the prepared snapshot and fingerprint, or 422 with field issues. This endpoint prepares inputs and makes no Python call. |
| POST `/api/v1/engine-decisions` | Same purchase DTO. Java assembles a fresh owner-scoped snapshot, calls Python, validates it and returns a persisted detail on success or field issues on 422. Server errors preserve the distinction between timeout, unavailable, and invalid engine responses. |
| GET `/api/v1/engine-decisions`, GET `/api/v1/engine-decisions/{id}` | Returns up to 20 owner-scoped historical summaries or one result with the original input snapshot. Absent or other-owner IDs return 404. |
| GET `/actuator/health` and probe subpaths | Available health route. Other configured Actuator routes and API documentation have admin policy. The security matcher for `/api/admin/**` establishes policy, while this inventory contains no admin application controller. |

[Auth routes and DTOs](../../product/backend/src/main/java/com/buyorwait/security/AuthController.java#L75) · [Legacy finance routes](../../product/backend/src/main/java/com/buyorwait/finance/FinanceController.java#L42) · [Structured facts routes](../../product/backend/src/main/java/com/buyorwait/finance/FinancialFactsController.java#L19) · [Financial DTOs](../../product/backend/src/main/java/com/buyorwait/finance/FinancialFactsRequests.java#L10) · [Engine decisions](../../product/backend/src/main/java/com/buyorwait/engine/EngineDecisionController.java#L12) · [Security rules](../../product/backend/src/main/java/com/buyorwait/security/SecurityConfiguration.java#L92)

### Transaction and authorization boundaries

`FinancialFactsService` validates explicit facts and binds balance inclusion to an observation ID. The financial writer retrieves a locked owner row. `FinancialSnapshotAssembler.assemble` reads the owner and relevant records under a bounded read-only repeatable-read transaction. It requires matching balance/request dates, coverage, same currency, explicit states and a request deadline inside the horizon. A user-declared weekly essentials allowance is serialized as 13 confirmed debit events on days 0, 7, …, 84 with the full supplied amount. That convention includes a full amount in the last six days. The CSV allowance uses a different input and prorates its last bucket. [Financial facts service](../../product/backend/src/main/java/com/buyorwait/finance/FinancialFactsService.java) · [Snapshot creation](../../product/backend/src/main/java/com/buyorwait/engine/FinancialSnapshotAssembler.java#L46)

`EngineDecisionService.evaluate` suspends any caller transaction while it calls the engine. `EngineDecisionStorage.saveValidated` opens a separate five-second transaction, confirms the owner, fingerprint and result correlation, and persists the exact snapshot and validated result. Concurrent fact edits can create a new observation while evaluation runs. The stored result remains evidence tied to the old input and its timestamp. The fingerprint omits per-call IDs and assembly time and includes the observation ID. It is neither a public idempotency key nor a guarantee of current financial freshness. [Decision service](../../product/backend/src/main/java/com/buyorwait/engine/EngineDecisionService.java#L32) · [Persistence](../../product/backend/src/main/java/com/buyorwait/engine/EngineDecisionStorage.java#L17) · [Fingerprint](../../product/backend/src/main/java/com/buyorwait/engine/SnapshotFingerprint.java#L10)

Browser security uses Spring Security with BCrypt strength 12, authenticated roles, CSRF protection and hardened cookies. JWT-enabled profiles use a five-minute HS256 access cookie bound to the admitted HTTP session, a separate opaque refresh credential stored as a digest, and a rotating refresh family. The session has a 15-minute idle lifetime and an eight-hour absolute admission limit. Three admissions per account are kept, with locking around admission and rotation. Current roles and admission state are checked on protected requests. Refresh reuse revokes its session. The default profile can run in session-only mode without a JWT key, and the local preview creates an ephemeral key with PostgreSQL. Production configuration requires secure cookies and a supplied signing key. Object-level protections query by owner across facts and history, including for admin users. The per-process authentication limit allows 25 tracked authentication POSTs per remote address each minute and returns 429 after the limit. [Password and roles](../../product/backend/src/main/java/com/buyorwait/security/SecurityConfiguration.java#L42) · [Cookies and token signing](../../product/backend/src/main/java/com/buyorwait/security/BrowserTokens.java#L32) · [Auth filter](../../product/backend/src/main/java/com/buyorwait/security/AuthBoundaryFilter.java#L19) · [Admission and refresh storage](../../product/backend/src/main/java/com/buyorwait/security/SessionAdmission.java#L20)

Financial and engine advice classes return bounded error shapes. Financial readiness uses typed field errors, client errors become stable HTTP statuses and service exception details are suppressed from responses. Implemented email and OAuth routes are configurable. The local preview disables email verification and login codes and requires loopback. The audit did not run live provider flows. There is no browser API for installments, partial payments, spending changes, recurrence inference, cross-currency forecasts, upload extraction or bank connections. [Preview profile](../../product/backend/src/main/resources/application-local-preview.yml) · [Financial advice](../../product/backend/src/main/java/com/buyorwait/finance/FinancialFactsAdvice.java#L13) · [Engine advice](../../product/backend/src/main/java/com/buyorwait/engine/EngineDecisionAdvice.java#L8) · [Structured capabilities](../../code/structured_adapter.py#L138)

## 5. Python service and Java integration

| Concern | Current behavior |
|---|---|
| Transport | Java `EngineClient` sends one HTTP/1.1 POST to Python `/internal/engine/v1/decisions`. The local launcher can start Python as a separate OS process. Java does its evaluation calls over HTTP. Python in turn spawns an isolated worker per accepted request. |
| Schema | Version `1.0`, capability `structured_full_payment_v1`. Required references, UTC assembly time, profile, 90-day coverage, events and purchase. References and money/date types are validated. The current completed response identifies engine version `structured-v1.1.0` and carries correlation IDs, outcome, decision, normalization, warnings, limitations and optionally a planner choice. |
| Authentication and routing | Bearer service credential from the environment, checked with constant-time comparison. Waitress binds to loopback. Java permits loopback HTTP or a configured HTTPS origin. Redirects and proxying for the internal client are disabled. Neither browser session cookies nor customer credentials are sent to Python. |
| Limits | Java defaults to 250 ms connection and 3 s response, including reading the bounded body. Python allows 1 MiB input, up to 1,000 events and 512 KiB response. It uses four Waitress threads and bounds connections. Spawned evaluation has 1.5 s in default/offline mode and up to 12 s in live mode. The runbook uses a longer Java response timeout for live planning. |
| Concurrency and lifecycle | At most two concurrent workers and one active worker per valid subject reference **per service process**. The parent polls a deadline and joins, terminates or kills overdue workers. It retains the capacity slot if reaping fails. Business work is computed from the supplied snapshot. Counters and admission are the service's transient state. |
| Failure and retry | Python returns 400 for invalid input, 422 for incomplete or unsupported data, 503 for capacity/unavailability with a retry hint on busy, and 504 for deadline expiry. Java validates HTTP status, content type, schema version, correlation, limits, result invariants and error shapes. Java neither retries upstream calls nor fabricates an affordability decision on failure. The browser's auth refresh retry is separate. |
| Duplicate submissions | Python rejects duplicate event IDs in a snapshot and blocks overlapping work for the subject. Java assigns new request/snapshot references on assembly. The database constrains stored references, but a repeated browser POST can create a distinct evaluation and row. There is no cross-instance subject serialization or deduplication by stable client request. |

[Python server](../../code/engine_service.py#L21) · [Python worker](../../code/engine_service.py#L57) · [Structured adapter](../../code/structured_adapter.py#L117) · [Java client](../../product/backend/src/main/java/com/buyorwait/engine/EngineClient.java#L44) · [Client config](../../product/backend/src/main/java/com/buyorwait/engine/EngineProperties.java#L9) · [DTOs](../../product/backend/src/main/java/com/buyorwait/engine/EngineContracts.java#L53) · [Response validator](../../product/backend/src/main/java/com/buyorwait/engine/EngineResponseValidator.java)

Both Python paths call `calculate_decision` and share Decimal math, reserve evaluation, candidate ranking, and explanation generation. The CSV path supplies inferred recurrence, protected allowance, FX, evidence and multiple payment methods. The structured path supplies only normalized confirmed same-currency records and a full-payment profile. It reserves qualifying same-day and overdue unpaid debits at opening, excludes unsupported or unsettled credits, and declines incomplete snapshots. This is a shared core with two data policies. [CSV integration](../../code/main.py#L130) · [Structured event normalization](../../code/structured_adapter.py#L201) · [Shared invocation](../../code/structured_adapter.py#L278)

## 6. PostgreSQL and frontend responsibilities

### PostgreSQL schema

| Table or migration | Role and ownership |
|---|---|
| `app_user` | Unique account email, BCrypt password hash, display name, balance/reserve/currency and timestamps. V2–V4 add verification, OTP and Google subject state. V5 adds confirmed observation, coverage and stable engine subject, V8 adds a weekly allowance, and V9 adds the constrained account role. |
| `financial_record` | Owner foreign key with cascade delete. Income and expense metadata plus V5 settlement, confirmation, income kind, currency and opening inclusion observation. Date/owner indexes support account-scoped reads. |
| `purchase_decision` | Legacy owner-scoped historical snapshots from the older application path. |
| `engine_decision` | Owner foreign key, request/snapshot references, contract and engine version, input fingerprint, exact request and validated response in JSONB with a timestamp. Schema checks and owner/request uniqueness apply. |
| `session_admission`, `auth_refresh_token` | Owner-bound session admission, and a dependent refresh family with use tracking and only one active digest per admission. V7 and V9 apply from Flyway. |
| Spring Session JDBC tables | Spring Session initializes its session tables using the configured JDBC store. Session admission is additional to this storage. |

Java owns reads/writes and the schema lifecycle under Flyway and Spring Session. Python sees only snapshot JSON and has no PostgreSQL connection. Record ownership is checked in Java repository filters and supported by FK/index constraints. The audited migrations do not define per-tenant row-level security. Historical result snapshots carry the financial fields needed to explain an old decision, so retention and deletion policy would matter in a public deployment. [Migrations V1–V9](../../product/backend/src/main/resources/db/migration/) · [Session and datasource config](../../product/backend/src/main/resources/application.yml#L25) · [Record repository](../../product/backend/src/main/java/com/buyorwait/finance/FinancialRecordRepository.java) · [Decision repository](../../product/backend/src/main/java/com/buyorwait/engine/StoredEngineDecisionRepository.java)

### Existing React experience

`App.tsx` handles signed-out landing and registration/sign-in, session restoration, and the authenticated dashboard. `Landing.tsx` and `forecastScene.ts` provide the Three.js purchase-timing demonstration with local sample numbers, price and date controls, and a chart fallback when WebGL is unavailable. `FinancialFactsPanel.tsx` and `financialFacts.ts` handle profile, records, observation, coverage and preview. The component calls legacy create/delete APIs and structured update APIs. Creation and confirmation are separate requests, so a failed second request can leave a saved record needing completion. The dashboard calls the engine-decision API through the common `api.ts` request helper. `ForecastDecisions.tsx` shows status, explanation, exact formatted amount, dates, observed assumptions, warnings, history, and an optional planner choice. `api.ts` manages CSRF, cookies and single-flight refresh with browser locks where available. [App](../../product/frontend/src/App.tsx) · [Landing](../../product/frontend/src/features/landing/Landing.tsx) · [Three.js](../../product/frontend/src/features/landing/forecastScene.ts) · [Facts panel](../../product/frontend/src/features/finance/FinancialFactsPanel.tsx) · [Forecast display](../../product/frontend/src/features/finance/ForecastDecisions.tsx#L27) · [API helper](../../product/frontend/src/services/api.ts#L4)

## 7. AI responsibilities and model evidence

The optional site planner chooses `earliest`, `deadline`, or `defer` from options Python has already verified. The forecast supplies options with IDs, dates and deadline flags, plus the user's goal. The prompt asks for exactly one JSON property, `choice`. The decoder rejects duplicate keys and the validator rejects missing, extra or unverified choices, including dates past the deadline. Python computes the safe amount and validates the schedule outside the model. Java checks correlation and planner fields as well. `off` skips the planner, `offline` applies deterministic preferences, and `live` sends the prompt to a configured provider. An invalid or unavailable planner adds `ai_plan_unavailable` and keeps the forecast. The site displays a separate planner status if present. [Options](../../code/structured_adapter.py#L299) · [Planner prompt and validator](../../code/purchase_planner.py#L8) · [Client providers](../../code/llm_provider.py) · [Forecast display](../../product/frontend/src/features/finance/ForecastDecisions.tsx#L27)

`compare_planners.py` tests exactly one choice per case. Twelve option/preference shapes repeat over three dates. The expected labels are balanced across earliest, deadline and defer. The three dates test date variations within the same shape and do not constitute 36 independent tasks. Temperature is zero and generation is capped at 96 output tokens. The historical runs used llama.cpp b12751 on Windows CPU, four threads, a single slot, and prompt caching disabled. Accuracy includes malformed responses in the denominator. Validity and accuracy are separate.

| Planner and identifier | Correct | Valid | Reported result |
|---|---:|---:|---|
| Offline preference rules | 36/36 | 36/36 | Directly implements the preferences that define the benchmark. Reran at 36/36 during this audit. |
| `qwen2.5-0.5b-instruct-q4_k_m` | 12/36 | 36/36 | Every response selected defer. Twelve cases expected defer. Median 1.63 s, p95 2.70 s. |
| `smollm2-360m-instruct-q8_0` | 0/36 | 0/36 | All 36 HTTP calls completed but responses failed the benchmark's shape/decoding check. Historical raw replies are not in the report, which limits finer attribution. Median 2.46 s, p95 3.80 s. |
| Anthropic `claude-haiku-4-5-20251001` default | Unmeasured | Unmeasured | Configurable HTTPS provider. Anthropic credentials and a live run are required for an empirical comparison. |

The audit reran both local models and reproduced their accuracy, format validity, and token counts over 72 calls. The observed medians were 1.38 s for Qwen and 2.24 s for SmolLM2. Each runtime ran on temporary loopback ports with zero API fees.

[Benchmark code](../../code/evaluation/tools/compare_planners.py) · [Measured comparison and setup](../../code/evaluation/tools/PLANNER_MODEL_COMPARISON.md#L16) · [Model defaults](../../code/llm_provider.py)

The CSV path can use message rules or Anthropic text/vision extraction for uncached evidence. For the audited dataset it reused the shipped fact caches and recorded zero calls. No provider scored the affordability mathematics. An experiment in `synthetic_benchmark.py` separately trains a message classifier. It scored 90/100 synthetic held-out messages and detected 10/20 uncertain credits on this audit rerun. A useful next AI task is extracting a proposed date, amount, cash state and source citation from an unstructured statement with field-level evaluation and an explicit confirmation step. Model output would remain proposed evidence subject to deterministic rules. [Message extractor](../../code/message_extraction.py) · [Image extractor](../../code/vision_extraction.py) · [Synthetic benchmark](../../code/evaluation/tools/synthetic_benchmark.py)

## 8. Component architecture

```mermaid
flowchart LR
    UI["Browser React and Three.js"] -->|"Same-origin JSON and cookies"| JAVA["Spring Boot API and Spring Security"]
    JAVA -->|"Owner-scoped queries and migrations"| DB[("PostgreSQL")]
    JAVA -->|"Private HTTP and bearer credential"| HTTP["Python Flask and Waitress"]
    HTTP -->|"Bounded spawned worker"| SNAP["Structured snapshot adapter"]
    SNAP --> CORE["Decision core, cash-flow simulator and plans"]
    SNAP -.->|Optional verified date choices| AI["Offline rules, Anthropic or local llama.cpp"]
    CSV["HackerRank CSV command"] -->|"Typed CSV, evidence, FX and projections"| CORE
    DATA[("Participant dataset and evidence caches")] --> CSV
    CSV --> OUT[("output.csv")]
```

## 9. End-to-end sequence

```mermaid
sequenceDiagram
    participant B as Browser
    participant J as Spring Boot
    participant D as PostgreSQL
    participant P as Python engine
    participant L as Optional planner
    B->>J: GET csrf, then POST login
    J->>D: Verify account and admit session
    J-->>B: Account view and session cookies
    B->>J: Save profile, events and coverage
    J->>D: Validate and store owner records
    B->>J: POST engine decision with purchase fields
    J->>D: Read owner snapshot in bounded transaction
    alt Required data incomplete
        J-->>B: 422 with field issues
    else Snapshot complete
        J->>P: POST versioned JSON
        P->>P: Normalize events, simulate and verify reserve
        opt Planner enabled
            P->>L: Goal and verified dates
            L-->>P: Choice or failure
        end
        P-->>J: Correlated decision or typed error
        alt Completed and valid
            J->>D: Store exact snapshot and validated result
            J-->>B: Historical decision detail
        else Service or input failure
            J-->>B: Typed failure, no saved completed decision
        end
    end
```

## 10. Public sample reconciliation and overestimation causes

The table covers the 25 public labeled requests. IDs shown as `03` mean `request_03`. Monetary amounts use the listed home currency. Normalized error is absolute amount error divided by that row's requested price. An arrow runs from expected to predicted. The last column shows both dates when they differ and the calendar-day delta when both exist. Source predictions were regenerated and matched the stored sample CSV after newline normalization. [Public labels](../../dataset/sample_requests.csv) · [Current predictions](../../code/evaluation/sample_output.csv) · [Comparator](../../code/evaluation/tools/compare_samples.py#L39)

| ID | Currency | Purchase | Expected safe | Predicted safe | Abs. error | % of price | Direction | Affordability status | Payment method | Earliest full-payment date |
|---|---|---:|---:|---:|---:|---:|---|---|---|---|
| 01 | ZAR | 25,256 | 25,256 | 25,256 | 0 | 0.00% | match | affordable_now | full_payment | 2024-03-03 |
| 02 | IDR | 46,018,000 | 17,229,139.2 | 16,220,947.02 | 1,008,192.18 | 2.19% | under | affordable_with_plan | installments | 2025-09-15 |
| 03 | IDR | 5,491,000 | 873,000 | 1,046,192.66 | 173,192.66 | 3.15% | over | affordable_later | wait | 2019-11-15 |
| 04 | IDR | 12,693,000 | 8,401,800 | 7,893,576.97 | 508,223.03 | 4.00% | under | affordable_later | wait | 2024-06-15 |
| 05 | ZAR | 15,488 | 737 | 3,780.66 | 3,043.66 | 19.65% | over | not_affordable | not_recommended | Both blank |
| 06 | EUR | 620.4 | 603.3 | 620.4 | 17.1 | 2.76% | over | affordable_with_plan → affordable_now | full_payment | 2026-01-15 → 2026-01-03 (-12d) |
| 07 | INR | 197,400 | 87,170.56 | 98,080.53 | 10,909.97 | 5.53% | over | affordable_with_plan | installments | 2024-10-23 → 2024-10-15 (-8d) |
| 08 | EUR | 996.6 | 284.57 | 0 | 284.57 | 28.55% | under | affordable_later → not_affordable | wait → not_recommended | 2025-04-15 → blank |
| 09 | EUR | 166.61 | 166.61 | 166.61 | 0.00 | 0.00% | match | affordable_now | full_payment | 2026-07-04 |
| 10 | INR | 266,700 | 12,700 | 14,835.47 | 2,135.47 | 0.80% | over | not_affordable | not_recommended | Both blank |
| 11 | IDR | 13,110,000 | 12,510,645 | 13,110,000 | 599,355 | 4.57% | over | affordable_with_plan → affordable_now | full_payment | 2025-07-15 → 2025-05-03 (-73d) |
| 12 | ZAR | 65,164 | 65,164 | 65,164 | 0 | 0.00% | match | affordable_with_plan | installments | 2026-04-05 |
| 13 | EUR | 941.6 | 433.4 | 941.6 | 508.2 | 53.97% | over | affordable_later → affordable_now | wait → full_payment | 2024-05-15 → 2024-03-07 (-69d) |
| 14 | EUR | 5,414.2 | 597.74 | 643.55 | 45.81 | 0.85% | over | not_affordable | not_recommended | Both blank |
| 15 | EUR | 3,685 | 83.05 | 157.24 | 74.19 | 2.01% | over | not_affordable | not_recommended | Both blank |
| 16 | INR | 122,500 | 122,500 | 122,500 | 0 | 0.00% | match | affordable_now | full_payment | 2023-08-12 |
| 17 | INR | 274,600 | 243,849.58 | 249,854.99 | 6,005.41 | 2.19% | over | affordable_with_plan | installments | 2026-03-15 → 2026-04-15 (+31d) |
| 18 | EUR | 3,246.1 | 462 | 785.9 | 323.9 | 9.98% | over | affordable_later | wait | 2026-09-15 → 2026-08-15 (-31d) |
| 19 | INR | 39,660 | 28,820 | 39,660 | 10,840 | 27.33% | over | affordable_with_plan | partial_payment → installments | 2024-09-15 → 2024-09-04 (-11d) |
| 20 | INR | 303,700 | 5,400 | 23,498.91 | 18,098.91 | 5.96% | over | not_affordable | not_recommended | Both blank |
| 21 | USD | 1,574.4 | 1,543.35 | 1,574.4 | 31.05 | 1.97% | over | affordable_with_plan → affordable_now | full_payment | 2026-04-15 → 2026-04-03 (-12d) |
| 22 | EUR | 731.5 | 475.46 | 475.98 | 0.52 | 0.07% | over | affordable_with_plan | installments | 2025-01-15 → 2024-12-15 (-31d) |
| 23 | ZAR | 38,016 | 9,152 | 7,234.69 | 1,917.31 | 5.04% | under | affordable_later | wait | 2025-07-15 |
| 24 | INR | 109,600 | 13,420 | 16,149.86 | 2,729.86 | 2.49% | over | not_affordable | not_recommended | Both blank |
| 25 | IDR | 60,496,000 | 1,425,000 | 3,080,835.24 | 1,655,835.24 | 2.74% | over | not_affordable | not_recommended | Both blank |

### Traces and attribution

The independent replay located each minimum checkpoint. Each “gap before cap” is projected low minus minimum reserve minus the public safe amount. This measures the reduction in uncapped headroom required to match the label. For capped rows, it can exceed the displayed prediction error. A projected checkpoint confirms what the engine counted. A causal classification requires stronger evidence about the reference forecast. The labels do not provide their underlying timelines.

| ID | Minimum date | Projected low | Gap before cap | Attribution | Forecast evidence and counterfactual |
|---|---|---:|---:|---|---|
| 03 | 2019-09-14 | 3,714,892.66 | 173,192.66 | Suspected | Six eligible grocery transactions miss the eight-transaction gate. Bulk groceries and the pending healthcare debit are already in the forecast. No credit enters before the floor. Requiring four observations increases the estimate to 1,280,583.53 IDR. |
| 05 | 2026-02-04 | 16,880.66 | 3,043.66 | Suspected | There is no scheduled income or next-month credit at the binding floor. Six eligible groceries transactions fail the allowance gate. Three-count bill cadence is material. Raising it to four yields zero and overshoots the required reduction. |
| 06 | 2026-01-15 | 1,576.79 | 173.49 | Unresolved | The confirmed salary reduction is present and transport already receives a weekly allowance. The prediction is capped at price. Raw headroom would need to fall by 173.49 EUR to reach the label, versus a displayed difference of 17.10 EUR. Neither tested threshold moves it. |
| 07 | 2024-09-20 | 191,080.53 | 10,909.97 | Suspected | The delayed salary evidence is parsed and the next-pay timing leaves the floor before its credit. Installments are the only accepted method. Recent grocery and other variable spend are outside the protected allowance. Requiring four observations worsens the amount. |
| 10 | 2025-03-06 | 240,235.47 | 2,135.47 | Suspected | Platform forecasts are excluded and the cached pending-income fact did not fund the plan. Groceries receive the allowance. Transport has seven eligible recent observations and is skipped. Removing the existing allowance would move the amount to 149,461.33 INR. The exact 2,135.47 INR residual has no confirmed source. |
| 11 | 2025-05-14 | 49,902,094.09 | 3,250,849.09 | Unresolved | The floor occurs before the payroll credit. Salary revision and uncertain income evidence both exist, but no credit has been counted at the floor. Housing, education and utilities are already forecast. The price caps the amount. The label would require 3,250,849.09 IDR less uncapped headroom. |
| 13 | 2024-03-14 | 2,640.62 | 907.22 | Suspected | Both protected groceries and transport miss the evidence threshold with five and six eligible observations. The floor precedes confirmed payroll. The matching salary projection is displaced by the ledger payment, so that pair is not doubled. The price masks part of the gap. |
| 14 | 2025-08-14 | 2,843.55 | 45.81 | Suspected | Six eligible groceries transactions miss the allowance gate, though one grocery cadence is already forecast. The salary delay places income after the floor. Using a four-observation threshold changes the result to 538.08 EUR, below the 597.74 EUR label. |
| 15 | 2026-01-15 | 1,357.24 | 74.19 | Unresolved | The floor is before the confirmed message-backed credit on the same date. Switching to daily netting raises the amount from 157.24 to 184.24 EUR. No protected allowance qualifies, and no omitted debit explains the remaining 74.19 EUR for this trace. |
| 17 | 2026-03-13 | 415,954.99 | 6,005.41 | Suspected | The floor occurs before the next payroll, and the ledger salary displaces its projection. The weekly groceries allowance already reduced the capped result. Transport has seven eligible observations outside the profile's allowance scope. Which extra debit or timing assumption accounts for the residual is unconfirmed. |
| 18 | 2026-07-11 | 2,185.90 | 323.90 | Unresolved | The floor is early, after insurance, healthcare and streaming debits and before payroll. The transfer-wash fact is informational in this path and there is no scheduled/pending row to reconcile for this case. No evidence ties the 323.90 EUR residual to the transfer. |
| 19 | 2024-09-15 | 137,538.11 | 15,918.11 | Unresolved | The forecast already includes family support before same-day salary and a groceries allowance. The full amount is the cap. The expected method is partial with a later second leg. The baseline date and cap require a lower pre-payroll floor to make that plan eligible. No specific missed expense has been established. |
| 20 | 2026-02-13 | 87,998.91 | 18,098.91 | Suspected | The pending merchant refund is excluded and both outstanding/pending debit rows are present. No credit reaches the binding date. Recent variable spending is outside the protected allowance scope and the engine does not reserve it at category level. The exact 18,098.91 INR gap remains unverified. |
| 21 | 2026-04-12 | 3,438.70 | 95.35 | Suspected | The pending fuel debit is included and the confirmed salary displaces the same-day projection. Only two grocery observations remain eligible outside recurring groceries in the recent window. The label expects subscription changes. The current amount is capped and needs 95.35 USD less uncapped headroom to match. |
| 22 | 2024-12-15 | 975.98 | 0.52 | Unresolved | The pending merchant debit is included. The noncash investment fact leaves the ledger unchanged. Debit-first reduces netting's 499.27 EUR to 475.98 EUR. The 0.52 EUR residual exceeds the local five-cent tolerance and survives these policy checks. A four-occurrence threshold produces 458.14 EUR. |
| 24 | 2026-01-13 | 67,149.86 | 2,729.86 | Suspected | The scheduled insurance debit and transport allowance enter the forecast. Returning to no allowance increases the estimate to 19,854.00 INR. The unresolved amount is compatible with missed protected-spending timing or level. A same-day policy or pending-debit shift does not remove it. |
| 25 | 2024-03-15 | 26,459,935.24 | 1,655,835.24 | Suspected | Salary is present once on the binding date and the debit-first checkpoint is before it. Transport is already reserved. Without the allowance the estimate rises to 4,680,032.26 IDR, and daily netting raises it to 3,805,234.32 IDR. The amount or timing of other variable spending may explain part of the gap. The trace establishes no missing event or incorrect opening value. |

The per-case classifications are **11 suspected and 6 unresolved**, with **zero confirmed exact causes** for the numerical label gaps. The verified behaviors include evidence gates, excluded credits, booking order and deduplication. For the suspected group, excess predictions sum separately to IDR 1,829,027.90, ZAR 3,043.66, INR 39,879.62, EUR 554.01, USD 31.05. For the unresolved group they sum to EUR 415.71, IDR 599,355.00, INR 10,840.00. These are label discrepancies in different currencies, with no cross-currency aggregation.

### Findings by hypothesis

| Hypothesis | Evidence and impact |
|---|---|
| Irregular protected spending | Eleven overestimated cases received no history-based weekly allowance at all. Removing active weekly allowances increased the reported safe amount in four cases, 10, 17, 24 and 25. In the other eligible cases the cap still applied. This establishes exposure to expense coverage, with uncertainty about the label's specific policy. |
| Three-observation recurrence | A temporary four-observation shadow run changed eight of the 17 overestimated amounts, in both directions, and produced 3/25 amount matches. This can remove expense and credit forecasts together. A global threshold change lacks a consistent improvement on these cases. |
| Same-day sequencing | Daily netting would raise the current amount in 15, 22 and 25. Debit-first is already active. The remaining gaps survive it. |
| Scheduled/projection duplicates | Matching salary projections were suppressed in 13, 17, 21 and 25. These included one retained scheduled salary per affected date. The broad deduplication key remains a code risk when one ledger row overlaps several separate series. No duplicate credit was established as the cause of those four gaps. |
| Income, termination and pending bonuses | Removing anchored inferred credits throughout the horizon changes 13 of the 17 amounts, frequently to zero. That demonstrates reliance on projected ordinary wages. It does not establish that wages were unconfirmed or excessive. The audit traced present reduction/change facts in 06, 07, 11 and 14 and excluded platform income in 10. Pending merchant refund 20 did not fund the estimate. |
| Pending debit timing and balances | Moving the in-window pending debits into the opening hold changed none of the 17 safe amounts in the sensitivity replay. The input opening balances were used as supplied. The data does not provide a separate account reconciliation to test the labels' opening balances. |
| Dates and leakage | Neither input set has a later-dated message by calendar date or a settled ledger row with settlement after the request. The 25 public samples also have no pending/scheduled settlements due at or before opening. The pipeline still lacks an explicit as-of and request-ID filter for messages, and future-settled rows can enter the future ledger on different datasets. Current CSV FX uses a fallback to a later quote before the first available rate. These are risks outside the observed cause of these 17 discrepancies. |
| Reserve arithmetic and interpretation | Independent replay reproduced the current amounts. Several labels differ in timing or allowed strategy, and the case traces identify separate forecasts and payment preferences. Three evaluation rows emit waits ending beyond the deadline under the actual ranking. This is a verified policy discrepancy, independent of whether it caused a public amount mismatch. |

Examples of the late waits are request 77 by one day, request 108 by 51 days, and request 176 by 47 days. The specification both states a deadline requirement and ranks on-time completion first. `plans.py` implements priority ranking for waiting or installment candidates, while the partial-payment path gates on the deadline. Decide how to represent a later safe opportunity before revising CSV semantics. The web response already has an explicit `completes_by_deadline` flag and warning. [Deadline language](../../problem_statement.md#L176) · [Rank key](../../code/plans.py#L119) · [Plan generation](../../code/plans.py#L337) · [Web warning](../../code/structured_adapter.py#L295)

## 11. Evaluation results and limitations

### Definitions and reproduced results

Let `y` be the public safe-to-pay amount, `p` be the predicted amount, and `q` be the requested amount. Absolute error is `abs(p-y)` in home currency. The audit's normalized absolute error is the mean of `abs(p-y)/q` for the 25 rows, multiplied by 100. It weights rows equally and permits comparing currencies without pooling their amounts. Overestimation counts `p>y` before tolerance. In the repository comparator, the safe-to-pay field matches within 0.05 currency units, and status, method, plan string, earliest date and spending-change string match exactly. An exact row for this comparator means all six tests pass. Explanations are outside this local six-field comparator even though the challenge scores them. [Field definitions](../../code/evaluation/tools/compare_samples.py#L18) · [Amount tolerance](../../code/evaluation/tools/compare_samples.py#L36) · [Official dimensions in supplied statement](../../problem_statement.md#L211)

| Metric | Historical Git sample output | Current rerun |
|---|---:|---:|
| Mean normalized safe-amount error | 12.43% | 7.43% |
| Safe-to-pay overestimates | 21/25 | 17/25 |
| Safe-to-pay underestimates | 0/25 | 4/25 |
| Safe amount within local tolerance | 4/25 | 4/25 |
| Affordability status | 19/25 | 20/25 |
| Payment method | 21/25 | 22/25 |
| Payment plan string | 17/25 | 19/25 |
| Earliest full-payment date | 12/25 | 15/25 |
| Spending changes string | 22/25 | 22/25 |
| All six scored fields | 4/25 | 4/25 |

The historical column uses the saved sample predictions at Git HEAD, compared anew with the public labels. The current run generated 250 unique rows and matched both saved artifacts after newline normalization. It made zero model calls. The 250 contained 68 immediate full payments, 54 waits, 68 payments with plans, and 60 no-recommendation rows. The 68 with plans break down into 58 installments, seven partial payments and three full payments with spending changes. This distribution is observable. Evaluation accuracy for the hidden set remains unavailable. [Submission predictions](../../output.csv) · [CLI](../../code/main.py#L161) · [Token report](../../code/evaluation/usage_report.md)

### What reserve validation measures

The reserve pass rate is **190/190 among proposed schedules**, or 100% conditional on the projected ledger. The other 60 have `not_recommended` and do not supply a schedule. They count toward request coverage and the safe amount audit. An audit-only daily replay independently aggregated each day's debits and credits using the production forecast's `CashFlow` inputs and opening balance. It checked the pre-credit and post-payment reserve and reproduced the capped safe amount within a cent on all 250. Replaying the serialized CSV amounts also passed for all 190 schedules. Where spending changes applied, it reused the existing change-to-cash-flow mapping. The replay uses separately implemented arithmetic, with **shared forecast inputs and assumption logic**. A missing future obligation can therefore pass both calculations. The earlier synthetic test is complementary and compares 1,800 generated schedule cases with its own reference function. [Plan mapping](../../code/plans.py#L130) · [Cash checkpoints](../../code/simulate.py#L148) · [Synthetic reference](../../code/evaluation/tools/synthetic_benchmark.py)

### Startup fixtures and validation scope

| Fixture | Independently expected result |
|---|---|
| `buy-at-reserve` | 30,000 INR opening minus 15,000 purchase and a 5,000 bill leaves the 10,000 reserve. Buy now, 15,000 safe today. |
| `one-paisa-short` | One paisa less opening cash yields 14,999.99 today and cannot fund the full amount. |
| `wait-for-confirmed-payday` | The bill uses the opening headroom. Confirmed salary on December 5 makes the 15,000 purchase safe later, with zero safe today. |
| `pending-bonus` | The same inflow is only pending/unconfirmed. Excluding it gives zero today and no safe full payment. |
| `same-day-debit-before-salary` | The same-day bill takes opening cash to 8,000 before salary, breaching the 10,000 reserve. No plan is approved. |
| `coverage-unconfirmed` | The adapter returns `inputs_incomplete` with no decision, even with enough apparent opening cash. |

All six ran against `evaluate_snapshot` with its planner off. These cases cover the structured website adapter and have no model calls. They validate behavioral boundaries rather than production forecasting accuracy. The sample output fixture freezes known application behavior and detects output drift. Updating an implementation snapshot cannot validate improvements against the public labels. [Starter data](../../code/evaluation/history/rebuild_starter_cases.json) · [CSV compatibility tests](../../code/tests/test_csv_compatibility.py#L22)

Public examples have been inspected and used repeatedly in forensics and during earlier forecasting design. They serve as regression examples. The audit found no overlap of request or user IDs between the supplied 25 and 250. The batch implementation reads input fields from the requested file, with the expected fields used in the separate comparator. No hidden accuracy is claimed. The 36 option-choice trials and six adapter cases address known synthetic rules. A valid accuracy gate needs challenge-independent held-out flows, evidence timestamps and expected outcomes created without reading current predictions. [Batch entry point](../../code/main.py#L161) · [Prior analysis](../../code/evaluation/history/PHASE9_AMOUNT_FORENSIC_REPORT.md#L228) · [Comparison design](../../code/evaluation/tools/compare_planners.py#L18)

## 12. Existing design patterns

| Principle or pattern | Existing implementation and implication |
|---|---|
| Separation of concerns and single responsibility | React presents and collects facts, Java authenticates and persists, Python evaluates. The service transport and model transport are separate. Within Python, `facts.apply_facts_to_flows` and `structured_adapter._evaluate` each combine several independently testable behaviors. Within React, `App` owns auth and dashboard state together. Extract only where a boundary is needed for a known change. |
| SOLID | Java constructor injection and repository interfaces make controller orchestration testable. Python's worker and `request_choice` can be substituted in tests. Most forecast policy branching still lives in functions with shared DTOs. There is no need for a hierarchy of abstract plan classes to solve the measured accuracy gap. |
| DRY and KISS | Both Python paths call one cash simulator and decision core. There are meaningful differences in evidence, expense coverage and enabled strategies. Legacy and v1 APIs share tables but expose different types and write flows. This produces a measurable two-request record creation edge. |
| Clean and hexagonal architecture | The core is independent of Flask, Spring and PostgreSQL, and CLI/JSON/HTTP act as adapters. CSV data classes still contain domain records consumed by the core, and Python modules import each other directly. The repo has some ports-and-adapters properties without a formal dependency boundary across every module. |
| Repository and dependency injection | Spring-managed `UserRepository`, `FinancialRecordRepository`, `StoredEngineDecisionRepository`, and `PurchaseDecisionRepository` isolate most persistence queries. JDBC is used deliberately for refresh/admission locking. Snapshot assembly and engine testing use constructor injection. |
| Strategy and adapter | The planner dispatch supports rules, Anthropic and local llama.cpp using function-level dispatch. CSV loading, evidence resolution and structured JSON normalization are adapters to common cash-flow types. Plan selection is a ranking function over candidates. |
| Stateless computation | A Python evaluation is computed from a supplied snapshot without a direct database write. Service admission and worker lifecycle are process-local. Java holds durable user and decision state. |
| Precision | Python uses Decimal and the service isolates its arithmetic context. Java uses BigDecimal and decimal text in v1. React's financial helper converts supported decimal text to integer cents for summaries. PostgreSQL uses numeric columns. Serialized schedule precision and FX fallback policy should remain explicit. |

[Shared core](../../code/decision_core.py#L328) · [Structured entry](../../code/structured_adapter.py#L117) · [Java repositories](../../product/backend/src/main/java/com/buyorwait/engine/StoredEngineDecisionRepository.java) · [Money contract](../../product/backend/src/main/java/com/buyorwait/engine/EngineContracts.java#L28) · [Frontend money helpers](../../product/frontend/src/features/finance/financialFacts.ts)

## 13. Architectural weaknesses by severity

“High” can affect forecast integrity, account-scoped operation, or readiness in a public deployment. “Medium” has a clear local failure or verification cost but limited observed impact in this run.

| Severity | Finding | Evidence and effect |
|---|---|---|
| High | Input provenance and evaluation confidence are weak at the boundary between source facts and forecast. | The saved forecast lacks a first-class explanation of why an obligation or credit qualified, so the user can see repeated overestimation without knowing which input needs correction. The Python adapter returns useful normalization and warnings, but CSV checkpoints and provenance require an instrumented replay. [Batch adapter](../../code/main.py#L108) · [Structured response](../../code/structured_adapter.py#L310) |
| High for external deployment | Default Compose does not start or connect the Python engine and the verified path is disabled by default. | Existing PowerShell local launcher can start both runtime processes. Compose builds frontend, API and DB only. An externally accessible site needs verified routing and explicit public configuration. [Compose](../../product/compose.yaml) · [Engine configuration](../../product/backend/src/main/resources/application.yml#L66) |
| Medium | No end-to-end idempotency for a forecast submit. | Browser resubmissions can assemble different request/snapshot IDs, and duplicate suppression is only in flight per subject in one process. The store has uniqueness for generated request references, not user intent. [Assembly](../../product/backend/src/main/java/com/buyorwait/engine/FinancialSnapshotAssembler.java#L119) · [Engine storage](../../product/backend/src/main/java/com/buyorwait/engine/EngineDecisionStorage.java#L17) · [Worker admission](../../code/engine_service.py#L69) |
| Medium | Financial-record creation is split between old and new APIs. | If structured confirmation fails after creation, the row exists and coverage needs reconfirmation. Parallel controllers also return different money and metadata representations. [Create and confirm UI](../../product/frontend/src/features/finance/FinancialFactsPanel.tsx#L16) · [Legacy API](../../product/backend/src/main/java/com/buyorwait/finance/FinanceController.java#L55) · [Structured API](../../product/backend/src/main/java/com/buyorwait/finance/FinancialFactsController.java#L32) |
| Medium | The service's work budget and authentication rate limits are per process. | Restart and replication change effective limits. Behind a proxy, many users can share the same observed peer. The code contains resource caps and safe failures, while the audit found no production workload or proxy validation. [Rate filter](../../product/backend/src/main/java/com/buyorwait/security/AuthBoundaryFilter.java#L26) · [Worker limits](../../code/engine_service.py#L57) |
| Medium | Storage and policy grow together in a few large functions. | `apply_facts_to_flows`, `_evaluate`, the Java assembler and response validator are key points for behavior drift. Duplicated invariants are intentional at trust boundaries, but service version checks, timing policies and UI disclosures need contract fixtures. [Fact merge](../../code/facts.py#L215) · [Adapter](../../code/structured_adapter.py#L138) · [Assembler](../../product/backend/src/main/java/com/buyorwait/engine/FinancialSnapshotAssembler.java#L48) |
| Medium | Existing checks are split by layer. | Browser tests exercise landing/fallback and delayed auth UI with stubbed API responses. The default Java suite skips opt-in DB and real-engine tests. There is no current audited run of an actual browser user saving facts and verifying a production-style forecast end to end. [Browser tests](../../product/frontend/tests/landing.browser.mjs) · [Private integration scripts](../../product/backend/scripts/verify-engine-decisions.py) |

## 14. Financial correctness issues by severity

| Severity | Issue | Classification and evidence |
|---|---|---|
| High | Today-safe headroom remains materially optimistic. | **Measured.** 17 of 25 public samples exceed their expected amount. The allowance can miss explicit protected variable spending due to sparse or fragmented records, and broad projections can also understate some cases. The matching hidden calculation inputs are unavailable. [Allowance gate](../../code/events.py#L561) · [Public outcomes](../../dataset/sample_requests.csv) |
| High | Deadline policy can emit a later safe purchase as a recommendation. | **Measured.** Three saved waits miss the target. Ranking treats the deadline as a priority, and the contract also states an on-time requirement. Preserve late safe-date information while settling the recommendation policy. [Rank key](../../code/plans.py#L119) · [Requirement](../../problem_statement.md#L176) |
| High if new datasets are admitted | Point-in-time eligibility is inconsistent across sources. | **Code risk.** Recurrence checks event and settlement dates. The future ledger can include a row marked settled after the request. CSV collects all messages for the user, without an explicit per-request and as-of cutoff at ingestion. Public traces showed no later calendar-dated messages or future settled rows. [Batch data preparation](../../code/main.py#L73) · [Recurrence date check](../../code/events.py#L327) · [Message application](../../code/facts.py#L215) |
| High for changed schemas | Identity is coarse during recurrence and deduplication. | **Code risk.** Recurrence uses category and description without direction or currency in the key. Deduplication treats category, date and direction as sufficient for removing projected records, and a single ledger event can suppress multiple projections. A combined rule needs explicit event/lifecycle identity and independent observations. [Grouping](../../code/events.py#L327) · [Deduplication](../../code/events.py#L667) |
| Medium to high | Credit certainty and lifecycle assumptions are inferred. | **Code risk.** Scheduled credits enter the CSV ledger by status. Future anchored projections use description exclusions and cadence, and confirmed income facts can generate a monthly continuation when no active same-category series exists. A one-time confirmed credit and a confirmed recurring employment stream need different semantics. [Normalization](../../code/events.py#L257) · [Confirmed future income handler](../../code/facts.py#L356) |
| Medium | The FX fallback can use an inverse, multi-leg, stale or later quote. | **Code risk.** The challenge asks for dated pair conversion. Any fallback should be explicit and tested against dated availability. No cross-currency forecast support exists in web v1. [FX policy](../../code/fx.py) · [Website currency check](../../code/structured_adapter.py#L222) |
| Medium | The same reserve phrase means different inputs in the two adapters. | **Implemented difference.** CSV estimates protected variables and prorates the last week. Java uses a user-declared unlisted essentials allowance with 13 full debit events. Date placement, whether listed bills are already excluded, and treatment of a partial week must be understandable to the user. [CSV reserve](../../code/events.py#L640) · [Structured allowance](../../product/backend/src/main/java/com/buyorwait/engine/FinancialSnapshotAssembler.java#L114) |
| Medium | Due-at-opening debits and unknown amounts need explicit provenance. | **Code risk.** CSV future flows are strictly after the request date. The structured path can reserve due/overdue debits at opening and refuses unclear observation input. A missing image amount may remain unresolved and excluded in CSV. Evidence gaps should reduce confidence even when arithmetic proceeds. [CSV normalization](../../code/main.py#L73) · [Structured normalization](../../code/structured_adapter.py#L237) |

## 15. Incremental implementation plan and acceptance measures

| Order | Problem and necessary change | Existing files and test | Outcome to measure |
|---|---|---|---|
| 1 | Freeze a reproducible baseline and add independent held-out examples. The current public sample has seen repeated tuning. Capture labeled future cash flows and evidence availability. Report amount bias and coverage separately from schedule safety. | Extend `code/evaluation/tools/compare_samples.py` with explicit compared files and trace mode. Add independent fixtures alongside `code/evaluation/history/rebuild_starter_cases.json`. Verify expected classification and per-date balance with a direct day-by-day reference. | Overestimate count and magnitude, normalized amount error, exact row count, held-out reserve breaches, and forecast-input coverage. Preserve the current 250-output schema. |
| 2 | Resolve deadline policy and make later safe opportunities explicit. Late dates should be represented in ways the challenge and site agree on. | Look at `code/plans.py`, `code/decision_core.py`, `code/structured_adapter.py`, `EngineResponseValidator.java` and `ForecastDecisions.tsx`. Add cases immediately before, on and after the deadline for full payment and installments. Update version contracts only with explicit compatibility tests. | Zero on-time recommendations with final dates after deadline. Track valid late information preserved and affordability/method regressions. |
| 3 | Fix evidence windows and event identity before fitting a spending estimate. A future or ambiguous record should not silently raise usable cash or erase a real expense. | `code/main.py`, `code/events.py`, `code/facts.py`, and `code/fx.py`. Add exact fixtures for later evidence, two same-day expenses in one category, matching settlement, balance already accounting for a debit, a one-time confirmed credit, and missing-date FX. | Zero future-only facts in as-of forecasts, no double reservations or lost obligations in identity fixtures, and no silent undocumented rate fallback. |
| 4 | Improve protected-variable forecasts using recorded spending before tuning. Compare the existing allowance with alternatives using temporal splits and replayed future obligations. Keep incomplete or high-uncertainty inputs visible. | `code/events.py`, `code/simulate.py`, `code/decision_core.py`, `code/evaluation/tools/compare_samples.py` and forecast explanation surfaces. Shadow candidates on the 25 and the independent held-out cases, with stress tests for income timing and outlier expenses. | Lower held-out overestimation and normalized error while tracking underestimation, zero-headroom rises and recommendation coverage. |
| 5 | Verify the public site workflow before widening its capability. Preserve the existing landing page. Decide the semantics of the site's allowance, improve incomplete-field guidance, and harden submit replay only when repeated writes are a demonstrated problem. | `FinancialSnapshotAssembler.java`, `EngineDecisionService.java`, `EngineDecisionStorage.java`, `FinancialFactsController.java`, `FinancialFactsPanel.tsx`, and `ForecastDecisions.tsx`. Use isolated PostgreSQL and real private Python with one browser flow per account and one repeat-submit check. | All six starter cases through the site, account isolation, expected readiness messages, no unsafe schedules, and bounded failure behavior. If implementing idempotency, exactly one stored result per agreed client key. |
| 6 | Evaluate AI on challenging unstructured evidence where it can contribute. Add a user confirmation step before any extracted fact changes a financial decision. | `code/message_extraction.py`, `code/vision_extraction.py`, `code/llm_provider.py`, and an extraction benchmark alongside `code/evaluation/tools/compare_planners.py`. Evaluate disjoint examples with field-level labels and measure definitive vs uncertain credit separately. | Extraction precision/recall by field and income class, unsafe false confirmations, latency, cost, and human correction rate. The simulator remains authoritative. |

The recommended sequence stays within the existing frontend, Java, PostgreSQL and Python components. Additional infrastructure would require workload evidence that these components cannot meet. [Repository integration](../../product/docs/engine-integration.md)

## 16. Exact likely change locations

- **Forecasting and evidence** include `code/main.py` (`decide_for_request`, `build_future_flows`), `code/events.py` (`_detect_regular_series`, `build_user_financials`, `project_protected_spending`, `deduplicate_recurring_projections`), `code/facts.py` (`apply_facts_to_flows`), and `code/fx.py` (`FxConverter`). [Events](../../code/events.py) · [Facts](../../code/facts.py)
- **Safety and deadline** include `code/simulate.py` (`Timeline.checkpoints`, `is_payment_schedule_safe`), `code/plans.py` (`generate_candidate_plans`, `_rank_key`), `code/decision_core.py` (`calculate_decision`, `validate_row`), and `code/explain.py` (`generate_explanation`). [Simulator](../../code/simulate.py) · [Plans](../../code/plans.py)
- **Contract, result and UI** include `code/structured_adapter.py`; Java `engine/EngineContracts.java`, `engine/EngineResponseValidator.java`, `engine/FinancialSnapshotAssembler.java` and `engine/EngineDecisionService.java` under `product/backend/src/main/java/com/buyorwait/`; and `product/frontend/src/features/finance/ForecastDecisions.tsx` and `FinancialFactsPanel.tsx`. [Contract](../../product/backend/src/main/java/com/buyorwait/engine/EngineContracts.java) · [Forecast display](../../product/frontend/src/features/finance/ForecastDecisions.tsx)
- **Regression evidence** includes `code/evaluation/tools/compare_samples.py`, `code/tests/test_hardening.py`, `code/tests/test_structured_adapter.py`, `code/tests/test_csv_compatibility.py`, `code/service_tests/test_engine_service.py`, Java `engine/FinancialSnapshotAssemblerTest.java`, `engine/EngineDecisionHttpTest.java`, and `product/frontend/tests/financial-facts.test.mjs`. [Core regressions](../../code/tests/test_hardening.py) · [Service tests](../../code/service_tests/test_engine_service.py)
- **Operational improvements if verified necessary** include `product/compose.yaml`, `product/backend/README.md`, `product/backend/src/main/resources/application-production.yml` and the private service launcher. A durable idempotency requirement could need a new Flyway migration and `StoredEngineDecisionRepository.java`. [Compose](../../product/compose.yaml) · [Decision storage](../../product/backend/src/main/java/com/buyorwait/engine/EngineDecisionStorage.java)

## 17. Regression risks, security and verification

### Regression controls

| Risk | Mitigation |
|---|---|
| Reducing overestimates by making all outcomes too pessimistic | Track false negatives and zero-headroom changes alongside overestimation. Compare on a held-out set and run the 250-output invariant checks in shadow mode. |
| Removing a ledger projection for the wrong event | Test two independent bills with the same date/category, explicit confirmation, amendment, cancellation, linked reimbursement and payout lifecycle in both forecast modes. |
| Changing the meaning of deadline or changes in an old result | Version the structured contract when its behavior changes. Preserve historical input/result pairs. Test CSV formatting, consistency of current messages and historic read compatibility. |
| Losing cents or shifting effective dates | Test exact reserve boundary, one cent below, serialized installment totals, round-down of safe amounts, rounding of FX and same-day debit ordering. |
| Introducing an operational regression | Keep auth, landing and Three.js tests intact. Use two synthetic accounts for owner isolation, refresh, repeated requests, and two concurrent forecast calls. Verify unavailable and timed-out planner paths. |

### Security, observability and privacy

Account-scoped repository queries, CSRF, HttpOnly session credentials and bearer-authenticated internal routing are in place. Email and Google flows are implemented but disabled or conditional in the local preview. Pending verification data and refresh credentials are hashed before persistence. Client and Python size limits, fixed failure bodies, typed Java validation and worker termination help keep failure modes bounded. The Python model receives the planning goal and date choices, not a full stored financial snapshot. CSV evidence extraction can send raw uncached messages/images to the configured Anthropic provider. Its use with new data requires a documented data-sharing policy. These findings describe read-only code and functional test evidence. No deployment or adversarial security certification was performed. [Browser tokens](../../product/backend/src/main/java/com/buyorwait/security/BrowserTokens.java) · [Engine transport](../../code/engine_service.py#L148) · [Planner transport](../../code/purchase_planner.py#L33) · [Image transport](../../code/llm_provider.py)

Actuator health and readiness, bounded HTTP statuses, SMTP and login timing logs and engine error codes exist. There is no repository evidence of a deployed metrics collection stack, trace correlation across all three tiers, log retention policy, or production alerting. Use stable request/snapshot IDs and outcome codes in aggregated telemetry. A logging change should avoid storage of financial event content or credentials. [Actuator configuration](../../product/backend/src/main/resources/application.yml#L48) · [Engine advice](../../product/backend/src/main/java/com/buyorwait/engine/EngineDecisionAdvice.java#L8)

### Test evidence from this audit

| Check | Observed result |
|---|---|
| Python core `python -B -m unittest discover -s tests` from `code/` | 146 passed. Covers Decimal, income/expense, timing, evidence, plans, CSV fixture, adapter and planner guards. |
| Python service `python -B -m unittest discover -s code/service_tests` | 32 passed. Covers transport, malformed bodies, execution timeouts, worker cleanup, isolation and admission behavior. |
| Java `mvn -o -B test` | 138 discovered, **110 passed, 28 skipped**, zero failures. Skips are opt-in PostgreSQL and real-engine checks. Controller, role, response/client and service tests ran. |
| Frontend `npm test` | 17 passed. Covers payload formatting, readiness, forecast rendering and auth refresh coordination. |
| Frontend `npm run test:browser` | Build succeeded. Three Playwright scenarios passed, reported as four including the parent test. They cover the desktop scene, mobile fallback, and password UI during a delayed response. Test uses intercepted backend calls. Vite emitted a bundle-size warning for the lazy Three.js chunk. |
| Synthetic forecast math and starter cases | 1,800/1,800 reference matches, zero unsafe approvals in the synthetic simulator, and all six handoff cases passed. |
| Bulk predictions and reserves | 25 and 250 rows reproduced, zero LLM calls, and all 190 forecast schedules passed conditional reserve replay. |

The audit used existing local dependencies and ephemeral CSV outputs. The opt-in database migrations and the live mail, Google and cloud LLM checks remain outside the scope of this run. The Java PostgreSQL test sources show intended verification paths, which need a fresh isolated run before making a release claim. [Python tests](../../code/tests/) · [Python transport tests](../../code/service_tests/test_engine_service.py) · [Java opt-in test](../../product/backend/src/test/java/com/buyorwait/engine/EngineDecisionHttpTest.java#L27) · [Browser tests](../../product/frontend/tests/landing.browser.mjs)

## 18. Unresolved questions and missing evidence

1. **Where do the public label forecasts come from?** Their source cash-flow timelines, treatment of essential variables and precise offsets are unavailable. That is why each remaining discrepancy has a suspected or unresolved classification despite exact reproduction of the app's arithmetic.
2. **How should a safe date after the deadline be represented?** The local documentation contains both a strict deadline requirement and a priority ranking. Resolve the intended CSV expectation and the product's user-facing wording before changing replay semantics.
3. **What information guarantees expense coverage?** The website requires user confirmation. A policy for the allowance's booking date, partial week and already-listed expenses still needs agreement and explicit UX documentation.
4. **What should count as recurring confirmed pay?** Stable payroll, an approved one-time invoice, commission and a settled platform payout have different risk. A typed signal and confirmation workflow need real examples and aligned fixtures.
5. **What can the 250 hidden outputs prove?** They prove forecast contract execution and conditional reserve safety on current inputs. Without accessible labels, the accuracy and calibration of those outputs remain unknown.
6. **What does production readiness require?** Live OAuth, mail, live Claude and public traffic behavior remain unmeasured. Data retention, cross-instance limits, engine topology and fault handling need verification in the intended deployment.
7. **Which documentation describes the current code?** `code/docs/STRUCTURED_ADAPTER.md` ends with a pre-integration cutover note, while the current Java controller and React UI already orchestrate evaluation locally. Treat snapshot-era documents as historical where observed code disagrees. [Adapter note](../../code/docs/STRUCTURED_ADAPTER.md#L117) · [Current engine orchestration](../../product/backend/src/main/java/com/buyorwait/engine/EngineDecisionService.java#L32)

## Appendix. Source and fixture inventory

This inventory omits dependency folders, caches generated by the runtime, build products, and operator-local logs. The distributed evidence caches and saved sample prediction fixture remain listed because the offline evaluations use them. The root prediction artifact is linked in section 11.

```text
.gitignore
AGENTS.md
CLAUDE.md
README.md
problem_statement.md
.github/
  workflows/
    product-ci.yml
.vscode/
  settings.json
code/
  ENGINE_SERVICE.md
  README.md
  STRUCTURED_ADAPTER.md
  data_loader.py
  decision_core.py
  engine_service.py
  events.py
  explain.py
  facts.py
  fx.py
  llm_provider.py
  main.py
  message_extraction.py
  plans.py
  purchase_planner.py
  requirements-service.txt
  simulate.py
  structured_adapter.py
  vision_extraction.py
  cache/
    image_facts.json
    message_facts.json
  evaluation/
    FINAL_ARCHITECTURE_NOTES.md
    PHASE1_REPORT.md
    PHASE2_REPORT.md
    PHASE3_REPORT.md
    PHASE4B_REPORT.md
    PHASE4_REPORT.md
    PHASE5_REPORT.md
    PHASE6_REPORT.md
    PHASE7_FORENSIC_REPORT.md
    PHASE8_CATEGORY_FORENSIC_REPORT.md
    PHASE9_AMOUNT_FORENSIC_REPORT.md
    PLANNER_MODEL_COMPARISON.md
    compare_planners.py
    compare_samples.py
    debug_request.py
    main.py
    rebuild_starter_cases.json
    sample_output.csv
    synthetic_benchmark.py
    usage_report.md
  service_tests/
    test_engine_service.py
  tests/
    __init__.py
    run_offline.py
    test_csv_compatibility.py
    test_edge_cases.py
    test_hardening.py
    test_message_image_facts.py
    test_purchase_planner.py
    test_structured_adapter.py
dataset/
  exchange_rates.csv
  financial_events.csv
  financial_profiles.csv
  images.csv
  messages.csv
  output.csv
  request_payment_options.csv
  requests.csv
  sample_requests.csv
  media/
    images/
      image_01.png
      image_02.png
      image_03.png
      image_04.png
      image_05.png
      image_06.png
      image_07.png
      image_08.png
      image_09.png
      image_10.png
      image_11.png
      image_12.png
      image_13.png
      image_14.png
      image_15.png
      image_16.png
java-learning/
  PurchaseChecker.java
product/
  compose.local.yaml
  compose.yaml
  backend/
    .gitattributes
    Dockerfile
    ENGINE_CLIENT.md
    ENGINE_DECISIONS.md
    FINANCIAL_FACTS.md
    LocalAuthSettings.ps1
    README.md
    SMTP_DELIVERY.md
    mvnw
    mvnw.cmd
    pom.xml
    start-engine-local.ps1
    start-local.ps1
    .mvn/
      wrapper/
        maven-wrapper.properties
    scripts/
      verify-engine-decisions.py
      verify-financial-facts.py
      verify_auth.py
    src/
      main/
        java/
          com/
            buyorwait/
              BuyOrWaitApplication.java
              engine/
                EngineClient.java
                EngineClientException.java
                EngineConfiguration.java
                EngineContracts.java
                EngineDecisionAdvice.java
                EngineDecisionController.java
                EngineDecisionService.java
                EngineDecisionStorage.java
                EngineProperties.java
                EngineResponseValidator.java
                FinancialSnapshotAssembler.java
                SnapshotFingerprint.java
                StoredEngineDecision.java
                StoredEngineDecisionRepository.java
              finance/
                ExactMoney.java
                FinanceController.java
                FinancialDates.java
                FinancialFactTypes.java
                FinancialFactsAdvice.java
                FinancialFactsController.java
                FinancialFactsException.java
                FinancialFactsRequests.java
                FinancialFactsService.java
                FinancialRecord.java
                FinancialRecordRepository.java
                PurchaseDecision.java
                PurchaseDecisionRepository.java
                RecordKind.java
                RecordStatus.java
              security/
                AuthBoundaryFilter.java
                AuthController.java
                BrowserTokens.java
                EmailVerificationService.java
                GoogleAccountService.java
                GoogleLoginSupport.java
                LoginOtpService.java
                SecurityConfiguration.java
                SessionAdmission.java
                VerificationMailer.java
              user/
                AppUser.java
                UserRepository.java
        resources/
          application-local-preview.yml
          application-production.yml
          application.yml
          db/
            migration/
              V1__create_finance_tables.sql
              V2__email_verification.sql
              V3__login_otp_and_google.sql
              V4__registration_otp.sql
              V5__structured_financial_facts.sql
              V6__versioned_engine_decisions.sql
              V7__session_admission.sql
              V8__weekly_essential_allowance.sql
              V9__auth_roles_and_refresh_tokens.sql
      test/
        java/
          com/
            buyorwait/
              engine/
                EngineClientTest.java
                EngineConfigurationTest.java
                EngineDecisionHttpTest.java
                EngineDecisionPostgresTest.java
                EngineDecisionServiceTest.java
                EngineFixtures.java
                EngineRealSmokeTest.java
                FinancialFactsPostgresTest.java
                FinancialSnapshotAssemblerTest.java
              finance/
                FinancialFactsDatabase.java
                FinancialFactsMigrationTest.java
                FinancialFactsValidationTest.java
                PurchaseDecisionTest.java
              security/
                AuthBoundaryFilterTest.java
                AuthControllerTest.java
                BrowserTokenPostgresTest.java
                BrowserTokensTest.java
                EmailVerificationPostgresTest.java
                EmailVerificationServiceTest.java
                GoogleAccountServiceTest.java
                GoogleLoginSecurityTest.java
                GoogleLoginSupportTest.java
                LoginOtpServiceTest.java
                MailConfigurationTest.java
                VerificationMailerTest.java
  docs/
    engine-integration.md
  frontend/
    Dockerfile
    FINANCIAL_FACTS_UI.md
    index.html
    nginx.conf
    package-lock.json
    package.json
    tsconfig.app.json
    tsconfig.json
    tsconfig.node.json
    vite.config.ts
    src/
      App.tsx
      FinancialFactsPanel.tsx
      ForecastDecisions.tsx
      Landing.tsx
      api.ts
      financialFacts.ts
      forecastScene.ts
      landing.css
      main.tsx
      styles.css
    tests/
      financial-facts.test.mjs
      landing.browser.mjs
```
