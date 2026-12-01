# Financial records, facts, and snapshots

These authenticated APIs capture the facts needed for `structured_full_payment_v1`.
Preview validates facts without calling Python or saving a decision. The optional
engine client need not be enabled for these APIs.

## Schema and legacy data

- **V5__structured_financial_facts.sql** adds nullable profile observation/basis,
  explicit setup and expense-coverage acknowledgement, opaque subject reference,
  and a balance-observation UUID. Records gain a separate settlement date,
  currency, cash state, confirmation, income kind and balance-inclusion assertion
  tied to an observation UUID. No legacy values are backfilled. Default balances,
  due dates, record statuses and labels do not establish these facts.
- **V6__versioned_engine_decisions.sql** creates a separate `engine_decision`
  table for immutable historical snapshot/result JSONB, contract/build/capability
  versions, correlation IDs, owner, fingerprint and creation time. The legacy
  `purchase_decision` table and its original uppercase statuses stay unchanged.
- V1-V4 were not edited. These migrations were tested only on a disposable
  PostgreSQL instance; they have **not been applied to the development database**
  by this task. A later backend restart against that database will apply them.

Money remains NUMERIC(19,2). New facts APIs accept decimal **strings**, at most
17 integer and two fractional digits; balances/reserve allow intentional zero,
purchases/events must be positive. Existing profile/record writes now reject
excess precision instead of allowing PostgreSQL to round it silently. The legacy
purchase request and calculation are unchanged. Dates are ISO dates in Python's
supported years 1..9999; a purchase requires room for its full 90-day horizon.

## Authenticated API contract

All paths below begin `/api/v1/financial-facts`. Use the existing session cookie
and CSRF acquisition/header flow for PUT/POST, without any user ID in requests.
Ownership always comes from the authenticated principal. An unknown/foreign
record ID returns 404. Existing security still rejects unauthenticated/CSRF-invalid
requests; no security rules or authentication routes were changed.

| Method/path | Purpose |
| --- | --- |
| GET /profile | Current values plus nullable confirmation/date/basis/coverage facts |
| PUT /profile | Explicit financial setup and a new balance observation |
| PUT /coverage | Declare coverage through a supplied date, or withdraw acknowledgement |
| GET /records | Own records, including their nullable engine metadata |
| GET /records/page | Search, filter, sort, and page through owned records |
| GET /records/summary | Full record count and upcoming amounts by currency |
| GET /records/{id} | Complete owned record for the editor |
| POST /records | Create the ledger entry and its financial facts |
| PUT /records/{id}/entry | Edit the ledger entry and its financial facts |
| PUT /records/{id} | Attach/correct engine facts for an existing owned record |
| POST /snapshots | Assemble a read-only preview; no engine call/history write |

Profile example:

```json
{
  "homeCurrency": "INR",
  "currentBalance": "50000.00",
  "minimumReserve": "10000.00",
  "balanceAsOfDate": "2026-10-19",
  "balanceBasis": "settled_cash_excluding_unsettled_debits"
}
```

The basis asserts that the balance includes settled history and excludes all
unsettled debits. A bank's displayed available balance may already reserve
pending payments: do not copy that value and subtract those payments again.
Reconcile the balance to the declared basis first. Zero defaults are unknown
until explicitly submitted through this endpoint. Supported currencies are
INR, USD, EUR, ZAR and IDR. Changing currency never converts existing amounts.

Record facts example (after creating a record through existing POST /api/records):

```json
{
  "settlementDate": "2026-10-25",
  "currency": "INR",
  "cashState": "scheduled",
  "confirmation": "confirmed",
  "incomeKind": null,
  "includedInOpeningBalance": false
}
```

The old record dueDate/status remain separate; metadata does not reinterpret or
overwrite them. The new list returns amount as a decimal string and adds
`balanceInclusionCurrent` so the UI can identify a stale inclusion assertion.

- cashState: `settled`, `pending`, `scheduled`, `cancelled`, `failed`, `unrealized`.
- confirmation: `confirmed`, `unconfirmed`, `unknown`. Unknown active cash meaning
  is stored as unknown and blocks readiness. Unconfirmed debits also block it.
- incomeKind, applicable only to INCOME: `salary`, `bonus`, `commission`,
  `refund`, `investment_gain`, `other`. Required for confirmed scheduled income.
  Only confirmed scheduled future salary can fund a later payment. Pending or
  unconfirmed credits and unsupported future income remain explicitly classified;
  the Python adapter will exclude them, not infer salary from a label.
