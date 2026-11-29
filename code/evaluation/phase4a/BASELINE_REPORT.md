# Buy or Wait? Phase 4A financial-engine baseline

The working-tree engine returned 4/25 six-field matches on the public examples and 55/76 on the independent development cases that had a numeric decision. On development, all 44 emitted schedules preserved the reserve under the engine's own forecast. Eight breached the reserve when replayed against independent cash flows. The engine also emitted three late schedules and one schedule requiring a protected spending cut in development. The 40-case holdout is frozen and has no engine predictions from this phase.

## Frozen inputs and reproducibility

- Branch `vamsi-build`, Git HEAD `ebdbfd2fc3a3266496b07773ce4e0158033b6e28`. The local branch was one commit ahead of its stored upstream reference. At entry, there were 40 modified tracked paths and 22 untracked paths, including pre-existing changes to the production engine and CSV outputs. The baseline measures that worktree. [Pre-phase Git status](baseline/git_status_before.txt)
- The source patch captures the Python engine files in `code/` and the HTTP service dependency pins relative to HEAD, including the untracked planner module. Applying it to a temporary copy of HEAD reproduced the hashes of all 16 engine source and requirements files. The run metadata records the exact input file, cache, fixture manifest and patch hashes, along with the Git status at generation. A second run reproduced the predictions and all decision metrics. Use the recorded checksums to confirm the public inputs and caches when restoring the baseline. [Run metadata](baseline/metadata.json) · [Engine patch](baseline/production_engine.patch)
- This phase adds the evaluation scripts, two fixture datasets and their manifest, separate prediction and assessment files, these reports, and one Python test module. The prior [public prediction CSV](../sample_output.csv), [bulk prediction CSV](../../../output.csv), [sample comparator](../tools/compare_samples.py), and [architecture audit](../../../docs/audits/BUY_OR_WAIT_ARCHITECTURE_AUDIT.md) remain available. The new public and bulk CSVs each reproduce their corresponding working-tree CSV byte for byte after LF normalization.
- The baseline ran on Windows with CPython 3.14.5. The CSV, reference and in-process snapshot tests use the Python standard library. The private HTTP service uses Flask 3.1.3 and Waitress 3.0.2. The Java checks used JDK 21.0.3, Maven 3.10.2, Spring Boot 3.5.3 and isolated PostgreSQL 16.16 for the gated tests. The frontend checks used Node 22.23.4 and npm 10.9.9 with React 19.3.1, Three.js 0.187.0, TypeScript 5.7.3, Vite 6.4.4 and Playwright Core 1.65.1. [Service requirements](../../requirements-service.txt) · [Backend POM](../../../product/backend/pom.xml) · [Frontend lockfile](../../../product/frontend/package-lock.json)

Run these commands from `code/` with the baseline interpreter or an equivalent installed `python`.

```powershell
python -B -m evaluation.phase4a.run --output-dir evaluation/phase4a/reproduction
python -B -m unittest discover -s tests
python -B -m unittest discover -s service_tests
```

The runner requires a new output directory and defaults to public, bulk and development. Use `--suite development` with a new directory for iteration. At the final Phase 4B verification, record the candidate source and development results first. Then use `--suite holdout --final-holdout` with a new directory for one held-out run. The fixture builder accepts a new directory via `python -B -m evaluation.phase4a.build_fixtures --output-dir PATH` and has a byte-for-byte reproducibility test. Use the frozen datasets for scoring. [Runner](run.py) · [Fixture hashes](data/manifest.json)

