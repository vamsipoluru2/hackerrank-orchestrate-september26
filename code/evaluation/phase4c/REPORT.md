# Phase 4C income evidence and forecasting

Starting branch `vamsi-build` at HEAD `ebdbfd2fc3a3266496b07773ce4e0158033b6e28`, with the Phase 4B implementation in the working tree. [Starting status and source hashes](before/metadata.json)

Implementation scope recorded before editing. First enforce the availability and request scope of CSV evidence. Then distinguish a confirmed one-time credit from a supported monthly payroll continuation. Reconcile the income representations where investigation confirms they refer to the same payment. Keep the base calculation, expense forecast, Phase 4B rules, and website contract in place.

## Evidence trace for D08

All four scenarios evaluate an INR 16,000 request on 2026-04-01, with no intraday request timestamp. They start with INR 17,000 of available cash and a reserve of INR 9,000. The desired completion date is 2026-05-06. No historical transactions support a recurring income stream. A separately scheduled INR 15,000 tuition debit on 2026-05-28 still counts because reserve safety extends through the forecast horizon. The traces include the source rows, production flow-by-flow inputs, independent reference ledger, balance checkpoints before and after money moves, and the minimum reserve with the emitted schedule where one exists. [Before traces](before/evidence_trace.json) · [After traces](after/evidence_trace.json)

| Case | Evidence known at request time | First production divergence on the old engine | Correction |
| --- | --- | --- | --- |
| `D08-01` | Client approval of a one-time INR 21,000 invoice sent 2026-04-03 at 09:00 UTC. It was due to settle on 2026-04-10, with no independent earlier confirmation. | On April 10 the engine credited the unavailable invoice. It also scheduled copies on May 10 and June 10. | `main.decide_for_request` excludes the notice before extraction and conflict resolution. Expected future income is zero. |
| `D08-02` | Same invoice and settlement date. The client sent it 2026-03-31 at 09:00 UTC and scoped it to a different request. | April 10. The engine loaded all notices for the user and applied a request-specific invoice to this request, followed by two synthetic copies. | `main.decide_for_request` respects `request_id`. Expected future income is zero. A blank scope remains user-level evidence. |
| `D08-03` | Same invoice, sent 2026-03-31 at 09:00 UTC, unscoped and expressly for one completed job. The eligible settlement date is April 10. | May 10. The April credit was supported, but `facts.apply_facts_to_flows` added a monthly continuation when it found no active income series. | The amended logic retains INR 21,000 once on April 10. May 10 and June 10 have no invoice credits. |
| `D08-04` | A structured salary row records a settled INR 21,000 posting with occurrence and settlement on 2026-04-10. No explicit earlier scheduled record or confirmation is supplied. The CSV has no separate observation timestamp. | April 10. `events.build_user_financials` normalized the later observed credit and `main.build_future_flows` passed it into the forecast just because its date fell inside the window. | The request-time ledger excludes the later settled credit. Independently confirmed scheduled cash flows still enter at their specified dates. Expected future income is zero. |

| Case | Safe today before → after | Earliest safe full payment before → after | Old schedule and independent result |
| --- | --- | --- | --- |
| `D08-01` | INR 8,000 → 0 | 2026-04-10 → blank | Wait to pay INR 16,000 on April 10. Minimum cash was −INR 14,000, a shortfall of INR 23,000. |
| `D08-02` | INR 8,000 → 0 | 2026-04-10 → blank | Same April 10 wait and INR 23,000 shortfall. |
| `D08-03` | INR 8,000 → 8,000 | 2026-04-10 → blank | April 10 wait left INR 7,000 after the tuition debit, INR 2,000 below reserve. |
| `D08-04` | INR 8,000 → 0 | blank → blank | No purchase schedule was emitted. The safe-today amount still overstated capacity. |

All four corrected decisions match all six label fields, including the fallback with no schedule. Without any purchase, the independent floor in D08-01, D08-02 and D08-04 is already INR 2,000 after tuition. The corrected forecast makes that existing shortfall visible. In D08-03 the invoice is real within the fixture, but paying INR 16,000 leaves only INR 7,000 after tuition. This is a forecast correction even though the safe-today field was already correct. [Exact decisions and independent replay](comparison.json)

## Implementation

