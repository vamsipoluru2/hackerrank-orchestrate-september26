# Authenticated forecast decisions (Task 16)

React -> Spring Boot -> private Python -> Spring Boot -> PostgreSQL is now
connected for `structured_full_payment_v1`. Legacy `POST /api/decisions/check`
and its history remain separate and compatible. No payment is executed, balance
deducted, recurrence inferred, installment offered, or automatic retry made.

## API

All routes use existing session authentication; POST requires the existing fresh
CSRF header. No browser receives the engine credential. No owner ID is accepted
as an ownership instruction: unknown `ownerId`/`userId` properties are ignored
by the existing JSON configuration, and the principal determines ownership.

`POST /api/v1/engine-decisions` accepts the same validated purchase fields as
snapshot preview, **not** a client-uploaded snapshot or result:

```json
{
  "itemName": "Synthetic purchase",
  "amount": "15000.00",
  "requestDate": "2026-10-20",
  "desiredCompletionDate": "2026-11-19",
  "sameDayCashFlowOrdering": null
}
```

- **201** `{outcome:"completed",fields:[],decision:{summary,snapshot}}`.
  `summary` contains UUID id, evaluatedAt, contractVersion, engineVersion,
  capability, inputFingerprint, the exact purchase JSON and validated `result`.
  `result` retains the Python snake_case envelope, money strings and ISO dates.
  `snapshot` is the exact evaluated JSON, not reassembled from later facts.
- **422** `{outcome:"inputs_incomplete"|"unsupported_capability",fields:[{path,reason}],decision:null}`.
  Assembler issues return before consulting the client, including when engine
  integration is disabled. Validated Python input issues use the same shape.
- **400** malformed/invalid purchase fields: `{code:"invalid_input",fields:[...]}`.
  Validated Python invalid-input responses use the evaluation envelope with
  outcome `invalid_input`. No input problem is saved as a financial decision.
- **GET /api/v1/engine-decisions**: 200 array of latest **20** own summaries,
  ordered by record time then ID descending. No full event snapshots in the list.
- **GET /api/v1/engine-decisions/{uuid}**: 200 `{summary,snapshot}` for an owned
  historical record. Unknown and foreign UUIDs both return 404; malformed UUIDs
  return 400. No owner entity, email, session, credentials or tokens are serialized.
- Success/history responses use `Cache-Control: no-store`. Existing security
  rejects unauthenticated/CSRF-invalid calls; these remain access failures.

Service errors have `{outcome:"service_error",code,message}` and no financial
decision. Messages are fixed; exception bodies and remote diagnostic text are
not forwarded. Main mappings:

| Cause | HTTP/code |
| --- | --- |
| Disabled integration | 503 `engine_disabled` |
| Transport unavailable | 503 `engine_unavailable` |
| Python capacity full | 503 `engine_capacity_exhausted` |
| Python unconfigured/interruption | 503 `engine_service_unconfigured` / `engine_interrupted` |
| Connect / Java response / Python worker timeout | 504 `engine_connection_timeout` / `engine_response_timeout` / `engine_remote_timeout` |
| Invalid response / engine failure / service authentication / local envelope | 502 `engine_invalid_response` / `engine_engine_failure` / `engine_authentication` / `engine_invalid_request` |
| Database read/write/commit failure | 503 `decision_storage_unavailable` |
| Unexpected orchestration failure | 500 `decision_internal_error` |

A failed/ambiguous write or lost HTTP response must prompt a history check,
not an automatic repeat purchase evaluation. This task adds no cross-request
idempotency key: explicit repeated successful evaluations produce separate rows.
React disables financial controls and uses an immediate submission guard while
evaluation is pending. Separate tabs or direct callers can still submit twice.

## Transactions and historical meaning

`EngineDecisionService.evaluate` uses NOT_SUPPORTED, suspending any outer
transaction. The existing assembler uses its own bounded REQUIRES_NEW,
read-only REPEATABLE READ transaction (5 seconds). It finishes before HTTP.
The client then performs one authenticated, validated call with existing finite
timeouts: connect 250 ms and full-response 3 seconds by default, including
headroom beyond Python's 1.5-second worker deadline. Java timing out does not
itself cancel Python computation; the service enforces its own worker deadline.

