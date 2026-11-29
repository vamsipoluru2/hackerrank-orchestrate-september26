# Website-to-Python engine integration design

Status: original Task 10 design, inspected on 2026-10-19, with Task 11/12
implementation annotations below. Task 13 adds an independently verified Java
live purchase integration. Task 10 itself changed no runtime behavior.
Task 14 adds nullable financial facts, authenticated capture/preview APIs,
consistent owner-scoped snapshot assembly and separate historical engine-result
storage. See [FINANCIAL_FACTS.md](../backend/FINANCIAL_FACTS.md) for the current
fields, API contract and isolated migration tests. Missing legacy facts are not
backfilled; the live purchase endpoint still does not call Python. The mapping
below records the original Task 10 gaps; Task 14's guide describes the implemented additions.
The observations come from local source files, not the public README. Java,
React, database and authentication integration remain unchanged by Tasks 11/12.

Task 11 follow-up: the in-memory adapter and shared calculation core now exist.
See [the adapter guide](../../code/STRUCTURED_ADAPTER.md) for usage, implemented guards, and offline tests.
Task 12 follow-up: the private Python HTTP route now exists; live website
integration does not. See [the service guide](../../code/ENGINE_SERVICE.md) for actual
endpoints, dependencies, authentication and execution limits. Future credits
require explicit `income_kind: salary` and confirmed scheduled status. Missing
netting acknowledgement defaults to debit-before-credit checks, never incomplete
solely for that omission. Explicit daily netting is disclosed in warnings.

## 1. Current implementation and request flow

```mermaid
flowchart LR
  R[React App.tsx] -->|session cookie + CSRF POST /api/decisions/check| J[FinanceController]
  J -->|authenticated owner lookup| DB[(PostgreSQL)]
  DB --> J
  J --> C[balance minus reserve minus upcoming debits]
  C --> H[save PurchaseDecision]
  H --> R
```

Relevant files:

| Source | Observed contract |
| --- | --- |
| `product/backend/src/main/java/com/buyorwait/user/AppUser.java` | `homeCurrency` defaults to `INR`; `currentBalance` and `minimumReserve` default to zero. No balance observation date, completeness acknowledgement, financial revision, or payment preferences. |
| `product/backend/src/main/java/com/buyorwait/finance/FinancialRecord.java` | Owner, kind, label, positive amount, due date, status, flexible/protected flags, creation instant. Amount is `NUMERIC(19,2)`; no event currency or settlement/confirmation metadata. |
| `RecordKind.java`, `RecordStatus.java` | `INCOME`, `EXPENSE`, `BILL`; only `UPCOMING`, `SETTLED`. |
| `FinanceController.java` | `PUT /api/profile`: currency, balance, reserve. `POST /api/records`: kind, label, amount, dueDate, status, flexible, protectedExpense. `POST /api/decisions/check`: **only itemName and amount**. |
| `FinancialRecordRepository.java` | Owner-filtered list and upcoming-date queries; deletion constrained by both record ID and owner ID. |
| `PurchaseDecision.java` | Owner, item, requested amount, safe amount, string status/recommendation, explanation capped at 600 characters, creation instant. No plan, forecast dates, engine version, or input snapshot. |
| `PurchaseDecisionRepository.java` | Latest 30 decisions, constrained by owner. |
| `product/frontend/src/App.tsx` | Relative `/api` fetches with cookies and fresh CSRF for mutations. Money is currently a JavaScript `number`, not an exact decimal-string contract. |

The purchase controller loads the authenticated account, sums non-income
`UPCOMING` records with `dueDate >= LocalDate.now()`, computes
`max(balance - reserve - commitments, 0)`, and compares it with the price.
It stores `AFFORDABLE_NOW/PAY_NOW` or `NOT_AFFORDABLE/WAIT` in a transaction.
It does not call Python, forecast income, inspect settlement evidence, or
distinguish inability to afford from incomplete information. It includes all
future due dates without a 90-day cap and ignores overdue upcoming records.
`LocalDate.now()` uses the JVM's date context, without an explicit account zone.

The current `safeToPayNow` is total uncapped headroom. Python's
`amount_safe_to_pay` is capped at this purchase's requested amount. These fields
cannot be silently interchanged, even for an affordable purchase.

## 2. Python engine: actual entry points and reuse limits

`code/main.py` exposes:

```text
decide_for_request(dataset, fx, request, financials_cache) -> dict[str, str]
run(dataset_dir, requests_filename, output_path) -> list[dict[str, str]]
```

