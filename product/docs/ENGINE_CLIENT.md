# Private Python engine client

Task 13 originally added the standalone client. Task 16 now uses it through a
separate authenticated forecast endpoint; see [ENGINE_DECISIONS.md](ENGINE_DECISIONS.md).
The legacy purchase endpoint stays separate. The client itself has no public
debug endpoint, database access, retries or fallback decision.

The existing stack is Spring Boot 3.5.3, Java 21 (tested Temurin 21.0.3), Maven
Wrapper 3.9.11, Spring Web 6.2.8 and Jackson 2.19.1. No application HTTP-client
convention existed. EngineClient uses Java 21 HttpClient and existing Jackson;
pom.xml/dependencies are unchanged. EngineContracts contains typed records and
BigDecimal money serialized as decimal strings with toPlainString(), without
rounding. Individual inputs retain Python's NUMERIC(19,2) restriction; signed
aggregate normalization balances can be wider. The dedicated mapper leaves
global application Jackson settings unchanged.

EngineResponseValidator checks schema 1.0, engine structured-v1.1.0, correlation,
currency, horizon, money bounds, status/method/payment/date/deadline consistency,
limitations, ordering disclosure and returned event-reference membership. It
does not duplicate financial forecasting. JSON parsing rejects unknown fields,
duplicate keys, trailing data, invalid dates/enums, numeric money, exponents,
non-finite values and scalar coercion. Responses are capped at 512 KiB; outgoing
snapshots at 1 MiB/1,000 events. No application retries, redirects, proxy forwarding,
cookies, CSRF headers, shared financial caches or database calls. HTTPS keeps
the JDK's normal certificate verification.

## Configuration

| Environment | Spring property | Default |
| --- | --- | --- |
| ENGINE_ENABLED | app.engine.enabled | false |
| ENGINE_BASE_URL | app.engine.base-url | empty |
| ENGINE_SERVICE_TOKEN | app.engine.token | empty |
| ENGINE_CONNECT_TIMEOUT | app.engine.connect-timeout | 250ms |
| ENGINE_RESPONSE_TIMEOUT | app.engine.response-timeout | 3s |

Disabled requires no engine settings and creates no client bean. Enabled rejects
missing/invalid settings at startup with value-free diagnostics; it does not
probe service availability. Normal backend database/provider setup is separate.
Use an origin such as http://127.0.0.1:8091 without path/query/credentials/fragment.
Plain HTTP is limited to loopback; private HTTPS origins are supported. This is
trusted server configuration, never browser input. Match Python's secret using
the process environment: 32..4096 non-whitespace ASCII characters. Never put it
in a committed file, CLI argument or URL. Diagnostics redact settings; exceptions
retain no raw remote body or transport/parser cause. Do not enable wire logging
or log DTO bodies.

Timeouts: positive, connect <= response, connect <= 30s, response <= 60s.
The default 3-second response deadline covers **headers and full body receipt**,
giving headroom beyond Python's 1.5-second worker deadline and normal 0.45-second
cleanup. Local serialization/validation are outside the network wait. Connect
timeout applies to new connections. Keep normal response timeouts at 3s or more;
short values in stub tests deliberately force failure. These are not latency guarantees.
Java timeout cancels its HTTP future and attempts to abandon the exchange;
**it does not itself cancel Python computation**. Python independently enforces
its deadline. No automatic retry or negative financial verdict follows.

## Outcomes and failures

Validated typed Responses: 200 COMPLETED (now/later/not-affordable), 422
INPUTS_INCOMPLETE or UNSUPPORTED_CAPABILITY, 400 INVALID_INPUT, and documented
413/415 transport INVALID_INPUT errors. Every non-completed result has no decision.
Financial/input responses must match both submitted request/snapshot IDs.
Transport errors invalid_json/request_too_large/event_limit_exceeded/
unsupported_media_type and service errors may omit both IDs; any supplied pair
must match completely. No service error is returned as a financial result.

EngineClientException.kind() distinguishes:

