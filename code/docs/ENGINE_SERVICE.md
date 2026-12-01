# Private structured engine service

The private Python service evaluates purchase snapshots from the Java backend.
The service uses the supplied snapshot, with optional AI planning over
engine-verified options. Java owns database access and saved forecasts.
[Java client setup](../../product/docs/ENGINE_CLIENT.md) ·
[Forecast API](../../product/docs/ENGINE_DECISIONS.md) ·
[Calculation contract](STRUCTURED_ADAPTER.md)

## Install and start locally (PowerShell, repository root)

Supported runtime: **CPython 3.14.x**, verified on Windows and in the Linux
Docker deployment. Flask 3.1.3 provides routing/testing;
Waitress 3.0.2 serves HTTP on Windows without a debug server. All runtime
dependencies, including transitive packages, are pinned in requirements-service.txt.
The offline calculation/CSV suite still needs no external dependencies.

### Choose a purchase-planning model

Set `PLANNER_MODE=live` to let a model choose among payment options already
verified by the engine. Use `PLANNER_PROVIDER=anthropic` (the default),
`ANTHROPIC_API_KEY`, and an optional `PLANNER_MODEL` to call an Anthropic model.
The service calls Anthropic over HTTPS using Python's standard library.

To use a local model, set `PLANNER_PROVIDER=llama_cpp`, `PLANNER_LOCAL_URL` to
the server's HTTP origin, and `PLANNER_MODEL` to the alias supplied to llama.cpp.
Use `http://127.0.0.1:8081` or `http://[::1]:8081` for a server on the engine's
loopback interface. Use `http://host.docker.internal:8081` from Docker Desktop
when llama.cpp runs on the host. The origin accepts an optional trailing slash.
The client calls the chat completions endpoint without a cloud API key and
rejects other hosts, protocols, credentials, paths, queries, and fragments.
Restart the Python engine to apply configuration changes.

`PLANNER_MODE=offline` uses a rule-based policy over the same verified
options. Live provider failures and invalid replies fall back to that
policy and add `ai_plan_unavailable`. The model receives the planning goal
and eligible dates. It has no access to amounts, account details, or the
ability to modify the financial decision. To compare either provider
with that policy on synthetic options, see the
[purchase planner benchmark](../../docs/BENCHMARKS.md).

```powershell
python -m venv .venv-engine
.\.venv-engine\Scripts\python.exe -m pip install -r code/requirements-service.txt
```

Set a private service credential in the **current terminal environment**, never
in a source file, CLI argument, browser or URL. For a new local credential:

```powershell
$env:ENGINE_SERVICE_TOKEN = (& .\.venv-engine\Scripts\python.exe -c 'import secrets; print(secrets.token_urlsafe(32))')
$env:ENGINE_PORT = '8091'  # optional, default 8091; range 1024..65535
.\.venv-engine\Scripts\python.exe code/engine_service.py
```

The credential is captured, not printed. It must be at least 32 non-whitespace
ASCII characters. Java client configuration must receive the same secret through
its own local environment. No Google, Gmail or user-session credentials belong
here. Changing the service credential requires restart. The launcher refuses
to start if it is absent/weak, and **always binds 127.0.0.1**; host binding is
not configurable. No frontend/backend/PostgreSQL process is started by this.
Do not expose it via public tunnels, port forwarding or another WSGI launcher.
HTTP has no TLS locally; a later private deployment needs verified TLS/mTLS.

## Endpoints and outcomes

- `GET http://127.0.0.1:8091/health`: unauthenticated minimal liveness/configuration
  check, `200 {"status":"UP"}`. It does not run a financial evaluation, check Java,
  inspect PostgreSQL, or prove worker capacity. An unconfigured application
  constructed programmatically returns `503 {"status":"DOWN"}`.
- `POST http://127.0.0.1:8091/internal/engine/v1/decisions`:
  `Authorization: Bearer <ENGINE_SERVICE_TOKEN>` and `Content-Type: application/json`.
  Accepts exactly the schema 1.0 snapshot, capability `structured_full_payment_v1`.
  Uses `evaluate_snapshot()` without duplicating calculations.

| Condition | HTTP / outcome |
| --- | --- |
| Completed safe or not-affordable financial decision | 200 / `completed` |
| Missing/ambiguous financial facts | 422 / `inputs_incomplete`, `decision: null` |
| Unsupported capability (including FX) | 422 / `unsupported_capability`, no decision |
| Invalid schema/date/money, unknown fields | 400 / `invalid_input`, no decision |
| Malformed UTF-8/JSON, duplicate keys at any depth, NaN/Infinity constants | 400 / `invalid_input`, code `invalid_json` |
| Wrong media type/charset | 415 / `invalid_input` |
| Body/event limit exceeded | 413 / `invalid_input` |
| Missing/wrong service credential | 401 / `service_error`, code `service_unauthorized` |
| No configured secret (programmatic application) | 503 / `service_error`, `engine_unconfigured` |
| Both evaluation slots occupied | 503 / `service_error`, `engine_busy`, Retry-After: 1 |
| Worker deadline exceeded | 504 / `service_error`, `engine_timeout` |
| Unexpected worker/service failure | 500 / `service_error`, `engine_internal_error` |

