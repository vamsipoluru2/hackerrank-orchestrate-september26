# Development

Use Java 21, Node 22 with npm, and Python 3.10 or newer for the CSV runner. The pinned private HTTP service is verified on CPython 3.14. Docker Compose is used for the local PostgreSQL service and for the existing web stack.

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

For a browser smoke check, sign in with synthetic data, save a dated balance and reserve, review record settlement facts, and confirm essential expenses through the 90-day horizon. Preview the saved facts and evaluate a purchase separately. Open the result from history and verify the saved snapshot uses the original dates. A later advisory date should appear without payment instructions. [Forecast verification](../product/docs/ENGINE_DECISIONS.md#verification)

Use fresh benchmark output directories and retain fixture bytes when changing test references. Keep credentials and generated artifacts in local ignored paths. [Benchmark commands and archive](BENCHMARKS.md)