| File | Functions and behavior |
| --- | --- |
| [main.py](../../main.py) | `decide_for_request` selects request-eligible messages and applies the availability cutoff before extraction, then passes the known ledger to reconciliation. `build_future_flows` still selects dated cash flows inside the forecast window. |
| [facts.py](../../facts.py) | `evidence_time` normalizes offset-aware evidence to UTC, and `_sent_at_key` resolves same-source timestamps by instant. `apply_facts_to_flows` requires confirmed facts, distinguishes one payday from continuation, links a confirmation to an existing payment, and applies linked salary changes or termination to the matching series. A dated amount amendment linked to the booked payment replaces that amount once. `_dominant_active_series` honors a linked event where available. |
| [message_extraction.py](../../message_extraction.py) | `_has_monthly_payroll_evidence`, `_base` and `_from_cached_dict` derive continuation from the notice so old cache entries retain compatibility. `_rule_based_extract` passes a stated employment-end date into reconciliation. |
| [events.py](../../events.py) | `build_user_financials` excludes unavailable settled observations. `normalize_event` preserves the credit's link for matching. `deduplicate_recurring_projections` matches credit occurrences by link or series description, and a dataset-standard generic confirmed payroll can replace at most one same-date salary projection. The existing debit matching policy is outside this change. |