- includedInOpeningBalance must be true for settled records and false for
  unsettled records under this basis. A settled date cannot follow observation.
  The server associates the assertion with the current balance observation;
  the browser never supplies an owner or observation UUID.

Coverage example, submitted **after** records have been captured/reconciled:

```json
{"expectedDebitsCompleteThrough":"2027-01-17","confirmedByUser":true,"weeklyEssentialAllowance":"0.00"}
```

This is a user declaration of expected debits and essential spending through
the supplied date. A weekly allowance accounts for unlisted essentials. Zero
means the user has already listed them. A positive allowance becomes forecast
debits in the assembled snapshot. Partial coverage or `confirmedByUser:false`
can be saved and cannot produce a ready snapshot.

Profile updates create a new observation even on the same date. Reconfirm each
relevant record's inclusion afterward. Legacy profile writes clear V1 setup;
record creates/deletes and metadata edits invalidate expense coverage. Financial
mutation paths lock the account row to serialize these changes with coverage
acknowledgement. Out-of-band administrative SQL bypasses these application rules.

Snapshot request:

```json
{
  "itemName":"Synthetic purchase",
  "amount":"15000.00",
  "requestDate":"2026-10-19",
  "desiredCompletionDate":"2026-11-18",
  "sameDayCashFlowOrdering":null
}
```

Request date must match the balance observation. Deadline is between that date
and date+90 inclusive. These preview dates are explicit for deterministic replay;
they do not certify the observation is current today. A later live evaluation
flow still needs an explicit business-date/currentness policy.

Missing sameDayCashFlowOrdering, null, or `intraday_order_required` selects the
conservative debit-before-credit policy and never causes missing-input failure.
Only `daily_netting_confirmed` opts into daily netting. Preference/date/deadline
belong to each request and its stored snapshot, not a global recurring schedule.

- **200 ready**: `{outcome, snapshot, inputFingerprint, missingInputs:[]}`.
  Snapshot uses the actual snake_case Python contract, decimal strings and ISO
  dates; it has newly generated request/snapshot IDs and an opaque subject ref.
- **422 inputs_incomplete**: snapshot/fingerprint are null; missingInputs lists
  field-specific paths/reasons such as profile.balance_as_of_date or
  records[42].included_in_opening_balance. An oversized relevant ledger also
  blocks with `events: too_many_relevant_records`; it is never silently truncated.
- **422 unsupported_capability** for an existing event currency requiring FX.
- **400 invalid_input** for malformed/types/range/cross-field errors. The scoped
  advice supplies safe field reasons without echoing submitted/rejected values.
- No failure or missing fact becomes a not-affordable financial decision.

## Workspace records API

`GET /records/page?page=0&size=12` returns `items`, `page`, `size`,
`totalElements`, `totalPages`, `hasNext` and `hasPrevious`. Pages are zero-based
and use a fixed size of 12. Optional filters apply before pagination.

- `q` searches the description, case-insensitively, up to 160 characters.
- `kind` accepts `INCOME`, `EXPENSE` or `BILL`. `status` accepts `UPCOMING` or `SETTLED`.
- `sort` accepts `due` (default), `due_desc`, `newest` or `amount`. Amounts sort
  within currency groups. Each sort has an ID tie-breaker.

`GET /records/summary` returns the owner's complete record count and upcoming
income and expense amounts grouped by recorded currency. Rows with unknown
currency contribute to counts only. The page's active search and filters do not
change these totals.

`POST /records` and `PUT /records/{id}/entry` accept `{record, facts}`.
`record` contains kind, label, decimal-string amount, due date, status,
flexible and protectedExpense. `facts` uses the settlement/currency example
above. Creation returns 201 and editing returns 200. The ledger and facts
are validated and saved together. Record deletion still uses `DELETE /api/records/{id}`.

## Snapshot consistency and storage boundaries

Assembly uses a new, read-only REPEATABLE READ transaction with a declared
5-second Spring/JPA timeout. It reads the authenticated account and at most
1,001 owned records in stable ID order. Known settlement dates beyond day 90
are outside scope; undated legacy rows are included regardless of due date,
because they could represent an overdue obligation. Historical settled rows
remain included for consistency/inclusion checks; a ledger exceeding the cap
requires reconciliation rather than a guessed/pruned financial picture.

This isolation keeps profile and event reads on one PostgreSQL snapshot, as
verified with a concurrent committed update. The Spring/JDBC timeout is not an
absolute HTTP/process kill deadline. Transaction ends before assembly returns;
all returned calculation objects/lists are request-local and detached. A future
caller must not wrap assemble -> HTTP -> save in an outer transaction.

