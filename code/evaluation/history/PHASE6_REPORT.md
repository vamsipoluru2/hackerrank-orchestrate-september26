# Phase 6 — Forensic report: variable/gig/commission income recurrence over-projection

**Status: analysis only. No production file was modified. B1/B2 (commit `4ccc64c`) behavior is unchanged and was exercised as-is by every harness run below.**

## 0. Scope and method

This report investigates one specific hypothesis raised after reviewing commit
`4ccc64c` read-only: that the existing fixed-interval / monthly-day-of-month
recurrence detector (`events._detect_regular_series`), designed and validated
against stable bills and salaries, can also fire on **gig-platform,
freelance/contract, and sales-commission** income, and that projecting this
income forward contributes to the still-unresolved `amount_safe_to_pay`
optimistic bias documented in Phase 5.

Method:
1. Enumerated every `(user, description)` group under `category == "salary"`
   (the only category any credit-direction event uses in this dataset — see
   §1) with 3+ settled occurrences, and ran the *actual*
   `events._detect_regular_series` against each user's full history to see
   which ones the current rule already promotes to a projected series.
2. For every one of those, pulled the raw event history (dates, amounts,
   currency) directly from `financial_events.csv`.
3. Built a read-only harness (`gig_removal_harness.py`, never imported by
   production code) that calls the *unmodified* production pipeline
   (`build_user_financials` → `project_recurring_cashflows` →
   `apply_facts_to_flows` → `deduplicate_recurring_projections` →
   `build_timeline` → `amount_safe_to_pay`/`earliest_date_for_full_payment`)
   twice per affected request: once as-is, once with the candidate
   gig/commission series filtered out of `financials.regular_series` before
   projection. The delta between the two runs is the *exact* contribution of
   that series to the published `amount_safe_to_pay`, not an estimate.
4. Ran this against both `sample_requests.csv` (25, with ground truth) and
   `requests.csv` (250, the real evaluation set, no hidden labels).

## 1. The dataset has no separate "gig income" category

Every credit-direction event in `financial_events.csv`, regardless of
character, is filed under `category == "salary"` — there are only 34 distinct
credit-direction *descriptions*, and category alone cannot distinguish a
stable paycheck from a freelance milestone payment. This matters for what a
narrower rule is allowed to look at: **the only structural fields available
are description-group identity (already used for grouping), event dates,
event amounts, and status** — exactly the same building blocks
`_detect_regular_series` already uses for every other category.

## 2. Which descriptions currently pass the recurrence detector

Running the current rule (3+ occurrences, plus either exact-day-of-month or
gap-regularity within 35%) against the full dataset finds **232
credit-direction regular series fleet-wide**. Of these, **18** carry a
description that reads as gig/freelance/commission income:

| user | description | n | cadence | typical_amount (conservative min) | amount spread (max−min)/min |
|---|---|---|---|---|---|
| user_10 | Driver platform payout | 4 | fixed_interval (16d) | 47,802.51 INR | 27.4% |
| user_11 | Performance commission | 3 | monthly_day_of_month | 8,908,379.93 IDR | 87.6% |
| user_26 | Website project payment | 3 | fixed_interval (61d) | 9,250,911.66 IDR | 91.3% |
| user_30 | Consulting invoice payment | 3 | fixed_interval (45d) | 513.88 USD | 44.3% |
| user_59 | Driver platform payout | 3 | fixed_interval (64d) | 36,019.49 INR | 83.0% |
| user_62 | Website project payment | 3 | monthly_day_of_month | 703.09 USD | 82.9% |
| user_66 | Consulting invoice payment | 4 | monthly_day_of_month | 38,872.32 INR | 74.9% |
| user_90 | Independent work payment | 3 | monthly_day_of_month | 4,701.54 ZAR | 25.3% |
| user_92 | Monthly sales commission | 3 | monthly_day_of_month | 10,916.19 ZAR | 151.3% |
| user_104 | Account commission payment | 3 | monthly_day_of_month | 7,634.57 ZAR | 162.8% |
| user_122 | Consulting invoice payment | 3 | monthly_day_of_month | 4,926,194.02 IDR | 70.4% |
| user_159 | Driver platform payout | 5 | fixed_interval (28d) | 2,640.53 ZAR | 44.7% |
| user_164 | Account commission payment | 3 | monthly_day_of_month | 10,979,499.55 IDR | 132.4% |
| user_192 | Performance commission | 4 | monthly_day_of_month | 393.53 USD | 74.3% |
| user_199 | Task marketplace payout | 3 | fixed_interval (7d) | 8,997,763.70 IDR | 32.0% |
| user_201 | Peak-season wages | 3 | monthly_day_of_month | 16,257,294.38 IDR | 10.0% |
| user_206 | Freelance milestone payment | 3 | fixed_interval (46d) | 436.62 EUR | 97.6% |
| user_215 | Delivery platform payout | 3 | fixed_interval (38d) | 3,917.87 ZAR | 28.6% |

