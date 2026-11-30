# Buy or Wait? Release blocker corrections

The corrections build on `portfolio-v1` (`7b32ec2`) on `vamsi-build`. The structured API remains schema `1.0` with engine identifier `structured-v1.1.0`. The original [frozen holdout results](../final_engine/holdout/results.json) remain intact.

## Source changes

- **Payroll.** Resolve linked notices by the recurring stream, even when notices reference different payslips. An employment end cuts off that stream while an independently supported amendment can still apply to another. A household notice with one remaining salary uses an evidenced cadence. If the remaining stream is ambiguous, the engine omits the uncertain projected pay. Request-time evidence filtering still applies. [Reconciliation](../../facts.py) · [Notice extraction](../../message_extraction.py) · [Tests](../../tests/test_phase4c_income.py)
- **FX.** Require the supplied quote for the settlement date and currency direction. A separately supplied reverse-direction quote is valid for that direction. A missing required quote produces an incomplete assessment. The CSV keeps its eight columns and emits a conservative row with zero capacity, no plan, and an explanation naming the missing currencies and date. The batch continues with the next request. [FX lookup](../../fx.py) · [Ledger normalization](../../events.py) · [CSV output](../../main.py) · [Tests](../../tests/test_release_fx.py)
- **Deadline.** After-deadline capacity is still returned in `earliest_date_for_full_payment`. The API emits `not_recommended`, an empty schedule, and `completes_by_deadline: false`. The late date stays out of the planner's choices. Java rejects a response carrying an actionable late schedule, and the website's existing advisory display continues to apply. [Python adapter](../../structured_adapter.py) · [Java validator](../../../product/backend/src/main/java/com/buyorwait/engine/EngineResponseValidator.java) · [API contract](../../../product/docs/engine-integration.md)

## Benchmark and regression results

All 25 public, 80 development, and 250 bulk predictions matched the `portfolio-v1` checkpoint, including the D10 and D13 corrections. The public and bulk CSVs also matched the checkpoint byte for byte after line-ending normalization. Evaluation used offline evidence.

| Suite | Outcome | Schedule validation |
| --- | --- | --- |
| 25 public examples | 20/25 affordability, 22/25 payment method, 4/25 all six fields, 7.43% normalized amount error | 17/17 reserve-safe under the engine forecast |
| 80 development cases | 72/76 exact amounts, 71/76 all six fields, 4/4 missing inputs detected, 1.73% normalized amount error | 37/37 reserve-safe under the engine forecast, 33/37 against independent cash flows |
| 250 bulk requests | 250/250 contract-compatible rows with distinct request IDs | 187/187 reserve-safe under the engine forecast, zero deadline or eligibility violations |

Across all three suites, no late schedules or protected-spending violations were found. Public and bulk data lack independent realized cash flows. The bulk data also lack accuracy labels. [Prior benchmark](../final_engine/after/results.json) · [Evaluation runner](../phase4a/run.py)

The **post-correction regression replay** reused all 40 already reviewed holdout cases. H02 matched all six fields in 4/4 cases and eliminated four reference reserve breaches. H09 retained the correct exact-quote result and detected all three missing quotes. H05's late case retained its capacity date with no schedule. Across the replay, all 16 schedules passed reserve checks against the reference cash flows, with zero deadline or eligibility violations. Missing input detection improved from 1/4 to 4/4 and six-field agreement from 23/36 to 27/36. This is a regression result on known cases. [Original holdout rows](../final_engine/holdout/holdout_predictions.jsonl)

## Tests and remaining limitations

- All six starter cases passed. The Python core suite ran 221 tests with its existing D02 expected failure. All 32 Python service tests passed. Java passed 26 tests, including the real Java-to-Python smoke and the late-response validator test. The opt-in Spring and PostgreSQL HTTP test was skipped. All 19 frontend tests, including the late-date advisory check, and three browser scenarios passed.
- The four D02 grocery scenarios still breach the reserve against independent cash flows. The website continues to require essential expense confirmation. The hackathon CSV represents that uncertainty in its explanation while retaining the original estimator and contract. [Known grocery limitation](../../../docs/LIMITATIONS.md)
- The structured API intentionally keeps its advisory capacity date even when a strict benchmark label has no date. The replay also retained eight conservative amount underestimates. Future CSV forecasts that need unavailable directed FX evidence remain incomplete.