No cash normalization, reserve subtraction, salary counting or forecasting is
done in Java. The adapter owns those calculations. The fingerprint hashes
financial inputs/request policy plus the observation ID, excluding generated
request/snapshot IDs and assembly timestamp. It is stable for unchanged facts,
not a client authorization credential or proof of bank accuracy.

Internal EngineDecisionStorage accepts only a complete prepared snapshot and
revalidates a completed typed engine result with matching owner/correlation and
invariants before writing. There is no public snapshot/result upload endpoint.
Storage is **historical**, even if financial facts have since changed; it never
claims the result describes current finances. Future live persistence needs a
stale-snapshot check or an explicitly historical UI. Unique request/snapshot
constraints prevent duplicate rows; automatic retries/idempotency workflows are
not added here. Engine input problems are not saved as completed decisions.

## Privacy and retention

JSON is built only from whitelisted financial DTOs, never AppUser serialization.
No email, display name, password/OTP hash, provider credential, cookie or session
token is stored in the snapshot/result. Event descriptions are generic rather
than copied private labels. Purchase itemName remains bounded financial context;
all snapshot financial data is still sensitive and must not be logged.

Stored rows are immutable through the application model and owner-filtered
reads are available; account deletion cascades these rows. The database/backup
still holds financial JSON in plaintext from the application's perspective.
No automatic retention expiry or at-rest encryption was added. Production
retention/backup access and any future history/export endpoint need an explicit
policy and authenticated owner filtering. Legacy history is not relabelled.
The V1 advice avoids echoing rejected values; the existing legacy MVC validation
resolver can still log rejected financial values (observed with synthetic test
input). A broader production logging/privacy review remains separate work.

## Tests and safe isolated PostgreSQL command

From repository root (Docker Desktop running, existing postgres:16-alpine image):

```powershell
python product/backend/scripts/verify-financial-facts.py
```

The standard-library runner creates a uniquely named disposable PostgreSQL
container, random loopback host port, generated environment-only password and
test database named buyorwait_snapshot_test_<random>. It uses tmpfs, no development
volume or Compose service. It runs FinancialFactsMigrationTest and
FinancialFactsPostgresTest, then stops/removes only that generated container.
It never runs clean, resets the development DB, or uses its datasource settings.
If cleanup fails, it prints the exact generated container name to stop manually.

Tests fail closed unless the dedicated URL has the expected loopback/test-name
shape and is not port 5432. RUN_FINANCIAL_POSTGRES_TESTS is the independent opt-in;
do not substitute RUN_POSTGRES_TESTS, which belongs to earlier authentication tests.
No engine or real user data is used. Migration fixtures first migrate an isolated
schema to V4, insert old rows, then apply V5/V6 and verify values/unknowns/history.
The application context also runs Flyway and Hibernate schema validation against
fresh PostgreSQL, and tests ownership/CSRF, validation, precision, coverage
invalidation, limits, historical storage and repeatable-read consistency.

From product/backend:

```powershell
.\mvnw.cmd --batch-mode verify
.\mvnw.cmd --batch-mode '-Dtest=FinancialSnapshotAssemblerTest,FinancialFactsValidationTest' test
```

Default verify explicitly skips PostgreSQL opt-ins and the real Python smoke;
the separate isolated runner must pass before claiming migration verification.

## Frontend workflow

1. Financial setup: homeCurrency, decimal-string currentBalance/minimumReserve,
   balanceAsOfDate, explicit settled-cash balanceBasis acknowledgement.
2. Record editing: existing kind/label/amount/dueDate/status plus separate
   settlementDate, currency, cashState, confirmation, incomeKind for income,
   includedInOpeningBalance. Use the workspace record routes to save the entry
   and facts together. Keep money as strings throughout.
3. Show unknown/null and balanceInclusionCurrent:false as needing confirmation.
   A new balance observation requires inclusion review, not automatic reuse.
4. After edits, collect expectedDebitsCompleteThrough and confirmedByUser covering
   all essential/expected dated debits through requestDate+90, even for an empty list.
5. Purchase preview: itemName, amount string, requestDate, desiredCompletionDate,
   optional explicit daily-netting acknowledgement. Default is conservative.
6. Readiness confirms that saved facts can form a snapshot. To calculate and
   save a forecast, use the [engine decisions endpoint](ENGINE_DECISIONS.md).
