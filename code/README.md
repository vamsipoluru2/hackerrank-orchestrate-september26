# Buy or Wait? — solution code

Deterministic financial decision engine for the HackerRank Orchestrate
"Buy or Wait?" challenge, with a small, cache-first LLM/VLM layer for
extracting structured facts out of unstructured messages and images.

## Requirements

- Python 3.10 or newer. The CSV engine uses the standard library.
- A `dataset/` directory as a **sibling** of this `code/` directory — i.e.
  the expected layout is:

  ```
  <project root>/
  ├── code/        <- this package
  └── dataset/     <- provided separately (financial_profiles.csv,
                      financial_events.csv, requests.csv, sample_requests.csv,
                      exchange_rates.csv, request_payment_options.csv,
                      messages.csv, images.csv, media/images/)
  ```

  This matches the original challenge repository's layout; if this code
  package is unzipped standalone, place (or symlink) the challenge's
  `dataset/` folder next to it before running.

## Running

From the project root (the directory containing both `code/` and
`dataset/`):

```bash
python code/main.py
```

Writes `output.csv` (one row per request in `dataset/requests.csv`) to the
project root. Optional flags:

```bash
python code/main.py --dataset-dir path/to/dataset --requests sample_requests.csv --output path/to/out.csv
```

`--requests` is a filename resolved inside `--dataset-dir` (default:
`requests.csv`; pass `sample_requests.csv` to run against the 25 solved
examples instead, for local verification against known answers).

### How the CSV calculates today's safe amount

The engine forecasts the next 90 days and takes the lowest balance across the
opening balance and all projected checkpoints. It subtracts the user's minimum
reserve and clamps the result between zero and the requested amount. Debits
hit before credits on the same day. The base forecast excludes optional
spending changes and future payouts inferred from bonus, commission, or
platform payout history.

For protected variable categories such as groceries or transport, the engine
uses the last eight weeks of settled spending. An allowance requires eight
transactions across at least four weeks. It excludes spending already
projected as a regular bill and covers the part of each weekly allowance
that remains after known debits. The last partial week is prorated.

## Running the tests

```bash
cd code
python -m unittest discover -s tests -p "test_*.py"
```

The core suite uses synthetic fixtures and checks compatibility against the
supplied data. It runs without live model calls.

The optional private HTTP engine service has its own dependency list and tests:

```bash
python -m pip install -r requirements-service.txt
python -m unittest discover -s service_tests -p "test_*.py"
```

The normal CSV prediction path remains standard-library-only. The service is
separate from that path; see [`ENGINE_SERVICE.md`](docs/ENGINE_SERVICE.md) for its
configuration and operation.

## Optional: live model calls

`code/llm_provider.py` reads `ANTHROPIC_API_KEY` from the environment (never
hardcoded). This dataset's 215 messages and 16 images are already fully
pre-cached in `code/cache/*.json`, so **a normal run needs no API key at
all**. The key is only consulted as a fallback when a message or image is
encountered that is not already in the cache. Nothing is ever charged or
called unless that specific fallback path is hit.

## Module responsibilities

| Modules | Responsibility |
| --- | --- |
| `main.py`, `data_loader.py` | Join the original CSV inputs, run each request, and write the ordered output contract. |
| `events.py`, `facts.py`, `fx.py` | Normalize and reconcile ledger entries and evidence, detect recurring cash flows, and apply exact dated currency quotes. |
| `decision_core.py`, `simulate.py`, `plans.py`, `explain.py` | Share the decimal forecast, reserve checks, eligible schedules, and explanations across the CSV and service entry points. |
| `engine_service.py`, `structured_adapter.py` | Authenticate private service calls, validate structured purchase snapshots, and return versioned decisions. |
| `message_extraction.py`, `vision_extraction.py`, `llm_provider.py` | Extract evidence, load cached facts, and handle optional model calls. |
| `purchase_planner.py` | Choose among options that the engine has already checked. |

Evidence stays in `cache/`. The core and HTTP suites are in `tests/` and
`service_tests/`. The service setup and wire examples are in [the service
guide](docs/ENGINE_SERVICE.md) and [the structured adapter guide](docs/STRUCTURED_ADAPTER.md).

## Evaluation

Run the public, development, and bulk benchmarks from `code/`. Choose a fresh
output directory to keep prior artifacts intact.

```sh
python -m evaluation.phase4a.run --suite baseline --output-dir path/to/new-run
```

From the repository root, these diagnostics use the existing saved sample
artifact, dataset, and synthetic fixtures.

```sh
python code/evaluation/tools/compare_samples.py
python code/evaluation/tools/debug_request.py request_01
python code/evaluation/tools/compare_planners.py
python code/evaluation/tools/synthetic_benchmark.py
```

The [six starter cases](evaluation/history/rebuild_starter_cases.json) and earlier
reports are in `evaluation/history/`. The [frozen holdout](evaluation/final_engine/holdout/results.json),
[latest release corrections](evaluation/release_blockers/REPORT.md), and
[submission usage report](evaluation/usage_report.md) remain in their existing locations.