| Failure | Kind |
| --- | --- |
| Local invalid envelope/size/event bound | INVALID_REQUEST |
| Connection refused, DNS/TLS/transport failure | UNAVAILABLE |
| New connection timeout | CONNECTION_TIMEOUT |
| Java response/body deadline | RESPONSE_TIMEOUT |
| Python 401 service_unauthorized | AUTHENTICATION |
| Python 503 engine_unconfigured | SERVICE_UNCONFIGURED |
| Python 503 engine_busy | CAPACITY_EXHAUSTED |
| Python 503 engine_unavailable | UNAVAILABLE |
| Python 504 engine_timeout | REMOTE_TIMEOUT |
| Python 500 engine_internal_error | ENGINE_FAILURE |
| Malformed/oversized/unsupported/inconsistent response, including HTML | INVALID_RESPONSE |
| Calling thread interrupted | INTERRUPTED; interrupt flag restored |

Error envelopes require supported version, explicit decision:null, consistent
status/outcome/code, bounded fields/messages and no completed-result metadata.
Remote messages never become exception messages. Controller status mapping and
history persistence remain future work.

## Build and synthetic smoke

From product/backend:

```powershell
.\mvnw.cmd --batch-mode verify
.\mvnw.cmd --batch-mode '-Dtest=EngineClientTest,EngineConfigurationTest' test
```

Stub tests use ephemeral loopback HTTP servers, no database or Spring server.
The real smoke is opt-in. Existing RUN_POSTGRES_TESTS remains separate; do not
enable it for this synthetic smoke.

First terminal, repository root, install dependencies using
[ENGINE_SERVICE.md](../../code/docs/ENGINE_SERVICE.md), then:

```powershell
$engineCredential = Read-Host 'Private local engine credential (32+ ASCII characters)' -AsSecureString
$env:ENGINE_SERVICE_TOKEN = [Net.NetworkCredential]::new('', $engineCredential).Password
$env:ENGINE_PORT = '8091'
.\.venv-engine\Scripts\python.exe code/engine_service.py
```

Second terminal, product/backend, enter the same credential locally:

```powershell
$engineCredential = Read-Host 'Same private local engine credential' -AsSecureString
$env:ENGINE_SERVICE_TOKEN = [Net.NetworkCredential]::new('', $engineCredential).Password
$env:ENGINE_BASE_URL = 'http://127.0.0.1:8091'
$env:RUN_ENGINE_SMOKE = 'true'
.\mvnw.cmd --batch-mode '-Dtest=EngineRealSmokeTest' test
Remove-Item Env:RUN_ENGINE_SMOKE, Env:ENGINE_SERVICE_TOKEN, Env:ENGINE_BASE_URL
Remove-Variable engineCredential
```

The smoke directly constructs an enabled client; no ENGINE_ENABLED, Spring
application context, Java port 8080, provider credentials or PostgreSQL is needed.
Five synthetic requests cover now, later after salary, not affordable, missing
balance and invalid horizon/deadline, checking exact money and ISO dates.
It reads/modifies no real user data. The Task 13 real smoke passed and its
temporary Python service was stopped afterward.

Stop Python with Ctrl+C in the first terminal, then clear its variables:

```powershell
Remove-Item Env:ENGINE_SERVICE_TOKEN, Env:ENGINE_PORT
Remove-Variable engineCredential
```

Keep Java/Vite/PostgreSQL running. For Python regressions, repository root:

```powershell
python code/tests/run_offline.py
.\.venv-engine\Scripts\python.exe -m unittest discover -s code/service_tests
```

Task 14 adds [fact-capture APIs, snapshot assembly and historical storage](FINANCIAL_FACTS.md).
The frontend still needs to collect the missing observation/coverage/event facts.
Live engine orchestration and stale-snapshot checks remain separate future work.
This smoke proves transport compatibility, not website integration,
financial-data completeness or browser acceptance.

Reference: [Java 21 HttpClient lifecycle/cancellation](https://docs.oracle.com/en/java/javase/21/docs/api/java.net.http/java/net/http/HttpClient.html).
# Task 16 integration

The client is now used by the separate authenticated forecast API. See
[ENGINE_DECISIONS.md](ENGINE_DECISIONS.md) for current routes, transaction
boundaries, startup and real HTTP tests. Legacy purchase behavior stays separate.
