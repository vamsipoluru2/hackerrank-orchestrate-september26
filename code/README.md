# Buy or Wait? — solution code

Deterministic financial decision engine for the HackerRank Orchestrate
"Buy or Wait?" challenge, with a small, cache-first LLM/VLM layer for
extracting structured facts out of unstructured messages and images.

## Requirements

- Python 3.9+ (standard library only — no `pip install` needed for a normal
  run; nothing in `requirements.txt` because there is nothing to install).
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

136 tests, no network access or dataset required — all synthetic fixtures.

The optional private HTTP engine service has its own dependency list and tests:

```bash
python -m pip install -r requirements-service.txt
python -m unittest discover -s service_tests -p "test_*.py"
```

The normal CSV prediction path remains standard-library-only. The service is
separate from that path; see [`ENGINE_SERVICE.md`](./ENGINE_SERVICE.md) for its
configuration and operation.

## Optional: live model calls

`code/llm_provider.py` reads `ANTHROPIC_API_KEY` from the environment (never
hardcoded). This dataset's 215 messages and 16 images are already fully
pre-cached in `code/cache/*.json`, so **a normal run needs no API key at
all**. The key is only consulted as a fallback when a message or image is
encountered that is not already in the cache. Nothing is ever charged or
called unless that specific fallback path is hit.

## Layout

```
code/
├── main.py                    entry point (see "Running" above)
├── data_loader.py              CSV loading / dataclasses for the dataset contract
├── events.py                   cash-flow normalization, recurrence detection, salary lifecycle
├── facts.py                    structured message/image fact schema + deterministic merge logic
├── fx.py                       fixed dated exchange-rate conversion
├── simulate.py                 90-day balance simulator
├── plans.py                    candidate payment plans, spending-change search, ranking
├── explain.py                  deterministic decision_explanation text
├── message_extraction.py       message -> structured fact (rule-based first, LLM fallback)
├── vision_extraction.py        image -> structured fact (vision model, cache-first)
├── llm_provider.py             thin Anthropic Messages API client + token-usage metering
├── cache/                      pre-populated message/image extraction cache (see above)
├── tests/                      136 unit/integration tests, no external dependencies
├── decision_core.py            shared decision logic for CSV and service use
├── structured_adapter.py       maps validated service inputs to decision facts
├── engine_service.py           optional private HTTP engine service
├── service_tests/              isolated tests for the HTTP service
└── evaluation/
    ├── usage_report.md         required submission artifact (model calls/tokens/cost)
    ├── compare_samples.py      field-by-field diff against the 25 solved examples
    ├── debug_request.py        ad-hoc single-request forecast dump for debugging
    ├── sample_output.csv       this run's output against the 25 solved examples
    ├── FINAL_ARCHITECTURE_NOTES.md   design summary and rejected-heuristic rationale
    └── PHASE*_REPORT.md        forensic investigation reports from development
```

`code/evaluation/main.py` is intentionally empty: no challenge document
requires an `evaluation/` entry point beyond `usage_report.md`, and nothing
in this codebase imports it (inherited unused from the original starter
scaffold).
