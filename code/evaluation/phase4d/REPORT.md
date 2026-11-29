# Phase 4D protected essential expense forecasting

Starting branch `vamsi-build` at `ebdbfd2fc3a3266496b07773ce4e0158033b6e28`, with the Phase 4B and 4C code in the existing working tree. [Starting status and source hashes](before/metadata.json)

Implementation scope recorded before changing production. Replay the current weekly allowance and compare median and mean estimates of observed weekly totals for protected groceries and transport. Keep the lookback, reserve arithmetic and payment rules fixed. Classify recurring series separately, reserve matched irregular scheduled debits once, leave the website coverage and budget mechanism alone, and assess candidates on the public and development suites with bulk invariant checks.

**Decision.** Keep the current numerical estimator. All five alternatives improved D02, but each rejected at least two plans supported by the public labels and increased public amount error and underestimation frequency. Ship conditional CSV explanations for incomplete essential-spending evidence and correct allowance reconciliation for renamed fixed bills with a known event link. The four D02 reserve breaches remain in production replay against independent cash flows.

## D02 expense evidence

Each request starts on 2026-04-01 with INR 10,000 reserved. The 56-day lookback covers February 5 through April 1, inclusive. Each case supplies distinct settled grocery receipts on March 2, 7, 10, 16, 22 and 28. The dates cover five request-relative seven-day buckets. February 5–25 contains no supplied grocery receipts. The CSV supplies no coverage declaration establishing whether spending in those three buckets was zero or unobserved.

| Case | Opening cash | Purchase | Observed weekly grocery totals from newest to oldest | Independent safe today |
| --- | ---: | ---: | --- | ---: |
| `D02-01` | INR 32,000 | INR 19,000 | 1,200, 1,915, 720, 3,580, 980 | INR 12,770 |
| `D02-02` | INR 33,250 | INR 20,500 | 1,270, 1,985, 790, 3,720, 1,050 | INR 13,752 |
| `D02-03` | INR 34,500 | INR 22,000 | 1,340, 2,055, 860, 3,860, 1,120 | INR 14,734 |
| `D02-04` | INR 35,750 | INR 23,500 | 1,410, 2,125, 930, 4,000, 1,190 | INR 15,716 |

`build_user_financials` uses the expense category protected by the user, settled debits inside the lookback, and existing recurring-series identities. These six irregular receipts have distinct descriptions and do not form a detected fixed series. The legacy statistical allowance is gated on eight receipts and four observed buckets. D02 passes the bucket count at five and fails the receipt count at six. There is no scheduled grocery debit. The existing forecast retains the separate INR 1,250 phone bill and INR 13,000 confirmed salary. The first production/reference divergence is the independently realized grocery debit on April 3, for INR 1,920, 1,975, 2,030, or 2,085 respectively. Those realized debits were unavailable at the request date and appear only on the evaluation side. [Pre-change evidence and timelines](before/expense_trace.json)