`EngineDecisionStorage.saveValidated` runs in a **separate** REQUIRES_NEW
transaction (5 seconds), verifies ownership/fingerprint and revalidates the
completed response/correlation before flushing the exact V6 snapshot/result.
No outer transaction spans snapshot -> HTTP -> save. The PostgreSQL test changes
the owner's facts during the mocked HTTP call and proves the old evaluated
snapshot is what gets saved. No fresh-data claim is made at persistence time.

`evaluatedAt` is the V6 `created_at` timestamp: Java's time recording a validated
completed evaluation, not a Python-measured computation start/end timestamp.
The snapshot separately records `assembled_at` and its explicit observation and
purchase dates. The UI labels all results as historical snapshots and shows
their recorded time; facts may change during or after evaluation. Money and
payment execution are untouched. Existing explicit-date/replay policy remains:
request date must match the observed balance, but need not equal today's date.

V6's privacy/retention boundaries remain as documented in FINANCIAL_FACTS.md:
bounded item context and financial JSON, opaque subject references, no auth
material, no automatic retention expiry or additional at-rest encryption.
History is bounded by row count, with at most 1,000 events per snapshot; listing
still loads those stored JSON rows inside its 5-second read transaction before
producing summaries. Transaction timeouts are not absolute process kill limits.

## Local startup and shutdown (PowerShell)

PostgreSQL must already be running. Use the existing pinned Python environment
from `code/docs/ENGINE_SERVICE.md`. Stop the currently running project backend before
starting another one. From `product/backend`:

```powershell
.\start-engine-local.ps1
```

This starts only private Python on **127.0.0.1:8091** and the local backend on
8080. It reuses `start-local.ps1` and encrypted local Gmail/Google settings without
changing login. If required auth settings are absent, that existing helper asks
for them locally. It does not start PostgreSQL or React. It refuses occupied
ports and permits an alternative loopback engine port with `-EnginePort 8092`.

The engine secret comes from process environment `ENGINE_SERVICE_TOKEN`; if
absent the helper generates one for this run. It is shared only through child
process environments, never source/CLI/browser/log output or a plaintext file.
`ENGINE_ENABLED=true` and `ENGINE_BASE_URL=http://127.0.0.1:8091` are set for the
backend child. Enabling integration without URL/secret fails clearly at startup;
normal `start-local.ps1` leaves optional integration disabled unless configured.
The helper restores the calling environment on exit and stops only its own
Python process tree, including Windows venv interpreter children. Logs are in
ignored `.local/`; avoid publishing local logs containing financial/session data.

For the foreground helper use Ctrl+C. For this task's background launch, stop
only the reported backend Java PID; its helper then cleans up its engine. If a
helper is forcibly terminated, check loopback 8091 and stop only its verified
remaining engine process tree. `docker compose -f compose.yaml -f
compose.local.yaml stop db` from `product` preserves the PostgreSQL volume.
Never use `down -v`. Keep the service private; no public binding/tunnel/deployment
was added. No external or live AI calls occur.

## Verification

From `product/backend` and `product/frontend`, respectively:

```powershell
.\mvnw.cmd --batch-mode verify
npm.cmd test
npm.cmd run build
```

From repository root, with Docker Desktop:

```powershell
python product/backend/scripts/verify-engine-decisions.py
.\.venv-engine\Scripts\python.exe code/tests/run_offline.py
.\.venv-engine\Scripts\python.exe -m unittest discover -s code/service_tests -q
```

The integration runner generates an environment-only service secret, launches
private Python on a random loopback port, and reuses the Task 14 disposable
PostgreSQL runner/strict datasource-name guard. It runs 27 database/HTTP tests:
Task 14 migrations/facts (13), engine decision PostgreSQL cases (13) and the real
HTTP scenario (1). The real HTTP test starts Spring Boot on a random local port,
registers two synthetic accounts through actual registration/email-code/login
OTP routes, uses independent cookie jars and fresh CSRF tokens, calls real
Python and verifies persistence/history/owner rejection. Only outbound email is
mocked to capture codes; it does not validate Gmail delivery. Accounts and their
sessions are deleted, then the disposable database and Python tree are removed.
Development datasource/volumes/user data are never used by this runner.