The first function is not a JSON endpoint. It takes `data_loader.Dataset`,
`FxConverter`, `Request`, and a caller-owned mutable cache. It builds user
financials, selects future ledger flows, projects recurrence, extracts/merges
message facts, deduplicates projections, builds a timeline, calculates safe
payment/earliest full date, generates/ranks plans, formats a CSV-shaped row,
and calls `validate_row`. `run()` additionally reads CSVs, resolves blank image
amounts in place, loops requests, and writes one output file.

The concrete input models in `code/data_loader.py` are:

- `Profile`: user ID, home currency, available balance, reserve, priorities,
  protected/reducible/stoppable categories, accepted payment methods, maximum
  installment months.
- `Event`: event/user IDs, type, description, category, direction, nullable
  amount, currency, event date, nullable settlement date, cash status, linked
  event, flexibility, minimum allowed amount.
- `Request`: request/user IDs, request date, request type, amount, desired
  completion date, partial-payment permission, request text.
- `PaymentOption`: request/option IDs and exact amount/count/dates/frequency/fees.
- `Dataset`: indexed profiles, events, requests, exchange rates, messages, images,
  and a filesystem directory. This is a batch-loading model, not the wire DTO.

Important dependencies and behavior:

| Code | Reusable behavior / constraint |
| --- | --- |
| `events.py` | `CashFlow`, `UserFinancials`, normalization, history-based recurrence. Detection requires at least three supported occurrences and groups by category/description. Passing website rows through this blindly could infer future income. |
| `simulate.py` | Decimal arithmetic, a fixed request-date-through-90-days window, reserve checks, safe amount, earliest full date, schedule safety. Both `build_future_flows` and `build_timeline` exclude flows on/before request date. Despite a module comment about defensive verification, `build_timeline` actually filters those rows; it does not reject ambiguous opening balances. |
| `plans.py` | Full payment, wait, partial payment, installments, and optional spending changes; ranking prefers meeting the deadline, fewer changes, lower cost, earlier start, fewer payments. A wait candidate can miss the desired deadline; that date is not a universal hard cutoff. |
| `explain.py` | Deterministic text templates, not an LLM call. |
| `fx.py` | Dated supplied rates, inverse/path conversion, and an earliest-rate fallback if a date predates the rate history. V1 must not invoke this fallback to fill unknown website FX. |
| `main.py` | Amount-safe output rounds down to cents and clamps to requested amount; other output uses existing formatting. `validate_row` checks enum/plan/preference/bounds consistency. |
| `message_extraction.py`, `vision_extraction.py` | Read/write shared `code/cache/*.json` files keyed by dataset IDs; image resolution mutates Dataset indexes. Exclude these paths from website V1. |
| `llm_provider.py` | Optional environment-configured Anthropic calls through standard-library `urllib`, with process-global `USAGE_LOG`. No third-party SDK, HTTP server, or database driver is supplied by this engine. Exclude live-model execution and this mutable usage state from V1. |

Core modules use Python standard-library types (`Decimal`, `date`, dataclasses,
collections, CSV/JSON, etc.) and local modules. There is now a private Python
transport, but no Java website integration. Importing the CLI entry module changes `sys.path` and imports
extraction modules, so it is not the desired long-term service import boundary.

## 3. First integration scope

Define the capability `structured_full_payment_v1`:

- One authenticated user's supplied cash balance, reserve, dated financial
  events, and one purchase, in one home currency.
- A fixed 90-day forecast, using only explicitly dated, understood cash flows.
- Full payment now, waiting for a supported safe full-payment date, or a valid
  not-affordable result within the supplied forecast.
- Confirmed scheduled future salary can support a later safe date. Pending or
  unconfirmed credits cannot fund a purchase. Missing confirmation is not
  evidence of income.
- Reserve pending debits and known expenses. Include known essential spending
  as dated debits, rather than inventing a daily allowance.

Disable recurrence inference, partial payments, installments, spending reductions,
FX, messages, uploads, and live AI calls for this capability. Thus V1 cannot
produce `affordable_with_plan`. An empty installment list means **not evaluated
in this capability**, not proof that the seller offers none. Do not synthesize
seller offers, paydays, salary recurrence, income growth, or permission to cut
expenses from a label or the website's single `flexible` flag.

The existing engine supports more than this. Its extra capabilities remain
available to CSV execution; website V1 deliberately supplies a narrower,
explicitly described financial picture.

## 4. Proposed flow and ownership