For date-only requests, the cutoff is the beginning of that UTC day, inclusive for a qualified timestamp at that instant. Date-only notices are treated as available by the end of their stated day. Missing timestamps and time-of-day strings with no timezone supply insufficient evidence for a historical decision. A future effective date in a notice received before cutoff is allowed. A settled credit with a future settlement date cannot be accepted as historically settled cash. Future scheduled income has a separate status, and the ledger retains scheduled expenses and incurred debit obligations. Historical settled amounts already reflected in the opening balance are kept out of the forward cash-flow sum. The cutoff and same-day reserve replay are distinct rules. [Input joins and dates](../../../problem_statement.md#L43) · [Cash-flow and conflict rules](../../../problem_statement.md#L176)

The recurrence detector still uses the established history thresholds and its existing exclusions for uncertain gig payouts, bonuses, commissions, refunds, windfalls and investment sales. Pending credits remain excluded. A confirmed invoice records one occurrence. An explicitly dated salary confirmation can update one payday without changing later projected salaries. A documented monthly salary change or resumption can update the supported stream. Employer first-payroll notices retain the repository's established monthly convention. The credit reconciliation tests cover both an explicit duplicate of a posted amount and two real credits with identical dates and amounts. When the contract supplies no identity or timing for an ambiguous income claim, these changes do not create a new inferred income stream.

## Evaluation and isolated impact

The Phase 4B source and input hashes matched the pre-change run. Public, bulk and development used the offline evaluation harness and the same inputs. The runs were saved separately. All 25 public and 250 bulk predictions were byte-identical to Phase 4B. Only D08-01 through D08-04 changed in development. Every formerly correct six-field row retained its exact match. All 33 independently reserve-safe schedules from Phase 4B were retained. No row gained a reserve breach.

| Stage | Development cases affected in that step | Normalized safe-amount MAE | Six-field matches | Independent reserve breaches |
| --- | --- | ---: | ---: | ---: |
| Phase 4B reproduced | Baseline | 7.121031% | 59/76 | 7/40 |
| Temporal and request scope | `D08-01`, `D08-02`, `D08-04` | 5.147347% | 62/76 | 5/38 |
| One-time recurrence | `D08-03` | 5.147347% | 63/76 | 4/37 |
| Credit identity and lifecycle | Covered by the focused linked and overlapping income tests | 5.147347% | 63/76 | 4/37 |

The last row combines the [credit identity run](reconciliation/results.json) and the [final dated-confirmation and linked-termination run](after/results.json), whose scored results agree. The first step lowered three INR 8,000 overestimates to zero. The recurrence step kept the real invoice but stopped it from producing a spend recommendation that depended on invented later credits. All three schedule removals followed corrected evidence or forecast flows. The existing Phase 4B filters continued to apply, and no change in a recommendation was due to stricter deadline or protected-spending logic. Correct confirmed salary and eligible on-time plans remain supported. [Temporal run](temporal/results.json) · [One-time recurrence run](recurrence/results.json) · [Final comparison](comparison.json)

| Measure | Public, before and after | Development, before → after | Bulk, before and after |
| --- | --- | --- | --- |
| Requests / completed | 25/25 completed | 76/80 → 76/80 completed | 250/250 completed |
| Mean normalized absolute safe-amount error | 7.43% (25) | 7.12% → 5.15% (76) | Labels unavailable |
| Mean normalized signed bias | +4.25% (25) | +1.18% → −0.79% (76) | Labels unavailable |
| Overestimates | 17/25 (68.0%) | 11/76 (14.5%) → 8/76 (10.5%) | Labels unavailable |
| Mean / max overestimate as share of requested price | 8.59% / 53.97% (17) | 28.68% / 50.00% (11) → 20.68% / 33.12% (8) | Labels unavailable |
| Underestimates | 4/25 (16.0%) | 4/76 → 4/76 (5.3%) | Labels unavailable |
| Mean / max underestimate as share of requested price | 9.95% / 28.55% (4) | 56.44% / 61.04% (4), unchanged | Labels unavailable |
| Affordability status / method matches | 20/25 / 22/25 | 64/76 / 64/76 → 67/76 / 67/76 | Labels unavailable |
| All six fields match | 4/25 | 59/76 → 63/76 | Labels unavailable |
| Earliest-date match, including both blank | 15/25 | 64/76 → 67/76 | Labels unavailable |
| Date MAE / signed error when both dates exist | 16.35 / −12.71 days (17 pairs) | 0.56 / +0.56 days (36 pairs), unchanged | Labels unavailable |
| Emitted schedules | 17/25 | 40/80 → 37/80 | 187/250 |
| Reserve breaches under production forecast | 0/17 | 0/40 → 0/37 | 0/187 |
| Reserve breaches under independent cash flows | Unavailable | 7/40 (17.50%) → 4/37 (10.81%) | Unavailable |
| Late schedules / protected cuts | 0/17 / 0/17 | 0/40 / 0/40 → 0/37 / 0/37 | 0/187 / 0/187 |
| Missing inputs detected / confident decisions on missing inputs | No labeled incomplete cases | 4/4 / 0/4, unchanged | No ground truth |

Absolute money metrics are calculated by home currency. Public MAE and signed bias remained unchanged: EUR 156.79 / +85.64 (8 rows), IDR 788,959.62 / +182,393.54 (5), INR 7,245.66 / +7,245.66 (7), USD 31.05 / +31.05 (1), and ZAR 1,240.24 / +281.59 (4). Independent INR MAE and bias changed from INR 1,198.65 / +483.94 to INR 845.71 / +131.00 across 68 cases. The mean / max INR overestimate changed from INR 5,200.73 / 8,000 (11) to INR 4,151.00 / 7,784 (8). The four INR underestimates averaged INR 6,075 and peaked at INR 7,050 in both runs. All four EUR and four USD development cases had zero amount error. Full conditional raw public magnitudes and exact denominators are in the metrics file. [Metric definitions](../phase4a/BASELINE_REPORT.md#metric-definitions) · [Before metrics](before/results.json) · [After metrics](after/results.json)

### Remaining findings

The four remaining independent reserve breaches are all `D02-01`–`D02-04`. Their shortfalls are INR 6,230, 6,748, 7,266 and 7,784. Those grocery forecasts omit an allowance because recent observations do not meet the current coverage threshold. These are differences against realized synthetic futures. `D10` still exposes unrelated same-date debits being merged, and `D13` still exposes unmatched treatment of paired internal transfers. These ledger issues are distinct from the four corrected income cases. Public amount accuracy remains at its Phase 4B level, with 17 overestimates and no independent public ledgers to reconcile them against.

## Verification

- Four D08 tests in [the Phase 4A module](../../tests/test_phase4a_evaluation.py) passed with their original assertions and were promoted from expected failures. The three expected failures retained are grocery realization, retention of the separate water debit and the linked internal transfer.
- [Fifteen new income regressions](../../tests/test_phase4c_income.py) cover the notice boundary, UTC offsets, missing dates, notice scope, same-source conflict chronology, known upcoming bills and salary, unavailable settled credits, pending credits, one-time invoices and payroll confirmations, explicit duplicates, equal distinct credits, linked salary amendments, linked termination and resumption. Focused runs reproduced the relevant defects before the corrections.
- Python core ran 196 tests with 193 passes and three expected failures. The Python HTTP service passed 32 tests. All six original structured starter cases matched their expected outputs.
- The frontend passed 17 tests and all three Playwright scenarios. Its production build reported the existing Vite chunk-size warning. The real Java-to-Python smoke test passed on a disposable loopback service, with the planner off. The separate PostgreSQL-gated migration-count assertion was outside this phase.
- The frozen holdout file matches its Phase 4A checksum. The engine was only run on public, bulk and development inputs. [Frozen manifest](../phase4a/data/manifest.json)

To reproduce from `code/`, run `python -B -m evaluation.phase4a.run --output-dir evaluation/phase4c/reproduction` into a new directory. Run `python -B -m evaluation.phase4c.trace evaluation/phase4c/reproduction/evidence_trace.json` for the D08/D09 ledgers. Restore the appropriate engine snapshot in a separate working copy when reproducing an intermediate stage. Each stage includes the actual source hashes and patch against the recorded Git HEAD.

## Proposed Phase 4D

Start with protected groceries and transport under limited recent history. Use the D02 development cases to compare the existing weekly reserve with conservative estimation or an explicit insufficient-coverage outcome. Verify that allowance calculations account for known scheduled debits without reserving the same spend twice. Measure independent reserve shortfall, signed amount bias, underestimates and retained safe schedules together. Hold the corrected income inputs fixed so the effect of the expense policy can be isolated. Keep distinct-utility deduplication and paired internal-transfer handling in separate regression-led changes. Reserve the frozen holdout for final verification.
