# Buy or Wait?

Buy or Wait? helps you decide whether a purchase fits your cash flow without dipping below your minimum reserve. The website lets you sign in, record income and expenses, confirm essential spending, review a full-payment forecast, and reopen saved forecasts. The original HackerRank CSV workflow also evaluates eligible partial payments, installments, and spending adjustments.

## Architecture

```mermaid
flowchart LR
    UI["React · TypeScript · Three.js"] -->|"Same-origin HTTP via Nginx"| API["Java 21 · Spring Boot · Spring Security"]
    API -->|"Profiles, records, forecasts"| DB[("PostgreSQL · Flyway")]
    API -->|"Authenticated snapshot"| HTTP["Private Python HTTP service"]
    HTTP --> CORE["Deterministic Decimal engine"]
    CSV["CSV CLI · messages and images"] --> CORE
    HTTP -.->|Verified dates only| AI["Offline policy or optional live planner"]
```

| Path | Purpose |
| --- | --- |
| `product/frontend/` | Website, interactive landing page, and browser tests |
| `product/backend/` | Authentication, financial records, forecast history, and integration tests |
| `code/` | Shared financial engine, private service, and CSV CLI |
| `code/evaluation/` | Reproducible suites, tracked metrics, and archived results |
| `dataset/` | Original challenge inputs and CSV template |

## Run the website

Install Docker with Compose. For a fresh local demo, run this from the repository root in PowerShell. Python generates the two secrets and writes them to a Git-ignored file.

```powershell
New-Item -ItemType Directory -Force .local | Out-Null
python -c "import secrets; from pathlib import Path; Path('.local/demo.env').open('x').write('POSTGRES_PASSWORD='+secrets.token_urlsafe(32)+'\nENGINE_SERVICE_TOKEN='+secrets.token_urlsafe(32)+'\n')"
docker compose --env-file .local/demo.env -p buyorwait-demo -f product/compose.yaml up -d --build --wait
```

Open [the website](http://127.0.0.1:8080) and create a synthetic account. [API health](http://127.0.0.1:8080/actuator/health) is available on the same local port. The Compose default uses password sign-in and the offline planner. PostgreSQL keeps its records in a named volume. Use the same env file on subsequent starts and with `docker compose … stop`. [Local development, exact stop command, and optional model setup](docs/DEVELOPMENT.md)

Outside Docker, use Java 21, Node 22 with npm, and Python 3.14 for the private service. [Run each service in a separate terminal](docs/DEVELOPMENT.md#run-and-verify-locally)

## Run the CSV workflow and tests

From the repository root, Python 3.10 or newer runs the offline CSV CLI and core tests without a cloud key. The original inputs have precomputed evidence caches.

```sh
python code/main.py --output predictions.csv
python code/tests/run_offline.py
```

Install `code/requirements-service.txt` for the Python service suite. Use the Maven wrapper in `product/backend/` for Java tests and packaging, and `npm test` plus `npm run test:browser` in `product/frontend/`. [Test commands and integration setup](docs/DEVELOPMENT.md#run-and-verify-locally) · [CSV specification](problem_statement.md)

The engine computes affordability, reserves, payment eligibility, and the available dates. The optional llama.cpp or Anthropic planner can select a verified date or defer. Invalid or unavailable model responses fall back to the offline policy. In CSV mode, Anthropic can extract unstructured message or image evidence, which the engine validates before use. Website forecasts use saved structured records in one currency over 90 days. The website has no bank sync, file evidence upload, installment planning, or partial payment workflow. [Architecture and execution flows](docs/ARCHITECTURE.md) · [AI providers](code/docs/ENGINE_SERVICE.md#choose-a-purchase-planning-model)

## Results and demo

All **355 predictions and explanations** matched the application checkpoint. The 25 public examples had **7.43%** normalized amount error. The 80 independent development cases had **1.73%** normalized amount error and **71/76** exact six-field matches among decision cases. The 250 bulk requests returned **250/250** contract-compatible rows with no deadline or protected-spending violations. [Benchmark definitions and evidence](docs/BENCHMARKS.md)

In the serial Docker benchmark, successful requests had a median latency of **0.84 s** for the private Python engine and **1.02 s** for the authenticated Java API. The API completed **19/20** serial requests. At concurrency 5 and 10, both paths completed 8/20 and 4/20 respectively. [Performance method and full results](docs/RELEASE_REPORT.md#measured-latency)

Four development CSV cases still breach reserve against independently realized grocery expenses. The website asks for expense coverage and a weekly allowance before recommending a payment. Every forecast depends on what the user records. External Gmail delivery, Google OAuth sign-in, and live Anthropic extraction remain unverified. [Known limitations](docs/LIMITATIONS.md)

For an interview, follow the [synthetic demo](docs/RELEASE_REPORT.md#portfolio-demo) from sign-in and essential-expense confirmation through affordable, delayed, and unaffordable purchases. Open a saved forecast to show why the decision was made.