Every one of these passes the date-regularity test cleanly (that part of the
rule is not the problem — a driver payout every ~16 days, or a consulting
invoice on the 8th of every month, is genuinely date-regular in this
dataset). What is structurally different from a real salary is **amount
stability**: for comparison, of the 232 total detected series, **181 (78%)
have exactly 0% amount spread**, and only 6 non-gig series exceed 15% spread
(discussed in §4). The 18 gig-like series above sit almost entirely in the
25%–163% range — a magnitude of month-to-month variance that a genuine
employer paycheck in this dataset never shows.

**Root cause, precisely stated:** `_detect_regular_series`'s regularity test
(`_is_regular`, `events.py:297`) checks only the *date* gaps between
occurrences. There is no analogous check on the *amount* sequence for a
credit-direction series. A debit-direction series is protected from
overstating cost by `_conservative_typical_amount`'s "use the historical
maximum" rule; a credit-direction series is "protected" by "use the
historical minimum" — but minimum-of-3 is still a confident claim that the
income *recurs at all*, which is exactly what is not established for
project-based, commission, or gig-platform income only 3–5 months into a
visible history.

## 3. Exact contribution to `amount_safe_to_pay` (removal-sensitivity test)

For every one of the 18 series above, and the one 25-sample request that
carries one (`request_10`), the actual pipeline was run with and without that
series projected. Results, all 19 requests:

| request | user | flagged series | `amount_safe_to_pay` (baseline) | `amount_safe_to_pay` (series removed) | delta |
|---|---|---|---|---|---|
| request_10 (sample) | user_10 | Driver platform payout | 266,700.00 | 149,461.33 | **117,238.67** |
| request_159 | user_159 | Driver platform payout | 13,398.00 | 11,438.70 | **1,959.30** |
| request_26 | user_26 | Website project payment | 15,656,000.00 | 15,656,000.00 | 0.00 |
| request_30 | user_30 | Consulting invoice payment | 775.20 | 775.20 | 0.00 |
| request_59 | user_59 | Driver platform payout | 140,600.00 | 140,600.00 | 0.00 |
| request_62 | user_62 | Website project payment | 404.23 | 404.23 | 0.00 |
| request_66 | user_66 | Consulting invoice payment | 22,200.00 | 22,200.00 | 0.00 |
| request_90 | user_90 | Independent work payment | 2,560.00 | 2,560.00 | 0.00 |
| request_92 | user_92 | Monthly sales commission | 34,034.00 | 34,034.00 | 0.00 |
| request_104 | user_104 | Account commission payment | 17,204.00 | 17,204.00 | 0.00 |
| request_11 (sample) | user_11 | Performance commission | 13,110,000.00 | 13,110,000.00 | 0.00 |
| request_122 | user_122 | Consulting invoice payment | 20,558,000.00 | 20,558,000.00 | 0.00 |
| request_164 | user_164 | Account commission payment | 27,018,000.00 | 27,018,000.00 | 0.00 |
| request_192 | user_192 | Performance commission | 296.34 | 296.34 | 0.00 |
| request_199 | user_199 | Task marketplace payout | 23,674,000.00 | 23,674,000.00 | 0.00 |
| request_201 | user_201 | Peak-season wages | 23,818,416.41 | 23,818,416.41 | 0.00 |
| request_206 | user_206 | Freelance milestone payment | 1,404.70 | 1,404.70 | 0.00 |
| request_215 | user_215 | Delivery platform payout | 29,986.00 | 29,986.00 | 0.00 |

