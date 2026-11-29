# Phase 4B financial business-rule corrections

The baseline was reproduced on `vamsi-build` at HEAD `ebdbfd2fc3a3266496b07773ce4e0158033b6e28` with the existing worktree changes in place. [Pre-change worktree and source hashes](before/metadata.json) · [Pre-change results](before/results.json)

Implementation scope recorded before editing. Make the CSV caller select only schedules that complete by the deadline before applying the existing rank order. Check the deadline at CSV row validation and explain advisory capacity dates that miss it. Share the spending-change eligibility rule between candidate generation and row validation, giving protected categories precedence. Keep the shared capacity calculation and the website's advisory deadline behavior.

## Corrections

The planner's existing `generate_candidate_plans` sets `completes_by_deadline` for each plan, using the installment's final payment. `choose_best_plan` had used this flag as a ranking priority, so a late wait or installment could win when there was no on-time candidate. The CSV row validator only rejected late partial payments. The problem statement requires on-time completion for all recommended schedules. Its ranking language applies when choosing between eligible plans. The existing `not_affordable` / `not_recommended` fallback with an empty schedule expresses the lack of an eligible plan. The CSV can still give a later base capacity date. The website already exposes a late date with a separate warning and completion flag, and its current request schema requires a date. [Deadline safety and ranking](../../../problem_statement.md#L176) · [Project contract](../../../AGENTS.md#L199) · [Website handling](../../structured_adapter.py#L294)

In `D19-04`, recurring childcare was marked stoppable, and education appeared in both the protected-category list and the user's general willingness-to-stop list. The candidate generator and row validator checked flexibility and willingness but did not check protection. Protection now takes precedence. Childcare remains in the cash-flow forecast.

| File | Functions changed |
| --- | --- |
| [main.py](../../main.py) | `decide_for_request` opts the CSV caller into strict deadline eligibility. |
| [decision_core.py](../../decision_core.py) | `calculate_decision` computes both base capacity fields first and filters the candidates before calling the existing ranking function. `validate_row` independently rejects late CSV schedules and applies the shared spending rule, alongside the existing duplicate and change-count checks. |
| [plans.py](../../plans.py) | `_candidate_change_actions` calls the new `spending_change_ineligibility` before simulating any cut. The helper checks protection, debit direction, flexibility, willingness and availability of a valid reduction minimum. The new `minimum_reduced_amount` uses the existing dated converter and rounds the proposed reduced amount up to a cent so both the simulated and published cut honor the original minimum. |
| [explain.py](../../explain.py) | `generate_explanation` can explain a missed deadline and give the later capacity date in the existing explanation field. |
| [Phase 4A tests](../../tests/test_phase4a_evaluation.py) and [Phase 4B tests](../../tests/test_phase4b_rules.py) | Promoted three verified regressions. Added cases for alternate offers, protected reductions, permitted reductions, fixed expenses, request coverage, and validation of deadlines, minimums and conflicting changes. |

The calculation and ranking algorithms stay shared. Eligible schedules retain their original terms and rank order. The strict check uses an inclusive deadline and covers upfront, waiting, part-payment, installment and spending-adjusted plans. The structured caller retains its existing deadline behavior. The fixed FX rates and base forecast arithmetic remain in their original modules.

## Evaluation

The pre-change run matched Phase 4A's decision metrics. All runs used the same input files, cached facts and development cases with zero live LLM calls. A row-by-row comparison verified identical safe amount and earliest full-payment date for **351/351 completed decisions**: 25 public, 250 bulk and 76 development. The other four development cases produced identical incomplete responses. No row gained a reserve breach. [Before metrics](before/results.json) · [After metrics](after/results.json) · [Row-by-row comparison](comparison.json)

| Metric | Public before → after | Development before → after | Bulk before → after |
| --- | --- | --- | --- |
| Requests | 25 → 25 | 80 → 80 | 250 → 250 |
| Mean absolute safe-to-pay error / request price | 7.43% → 7.43% (25) | 7.12% → 7.12% (76) | Unlabeled |
| Positive safe-amount error | 17/25 → 17/25 | 11/76 → 11/76 | Unlabeled |
| Mean / max overestimate as share of price, overestimated rows only | 8.59% / 53.97% → same (17) | 28.68% / 50.00% → same (11) | Unlabeled |
| Affordability status matches | 20/25 → 20/25 | 60/76 → 64/76 | Unlabeled |
| Payment-method matches | 22/25 → 22/25 | 60/76 → 64/76 | Unlabeled |
| All six scored fields match | 4/25 → 4/25 | 55/76 → 59/76 | Unlabeled |
| Recommended schedules | 17/25 → 17/25 | 44/80 → 40/80 | 190/250 → 187/250 |
| Reserve breaches under engine forecast | 0/17 → 0/17 | 0/44 → 0/40 | 0/190 → 0/187 |
| Reserve breaches under independent cash flows | Unavailable | 8/44 → 7/40 | Unavailable |
| Deadline violations | 0/17 → 0/17 | 3/44 → 0/40 | 3/190 → 0/187 |
| Protected spending violations | 0/17 → 0/17 | 1/44 → 0/40 | 0/190 → 0/187 |
| Changed recommendations / removed schedules | 0 / 0 | 4 / 4 | 3 / 3 |

Signed amount bias, exact-amount matches, and underestimation counts remained identical. The results JSON includes conditional mean and maximum errors by currency. Five other rows gained more precise deadline wording without changing any scored fields. The reduction from eight independent reserve breaches to seven came from rejecting the protected-cut schedule. The higher development recommendation match rate measures eligibility, with the amount error unchanged.

### Changed recommendations

| Case | Deadline | Before | After | Safe today and earliest full date |
| --- | --- | --- | --- | --- |
| `request_77` | 2025-11-14 | Wait and pay INR 60,700 on 2025-11-15 | No eligible plan | INR 57,147.08, 2025-11-15 |
| `request_108` | 2026-07-26 | Wait and pay ZAR 55,308 on 2026-09-15 | No eligible plan | ZAR 4,690.55, 2026-09-15 |
| `request_176` | 2025-02-27 | Wait and pay EUR 1,239.70 on 2025-04-15 | No eligible plan | EUR 381.62, 2025-04-15 |
| `D19-04` | 2026-05-16 | Stop protected childcare and pay INR 27,000 today | No eligible plan and no spending change | INR 22,600, no safe full date in the forecast |

The corrected CSV rows use `not_affordable`, `not_recommended` and `payment_plan=none`. The three bulk rows retain the dates as advisory capacity. The childcare schedule would have put the independent balance at INR 5,600 against its INR 10,000 reserve. The other changed development rows are the late waits `D04-03` and `D04-04` and the late installment `D18-03`. [Original deadline traces](../phase4a/DEADLINE_INVESTIGATION.md) · [Exact recommendation changes](comparison.json)

### Remaining independent reserve breaches

| Development cases | Independently replayed shortfall | Open issue |
| --- | --- | --- |
| `D02-01`–`D02-04` | INR 6,230, 6,748, 7,266, 7,784 | Sparse grocery history yields no protected-variable allowance. The fixtures assess the forecast against realized synthetic spending. |
| `D08-01` and `D08-02` | INR 23,000 each | A later-dated notice and a notice for another request enter the forecast. |
| `D08-03` | INR 2,000 | A confirmed one-time invoice is repeated in later months. |

Other open regressions cover a later settled posting treated as known at request time (`D08-04`), a recurring water debit suppressed by a separate confirmed power bill (`D10`), and a linked transfer inside the accessible balance treated as a debit without its counterpart (`D13`). The 17 public overestimates remain. The 250 bulk requests have no accessible ground-truth labels.

## Tests and reproduction

- From `code/`, `python -B -m evaluation.phase4a.run --output-dir evaluation/phase4b/reproduction` reruns public, bulk and development into a new directory. The retained source patches and hashes identify the actual worktree files for each run. The historical Phase 4A data and prediction CSVs remain in their original locations.
- `python -B -m unittest discover -s tests` ran 181 tests with 174 passes and seven expected failures. The newly added regressions reproduced the late-wait validation gap, both protected-cut paths and the missing minimum check before the fix. The original three expected failures promoted to normal passing tests cover a late wait, a late final installment and the protected childcare stop.
- The seven expected failures retained are `test_grocery_realization_preserves_reserve`, `test_later_dated_notice_is_not_used`, `test_notice_scoped_to_another_request_is_not_used`, `test_confirmed_one_time_invoice_is_not_repeated`, `test_later_settled_posting_is_not_known_at_request`, `test_confirmation_of_power_bill_retains_separate_water_debit`, and `test_linked_internal_transfer_leaves_combined_cash_unchanged`.
- `python -B -m unittest discover -s service_tests` passed 32 checks. All six starter snapshots matched their original expected fields with the planner off. The existing structured deadline regression still verifies the late warning and behavior when the date is missing.
- From `product/backend`, `mvn -o -B test` with `RUN_ENGINE_SMOKE=true` passed 111 tests, including the real Java-to-Python smoke test on a private loopback service. It skipped 27 opt-in checks. Initial Maven attempts could not use the offline dependency cache. The run succeeded with a writable copy of the cache inside disposable workspace storage. The Phase 4A migration-count assertion remains a separate known issue. Phase 4B did not rerun the PostgreSQL-gated suite.
- From `product/frontend`, `npm test` passed 17 tests. `npm run test:browser` built and passed all three Playwright scenarios. Vite reported the existing chunk-size warning.

The frozen 40-case holdout hash matches its Phase 4A manifest. This phase generated no holdout predictions or scores. [Fixture manifest](../phase4a/data/manifest.json)

## Proposed Phase 4C

Correct CSV evidence eligibility first. At the request boundary, use evidence available as of the request date and applicable to the request. Distinguish later settled observations from scheduled obligations and confirmed salary known at the time. Keep one-off invoice confirmation separate from evidence of a recurring income stream. Address `D08-01` through `D08-04` and verify scheduled debits, true recurring salary and legitimate amendments still work. Use Phase 4B as the comparison point and report differences in forecast-derived capacity, independent reserve shortfalls and usable schedules. Keep debit deduplication, internal transfers and sparse grocery estimation as separate changes to make each effect measurable.
