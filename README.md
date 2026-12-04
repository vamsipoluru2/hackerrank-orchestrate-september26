# Buy or Wait?

Buy or Wait? is a cash-flow planner for purchase decisions. Enter a dated balance, the money you want to keep untouched, and upcoming income and expenses. The app checks how much you can safely pay on that balance date, when a full payment first becomes feasible, and whether it fits your deadline. You can reopen any saved assessment with the financial information it used.

This portfolio project grew out of the HackerRank Orchestrate **Buy or Wait?** challenge. The browser app and the original batch CSV workflow share a deterministic Python calculation core.

![Buy or Wait? dashboard with a synthetic purchase assessment and a verified AI-assisted recommendation](docs/screenshots/dashboard.png)

[Run the app](#run-the-website) · [Try the demo scenarios](docs/DEMO.md) · [Architecture](docs/ARCHITECTURE.md) · [Development and tests](docs/DEVELOPMENT.md) · [Benchmarks](docs/BENCHMARKS.md)

## Run the website

Install Git, Python 3.10 or newer, and Docker with the Compose plugin. Docker builds the frontend, Java API, and Python service, and starts PostgreSQL. Run these commands in PowerShell or a POSIX shell.

```sh
git clone --branch vamsi-build https://github.com/vamsipoluru2/hackerrank-orchestrate-september26.git buy-or-wait
cd buy-or-wait
python -c "from pathlib import Path; from secrets import token_urlsafe; p=Path('.local/demo.env'); p.parent.mkdir(exist_ok=True); p.open('x', encoding='utf-8').write('POSTGRES_PASSWORD='+token_urlsafe(32)+'\nENGINE_SERVICE_TOKEN='+token_urlsafe(32)+'\n') if not p.exists() else None"
docker compose --env-file .local/demo.env -p buyorwait-demo -f product/compose.yaml up -d --build --wait
```

Open [127.0.0.1:8080](http://127.0.0.1:8080), create an account with a synthetic address such as `demo@example.invalid`, and sign in. The local demo uses password sign-in and the offline planner by default. It runs without email, Google credentials, or a model key. [Seed a synthetic ledger and try four purchase outcomes](docs/DEMO.md).

Check [API health](http://127.0.0.1:8080/actuator/health). To stop the application and keep the database, run the following from the repository root. Reuse the same env file and project name when restarting.

```sh
docker compose --env-file .local/demo.env -p buyorwait-demo -f product/compose.yaml stop
```

For separate development processes, use Node 22 with npm, Java 21, and the pinned Python service environment verified on CPython 3.14. [Dev terminals, test commands, troubleshooting, and optional local Qwen](docs/DEVELOPMENT.md)

## How it works

```mermaid
flowchart LR
    UI["React · TypeScript · Three.js"] -->|"Nginx · same-origin API"| API["Java 21 · Spring Boot · Spring Security"]
    API -->|"Records and saved assessments"| DB[("PostgreSQL · Flyway")]
    API -->|"Validated financial snapshot"| SVC["Private Python HTTP service"]
    SVC --> CORE["Deterministic Decimal core"]
    CLI["Batch CSV CLI"] --> CORE
    SVC -.->|"Eligible timing choices"| AI["Offline policy or optional live planner"]
```

- **Website.** The dashboard opens balance, expense coverage, and purchase dialogs. Financial records and forecast history have their own paginated pages. Purchase review checks for missing information before evaluation. A saved forecast preserves the original snapshot and decision.
- **Financial engine.** The engine computes safe-to-pay capacity, reserve checks, and eligible payment dates. The website evaluates full payments in one currency over 90 days. The CSV path also evaluates eligible installments, partial payments, and permitted spending adjustments.
- **AI planner.** Optional live Qwen through llama.cpp, or a configured Anthropic provider, can choose among computed timing options or defer. Eligibility and alignment with the user's chosen goal are checked before any model selection is shown. An invalid or unavailable response uses the labeled rule-based fallback. [Planner configuration](code/docs/ENGINE_SERVICE.md#choose-a-purchase-planning-model)

| Start here | Responsibilities |
| --- | --- |
| [product/frontend/](product/frontend/) | React workspace, Three.js landing, forms, results, and tests |
| [product/backend/](product/backend/) | Authentication, owner-scoped APIs, Flyway migrations, and Java-to-Python integration |
| [code/](code/) | Decimal engine, private HTTP service, and batch CLI |
| [code/evaluation/](code/evaluation/) and [dataset/](dataset/) | Benchmark runner, versioned evidence, and challenge inputs |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md#where-to-change-the-code) | Where to implement and test changes |

## CSV and verification

From the repository root, run:

```sh
python code/main.py --output predictions.csv
python code/tests/run_offline.py
```

The offline run uses shipped evidence caches and writes one row per original request. [CSV specification](problem_statement.md) · [Reproduce the public, development and bulk benchmarks](docs/BENCHMARKS.md#reproduce-the-public-development-and-bulk-runs)

| Check | Measured result |
| --- | --- |
| 25 labeled public examples | 20/25 affordability matches and 4/25 exact six-field matches |
| 80 independent development scenarios | 1.73% normalized amount error, 71/76 exact among decision cases, and 4/4 missing-input outcomes |
| 250 original bulk requests | 250/250 contract-compatible outputs, with zero deadline or protected-spending violations |
| 36 synthetic browser assessments | 36/36 forecast and final recommendation matches. Raw Qwen replays aligned in 16/23 calls. The browser fell back in 7/23 attempted calls. |

[Benchmark methods and limits](docs/BENCHMARKS.md) · [Regression and browser checks](docs/DEVELOPMENT.md#run-and-verify-locally)

In a separate 36-case timing benchmark, **Qwen 3.8 27B on Groq Free** matched all 36 raw choices, compared with 21/36 for local Qwen2.5 0.5B, and reduced median response latency from 2,364 ms to 183 ms. The offline policy also matched 36/36 and remains the default. [Free-tier model comparison](docs/MODEL_COMPARISON.md)

## Current limits

The app forecasts from user-supplied data. It has no bank connection or payment execution. Four development CSV cases still breached the reserve against independently realized grocery expenses. The website requires an explicit coverage declaration and weekly allowance. The local concurrency benchmark and external-provider verification limits are documented separately. [Known limitations](docs/LIMITATIONS.md) · [Performance report](docs/RELEASE_REPORT.md#measured-latency)
