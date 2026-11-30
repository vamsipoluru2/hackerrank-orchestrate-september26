# Buy or Wait? Financial engine completion

**Portfolio checkpoint `portfolio-v1`** on `vamsi-build`, starting from `ebdbfd2fc3a3266496b07773ce4e0158033b6e28` and the existing working tree. The structured engine identifies as `structured-v1.1.0` over schema `1.0`. The 90-file frozen source fingerprint is `310b414499783353b316b4d1ade56c70a2988d0657ea17bfff76090fbf8ae74a`. The 40-case holdout ran once after the freeze, with matching source and input hashes. [Source and input hashes](freeze.json) · [Final benchmark run](after/results.json) · [One-time holdout](holdout/results.json)

## Changes

- **D10 ledger identity.** The CSV engine matches a booked debit to one same-date recurring occurrence using a verified link to the series, or an unambiguous matching description. An electricity invoice can replace its own projection while keeping the separate water debit. Ambiguous booked debits remain reserved. The same identity preserves the separate irregular allowance. [`events.py`](../../events.py) · [`main.py`](../../main.py)
- **D13 internal transfers.** An available bank notice must confirm both accounts are in the same accessible cash balance and the movement is immediate. A uniquely linked, same-date, same-currency, equal-amount pair of scheduled legs can then be neutral. An ambiguous, conflicting, unsettled or delayed pair keeps the outgoing obligation. Transfer credits supply no independent income, and pending credits still provide none. All four D13 cases changed from waiting to independently valid full payments. [`events.py`](../../events.py) · [`main.py`](../../main.py) · [`message_extraction.py`](../../message_extraction.py)
- **Essential expense confirmation.** The website requires acknowledgment of grocery, transport and other essentials through the forecast plus an explicit weekly allowance or explicit zero for fully listed expenses. Java blocks legacy confirmations with a missing allowance before calling Python. The frontend prompts for clarification, hides current payment guidance when coverage is unresolved, and shows saved or late dates as informational. This is a confirmation of the inputs, and the outcome depends on those inputs. The CSV retains its numerical estimator and columns, with the Phase 4D conditional explanation on thin essential-spending evidence. [Java assembly](../../../product/backend/src/main/java/com/buyorwait/engine/FinancialSnapshotAssembler.java) · [Coverage save](../../../product/backend/src/main/java/com/buyorwait/finance/FinancialFactsService.java) · [Frontend coverage helpers](../../../product/frontend/src/features/finance/financialFacts.ts) · [Confirmation panel](../../../product/frontend/src/features/finance/FinancialFactsPanel.tsx) · [Results and history](../../../product/frontend/src/features/finance/ForecastDecisions.tsx)

The tests added the ledger cases, promoted the two verified D10 and D13 regressions without changing their assertions, and exercised the Java readiness and frontend presentation boundaries. The engine still uses the shared Decimal calculation and existing payment eligibility. The benchmark used offline extraction and zero live model calls. [Ledger tests](../../tests/test_final_ledger.py) · [Reference regressions](../../tests/test_phase4a_evaluation.py) · [Java readiness tests](../../../product/backend/src/test/java/com/buyorwait/engine/FinancialSnapshotAssemblerTest.java) · [Java validation tests](../../../product/backend/src/test/java/com/buyorwait/finance/FinancialFactsValidationTest.java) · [Frontend tests](../../../product/frontend/tests/financial-facts.test.mjs)

## Verification

| Stage | Public amount error / six fields | Development amount error / six fields | Independent development reserve breaches | Bulk late schedules |
| --- | --- | --- | --- | --- |
| 4A | 7.43% / 4 of 25 | 7.12% / 55 of 76 | 8/44 | 3/190 |
| 4B | 7.43% / 4 of 25 | 7.12% / 59 of 76 | 7/40 | 0/187 |
| 4C | 7.43% / 4 of 25 | 5.15% / 63 of 76 | 4/37 | 0/187 |
| 4D | 7.43% / 4 of 25 | 5.15% / 63 of 76 | 4/37 | 0/187 |
| Final | 7.43% / 4 of 25 | 1.73% / 71 of 76 | 4/37 | 0/187 |