Observed synthetic outcomes: INR 50,000 balance / 10,000 reserve, a 20,000 bill
on 2026-10-21 and confirmed 20,000 salary on 2026-10-30, observed/requested on
2026-10-20, deadline 2026-11-19, coverage through 2027-01-18:

| Price | HTTP/outcome | Earliest full payment |
| --- | --- | --- |
| 15000.00 | 201 affordable_now | 2026-10-20 |
| 25000.00 | 201 affordable_later | 2026-10-30 |
| 100000.00 | 201 not_affordable | none |

The scenario also verifies incomplete inputs 422; missing CSRF 403; other-owner
detail 404 and empty history; own history length 3; legacy endpoint still works;
balance unchanged after evaluation; stored snapshot unchanged after a new balance
observation; and logout access 403. Stub/client and PostgreSQL tests cover timeout,
unavailability, invalid response, capacity/authentication failures, sanitized
unexpected errors, response validation and unchanged legacy history.

Standard Maven verify reports 129 tests / 103 executed / 26 skipped because
conditional parameterized PostgreSQL methods are counted as single skips.
The separate runner expands/runs 27 cases with no skips. Five earlier email-DB
opt-ins and the earlier client-only Python smoke are not rerun here; this task's
real HTTP test is a separate, broader end-to-end check. Frontend has 16 focused
tests plus the production build. Python offline 136 tests and HTTP 31 tests pass.
During concurrent suite execution one existing spawned-worker error test exceeded
its deadline; the unchanged HTTP suite passed when rerun alone. Tight Windows
worker-startup timing under load remains a limitation, not a changed deadline.

Final development-service check: private Python health is HTTP 200 and backend
readiness is HTTP 200; PostgreSQL is healthy and V1–V6 validate at startup. The
backend's **overall** `/actuator/health` currently returns **503**: its existing
mail health check logged `jakarta.mail.AuthenticationFailedException`. Existing
Gmail credentials were reused, not changed, and no mail check was disabled.
Consequently real Gmail OTP delivery/new interactive login remains blocked or
unverified until the local sender configuration is corrected. This is separate
from the passing isolated engine flow, whose outbound mail is explicitly mocked.

## Manual browser verification — not executed

Browser automation exposed no apps/browsers, so there are no browser screenshots
or verified clicks. Component rendering and HTTP evidence are separate checks.

1. Open **http://127.0.0.1:5173** consistently. Log into a dedicated synthetic
   test account through normal email/password/OTP; do not use personal finances.
2. Save INR balance `50000.00`, reserve `10000.00`, observation `2026-10-20`,
   explicitly confirm settled-cash basis. Add the synthetic bill and salary from
   the table above: proper settlement date, INR, scheduled, confirmed, not already
   in opening balance; choose salary for income. Explicitly confirm coverage
   through `2027-01-18` only after reviewing the test facts.
3. Preview a purchase with request `2026-10-20`, deadline `2026-11-19` and price
   `15000.00`. Readiness alone must not create a decision. Then click **Evaluate
   and save forecast**: expect Affordable now, safe `15000.00`, earliest
   `2026-10-20`, explanation, assumptions, engine version and recorded time.
4. During evaluation, verify financial controls are disabled and repeated clicks
   produce only one POST. No legacy POST should be sent by the forecast button.
5. Explicitly evaluate `25000.00` and `100000.00`: expect later on `2026-10-30`
   and not affordable, respectively. All three should appear in **Forecast
   decision history**, separate from **Legacy decision history**.
6. Refresh and open saved forecast detail. Save a new observed balance or edit
   a record. Old forecasts must retain their original values/time and historical
   label; a new evaluation should return actionable incomplete/stale facts until
   inclusion and expense coverage are explicitly reconfirmed.
7. Try `1.001` or an invalid deadline: expect validation, not “engine unavailable”.
   Stop only the private engine and evaluate complete facts: expect a service
   error, no negative financial decision or automatic retry. Check history before
   resubmitting after any uncertain network/write failure. Restart the helper
   with the backend stopped to restore a shared ephemeral credential.
8. In a second synthetic account, confirm forecast history contains no first-user
   entries and direct access to its saved UUID fails. Log out and verify protected
   data disappears. Check console/network errors without copying credentials,
   cookies or tokens. Remove only your own test records if cleanup is desired.