```mermaid
flowchart LR
  R[React] -->|session + CSRF, versioned Spring API| J[Spring Boot]
  J -->|owner-filtered consistent snapshot| DB[(PostgreSQL)]
  J -->|versioned JSON, private service authentication| P[Python adapter]
  P --> V[validate and normalize request-local inputs]
  V --> E[shared deterministic decision core]
  E -->|typed result, no CSV files| J
  J -->|validate result and persist with owner/snapshot| DB
  J -->|versioned user response| R
```

Propose a later browser endpoint `POST /api/v1/decisions/check` and a private
Python endpoint `POST /internal/engine/v1/decisions`. The Python route is now
implemented; the versioned browser route remains proposed. React must call Spring only. Python has no database
credentials, repositories, sessions, user lookup endpoint, or filesystem
dataset selection supplied by the caller.

Java authenticates/authorizes, validates the user request, resolves the business
date in an explicitly configured zone, and builds the financial snapshot from
owner-filtered database reads. It generates correlation/request/snapshot IDs;
the browser cannot choose an owner or supply another account's financial rows.
Java retains authoritative persistence and decides whether a returned result
can be saved. Python only evaluates the supplied snapshot.

Do not keep a database transaction/row lock open during an engine network call.
Later implementation should capture a consistent snapshot in a short read
transaction and persist the validated result in a separate transaction.
PostgreSQL `REPEATABLE READ` is one suitable read strategy; default
`READ COMMITTED` across multiple queries does not by itself guarantee one
unchanging financial picture. A
financial revision or canonical input fingerprint must prevent attaching a
result to changed inputs: reject with `409 financial_snapshot_changed` and
re-evaluate, or explicitly retain it as a historical snapshot result. Do not
claim it describes current finances. Revision storage is a future schema task.

Keep `/api/decisions/check` unchanged until the new DTO, history persistence, and
frontend consumer are ready. Do not silently coerce a richer Python decision
back into the old two-status response. A rollout flag may choose an explicitly
versioned path; a failed Python call must never silently fall back to the old
formula and present that as the same engine result.

## 5. Mapping and missing information

| Website source | Engine/model destination | V1 handling and gap |
| --- | --- | --- |
| Authenticated `AppUser.id` | `Profile.user_id`, `Request.user_id` | Java derives an opaque `subject_ref`; only one subject per request-local context. No email/name/password/session/OTP is sent. |
| `currentBalance` | `Profile.current_available_balance` | Decimal string. Need explicit observed balance date, balance basis, and confirmation that zero is known rather than the entity's default. Never substitute the snapshot assembly time for the balance's observation time. |
| `minimumReserve` | `Profile.minimum_balance_to_keep` | Decimal string; confirm it was intentionally set, including an intentional zero. |
| `homeCurrency` | Profile, request, and every event currency | Existing profile accepts any three letters. Require a supported currency and explicit confirmation that records use it; changing profile currency does not convert historical records. V1 rejects mixed currencies. |
| `FinancialRecord.id` | `Event.event_id` / `CashFlow.event_id` | Java creates a stable, owner-scoped opaque reference; reject duplicates. |
| `label` | Description | Display/explanation text only; never instructions or evidence of recurrence/confirmation. Enforce length. |
| `kind` | Direction | `INCOME` is credit; `EXPENSE/BILL` are debits. Kind is not an engine category or proof of confirmed settlement. |
| `dueDate` | Proposed `settlement_date`, then `CashFlow.flow_date` | Due date is not always actual/expected cash settlement. Require confirmation of its cash meaning; do not use `createdAt` as an event date. |
| `UPCOMING` | Could be scheduled or pending | Ambiguous. Add explicit cash state and credit confirmation in a future DTO/schema task; do not automatically count upcoming income. |
| `SETTLED` | Historical settled cash | Need date and whether already included in the starting balance. Do not replay it into the forecast or use it to infer recurrence in V1. |
| `flexible`, `protectedExpense` | Flexibility and profile category permissions | Keep all supplied debits unchanged in V1. If constructing compatibility models, use `fixed` and empty reduction/stop sets as capability restrictions, not claims about the user's preferences. |
| No category | `Event/CashFlow.category` | Neutral `uncategorized` is permitted for scheduled-only V1, because category-based inference/changes are disabled. Never infer `salary`, `rent`, etc. from a label. |
| `PurchaseRequest.itemName` | `Request.request_text` | Bounded descriptive text; no model execution. |
| Purchase-check route | `Request.request_type` | `purchase` follows from the operation, rather than guessing from the item label. |
| `PurchaseRequest.amount` | `Request.requested_amount` | Positive decimal string in the profile currency. Existing React `Number(...)` conversions need a later contract change. |
| Current implicit server date | `Request.request_date` | Java-owned explicit business date; include it in the snapshot for deterministic replay. Historical evaluation needs a separately authorized contract. |
| No desired completion date | `Request.desired_completion_date` | Required new user input, within the 90-day window for V1. Do not silently invent a deadline of today, payday, or horizon end. |
| No payment-method preference/partial permission | `Profile.payment_methods_user_will_consider`, `Request.allows_partial_payment` | V1 explicitly evaluates full-payment-only: `{full_payment}`, false, max installments null. This is an API capability restriction to disclose, not an inferred preference. |
| No financial priorities/category budgets | Profile lists/sets | Empty compatibility collections disable unsupported optimization; unknown essential spending still triggers the completeness gate. |
| No seller options or FX rows | `PaymentOption`, `FxConverter` | Empty options, same-currency converter only. No live rates or invented options. |
| No historical event date/type or lifecycle link | `Event.event_date`, `event_type`, `linked_event_id` | Structured V1 builds explicit `CashFlow` objects without manufacturing historical `Event` fields. Defer lifecycle/history reconciliation; ambiguous duplicate representations require clarification. |
| Existing `PurchaseDecision` | Typed decision + snapshot/version metadata | Current schema cannot preserve plans, dates, completeness, engine version, or snapshot. Add persistence deliberately in a later task. Do not truncate an explanation to fit 600 characters without an explicit policy. |

