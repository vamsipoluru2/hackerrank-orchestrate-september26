# Buy or Wait?

Buy or Wait? estimates whether a purchase fits a user's cash flow and minimum reserve. It combines a HackerRank CSV engine with a web app for recording financial facts, checking a purchase, and reviewing saved forecasts.

| Path | Application |
| --- | --- |
| `product/frontend/` | React, TypeScript, Vite, and Three.js |
| `product/backend/` | Java 21, Spring Boot, Spring Security, PostgreSQL, and Flyway |
| `code/` | Python financial engine, batch CLI, and private HTTP service |
| `code/evaluation/` | Offline verification, test fixtures, published metrics, and frozen holdout |
| `dataset/` | Original challenge inputs and CSV template |
| `product/compose*.yaml` | Local deployment configuration |

## Quick start

**CSV.** Run `python code/main.py` from the root. It writes `output.csv` with one row per request. Pass `--output path/to/predictions.csv` to generate a separate file. The supplied extraction caches make the original dataset runnable without a model key. [Python setup](code/README.md) · [CSV contract](problem_statement.md)

**Website.** Run `docker compose -f product/compose.yaml up --build` and open `http://localhost:8080` for the containerized stack. The local forecast walkthrough enables the private Python service and starts the separate Vite development server. [Run and test locally](docs/DEVELOPMENT.md)

## Documentation

- [Architecture](docs/ARCHITECTURE.md) explains the application boundaries and both execution flows.
- [Development](docs/DEVELOPMENT.md) links to local setup, authentication configuration, and isolated tests.
- [API guide](product/docs/engine-integration.md) documents website endpoints and the private engine contract.
- [Benchmarks](docs/BENCHMARKS.md) lists measured results, reproduction commands, and archive recovery.
- [Limitations](docs/LIMITATIONS.md) covers forecast uncertainty and existing test issues.

All **250 bulk rows** met the output contract. On the independent development suite, **71/76** decision cases matched all six fields and normalized amount error was **1.73%**. Four grocery cases still breach reserve against independent cash flows. Forecasts depend on the financial facts and coverage entered by the user. [Published results and holdout provenance](docs/BENCHMARKS.md)