Amount error is mean normalized absolute safe-to-pay error. All 25 public rows reproduced their Phase 4D predictions. All 80 development cases and 250 original bulk IDs produced results. Eight development cases changed, with all four D10 and all four D13 cases now matching all six fields. The 33 independently reserve-safe development plans were retained. D08 stayed correct. Two bulk rows changed amount after a scheduled retry with no confirmed identity was retained alongside the same-day recurring debit. All 187 bulk plans passed forecast reserve, deadline and eligibility checks. Bulk accuracy labels are unavailable. [Phase 4 report recovery](../../../docs/BENCHMARKS.md#recover-historical-evidence) · [Final bulk CSV](after/bulk_predictions.csv)

| Final check | Public | Development | Holdout |
| --- | ---: | ---: | ---: |
| Cases / labeled amount decisions | 25 / 25 | 80 / 76 | 40 / 36 |
| Normalized mean amount error | 7.43% | 1.73% | 14.11% |
| Exact amount | 4/25 | 72/76 | 24/36 |
| Overestimated / underestimated amounts | 17 / 4 of 25 | 4 / 0 of 76 | 4 / 8 of 36 |
| Affordability / method matches | 20 / 22 of 25 | 71 / 71 of 76 | 28 / 28 of 36 |
| Plan / earliest date matches | 21 / 15 of 25 | 71 / 71 of 76 | 24 / 25 of 36 |
| All six decision fields | 4/25 | 71/76 | 23/36 |
| Missing input detection | No labeled missing cases | 4/4 | 1/4 |
| Forecast reserve breaches | 0/17 | 0/37 | 0/17 |
| Independent reserve breaches | Unavailable | 4/37 | 4/17 |
| Late schedules in raw payloads | 0/17 | 0/37 | 1/17 |
| Protected cuts or payment eligibility violations | 0/17 | 0/37 | 0/17 |

The holdout returned 39 completed decisions and one incomplete response, with no malformed outputs. Its 17 raw schedules include one structured after-deadline advisory. The website suppresses its payment instruction. The independent validator found 12 of the 17 raw schedules passed reserve, deadline and eligibility together. [Public and development details](after/results.json) · [Holdout decisions](holdout/holdout_predictions.jsonl)

**Tests.** Python core ran 212 tests with 211 passes and one expected D02 grocery failure. The service passed 32 tests on an isolated rerun after worker timeouts under concurrent testing. All six original starter cases passed. The frontend passed 19 tests and three browser scenarios. All 37 targeted Java tests passed, including the real Java-to-Python smoke test. The smoke was rerun after retaining the historical wire engine identifier the Java validator requires. The unrelated PostgreSQL migration assertion was outside this run.

## Release limitations

- **D02 grocery uncertainty remains.** The four independent development shortfalls are INR 6,230–7,784. The website requires confirmation and the CSV gives a conditional explanation. The numerical CSV forecast still lacks those realized expenses. [Phase 4D report recovery](../../../docs/BENCHMARKS.md#recover-historical-evidence)
- **Holdout payroll release blocker.** All four H02 payroll variants missed termination of one household income stream. Same-scope, same-source conflict resolution kept the salary change and lost the paired termination. The engine then used an unsupported April 8 credit and offered early payments. Independent shortfalls were INR 15,000–18,900. [Conflict handling](../../facts.py#L160) · [Holdout rows](holdout/holdout_predictions.jsonl)
- **Holdout FX release blocker.** H09-02 through H09-04 produced completed capacity figures using fallback rate dates or directions when the reference required the exact dated quote. These cases emitted no schedule. They still failed missing-information detection. [FX converter](../../fx.py) · [Holdout rows](holdout/holdout_predictions.jsonl)

The frozen result is a reviewed portfolio checkpoint. The holdout findings block treating unrestricted CSV recommendations as reliable financial guidance. The website workflow uses explicitly confirmed coverage, same-currency inputs and supported dated cash flows. The next deliverable is the existing web application's deployment and portfolio documentation.