The blocking website gaps are balance observation/basis, intentional setup of
balance/reserve, event cash state and settlement meaning, confirmation of future
credits, same-day/overdue treatment, essential-expense coverage, a deadline, and
a consistent versioned snapshot. No current table or DTO proves all of these.
Existing rows cannot be automatically certified complete by a migration.

## 6. Unknown information and cash/date boundaries

Use a pre-decision completeness gate in both Java and Python. A missing amount
is never zero; an empty list is never automatically “no expenses”; unknown
income is never confirmed income. Reject NaN/infinity, numeric JSON money,
invalid dates, unsupported cash states, duplicate IDs, and contradictory balance
inclusion flags rather than letting loose `Decimal` parsing guess.
An event claimed settled after the balance observation date is contradictory;
reject/clarify it rather than use future knowledge. Different IDs with the same
description/date are not proof of a duplicate transaction; do not silently
deduplicate economic events from a label.

V1 requires an explicit declaration that all expected debits/essential spending
through the horizon are represented, or that none are expected. This is a
user-supplied scope declaration, not independently verified bank coverage.
If the declaration is missing/false, return `inputs_incomplete`, with field
paths/reasons and no affordability decision. Later UI/schema work must collect
it; the adapter must not mark existing website data complete on its own.
Insufficient history alone does not block an explicitly complete scheduled-only
forecast, but it always prevents claiming a recurring forecast was performed.

An explicitly unconfirmed credit may be excluded with a visible warning. A
credit whose confirmation is unknown cannot be counted; if its treatment or
completeness is ambiguous, request clarification. Missing FX or unresolved cash
amounts block the result. Cancelled/failed/non-cash/unrealized rows do not add
available cash. A decision is conditional on the supplied financial picture;
warnings cannot turn materially missing expenses into an unconditional “safe”.

Opening-balance rules are essential because the current simulator excludes
flows dated on/before request date:

1. Require `balance_as_of_date == request_date` and a declared settled-cash
   basis that includes settled history but excludes unsettled debits. A stale
   balance needs clarification or explicitly supported reconciliation; V1
   does not extrapolate it to today.
2. Do not replay settled history already included in that balance.
3. For understood pending/unpaid debits due today or overdue, reserve the
   unreflected amount once in an effective opening balance before calling the
   existing simulator. Mark them reserved in the evaluation metadata; do not
   also add them to future flows. If inclusion in the balance is unknown,
   return incomplete rather than drop or double-subtract them.
4. Unsettled credits dated today/past do not increase today's cash. Clarify a
   revised future settlement date or exclude them explicitly; do not move a
   promised salary to another day by assumption.