Service failures contain `schema_version`, `outcome`, `decision: null` and a fixed
`error.code/message`. They do not echo unvalidated request IDs, payloads,
exceptions, credentials or tracebacks. Contract validation uses the adapter's
bounded field reasons and safe request/snapshot references. No internal failure
ever becomes a completed `not_affordable` result. Reverse proxies/Waitress may
reject HTTP framing or body limits before Flask; those transport errors need
not use the JSON envelope. No CORS is enabled, and responses use `no-store`.

Money must remain decimal **strings**, such as `"15000.00"`, never JSON numbers.
Dates are ISO `YYYY-MM-DD`, assembly timestamps UTC ISO. Numeric money, exponents,
non-finite values and implicit zero are rejected. The Python engine build is
`structured-v1.1.0`; wire schema remains `1.0`.

Same-day default: supplied debits are checked before credits, without requiring
acknowledgement. Earlier obligations must maintain reserve before salary arrives;
a discretionary later purchase can follow that day's actually settled salary.
This does not infer bank timestamps. Explicit daily netting is optional and
disclosed by `same_day_flows_netted_as_confirmed`. The default warns
`same_day_debits_before_credits`.

## Example calls (another PowerShell terminal)

Set the same service secret locally in that terminal without displaying it.
The complete synthetic request is the first JSON example in the integration
design. It can be loaded without writing user data to a shared file:

```powershell
$design = Get-Content -Raw product/docs/engine-integration.md
$snapshotJson = [regex]::Match($design, '(?s)```json\s*(.*?)\s*```').Groups[1].Value
$headers = @{ Authorization = "Bearer $env:ENGINE_SERVICE_TOKEN" }
Invoke-RestMethod http://127.0.0.1:8091/health
Invoke-RestMethod http://127.0.0.1:8091/internal/engine/v1/decisions `
  -Method Post -Headers $headers -ContentType 'application/json' -Body $snapshotJson
```

The example yields HTTP 200, `completed`, `affordable_now`, safe amount
`"15000.00"`, and an ISO payment date. Do not print `$headers` or the credential.
These example dates are deliberately explicit for deterministic replay, not
replaced with today's clock value.

## Resource bounds and actual timeout semantics

- Raw HTTP body: 1 MiB. Header bytes: 16 KiB. Events: 1,000. Adapter also checks
  its canonical ASCII JSON encoding against 1 MiB; a raw body within the HTTP
  bound can still be invalid if its canonical encoding exceeds the adapter bound.
  Bounded strings/IDs and a 90-day forecast remain enforced by the adapter.
- Two simultaneous evaluations per service process, **no evaluation queue**.
  Each gets a new Windows-compatible `spawn` process, fresh Decimal context,
  snapshot and local financial objects. Repeated subject/request IDs do not
  enable result reuse. No cross-request financial cache is present.
- Worker deadline: 1.5 seconds in off or offline mode and 12 seconds in live mode,
  including spawn, evaluation and receipt of result. Live provider calls time
  out after 7 seconds.
  Results are limited to 512 KiB. Timeout discards late results, terminates the
  worker and reaps it; it is not just a timed-out thread. Cleanup allows 0.05 s
  graceful join, 0.2 s after terminate, then 0.2 s after kill. Process/OS scheduling
  can delay responses beyond these budgets; there is no absolute HTTP SLA.
  If the OS fails to stop a worker, its capacity slot is retained, failing closed.
  A real spawned timeout/reaping test verifies normal OS cancellation behavior.
- Waitress: four request threads, 16 accepted connections, listen backlog 16;
  HTTP requests may wait for a request thread. The 15-second channel inactivity
  setting (cleanup interval 1 second) is **not a total upload deadline**. A slow
  sender can retain a connection by remaining active. This local service is not
  hardened for hostile public traffic and has no per-process memory/CPU quota.
- Parsing, HTTP admission/queuing, body receipt and response writing are outside
  the worker timer. Client disconnect does not immediately cancel an evaluation;
  its worker deadline still applies. Java now has a separate 3-second response
  deadline and 250 ms connect timeout. No retries or persistence occur here.
- The launcher selects the worker deadline by planner mode and fixes the other
  execution limits. One service instance is assumed. Starting multiple
  instances multiplies capacity. No production load/performance claim is made.

## Checks and safe shutdown

```powershell
python code/tests/run_offline.py
.\.venv-engine\Scripts\python.exe -m unittest discover -s code/service_tests -v
.\.venv-engine\Scripts\python.exe -m pip check
```

Most HTTP contract tests use Flask's real test client plus the actual adapter.
Additional tests exercise real spawned success, concurrent isolated snapshots,
worker failure and deadline termination/reaping. A real Waitress subprocess is
also started on a free loopback port, checked over HTTP, then stopped. The
launcher is tested to refuse missing credentials. No AI or real financial data
is used. The offline suite separately verifies CSV fixture compatibility and
unchanged submission/cache hashes.

Press **Ctrl+C in the terminal running engine_service.py** to stop this service.
Its evaluation children are daemon processes, also terminated at parent exit.
Then clear the terminal credential if no longer needed:

```powershell
Remove-Item Env:ENGINE_SERVICE_TOKEN
Remove-Item Env:ENGINE_PORT -ErrorAction SilentlyContinue
```

Java, Vite, and PostgreSQL run in separate processes. The
[forecast endpoint](../../product/docs/ENGINE_DECISIONS.md) uses the Java client
for private engine calls and saves validated results.

Framework references: [Flask installation](https://flask.palletsprojects.com/en/stable/installation/),
[Waitress project](https://pypi.org/project/waitress/). Supported-version claims
for this application are limited to the runtime tested above.
