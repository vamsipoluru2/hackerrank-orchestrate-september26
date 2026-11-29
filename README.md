# Buy or Wait?

Buy or Wait? estimates whether a purchase fits a user's cash flow and minimum reserve. It started as a HackerRank Orchestrate challenge submission and now also includes a web application for recording financial facts and reviewing purchase forecasts. The calculation uses decimal arithmetic, dated cash flows, and payment eligibility rules.

## Repository map

| Path | Contents |
| --- | --- |
| `code/` | Python financial engine, CSV entry point, and private HTTP service |
| `code/docs/` | Python service setup and structured snapshot contract |
| `code/evaluation/` | Benchmark runner, verified results, historical reports, and diagnostic tools |
| `dataset/` | Original challenge inputs, 25 public labels, and blank CSV template |
| `product/frontend/` | React, TypeScript, Vite, and the Three.js landing page |
| `product/backend/` | Java 21, Spring Boot, Spring Security, PostgreSQL, and Flyway |
| `product/docs/` | Website setup, authentication, and Java-to-Python integration |
| `docs/` | Architecture audit and archived Java practice code |

## Run the CSV engine

From the repository root, run Python 3.10 or newer. The supplied dataset and extraction caches support a standard-library-only run without an API key.

```sh
python code/main.py
```

This writes one row per request to the root `output.csv`. To direct a run to a separate file, use `--output`. The ordered eight-column contract covers the safe-to-pay amount, decision, schedule, earliest date, spending changes, and explanation. The CSV engine supports full payment, waiting, eligible partial payments or supplied installment offers, and eligible flexible spending changes. [Python commands and modules](code/README.md) · [Challenge contract](problem_statement.md) · [CSV template](dataset/output.csv)

## Run the website

For the existing containerized shell, start Docker Compose from the root and open `http://localhost:8080`.

```sh
docker compose -f product/compose.yaml up --build
```

For a local forecast, run PostgreSQL, the private Python service, Spring Boot, and Vite. The PowerShell walkthrough gives the commands and the shared service credential setup. It uses `local-preview` for password sign-in with synthetic data. The normal profile supports email verification and login OTP, and can enable Google OAuth with provider credentials. The Python integration is opt-in. [Local forecast and sign-in setup](product/backend/README.md#local-preview-with-password-sign-in) · [Engine service setup](code/docs/ENGINE_SERVICE.md) · [Engine integration](product/docs/engine-integration.md)

The website records the balance, reserve, dated obligations, and confirmed income. After the user confirms essential-expense coverage, it evaluates a full purchase and saves the result in their forecast history. An after-deadline capacity date is informational. Optional AI extracts evidence in the CSV workflow or chooses among engine-validated options in the website. The local model comparison and synthetic classifier are experiments. [Forecast API and history](product/docs/ENGINE_DECISIONS.md) · [Planner comparison](code/evaluation/tools/PLANNER_MODEL_COMPARISON.md)

## Verify locally

| Component | Commands from its directory |
| --- | --- |
| `code/` | `python -m unittest discover -s tests` and `python -m unittest discover -s service_tests` |
| `product/backend/` | `./mvnw --batch-mode verify` or `.\mvnw.cmd --batch-mode verify` on Windows |
| `product/frontend/` | `npm ci`, `npm test`, `npm run build`, and `npm run test:browser` |

The service tests use the pinned requirements. The PostgreSQL integration checks use disposable databases. [Python test setup](code/README.md#running-the-tests) · [Java test setup](product/backend/README.md#build-and-test) · [Isolated database tests](product/docs/FINANCIAL_FACTS.md#tests-and-safe-isolated-postgresql-command)

## Benchmark results and limits

| Suite | Result |
| --- | --- |
| 250 original requests | 250/250 contract-compatible rows |
| 80 independent development cases | 1.73% normalized amount error and 71/76 exact six-field matches across the 76 decision cases |
| 25 public examples | 4/25 exact six-field matches |
| Previously reviewed 40-case holdout | Original frozen result preserved. The corrected replay is a regression on known cases. |

Four development CSV cases still breach the reserve when replayed against independent grocery expenses. The forecast depends on the obligations, income, and coverage supplied, and results cannot guarantee financial safety. [Release correction results](code/evaluation/release_blockers/REPORT.md) · [Frozen holdout](code/evaluation/final_engine/holdout/results.json) · [Historical architecture audit](docs/audits/BUY_OR_WAIT_ARCHITECTURE_AUDIT.md)