5. Pass understood future cash flows strictly after request date and through
   request date + 90 days. Ignore later rows for this horizon with a limitation,
   never claim safety beyond it. By default, check all supplied future debits
   before credits on the same date, independently of input array order. Missing
   `same_day_cash_flow_ordering` or `intraday_order_required` selects this policy;
   neither makes otherwise complete input incomplete. Known obligations must
   preserve the reserve before salary arrives. A discretionary later purchase
   can follow that day's actually settled salary, but cannot hide an earlier
   reserve breach. This is a conservative date-only model, not bank timestamps.
   Explicit `same_day_cash_flow_ordering: daily_netting_confirmed` enables daily
   netting and adds warning `same_day_flows_netted_as_confirmed`; the default
   adds `same_day_debits_before_credits`. Legacy CSV retains daily netting.

The effective balance may be below reserve (or negative after reserving known
debts); that is valid unfavorable financial information, not an engine crash.
The decision must remain subject to the reserve checks. Keep the raw input
snapshot separate from normalized amounts for reproducibility.

## 7. Proposed versioned JSON contract

The financial request examples are accepted by the private Python service.
Java/browser integration remains proposed. Response explanations below illustrate
the contract; the adapter emits its deterministic explanation text and normalization metadata.
Version the contract independently of the engine build identifier. Money on
both hops (React/Java and Java/Python) is a base-10 decimal **string**, validated
as finite non-exponent notation, at most two fractional digits and at most
`NUMERIC(19,2)` precision. No binary floats; serialize canonical amounts with two
fractional digits. Dates are `YYYY-MM-DD`; snapshot assembly time is ISO-8601 UTC.
Python constructs `Decimal` from the original string; Java uses `BigDecimal` and
`toPlainString()`. Preserve existing engine safe-amount round-down semantics.

### Java -> Python request

```json
{
  "schema_version": "1.0",
  "capability": "structured_full_payment_v1",
  "request_id": "purchase-001",
  "snapshot_id": "snapshot-001",
  "subject_ref": "subject-opaque-001",
  "assembled_at": "2026-10-19T10:00:00Z",
  "profile": {
    "home_currency": "INR",
    "current_available_balance": "50000.00",
    "minimum_balance_to_keep": "10000.00",
    "balance_as_of_date": "2026-10-19",
    "balance_basis": "settled_cash_excluding_unsettled_debits"
  },
  "coverage": {
    "expected_debits_complete_through": "2027-01-17",
    "confirmed_by_user": true,
    "recurrence_inference": false
  },
  "events": [
    {
      "event_id": "record-001",
      "description": "Upcoming expense",
      "direction": "debit",
      "amount": "20000.00",
      "currency": "INR",
      "settlement_date": "2026-10-25",
      "cash_state": "scheduled",
      "confirmation": "confirmed",
      "included_in_opening_balance": false
    },
    {
      "event_id": "record-002",
      "description": "Explicitly confirmed future income",
      "direction": "credit",
      "amount": "10000.00",
      "currency": "INR",
      "settlement_date": "2026-11-01",
      "cash_state": "scheduled",
      "confirmation": "confirmed",
      "income_kind": "salary",
      "included_in_opening_balance": false
    }
  ],
  "purchase": {
    "item_name": "Synthetic purchase",
    "request_date": "2026-10-19",
    "requested_amount": "15000.00",
    "desired_completion_date": "2026-11-15"
  }
}
```

The capability fixes full-payment-only permissions, no spending changes, and the
90-day horizon. It does not need arbitrary seller-option or AI configuration
fields. Reject attempts to enable deferred capabilities. Require the same
subject context for every input; no foreign IDs are resolved from any store.

### Completed decision: HTTP 200, including an affordable result

```json
{
  "schema_version": "1.0",
  "engine_version": "structured-v1.1.0",
  "request_id": "purchase-001",
  "snapshot_id": "snapshot-001",
  "outcome": "completed",
  "forecast_end_date": "2027-01-17",
  "decision": {
    "currency": "INR",
    "amount_safe_to_pay": "15000.00",
    "affordability_status": "affordable_now",
    "recommended_payment_method": "full_payment",
    "payment_plan": [{"date": "2026-10-19", "amount": "15000.00"}],
    "earliest_date_for_full_payment": "2026-10-19",
    "spending_changes_needed": [],
    "completes_by_deadline": true,
    "decision_explanation": "Pay INR 15,000 today. The supplied dated flows keep the INR 10,000 reserve protected throughout the forecast."
  },
  "limitations": ["supplied_data_only", "no_recurrence_inference", "full_payment_only"],
  "warnings": ["same_day_debits_before_credits"]
}
```

