# Buy or Wait? Repository reorganization

The review started from `7daff77cc44f2dcc89afa366c6cb25e5153ec7e5` on `vamsi-build` with a clean working tree and one active coding agent in this session. The local tag `vamsi-build-pre-restructure` records that checkpoint. The earlier audit describes its own snapshot. The current CSV contract and Python and Java engine identifier `structured-v1.1.0` were checked at the release-blocker checkpoint. [Historical audit](audits/BUY_OR_WAIT_ARCHITECTURE_AUDIT.md) · [Release corrections](../code/evaluation/release_blockers/REPORT.md)

## Final directory tree

```text
code/
  *.py, cache/, tests/, service_tests/
  docs/
  evaluation/
    tools/, history/
    phase4a/, phase4b/, phase4c/, phase4d/
    final_engine/, release_blockers/
dataset/
docs/
  audits/, archive/java-learning/
product/
  docs/
  backend/src/main/java/com/buyorwait/{engine,finance,security,user}/
  backend/src/main/resources/db/migration/
  frontend/src/
    App.tsx, main.tsx
    features/landing/, features/finance/, services/, styles/
```

## Exact moves and path updates

| Previous location | New location | Files |
| --- | --- | --- |
| Root | `docs/audits/` | `BUY_OR_WAIT_ARCHITECTURE_AUDIT.md` |
| `java-learning/` | `docs/archive/java-learning/` | `PurchaseChecker.java` |
| `code/` | `code/docs/` | `ENGINE_SERVICE.md`, `STRUCTURED_ADAPTER.md` |
| `code/evaluation/` | `code/evaluation/history/` | `FINAL_ARCHITECTURE_NOTES.md`, `PHASE1_REPORT.md`, `PHASE2_REPORT.md`, `PHASE3_REPORT.md`, `PHASE4_REPORT.md`, `PHASE4B_REPORT.md`, `PHASE5_REPORT.md`, `PHASE6_REPORT.md`, `PHASE7_FORENSIC_REPORT.md`, `PHASE8_CATEGORY_FORENSIC_REPORT.md`, `PHASE9_AMOUNT_FORENSIC_REPORT.md`, `rebuild_starter_cases.json` |
| `code/evaluation/` | `code/evaluation/tools/` | `compare_samples.py`, `debug_request.py`, `compare_planners.py`, `synthetic_benchmark.py`, `PLANNER_MODEL_COMPARISON.md` |
| `product/backend/` and `product/frontend/` | `product/docs/` | Backend `ENGINE_CLIENT.md`, `ENGINE_DECISIONS.md`, `FINANCIAL_FACTS.md`, `SMTP_DELIVERY.md`. Frontend `FINANCIAL_FACTS_UI.md`. |
| `product/frontend/src/` | `product/frontend/src/features/landing/` | `Landing.tsx`, `forecastScene.ts`, `landing.css` |
| `product/frontend/src/` | `product/frontend/src/features/finance/` | `FinancialFactsPanel.tsx`, `ForecastDecisions.tsx`, `financialFacts.ts` |
| `product/frontend/src/` | `product/frontend/src/services/` and `product/frontend/src/styles/` | `api.ts` and `styles.css`, respectively |

The 34 moves changed tool root lookup, frontend imports and test module paths, and the engine guide references in the PowerShell launcher and integration test runner. The Three.js dynamic import remains relative to the landing feature. The four relocated tools ran with identical output in their default offline modes. Historical report changes are limited to paths and link anchors. [Engine layout](../code/README.md) · [Website integration](../product/docs/engine-integration.md)

## Before and after

| Check | Before → after |
| --- | --- |
| 25 public cases | 4/25 six-field matches → 4/25. All predictions and explanations identical. |
| 80 independent development cases | 71/76 exact six-field matches and 1.73% normalized amount error in both runs. All 80 results identical. |
| 250 bulk requests | 250/250 contract-compatible outputs in both runs. The generated CSV was byte-identical. |
| Python | 221 core cases in each run, including the existing D02 expected failure. 32/32 service tests and 6/6 starter cases passed in both runs. |
| Java | 145/146 passed in both combined runs, including authentication, contract validation, the real Java-to-Python smoke, and the HTTP workflow with disposable PostgreSQL. The isolated mailer suite passed 6/6 and Maven packaging succeeded in both runs. |
| Frontend | 19/19 tests, production build, and three browser scenarios passed in both runs. The four built files matched byte for byte. A separate signed-in browser check exercised the financial facts panel, forecast result, and history using synthetic API responses. |

Benchmark artifacts were written to separate temporary directories. Comparisons excluded timing fields and run provenance metadata. The original holdout files and manifest hashes are unchanged, and the holdout was excluded from the test run. Its previously corrected replay remains a regression against known cases. [Frozen holdout](../code/evaluation/final_engine/holdout/results.json) · [Development and bulk evidence](../code/evaluation/final_engine/after/results.json)

Python production modules, Java source and tests, Flyway migrations, input datasets, saved outputs, dependency manifests, and Docker files match the starting checkpoint. This preserves the financial rules, reserve and deadline enforcement, API contracts, auth and optional AI behavior. Four development CSV scenarios still breach reserves against independently realized grocery expenses. The isolated migration test still expects two migrations after V4 and finds five. The combined Java suite still misses the expected SMTP success log in one mailer test, which passes on its own.

The exact structural commit is available with `git log -1 --format=%H -- docs/REORGANIZATION_REPORT.md`.
