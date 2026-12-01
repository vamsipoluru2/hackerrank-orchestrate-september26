# Development

Use Java 21, Node 22 with npm, and Python 3.10 or newer for the CSV runner. The pinned private HTTP service is verified on CPython 3.14. Docker Compose is used for the local PostgreSQL service and for the existing web stack.

## Run the local Docker demo

Use the [Compose quick start](../README.md#run-the-website) from the repository root, or copy [the environment example](../product/.env.example) into an ignored file and supply your own local database password and a random engine token of at least 32 ASCII characters. Reuse the same password with an existing volume. To run a separate demo, choose a new Compose project name and set a free `PORT` in its env file.

```powershell
docker compose --env-file .local/demo.env -p buyorwait-demo -f product/compose.yaml ps
docker compose --env-file .local/demo.env -p buyorwait-demo -f product/compose.yaml stop
```

The demo binds Nginx to `127.0.0.1`. Nginx, Java, and Python share a network namespace so Java and Python can retain their loopback bindings. PostgreSQL listens on the private Compose network. Both applications receive the same credential for Java-to-Python calls. Password-only preview is for synthetic accounts on this machine. The normal authentication profile and external provider configuration are covered in the backend guide. [Authentication configuration](../product/backend/README.md#local-setup-for-both-email-and-google-login)

### Optional Qwen timing in Docker

If llama.cpp already runs on the Docker Desktop host, set `PLANNER_MODE=live`,
`PLANNER_PROVIDER=llama_cpp`, `PLANNER_MODEL` to its model alias,
`PLANNER_LOCAL_URL=http://host.docker.internal:8081`, and
`ENGINE_RESPONSE_TIMEOUT=15s` in the demo env file. Use the port configured
on your local llama.cpp server.

Recreate the services that share the engine's network namespace after editing
the env file.

```powershell
docker compose --env-file .local/demo.env -p buyorwait-demo -f product/compose.yaml up -d --no-deps --force-recreate --wait engine api web
```

For a llama.cpp container that shares the engine's network namespace, use
`PLANNER_LOCAL_URL=http://127.0.0.1:8081` and set `PLANNER_MODEL=qwen2.5-0.5b`.
Put the model GGUF in a local folder outside the repository. Replace
`$modelDir` with that folder's absolute path and run this after starting Compose.

```powershell
$engine = docker compose --env-file .local/demo.env -p buyorwait-demo -f product/compose.yaml ps -q engine
docker run --rm --network "container:$engine" --mount "type=bind,source=$modelDir,target=/models,readonly" `
  ghcr.io/ggml-org/llama.cpp:server -m /models/qwen2.5-0.5b-instruct-q4_k_m.gguf `
  --host 127.0.0.1 --port 8081 --alias qwen2.5-0.5b --threads 4 --ctx-size 2048 --parallel 1
```

Start the model again if the engine container is replaced. Live mode uses a 12-second evaluation worker deadline and a 7-second provider timeout. Use `PLANNER_MODE=offline` for demos without a running model. Live and fallback results are identified in the forecast. [llama.cpp server](https://github.com/ggml-org/llama.cpp/tree/master/tools/server) · [Docker networking](https://docs.docker.com/engine/network/)

### Reproduce the latency sample

Use an isolated local-preview project with synthetic data. The API benchmark creates ten disposable accounts and saves their assessments to that project's database. The private benchmark runs inside the engine container using its existing service credential.

```powershell
python product/backend/scripts/benchmark-release.py api --url http://127.0.0.1:8080 --requests 20
Get-Content -Raw -Encoding UTF8 product/backend/scripts/benchmark-release.py |
  docker compose --env-file .local/demo.env -p buyorwait-demo -f product/compose.yaml exec -T engine python - engine --url http://127.0.0.1:8091 --requests 20
```

For the separate host-side model measurement, start llama.cpp on the host's loopback interface, set `PLANNER_PROVIDER`, `PLANNER_LOCAL_URL`, and `PLANNER_MODEL` in that terminal, then run `python product/backend/scripts/benchmark-release.py planner --requests 8`. [Method and measurements](RELEASE_REPORT.md#measured-latency)

## Run and verify locally

Follow the local-preview instructions to start PostgreSQL, the private Python engine, Spring Boot, and Vite in separate terminals. Keep the engine on loopback and give Java and Python the same service credential through the process environment. Local preview uses password sign-in with synthetic data. The normal profile uses email verification and OTP, and Google OAuth is optional. [Local preview](../product/backend/README.md#local-preview-with-password-sign-in) · [Engine setup and planner options](../code/docs/ENGINE_SERVICE.md) · [Email and Google sign-in setup](../product/backend/README.md#local-setup-for-both-email-and-google-login)

From the repository root in PowerShell, install the pinned engine requirements
once and start PostgreSQL. [Engine installation](../code/docs/ENGINE_SERVICE.md#install-and-start-locally-powershell-repository-root)

```powershell
python -m venv .venv-engine
.\.venv-engine\Scripts\python.exe -m pip install -r code/requirements-service.txt
docker compose -f product/compose.yaml -f product/compose.local.yaml up -d db
```

Set the same generated `ENGINE_SERVICE_TOKEN` in the Python and Java
terminals using their local environments. Start each command in a separate
terminal, initially at the repository root.

```powershell
$env:PLANNER_MODE = 'offline'
.\.venv-engine\Scripts\python.exe code/engine_service.py
```

```powershell
$env:SPRING_PROFILES_ACTIVE = 'local-preview'
$env:ENGINE_ENABLED = 'true'
$env:ENGINE_BASE_URL = 'http://127.0.0.1:8091'
Set-Location product/backend
.\mvnw.cmd spring-boot:run
```

```powershell
Set-Location product/frontend
npm ci
npm run dev
```

Open the URL Vite prints. For live planning, configure the provider in
the Python terminal and set `ENGINE_RESPONSE_TIMEOUT=15s` in Java's
environment. [Live planner configuration](../code/docs/ENGINE_SERVICE.md#choose-a-purchase-planning-model)

| From | Checks |
| --- | --- |
| Repository root | `python code/tests/run_offline.py` |
| `code/` | `python -m pip install -r requirements-service.txt`, then `python -m unittest discover -s service_tests` |
| `product/backend/` | `./mvnw --batch-mode verify` or `.\mvnw.cmd --batch-mode verify` on Windows |
| `product/frontend/` | `npm ci`, `npm test`, `npm run build`, and `npm run test:browser` |

PostgreSQL-backed and private-engine integration checks use a disposable database and a loopback engine. From the repository root, the existing runners are `python product/backend/scripts/verify-financial-facts.py` and `python product/backend/scripts/verify-engine-decisions.py`. The direct Java-to-Python smoke has its own service setup. [Isolated PostgreSQL tests](../product/docs/FINANCIAL_FACTS.md#tests-and-safe-isolated-postgresql-command) · [Java-to-Python smoke](../product/docs/ENGINE_CLIENT.md#build-and-synthetic-smoke)

### Run the Docker browser regression

Start the [local Compose demo](#run-the-local-docker-demo) and run this from `product/frontend/`. The test uses Microsoft Edge by default. It registers separate synthetic accounts and adds 25 records and 21 saved forecasts to test real Docker-backed pagination, ownership, forms, and mobile layout.

```powershell
npm ci
$env:BOW_WORKSPACE_URL = 'http://127.0.0.1:8080'
node --test tests/workspace.browser.mjs
```

To save screenshots locally, set `BOW_WORKSPACE_SCREENSHOTS` to an absolute path under the repository's ignored `.local/` directory. Set `BOW_HEADED=true` for a visible window and `BOW_WORKSPACE_REQUIRE_LIVE=true` when Qwen is running and you want the suite to require a verified live choice. For a manual walkthrough, follow the [demo scenarios](DEMO.md).

Use fresh benchmark output directories and retain fixture bytes when changing test references. Keep credentials and generated artifacts in local ignored paths. [Benchmark commands and archive](BENCHMARKS.md)

## Where to change the code

| Change | Entry points | Verify |
| --- | --- | --- |
| Dashboard, forms, or record cards | [Workspace](../product/frontend/src/features/finance/Workspace.tsx), [forms](../product/frontend/src/features/finance/FinancialFactsPanel.tsx), [records page](../product/frontend/src/features/finance/FinancialRecordsPage.tsx), [workspace styles](../product/frontend/src/features/finance/workspace.css) | Frontend tests and the Docker browser regression |
| Record or history endpoints | [Financial facts controller](../product/backend/src/main/java/com/buyorwait/finance/FinancialFactsController.java), [forecast controller](../product/backend/src/main/java/com/buyorwait/engine/EngineDecisionController.java) and their services | PostgreSQL and HTTP integration tests, including owner isolation and stable page ordering |
| Data sent to and accepted from the engine | [Java snapshot assembler](../product/backend/src/main/java/com/buyorwait/engine/FinancialSnapshotAssembler.java), [Java response validator](../product/backend/src/main/java/com/buyorwait/engine/EngineResponseValidator.java), [Python structured adapter](../code/structured_adapter.py) | Service tests and the Java-to-Python smoke test |
| Financial calculation or CSV behavior | [Python module guide](../code/README.md), [CSV entry point](../code/main.py) | Offline tests and benchmark comparisons against the versioned reference |
| Model selection or prompt | [Purchase planner](../code/purchase_planner.py) and [provider client](../code/llm_provider.py) | Planner tests, then an optional live timing check using synthetic data |

## Troubleshooting

- **Port 8080 is occupied.** Check the existing Compose stack. To run a separate instance, use a different project name and set `PORT` in its own env file.
- **API health is unavailable.** Check `docker compose --env-file .local/demo.env -p buyorwait-demo -f product/compose.yaml ps` and inspect the service logs for the unhealthy container.
- **Review is incomplete.** Match the purchase date to the saved balance date, reconfirm the affected records' balance inclusion, and confirm expenses through the 90-day horizon.
- **Live planner falls back.** Check the configured llama.cpp origin and model alias, then try the earliest preference on the demo ledger. Fallback also occurs when the model picks an eligible option that misses the selected goal.