The example's lowest balance after this purchase and the supplied expense is
INR 15,000, above the INR 10,000 reserve. `amount_safe_to_pay` is capped at the
requested INR 15,000; it is not a new name for the website's uncapped headroom.
A wait decision includes a payment only when it meets the requested deadline.
If capacity is first reached after the deadline, the engine returns
`affordable_later` with the informational `earliest_date_for_full_payment`,
`not_recommended`, an empty `payment_plan`, and
`completes_by_deadline: false`. The response includes
`desired_completion_date_not_met` and the planner receives no late payment option.

### Valid unfavorable decision: still HTTP 200

For the same snapshot with request ID `purchase-002` and price `40000.00`:

```json
{
  "schema_version": "1.0",
  "engine_version": "structured-v1.1.0",
  "request_id": "purchase-002",
  "snapshot_id": "snapshot-001",
  "outcome": "completed",
  "forecast_end_date": "2027-01-17",
  "decision": {
    "currency": "INR",
    "amount_safe_to_pay": "20000.00",
    "affordability_status": "not_affordable",
    "recommended_payment_method": "not_recommended",
    "payment_plan": [],
    "earliest_date_for_full_payment": null,
    "spending_changes_needed": [],
    "completes_by_deadline": false,
    "decision_explanation": "The supplied forecast does not support a safe full payment of INR 40,000 within 90 days while retaining the reserve."
  },
  "limitations": ["supplied_data_only", "no_recurrence_inference", "full_payment_only"],
  "warnings": ["same_day_debits_before_credits"]
}
```

### Incomplete inputs: HTTP 422, no financial verdict

```json
{
  "schema_version": "1.0",
  "request_id": "purchase-003",
  "snapshot_id": "snapshot-002",
  "outcome": "inputs_incomplete",
  "decision": null,
  "error": {
    "code": "inputs_incomplete",
    "message": "Confirm the balance date and expected expenses before checking this purchase.",
    "fields": [
      {"path": "profile.balance_as_of_date", "reason": "required"},
      {"path": "coverage.expected_debits_complete_through", "reason": "not_confirmed"}
    ]
  }
}
```

### Engine/service failure: HTTP 503 example

```json
{
  "schema_version": "1.0",
  "request_id": "purchase-004",
  "snapshot_id": "snapshot-003",
  "outcome": "service_error",
  "decision": null,
  "error": {
    "code": "engine_unavailable",
    "message": "The purchase check is temporarily unavailable. Please try again."
  }
}
```

`null` and empty arrays are deliberate JSON representations; the existing CSV
serializer continues to use empty dates and `none`. JSON result enums retain
the engine's lowercase values, not the current frontend's uppercase conventions.

## 8. Validation, isolation, timeouts, and failure semantics

| Situation | Proposed public behavior |
| --- | --- |
| Valid complete input, safe or unsafe financial outcome | HTTP 200, `outcome=completed`. Persist as the authenticated owner's decision. |
| Malformed JSON, bad date/decimal, invalid enum, unsupported version | HTTP 400 with bounded structured field errors; no engine calculation/persisted financial verdict. |
| Well-formed but missing/ambiguous financial facts or unsupported financial capability | HTTP 422, `inputs_incomplete` or `unsupported_capability`, `decision=null`. Never convert to “not affordable”. |
| Missing authentication | Preserve Spring Security's existing behavior; do not change its current session/CSRF error statuses in this task. |
| Genuine CSRF failure | Remains HTTP 403; never relabel as engine/input failure. |
| Another owner's resource reference | Reject at Java ownership boundary, using non-disclosing not-found behavior; do not send it to Python. |
| Financial data changed during evaluation | HTTP 409 `financial_snapshot_changed`; never silently attach current-data meaning to an old result. |
| Python unavailable, unhealthy, or capacity exhausted | Java returns HTTP 503, generic `engine_unavailable`, no saved negative verdict. |
| Engine call exceeds deadline | Java returns HTTP 504 `engine_timeout`, `decision=null`; no automatic fallback or duplicate history row. |
| Invalid/mismatched/malformed engine response, failed invariants | HTTP 502 `invalid_engine_response`; retain only safe diagnostics and correlation ID. |
| Java decision persistence fails | HTTP 503 `decision_save_failed`; do not claim a saved success. |

Java must verify schema/engine support, matching request/snapshot IDs, currency,
finite decimals, bounds, status-method consistency, dates within horizon, plan
totals, and that returned event references belong to the sent snapshot. Python
also enforces deterministic plan invariants. Treat engine text as untrusted
display text; React escapes it. Never execute a returned instruction or log
entire financial payloads. Avoid HTML/stack traces, environment settings, or
secrets in error bodies. Use response and explanation size limits.