The production run uses the unchanged 90-day horizon, inclusive of the starting date and day 90. The CSV path reconstructs flows with the existing recurrence and fixed-date FX rules. Its protected-variable-spending forecast uses an eight-week history window with coverage thresholds. Daily debits precede credits in the default safety check. The structured adapter can explicitly enable same-day netting. The synthetic CSV cases use fresh rule-only evidence caches. The public and bulk runs use copies of the archived message and image facts from the checkout. The runner removes public labels from the prediction input, turns the structured planner off, and blocks provider calls on the CSV path. All three suites made zero live LLM calls. [Production adapter](production.py) · [Event projection](../../events.py#L562) · [Cash simulation](../../simulate.py#L40)

## Independent data and reference validator

| Split | Cases | Families | CSV / structured | Contractual or missing / realized |
| --- | ---: | ---: | ---: | ---: |
| Development | 80 | 20 | 76 / 4 | 72 / 8 |
| Frozen holdout | 40 | 10 | 28 / 12 | 36 / 4 |

Each family has four related variants and belongs to one split. The generator authors evidence and the corresponding cash flows separately. Stable payroll and bills, variable groceries and transport, gig income, confirmed salary, pending income, salary lifecycle, duplicate and independent debits, amendments and cancellations, transfers and refunds, same-day posting order, missing information, minor-unit reserve boundaries, all three completion boundaries, partial payments, installment terms, protected and flexible expenses, FX and forecast edges are covered across the two splits. The original six cases remain separate. [Fixture definitions and families](build_fixtures.py#L582) · [Original starter cases](../history/rebuild_starter_cases.json)

A fixture carries its ID, family, tags, invariants, rationale and visible request and evidence. The reference includes a resolved ledger, why certain flows are excluded, a dated cash-flow trace, a safe amount and earliest full-payment date, acceptable recommendation tuples, or named missing fields. Repeated obligations are enumerated as dated reference entries. Realized forecasts store the later observed events separately. The predictor receives only the `visible` payload and the benchmark asserts that boundary. Realized outcomes measure forecast calibration against one authored future, so actual cash flows can differ from what was knowable when a decision was made. [Development data](data/development.jsonl) · [Frozen holdout data](data/holdout.jsonl) · [Isolation tests](../../tests/test_phase4a_evaluation.py#L42)

```mermaid
flowchart TD
    V[Visible request and evidence] --> P[Production prediction and captured forecast]
    R[Authored reference ledger and dated realized events] --> E[Independent Decimal replay and labels]
    P --> F[Replay emitted schedule under production cash flows]
    P --> I[Replay emitted schedule under reference cash flows]
    E --> I
    P --> M[Compare with labels and aggregate metrics]
    E --> M
```

The reference evaluator uses `Decimal` end to end. It starts from supplied cash, accounts for unpaid debits due at opening, avoids replaying activity already in the opening balance, excludes failed, cancelled, unrealized and pending credit records, and uses fixed dated FX. A confirmed dated salary or explicitly approved one-time invoice can fund later payments in these fixtures. On each date it applies debits, then confirmed credits, then purchase payments, checking the balance floor at opening and after debits and payments. The explicitly netted structured cases check the daily net balance. The numeric label is the minimum forecast balance minus the reserve, bounded by zero and the price and floored to a minor unit. It tests each date for one safe full payment without relying on optional cuts.

The reference enumerates eligible small payment schedules against the supplied offers and user preferences. It validates amounts, total cost, payment dates, the deadline, protected categories and authorized spending changes. It accepts tied recommendations when the fixture does not distinguish them, while honoring an explicit CSV option-ID tie-breaker. The production-forecast replay grants the emitted changes to measure arithmetic under those assumptions and flags illegal cuts separately. The independent replay grants only eligible changes. Public and bulk inputs lack an independent resolved cash ledger, so their second replay and independent reserve-violation rate are unavailable. [Reference evaluator](reference.py) · [Scoring and replay metrics](metrics.py)

## Results

| Metric | Public labeled samples | Independent development |
| --- | ---: | ---: |
| Predictions | 25 | 80 |
| Cases with a numeric label | 25 | 76 |
| Mean normalized absolute amount error | 7.432525% | 7.121031% |
| Mean normalized signed amount bias | +4.249138% | +1.179982% |
| Exact safe amount | 4/25 | 61/76 |
| Overestimated / underestimated | 17/25 / 4/25 | 11/76 / 4/76 |
| Mean / max normalized overestimate, among overestimates | 8.589458% / 53.971963% | 28.676226% / 50.000000% |
| Mean / max normalized underestimate, among underestimates | 9.948085% / 28.554084% | 56.439964% / 61.038961% |
| Affordability status match | 20/25 | 60/76 |
| Payment-method match | 22/25 | 60/76 |
| Payment-plan match, canonical amounts and dates | 21/25 | 60/76 |
| Earliest-date match, including both blank | 15/25 | 64/76 |
| Earliest-date MAE / signed bias, both dates present | 16.35 / −12.71 days (17 pairs) | 0.56 / +0.56 days (36 pairs) |
| Spending-change match | 22/25 | 75/76 |
| All six fields on the same case | 4/25 | 55/76 |
| Schedules preserving reserve under production forecasts | 17/17 | 44/44 |
| Schedules preserving reserve under independent cash flows | Unavailable | 36/44 |
| Late schedules / ineligible schedules | 0 / 0 of 17 | 3 / 1 of 44 |
| Schedules passing reserve, deadline and eligibility together | 17/17 under production forecasts | 33/44 under independent cash flows |
| Correct missing-information detection / incorrect confidence | No labeled missing cases | 4/4 / 0/4 |
| Invalid outputs | 0/25 | 0/80 |
| Median / p95 decision latency | 4.42 / 15.57 ms | 0.94 / 2.42 ms |

The legacy public comparator uses raw field strings and a 0.05 home-currency tolerance for the safe amount. It reports 19/25 payment plans and 4/25 joint matches. Canonical comparison counts two extra plans with equivalent numeric amounts. The earlier Git-version public CSV reproduces 12.432356% normalized amount error and 21/25 overestimates. The 7.432525% figure describes the pre-existing working-tree engine. The public and development suites contain different cases. [Full metrics, including MAE, median absolute error, signed bias and over/underestimate amounts by currency](baseline/results.json) · [Public per-request comparisons](baseline/public_assessment.jsonl) · [Development predictions and comparisons](baseline/development_predictions.jsonl)

Within development, the 68 numerically labeled contractual cases had 57 exact amounts, 7 overestimates, 4 underestimates, 6.019722% normalized amount error and 52 joint matches. Four of the 40 contractual schedules breached the independent reserve. The eight realized cases had four exact amounts, four overestimates, 16.482153% normalized error and three joint matches. All four schedules emitted for them breached the reserve against the realized futures. Across development, 32 completed evaluations recommended no payment and three valid decisions reported zero safe today.

The bulk run produced one valid output for each of 250 distinct IDs. Independent replay matched the engine's stated amount on its own inputs for all 250. Of 190 emitted schedules, all 190 maintained the reserve under those inputs and 187 also passed deadline and eligibility checks. Three late waits were `request_77`, `request_108` and `request_176`. The remaining 60 decisions recommended no payment, and five valid decisions reported zero safe today. Median decision latency was 5.23 ms and p95 was 16.78 ms. Bulk ground-truth labels are unavailable. [Bulk predictions](baseline/bulk_predictions.csv) · [Bulk invariant checks](baseline/bulk_assessment.jsonl) · [Deadline trace](DEADLINE_INVESTIGATION.md)

### Metric definitions

| Measure | Formula and denominator |
| --- | --- |
| Amount MAE, median absolute error and signed bias | Let `d = predicted safe amount − labeled safe amount`. Report the mean and median of `abs(d)` and the mean of `d` by home currency among valid, comparable amounts. |
| Normalized absolute error and signed bias | Average `100 × abs(d) / requested_amount` or `100 × d / requested_amount` over comparable cases with positive requested amounts. Cases with a zero or nonpositive price are excluded only from the ratio and reported separately. A zero expected or predicted safe amount is a valid amount. |
| Over- and underestimation | Counts for `d > 0` and `d < 0` over comparable amounts. Mean and maximum magnitudes use only cases in that direction, by currency and as a percentage of the positive request amount. |
| Exact and recommendation fields | Exact numeric amount and exact business values over cases with a decision label. Schedules compare ordered dates and decimal amounts. Changes compare action, target and replacement amount regardless of order. For joint accuracy, all fields must match the same accepted tuple and the exact capacity fields. Missing or malformed predictions count as misses in these denominators. |
| Date error | Exact date or both absent count as matches. An unexpected or missing date counts as a mismatch. MAE and signed error in calendar days use only paired dates. The date categories and number of pairs are recorded. |
| Reserve, deadline, eligibility and usability | Divide deadline and eligibility counts by emitted nonempty schedules that can be parsed. Reserve safety uses schedules that can be replayed within the forecast window. A reserve breach occurs when the replayed minimum falls below the reserve. A deadline breach occurs when the final payment occurs after the deadline. Eligibility checks method, schedule, term, amount and authorized spending changes. Usable schedules pass all these checks and output shape together. |
| Missing information and invalid output | Among labeled incomplete cases, a correct outcome names all required missing fields and carries no decision. A completed decision on such a case counts as incorrect confidence. Invalid rate uses all predictions and checks output shape, bounds and outcome/decision consistency. |
| Latency and usefulness | Latency is the median and nearest-rank p95 of in-process time per decision, including production forecast capture and excluding network and fixture setup. Usefulness tracks no-payment recommendations, valid zero predictions, underestimations and eligible reserve-safe schedules. |

## Regression and integration results

| Suite | Result |
| --- | --- |
| Six original starter fixtures | 6/6 through `structured_adapter.evaluate_snapshot` with the planner off |
| Python core | 171 run, 161 passed and 10 known expected failures in the new Phase 4A module. All 146 pre-existing tests passed. |
| Python private service | 32 passed |
| Java default, `mvn -o -B test` from `product/backend` | 110 passed, 28 skipped by opt-in guards |
| Java gated database and real-engine checks | 35 methods ran across seven gated classes. 33 passed on the combined run, one real-engine test passed on isolated retry, and one migration assertion remains failing. |
| Frontend, `npm test` from `product/frontend` | 17 passed |
| Frontend build and browser, `npm run test:browser` | Production build succeeded with an existing bundle-size warning. All three Playwright scenarios passed. |

The gated run used an isolated copy, a disposable loopback PostgreSQL 16.16 cluster and a fresh loopback Python engine with a generated service token. The real HTTP test exercised the Java server, test database and Python engine together. Email delivery used test doubles and the planner was off. Docker access in this environment was denied, so the run used an embedded PostgreSQL distribution. The test guards count 28 skips in the default run, and the enabled test classes executed 35 methods.

To reproduce the gated suite, provision a disposable PostgreSQL database. Set the test database URL, user and password using `FINANCIAL_TEST_DATABASE_*` and the datasource using `SPRING_DATASOURCE_*`. Start the private service with `python -B code/engine_service.py` from the repository root, using `PLANNER_MODE=off` and an available `ENGINE_PORT`. Point `ENGINE_E2E_BASE_URL` and `ENGINE_BASE_URL` at the service and supply the same freshly generated `ENGINE_SERVICE_TOKEN` to the client and service. Set the class guards `RUN_FINANCIAL_POSTGRES_TESTS`, `RUN_POSTGRES_TESTS`, `RUN_BROWSER_TOKEN_E2E`, `RUN_ENGINE_E2E` and `RUN_ENGINE_SMOKE` to `true`.

```powershell
mvn -o -B "-Dtest=FinancialFactsMigrationTest,FinancialFactsPostgresTest,EngineDecisionPostgresTest,EngineDecisionHttpTest,EngineRealSmokeTest,EmailVerificationPostgresTest,BrowserTokenPostgresTest" test
mvn -o -B "-Dtest=EngineRealSmokeTest" test
```

`FinancialFactsMigrationTest.forwardMigrationsPreserveLegacyRowsWithoutInventingFacts` expects two migrations after V4 and found five, V5–V9. Its early assertion prevents the remainder of its legacy-row checks from running. `EngineRealSmokeTest.evaluatesSyntheticSnapshotsAgainstRealPython` initially returned `REMOTE_TIMEOUT`. The same test passed against a fresh isolated engine. That retry confirms the engine can pass the smoke test and leaves the initial timeout cause undetermined. No existing expected outputs were changed. [Java setup](../../../product/backend/README.md) · [Engine client configuration](../../../product/docs/ENGINE_CLIENT.md) · [New Python regressions](../../tests/test_phase4a_evaluation.py)

## Findings and next scope

The highest-priority fixes are rejecting late CSV recommendations without changing the capacity date and rejecting cuts to protected spending. The eight other expected failures cover as-of evidence, request scope, income repetition, incorrectly merged debits, linked internal transfers and irregular essentials. The 17 current public overestimates still lack independent real ledgers. Audit traces suggested possible explanations for 11 and left six unresolved. The synthetic cases establish individual failure mechanisms without assigning them to all 17 public discrepancies. [Deadline investigation](DEADLINE_INVESTIGATION.md) · [Prioritized Phase 4B plan](PHASE4B_PLAN.md)