The independent ledger includes eight later grocery payments totaling INR 15,490, 16,154, 16,818 and 17,482. Each reference decision has a blank earliest full-payment date, no schedule and the safe-today amount shown above. The production forecast recommends paying the full purchase on April 1 with the entire price reported safe today. Phase 4D keeps those financial fields and projected expenses as-is for D02 and adds the coverage condition. There are no new invented debits. The replayed reserve shortfalls remain INR 6,230, 6,748, 7,266 and 7,784. These cases measure forecast error against a realized path. They do not show a failure of Decimal arithmetic or an exact contractual grocery schedule. [Final evidence and timelines](after/expense_trace.json) · [Reference fixture and separation](../phase4a/BASELINE_REPORT.md#independent-data-and-reference-validator)

## Controlled alternatives

All candidates receive the same request-visible, normalized settled debit records in the same 56-day lookback. They group same-day receipts for estimating spend and leave the individual obligations in the ledger. This shared preprocessing takes time linear in the receipt count and space linear in the observed receipt days. Fixed recurring identities, unrelated categories, future transactions and realized reference data are excluded from estimating the irregular rate. Each forecast keeps the production horizon and the weekly residual allowance reconciliation. The alternatives change only daily allowance rates for protected groceries and transport.

| Policy | Evidence, estimate and cost | Main uncertainty |
| --- | --- | --- |
| Phase 4C baseline | At least eight transactions and four observed buckets. Divide the recorded spend by 56 calendar days. Aggregation is linear in receipts with at most eight bucket keys. | The rate is a historical exposure proxy. Empty periods are unverified, so the denominator can dilute real spending and the gate can drop all statistical allowance. |
| Observed-week median | At least three distinct observed weeks, the minimum for a median to resist one anomalous weekly total. Take the median of the nonempty weekly sums and divide by seven. Linear aggregation, then sort at most eight sums. | A large purchase in one week has limited influence. Sparse receipts within weeks can understate cost. Sampling only observed weeks can overstate regular spend if some unobserved weeks were genuinely zero. |
| Observed-week mean | Same observed-week gate. Arithmetic mean of nonempty weekly sums, divided by seven. Linear time and at most eight weekly sums per category. | Preserves large amounts in the estimate and is sensitive to one-off purchases and seasonal peaks. |
| Receipt cadence | At least three observed weekly buckets and four distinct receipt days. Divide the median daily receipt total by the median elapsed days between adjacent observed receipt days. Sorting and medians take `O(n log n)` time and `O(n)` space in the number of observed receipt days. | No specific store visits or calendar dates are predicted. Missing receipts can lengthen measured gaps, bursts can shorten them, and the median can miss repeated atypical spending or a seasonal shift. |
| Calendar average with observed-week coverage, cadence otherwise | Use the calendar average when each of the eight weekly buckets is represented by receipts. Use the receipt-cadence rule with its minimum history elsewhere. Worst-case cost is that of cadence. | Seeing at least one receipt in each week supports using the full exposure span. It does not establish complete records for that span. |
| Cadence only where baseline has no estimate | Preserve the baseline where it emits a rate and use cadence when its support gate passes for an otherwise uncovered category. Worst-case cost is that of cadence. | Limits changes to weak evidence, where any extrapolation still depends on unverified coverage. Keeps the older exposure proxy for mature profiles. |

The numerical candidates fall back to documented obligations when their receipt evidence is below the support gate. No values are inserted for missing weeks. All candidates assume the estimated pace remains informative over the forecast horizon. The weekly reservation is a modeled allowance, and current data do not establish weekly seasonality or a complete series of zero-spending weeks. The experiments use Decimal amounts and no category multipliers. An EWMA or a higher quantile would add sensitivity or poorly supported tail assumptions on this short history. A confirmed budget or a verified window with actual zero weeks would be preferable when available. The website already uses user-declared coverage and the explicitly supplied allowance path. Those declarations have no equivalent in the CSV. [Experiment runner](experiment.py) · [Website coverage checks](../../structured_adapter.py#L184) · [Explicit website allowance](../../../product/backend/src/main/java/com/buyorwait/engine/FinancialSnapshotAssembler.java)

| Candidate | D02 normalized amount error (4) | Development normalized amount error (76) | D02 breach schedules | Public normalized amount error (25) | Public underestimates | Public labeled plans dropped | Bulk schedules |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Before / selected numerical policy | 32.96% | 5.15% | 4 of 4 emitted | 7.43% | 4/25 | 0 | 187/250 |
| Observed-week median | 18.11% | 4.37% | 0 emitted | 13.18% | 13/25 | 4 | 165/250 |
| Observed-week mean | 8.30% | 3.85% | 0 emitted | 12.70% | 13/25 | 4 | 163/250 |
| Receipt cadence | 3.64% | 3.60% | 0 emitted | 8.79% | 11/25 | 2 | 168/250 |
| Calendar coverage or cadence | 3.64% | 3.60% | 0 emitted | 8.75% | 11/25 | 2 | 167/250 |
| Sparse-only cadence fallback | 3.64% | 3.60% | 0 emitted | 8.67% | 11/25 | 2 | 167/250 |

Each experimental estimator keeps all 33 previously independently reserve-safe development schedules, eliminates the four unsafe D02 schedules, and matches the reference method on D02. None reaches an exact safe-today match on D02. Receipt cadence gives INR 13,725.00, 13,924.96, 14,124.92 and 14,325.00 against the independent amounts above. Its first two estimates are still high. These results are evidence for studying the method further, with four variants from one grocery family. They provide limited evidence about the wider population.

The 28 other protected CSV profiles have 1.20% normalized error, 23/28 exact decision matches and 8/8 independently safe schedules in every run. Their protected costs are outside the grocery and transport estimator's scope. The other 48 development cases have 44 amount labels, 5.13% normalized error, 40/44 exact decision matches, and 25/25 independently safe schedules in every run. There is no separate transport-only or other grocery family in the development set.

Additional allowance charges caused the public declines. Median and mean cut the safe amount on `request_01`, `request_09` and `request_12` and removed their three previously exact plans. The median displaced 9,352.36, 142.38 and 5,471.57 respectively in their home currencies. Both also declined the labeled installment on `request_22`. Cadence and both gated cadence variants still removed the full payment for `request_01` and the installment for `request_22`. The strongest sparse fallback had public error 8.67%, 11/25 underestimates and 3/25 six-field matches. The original numbers are 7.43%, 4/25 and 4/25. The public labels cannot establish independent reserve safety, and the 250 bulk requests have no accuracy labels. The observed loss of label-supported purchases and large shift toward underestimation make the numerical alternatives unsuitable for this release. The retained policy preserves those plans while making the evidence limit explicit. [All stages, case-level regressions and subset metrics](comparison.json) · [Sparse cadence result](sparse_cadence/results.json)

## Production policy and reconciliation

| File | Change |
| --- | --- |
| [events.py](../../events.py) | `build_user_financials` tracks scheduled debit IDs explicitly linked to a settled, same-category recurring bill. `UserFinancials` carries those IDs with an empty default. `project_protected_spending` excludes those fixed bills from the irregular allowance offset even after a supplier renames the description. |
| [main.py](../../main.py) | `decide_for_request` uses the existing explanation field to identify statistical allowances and explicitly condition results on confirming additional costs when a protected grocery or transport category has insufficient evidence. |
| [Essential regressions](../../tests/test_phase4d_essentials.py) · [CSV parity](../../tests/test_csv_compatibility.py) | Added boundary and coverage tests. CSV parity checks the new explanation snapshot byte for byte and independently requires all historical financial fields to match. The Phase 4C CSV and the original label files remain intact. |

An estimated weekly allowance applies to the irregular part of one protected category. The engine deducts only eligible dated debits in that same category and forecast week, and reserves the positive residual at the beginning of the week. It prorates the last partial week. A known scheduled or pending debit remains in full even above the allowance. An exact recurring name or an explicit link to a settled recurring same-category row identifies a fixed bill for offset purposes. The link does not delete the bill. Distinct ledger events with equal dates and amounts stay distinct. This fixes a demonstrated double classification in the linked-bill regression. The baseline debit projection matching and its D10 limitation stay in place.

When no numerical allowance is supported by the current policy, the CSV computes capacity from available evidence and makes the amount and schedule conditional on confirming the missing costs. This produces no invented zero-spending period or estimated transaction. Legacy qualifying averages still have incomplete-coverage risk, which the CSV calls an estimate. Given the fixed CSV output contract, the coverage caveat lives in the explanation. The structured website still requires coverage confirmation and can express a confirmed period with no future expenses. Machine consumers that use only CSV amounts or dates will miss the coverage condition. This phase does not establish the safety of D02 purchases.

## Final before-and-after evidence

All 355 predictions retain their original financial fields. The only output changes are explanation text on 20 public rows, 4 development rows and 192 bulk rows. No previously exact case or independently safe schedule was lost. The D08 forecasts and decisions remain correct. The published numeric baseline deliberately keeps the following metrics.

| Metric | Public before and after | Development before and after | Bulk before and after |
| --- | --- | --- | --- |
| Evaluations / numeric labels | 25 / 25 | 80 / 76 | 250 / unavailable |
| Mean normalized safe-to-pay error | 7.43% | 5.15% | Unavailable |
| Mean normalized signed bias | +4.25% | −0.79% | Unavailable |
| Overestimates | 17/25 | 8/76 | Unavailable |
| Mean / maximum overestimate among overestimates, as share of price | 8.59% / 53.97% | 20.68% / 33.12% | Unavailable |
| Underestimates | 4/25 | 4/76 | Unavailable |
| Mean / maximum underestimate among underestimates, as share of price | 9.95% / 28.55% | 56.44% / 61.04% | Unavailable |
| All six fields match | 4/25 | 63/76 | Unavailable |
| Affordability / method / earliest date matches | 20/25 / 22/25 / 15/25 | 67/76 / 67/76 / 67/76 | Unavailable |
| Recommended schedules | 17/25 | 37/80 | 187/250 |
| Reserve breaches under the production forecast | 0/17 | 0/37 | 0/187 |
| Reserve breaches under independent cash flows | Unavailable | 4/37 | Unavailable |
| Late schedules / protected cuts | 0 / 0 of 17 | 0 / 0 of 37 | 0 / 0 of 187 |
| Correct missing inputs / confident decisions with missing labels | No labeled incomplete rows | 4/4 / 0/4 | Unavailable |

Mean and median absolute error, signed bias and conditional error amounts by currency are preserved in each stage's metrics. For example, the 68 labeled INR development cases retain INR 845.71 mean absolute error and +INR 131.00 mean signed bias. The four independent shortfalls sum to INR 28,028, with a maximum of INR 7,784. No new reserve breach was detected. The scored fields and validation reports use the Phase 4A metric definitions. [Before metrics](before/results.json) · [After metrics](after/results.json) · [Definitions](../phase4a/BASELINE_REPORT.md#metric-definitions)

## Verification and reproducibility

- Python core ran 205 tests with 202 passes and three expected failures. The existing grocery realization assertion still fails and remains marked, along with the separate water debit and internal transfer checks. The totals include Phase 4B, Phase 4C, and nine new essential-allowance tests. The tests exercise known amounts below, at, and above the allowance, multiple same-day debits, category matching, the horizon boundary, linked fixed expenses, sparse observations, an isolated large expense, and a confirmed zero-expense structured snapshot.
- The Python HTTP service passed 32 tests, and all six original structured starter cases matched their existing results. The frontend passed 17 tests and three Playwright scenarios, with the existing Vite chunk size warning. The real Java-to-Python smoke test passed with a disposable loopback service. The PostgreSQL-gated migration assertion remains open from the earlier phase.
- The 40-case holdout checksum matches its frozen manifest. No holdout predictions or scores were generated. The production hashes and saved worktree metadata identify the exact base and final engines. No server, database or API contract changes were required. [Frozen manifest](../phase4a/data/manifest.json)

From `code/`, use `python -B -m evaluation.phase4a.run --output-dir evaluation/phase4d/reproduction` for a new final run and `python -B -m evaluation.phase4d.trace evaluation/phase4d/reproduction/expense_trace.json` for the D02 timelines. To reproduce the numerical experiments, restore the Phase 4C snapshot in a separate copy and run `python -B -m evaluation.phase4d.experiment ESTIMATOR NEW_DIRECTORY`, using `median`, `mean`, `cadence`, `cadence_or_calendar` or `cadence_fallback`. Each experiment's policy and source provenance are next to its results. The comparison command reads the retained stages from a directory with the recorded layout.

## Proposed Phase 4E

Tackle ledger identity one defect at a time. For D10, use explicit event relationships and reliable recurring identities so a confirmed power bill replaces its own projection and keeps the unrelated water debit. For D13, distinguish transfers fully inside the accessible cash balance from external, delayed or unmatched legs. Preserve a genuine unresolved debit and the pending-credit rule. Freeze the Phase 4D baseline, promote each expected failure only after the corresponding source-level replay passes, and compare both reserve and retained useful plans on public and development. Keep improved irregular estimation contingent on better independently labeled coverage data, and leave the held-out run for final verification.