Java's implemented client defaults to 250 ms connect and a 3-second response
deadline covering headers and bounded body receipt, with headroom beyond Python's
worker and cleanup budgets. It does not itself cancel Python computation and
does not retry. The private Python launcher now enforces at most 1 MiB raw body,
1,000 events, two simultaneous spawned evaluation processes, and no evaluation
queue. Each worker has a 1.5-second deadline including spawn, evaluation and
result receipt. Timeout terminates/reaps the worker; cleanup can add up to
0.45 seconds under normal OS termination. This is not an end-to-end HTTP deadline:
body receipt/parsing, HTTP queuing and response transmission are outside it.
Client disconnect does not proactively cancel work; the worker deadline still
applies. If OS termination fails, its capacity slot stays occupied, failing closed.
See the service guide for Waitress connection/header limits and error mappings.
Health/startup never loads a dataset or calls a model. Production capacity and
cross-platform latency still require measurement before rollout.

Use a private loopback-bound service locally, and a private authenticated link
when deployed (environment-provided service credentials and verified TLS/mTLS).
Do not forward browser cookies, CSRF tokens, Google credentials, or database
credentials to Python. No browser CORS access to the engine is needed. Java's
engine URL is trusted server configuration, never a browser-supplied URL.

No shared `output.csv`, temporary user CSV directories, global `Dataset`, or
mutable cross-request financial cache is permitted. The current cache key
`(user_id, request_date)` is insufficient in a service because a balance or
event can change on the same day. Allocate a new context/cache per invocation,
and return JSON in memory. No shared extraction caches or global usage meter
on this path. Immutable versioned reference data is different from user state,
but V1 needs no FX reference data at all.

If later adding retries, Java must own an idempotency key scoped to owner plus
snapshot plus purchase, validate repeated payload identity, and avoid duplicate
decision saves. Initial integration has no automatic network retry. Python
calculation has no external side effect; saving a decision never moves money,
updates a balance, or implicitly creates a purchase financial record.

## 9. Safe refactoring boundary and CSV compatibility

Recommended eventual structure, with names illustrative:

```text
CSV loader + evidence extraction + recurrence ----+
                                                 |
                                                 v
                              deterministic decision core
                                                 ^
                                                 |
JSON validation + structured-only normalization --+
```

Extract a typed decision core from `decide_for_request` after flow preparation:
it receives a `Request`, `UserFinancials`, explicit future `CashFlow` objects,
and explicit payment options/converter; it runs the existing timeline, safe
amount/date, plan generation/ranking, explanation, and validation logic. Return
a typed decision plus the metadata needed by the existing validator, rather
than making the HTTP layer parse pipe-delimited CSV payment plans.

The structured adapter constructs request-local `Profile`/`Request` compatibility
objects and `UserFinancials` with **no regular series**, no unresolved blanks,
no variable-spend inference, fixed debits, and the explicit normalized ledger.
Use the existing cash-flow arithmetic/plan algorithms, not a second Java
forecast implementation. Compatibility values for disabled features must be
documented policy restrictions, not synthetic evidence. Keep all state local.

Keep `decide_for_request(dataset, fx, request, financials_cache)` callable for
the CSV path. It continues its existing extraction/recurrence preparation,
delegates to the shared core, then renders and validates the exact existing
eight-column row. Keep `python code/main.py`, `--dataset-dir`, `--requests`,
and `--output` supported, with the same rounding, empty-date/`none` encoding,
and CSV output order. `run()` alone owns CSV I/O; website calls never invoke it.
No batch CLI invocation per web request and no filesystem path parameters in
the service DTO. Compare before/after deterministic CSV fixtures byte for byte;
do not run live models to establish refactoring parity.

Do not change the current historical recurrence rules, FX fallbacks, or optional
extraction behavior while extracting the core. Tests should expose differences
as separately scoped future fixes, not blend them into a transport refactor.

## 10. Authentication and verification status (unchanged by this design)

Observed implementation:

- Session authentication remains JDBC-backed, with BCrypt password hashing,
  CSRF cookie/header checks, and explicit session security-context saving.
- Registration normalizes email, uses PostgreSQL uniqueness as the final guard,
  and returns structured 409 for the relevant email constraint. Invalid
  credentials return generic 401; genuine CSRF failures remain 403. Direct
  controller error responses avoid the earlier error-dispatch masking problem.