**16 of 18 fleet requests, and 1 of 2 sample requests, show a delta of
exactly $0.00.** In these cases the flagged series is real (it does get
projected), but the user's overall balance trajectory is dominated by other,
much larger cash flows or a much larger starting balance/min-balance gap, so
the specific gig/commission cashflow's presence or absence never changes
which checkpoint binds `amount_safe_to_pay`. This was confirmed, not assumed:
each is a same-input, code-identical A/B run through the real pipeline.

Only **two rows are actually affected**: `request_10` (sample, ground-truth
mismatch) and `request_159` (fleet, no ground truth available). `request_159`
is also structurally notable: without the gig series, its
`earliest_date_for_full_payment` moves from `2026-01-04` to **unreachable
within the 90-day window** — the flagged series is the entire reason this
request currently looks payable via `full_payment` at all.

## 4. `request_10` in depth — and why fixing gig income does not fix it

`request_10` (user_10, INR): ground truth `amount_safe_to_pay = 12,700`.
Current pipeline: `266,700` (exactly the full requested amount — the model
currently believes this purchase is trivially, immediately safe).

Raw history for the flagged series:

```
2024-10-18   60,517.87 INR
2024-11-04   60,877.41 INR
2024-11-18   47,802.51 INR   <- min, used as typical_amount (conservative)
2024-12-04   52,239.80 INR
```

Removing "Driver platform payout" entirely drops `amount_safe_to_pay` to
`149,461.33` — a real, correctly-directed **117,238.67** reduction — but this
is still **136,761.33 above ground truth**. Tracing the resulting timeline,
the binding (minimum) checkpoint is `2025-03-06`, the *last* day of the
90-day window, at `374,861.33` — i.e. even after removing every dollar of gig
income, this model's own accounting never shows the balance under strain
within the forecast horizon.

user_10 has no pending/scheduled events, no debt/investment/insurance
categories at all — only `groceries` (26 events), `transport` (25),
`dining` (13, **114,890.99 INR total, zero of it currently reserved**), plus
one detected `groceries` description and one `transport` description. This
is precisely the already-documented Phase 5 finding (`PHASE5_REPORT.md`):
essential variable-category spend fragmented across many descriptions is
under-reserved because only descriptions that individually pass the
3-occurrence regularity test are counted. **Gig income is a real,
measurable, ~46%-of-the-gap contributor for this one sample — not the
dominant cause, and not sufficient on its own to close the gap.** Attributing
the remainder to a new gig-income rule would not be dataset-grounded; it
belongs to the separate, already-investigated variable-spending gap that
Phase 5 explicitly declined to fix with a uniform model.

## 5. Comparing candidate narrower rules against the dataset

The instruction asks whether the dataset supports a narrower rule than the
current fixed-interval detector. Two purely structural (non-description-text)
candidate signals were tested against every borderline case actually present
in the data:

**Candidate A — amount-stability threshold** (reject a credit series if
`(max−min)/min` across its occurrences exceeds some cutoff, mirroring the
existing `_MAX_INTERVAL_RATIO_DEVIATION` gap check but applied to amount):

