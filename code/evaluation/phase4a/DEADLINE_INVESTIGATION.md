# Deadline investigation

The CSV contract requires every recommended schedule to finish on or before `desired_completion_date`. The working-tree engine treats this as a hard filter for partial payments and as a ranking preference for waits and installments. This produces three late waits in the 250-row bulk run. Each maintains the reserve under the engine's forecast, so these are recommendation eligibility errors even with unchanged financial inputs.

## How to read the output fields

| Field | Role |
| --- | --- |
| `request_date` | First day of the forecast and date for payment today. The safety window includes day 90. |
| `desired_completion_date` | Latest permitted date of the final recommended payment. A final payment exactly on that date qualifies. |
| `amount_safe_to_pay` | Capacity on the request date, bounded by zero and the purchase price, before optional spending changes. |
| `earliest_date_for_full_payment` | First safe date for paying the whole price as a single payment under the base forecast. It can fall after the deadline and still communicate projected capacity. It is empty when no such date is safe within the horizon. |
| `affordability_status` | `affordable_now` requires a safe full payment on the request date and willingness to pay in full. `affordable_with_plan` covers an eligible partial, installment or spending-change plan. `affordable_later` accompanies an eligible safe wait. The strict CSV reference reports `not_affordable` when no safe eligible plan can complete the request. |
| `recommended_payment_method` and `payment_plan` | A recommendation must use a willing payment method and list all dated payments. A wait requires willingness to pay in full and completes on the safe later date. When no eligible safe option remains, use `not_recommended` and `none`. |

The problem statement describes the deadline as a safety requirement in the introduction and as a must in the 90-day safety section. Its ranking rule comes after eligibility. The safe amount and capacity date measure the base forecast independently of payment preferences and optional spending changes. The original wording for `affordable_later` describes capacity, so the strict reference also applies the allowed status/method combinations to express the result. `not_affordable` with `not_recommended` and an advisory capacity date follows the CSV validator's existing support for a capacity date alongside no eligible recommendation. This is the reference interpretation of the published contract. Hidden expected rows remain unavailable. [Problem statement introduction](../../../problem_statement.md#L25) · [Field and method definitions](../../../problem_statement.md#L99) · [90-day safety and plan ranking](../../../problem_statement.md#L176) · [CSV status validation](../../decision_core.py#L162)

AGENTS.md states the base capacity fields and the strict two-payment structure for partial payments, and gives completion by the deadline priority when choosing plans. The repository README confirms the capacity date meaning, chronological schedule format, and explicit partial deadline. The problem statement's hard requirement determines eligibility for all recommended schedules. The deadline and the 90-day horizon both apply. [Project contract](../../../AGENTS.md#L199) · [README output rules](../../../problem_statement.md#L80)

## Bulk rows

All three outputs used `affordable_later` and `wait`. The amounts and dates below replay using the same captured forecast used by production. The strict result for each keeps the safe amount and earliest date, emits `not_affordable`, `not_recommended`, `payment_plan=none` and `spending_changes_needed=none`, and can explain the later capacity as an advisory date.

| Request | Price | Request date | Deadline | Base safe today | Earliest safe full payment | Actual plan | Days late |
| --- | ---: | --- | --- | ---: | --- | --- | ---: |
| `request_77` | INR 60,700.00 | 2025-11-05 | 2025-11-14 | INR 57,147.08 | 2025-11-15 | `2025-11-15:60700` | 1 |
| `request_108` | ZAR 55,308.00 | 2026-07-07 | 2026-07-26 | ZAR 4,690.55 | 2026-09-15 | `2026-09-15:55308` | 51 |
| `request_176` | EUR 1,239.70 | 2025-02-03 | 2025-02-27 | EUR 381.62 | 2025-04-15 | `2025-04-15:1239.7` | 47 |

- `request_77` accepts full payment only. Offer 214 is an immediate full payment and exceeds safe capacity. The request disallows partial payments. The 15- and 6-payment installment offers 215 and 216 are outside the user preference. The late wait is the sole reserve-safe candidate emitted by production and misses the deadline by one day.
- `request_108` accepts full and partial payments at the profile level. The request itself disallows partial payment. The immediate full-payment offer 304 exceeds safe capacity and the profile excludes the 18- and 24-payment installment offers 305 and 306. The only emitted candidate is a wait 51 days after the deadline.
- `request_176` accepts full payments, partial payments and installments with a maximum installment duration of 12 months. The request disallows partial payment and the immediate offer 500 exceeds safe capacity. Installment offers 501 and 502 span 420 and 644 days respectively, exceeding both the user's 12-month limit and the 90-day safety window. The only emitted candidate is a wait 47 days after the deadline.

Each row has zero safe eligible strategies before or on the deadline under the captured inputs. The reserve finding answers whether the emitted schedule can run against that forecast. The deadline finding answers whether it can satisfy the request. [Bulk predictions](baseline/bulk_predictions.csv) · [Bulk validation](baseline/bulk_assessment.jsonl) · [Seller schedules](../../../dataset/request_payment_options.csv)

## Current implementation

1. `calculate_decision` computes the base safe amount and the earliest safe date from the full forecast. Deadline eligibility can change independently of these values. [Shared decision calculation](../../decision_core.py#L328)
2. `generate_candidate_plans` includes a reserve-safe wait even if its date is late. Installment generation attaches whether the last installment meets the deadline. Partial payment already checks that the second leg is on or before the deadline. `choose_best_plan` can select a late candidate if it is the only candidate available. [Candidate generation and selection](../../plans.py#L308) · [Ranking key](../../plans.py#L119)
3. `validate_row` rejects a late partial payment and a row extending beyond the forecast horizon. It accepts waits and installment schedules within the horizon even when their final payment is after the requested date. [CSV deadline checks](../../decision_core.py#L226)
4. The structured website adapter has a separate full-payment response contract. It exposes `completes_by_deadline` and a warning on a later opportunity. Java currently requires a date and one payment for `affordable_later`, and an empty capacity date for `not_affordable`. Phase 4A leaves this behavior in place. Phase 4B must apply the strict CSV policy without changing the website response. [Structured adapter](../../structured_adapter.py#L294) · [Java response validator](../../../product/backend/src/main/java/com/buyorwait/engine/EngineResponseValidator.java#L112)

## Regression coverage

| Behavior | Cases | Current result |
| --- | --- | --- |
| Wait finishes before / on the deadline | `D04-01`, `D04-02` | Pass |
| Wait finishes after the deadline, with unchanged base amount and capacity date | `D04-03`, `D04-04` | Both emit a late wait. The test covers `D04-03` as an expected failure. |
| Partial payment finishes before / on the deadline | `D17-01`, `D17-02` | Pass |
| Partial payment would finish late / request disallows it | `D17-03`, `D17-04` | Correctly rejects partial payment |
| Supplied installment finishes before / on the deadline | `D18-01`, `D18-02` | Pass |
| Supplied installment finishes after the deadline | `D18-03` | Emits the late installment. Expected failure. |
| Installment term exceeds the user limit | `D18-04` | Correctly rejects the option |

The independent reference test changes only the deadline to show that recommendation eligibility changes while the capacity fields remain identical. The production tests exercise the unchanged CSV entry point. [Deadline tests](../../tests/test_phase4a_evaluation.py#L105) · [Development run](baseline/development_predictions.jsonl)