- Account verification uses an emailed six-digit OTP; successful verification
  alone does not authenticate. Password login then requires its own OTP.
  Codes are hashed, expire in five minutes, allow five attempts, and are
  single use. Resend issuance has a one-minute cooldown. Unverified accounts
  with a valid password enter the account-verification flow first.
- Google OIDC is conditionally enabled by server configuration. The resolver
  requires a verified email/stable Google subject and refuses automatic linking
  to an existing password account. No JWT replaces the app session.
- The frontend shows OTP entry immediately during submission but prevents
  confirmation before the backend has accepted the credentials and mail send.
- Local provider settings have a Windows-user-encrypted, Git-ignored store;
  the backend reads environment values. No credential file was opened for this
  documentation task.

Evidence and outstanding work:

- Latest existing Surefire reports: 66 tests total, **61 passed, 5 skipped**, no
  failures/errors. The skipped tests are opt-in PostgreSQL integration tests.
  Earlier PostgreSQL runs passed, but they were not rerun for the latest SMTP
  configuration. These counts do not establish finance API correctness.
- The frontend production build passed in the preceding UI task. No browser
  acceptance run is established by these builds or by this documentation task.
- Earlier SMTP authentication failures were diagnosed; subsequent no-send Java
  authentication checks succeeded. The latest diagnostic compared connection
  setup around 3.6 s versus 2.1 s, not a complete password-to-inbox benchmark.
  Live OTP delivery latency after the latest restart remains unverified.
- Google consent/callback in a real browser, the complete latest registration/
  login/logout journey, and fresh user-isolation acceptance checks remain to
  be verified. Earlier manually reported login is not an independent browser
  test. Replacement of the previously exposed OAuth secret has not been
  independently confirmed; handle that separately without reproducing it.
- Dead legacy verification error wording still exists in `AuthController`
  (including a reference to the removed login-page verification button).
  Record this as follow-up cleanup; it is not modified here.

## 11. Implementation sequence and smallest next task

1. **Implemented by Task 11:** extract the pure decision core and add an in-memory structured
   adapter with synthetic contract fixtures, without HTTP, Java changes, DB,
   dependencies, or frontend changes. Accept only the capability above;
   prove exact decimal/date parsing, completeness failures, same-day reserve
   normalization, supported future income, and request-local isolation.
   Preserve `decide_for_request` and byte-for-byte CSV fixtures. This is the
   smallest useful step because it proves safe reuse and financial semantics
   before a network service can hide an adapter bug.
2. Task 14 implements Java DTO/schema/capture APIs and snapshot assembly for the
   missing financial facts. Frontend collection remains future work. Existing rows remain incomplete until their
   meaning is confirmed. Review versioned decision/history storage and snapshot
   identity/revision together. No integration cutover before these gaps close.
3. **Implemented by Task 12:** wrap the tested adapter in a private Python JSON service with version and
   size validation, service authentication, bounded workers/deadlines, and
   no DB/filesystem/model access. Flask/Waitress and pinned runtime dependencies
   are documented in the service guide.
4. **Client/result validator implemented and independently tested by Task 13,
   without switching the live purchase endpoint.** Next collect the missing
   financial facts in step 2 using the Task 14 APIs/snapshot assembler. Historical
   storage also exists; live orchestration still needs short snapshot/save
   transactions, ownership/idempotency checks, versioned public DTOs, and
   failure handling. Test A/B isolation, unavailable/slow/malformed engine,
   stale snapshots, duplicate submissions, and no false “not affordable”.
5. Connect the versioned React consumer, render incomplete/service states and
   rich decisions/history, and run an actual browser acceptance suite. Verify
   that Python is inaccessible directly from the browser and existing auth
   still works. Keep old and new historical results distinguishable.

Useful first adapter fixtures: full payment now; full payment only after a
confirmed dated credit; pending credit excluded; no safe full payment in the
window; unknown balance date; missing essential-expense coverage; unresolved
amount; zero balance intentionally supplied; same-day pending debit reserved
once; settled history not replayed; overdue unreflected debit; mixed currency
rejected; no recurrence/installment offers invented; debit-before-credit ordering and explicit netting;
two subjects sharing local event IDs without state leakage; same subject/date
with changed inputs; unchanged CSV output on existing deterministic fixtures.

Task 10 validation is document review plus JSON/date/money-example checks only.
No services, live authentication, model calls, migrations, application builds,
or full-dataset runs are necessary for this document-only change.