Rejected. The dataset contains a *deliberately designed* counter-example: 9
users (`user_08, 60, 114, 132, 150, 168, 177, 186, 195, 249`, plus `user_06`
with a different shape) show a genuine, single, sustained step-reduction in
an otherwise perfectly stable `Payroll credit` (4 identical payments, then
one lower one — a `salary_reduction`-style event, already handled correctly
today by the existing conservative-minimum rule) with **exactly 81.8%
spread** — numerically *inside* the gig/commission range (25.3%–162.8%).
`user_270`'s genuine second-household-income series shows 37.5% spread,
*lower* than `user_90`'s genuine freelance series at 25.3%. No single
threshold separates these groups without either re-breaking a
correctly-handled salary-reduction case or missing real gig income.

**Candidate B — concurrent-description-count threshold** (a series is
suspect if the user has 2+ *other* concurrent `salary`-category
credit descriptions, structurally proxying "more than one income label in
play," never a literal-text match):

Strong for the *bulk* of cases: all 11 salary-reduction users above have
`n_concurrent == 1` (cleanly excluded); all three real archetypes this
dataset actually contains —

- base salary + rotating commission label (`user_11, 76, 80, 92, 104, 164,
  176, 192`: `Base salary` / `Account commission payment` / `Monthly sales
  commission` / `Performance commission`),
- rotating gig-platform label (`user_10, 59, 159, 199, 215`: `Delivery
  platform payout` / `Driver platform payout` / `Task marketplace payout` /
  `Weekly app earnings`),
- rotating freelance/contract label (`user_26, 30, 62, 66, 90, 122, 206`:
  `Application/Client/Content/Design/Website project` and
  `Freelance/Consulting/Independent` payment labels)

— have `n_concurrent >= 3`, usually 4–7. But at the `n_concurrent == 3`
boundary the dataset also places two users (`user_13`, `user_270`) whose
extra descriptions are `Primary household salary` / `Second household
income` / `Next confirmed salary` — a **second real household earner**, not
gig income, that should keep projecting. A count-only rule at this boundary
cannot tell a rotating-commission user (`user_11`, also `n_concurrent == 3`)
from a two-earner household without also reading which descriptions are
present — which reintroduces the literal-text matching this project has
deliberately avoided everywhere else.

**Conclusion on both candidates:** the dataset gives strong evidence that
most of the 18 flagged series *are* structurally distinct from genuine
salary, but it does not provide a clean, purely-structural rule that
reproduces that classification at its own boundary cases without new
description-text matching. Per the instruction to reject changes that are
not dataset-grounded, **neither candidate is proposed for implementation.**

## 6. Recommendation

**Do not implement a gig/commission-specific recurrence rule at this time.**

1. The phenomenon is real and precisely characterized (§2), but its measured
   effect on the published output is negligible: 16 of 18 fleet detections
   change nothing (§3), and the one sample with ground truth where it does
   matter is still 54% unexplained by it after removal (§4) — the actual
   accuracy lever there is the separate, already-investigated
   variable-essential-spending gap.
2. Every structural rule the dataset actually supports either reintroduces
   the false positives the dominant-series/on-cadence checks in Phase
   5A/5A-hardening were built to eliminate, or requires literal
   description-text matching this project has consistently avoided (§5).
3. `request_159` is the one case where a change would visibly move a
   published field (`earliest_date_for_full_payment` becomes unreachable),
   but with zero fleet requests carrying ground truth for this pattern,
   there is no way to verify a proposed rule is net-correct rather than
   net-harmful — the same evidentiary bar Phase 5 already applied when
   rejecting its own variable-spending candidates.

If this is revisited later, the concurrent-description-count signal (§5,
Candidate B) is the more promising starting point, but it would need a
principled way to resolve the `n_concurrent == 3` boundary (commission vs.
second household earner) without literal description matching — no such
mechanism was found to be dataset-grounded in this pass.

B1/B2 (commit `4ccc64c`) were exercised unmodified throughout every harness
run in this report and are confirmed unaffected.
