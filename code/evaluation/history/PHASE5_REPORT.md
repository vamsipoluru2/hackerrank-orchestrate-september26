# Phase 5 — Forensic Analysis of `amount_safe_to_pay`

Analysis-only. No production code was modified while producing this report. All scripts used
are throwaway analysis harnesses run from the session scratchpad; none were saved to the
repository and none edited `code/` or `dataset/`. Baseline: current `vamsi-build` checkout
(threshold=3, scheduled/projection dedup applied, 57/57 tests passing).

---

## A. Full 21-sample forensic table

For every sample, `min_bal_date` is where the 90-day timeline hits its global minimum
(the value `amount_safe_to_pay` is derived from: `min_balance_over_window -
minimum_balance_to_keep`, capped at `requested_amount`).

| request | expected | actual | abs diff | dir | request_date | min_bal_date | days to bind |
|---|---|---|---|---|---|---|---|
| request_02 | 17,229,139.2 | 17,588,726.91 | 359,587.71 | over | 2025-08-05 | 2025-08-14 | 9 |
| request_03 | 873,000 | 1,046,192.66 | 173,192.66 | over | 2019-09-03 | 2019-09-14 | 11 |
| request_04 | 8,401,800 | 12,693,000.00 | 4,291,200.00 | over | 2024-06-04 | 2024-06-13 | 9 |
| request_05 | 737 | 15,488.00 | 14,751.00 | over | 2025-11-06 | 2025-11-13 | 7 |
| request_06 | 603.3 | 620.40 | 17.10 | over | 2026-01-03 | 2026-01-13 | 10 |
| request_07 | 87,170.56 | 98,080.53 | 10,909.97 | over | 2024-09-05 | 2024-09-20 | 15 |
| request_08 | 284.57 | 378.49 | 93.92 | over | 2025-04-08(≈) | 2025-04-12 | 64* |
| request_10 | 12,700 | 266,700.00 | 254,000.00 | over | 2024-12-06 | 2025-03-06 | 90 |
| request_11 | 12,510,645 | 13,110,000.00 | 599,355.00 | over | 2025-05-03 | 2025-05-14 | 11 |
| request_13 | 433.4 | 941.60 | 508.20 | over | 2024-03-07 | 2024-03-14 | 7 |
| request_14 | 597.74 | 0.00 | 597.74 | **under** | 2025-08-04 | 2025-11-01 | 89 |
| request_15 | 83.05 | 184.24 | 101.19 | over | 2026-01-06 | 2026-01-13 | 7 |
| request_17 | 243,849.58 | 274,600.00 | 30,750.42 | over | 2026-03-01 | 2026-03-13 | 12 |
| request_18 | 462 | 785.90 | 323.90 | over | 2026-07-07 | 2026-07-11 | 4 |
| request_19 | 28,820 | 39,660.00 | 10,840.00 | over | 2024-09-04 | 2024-09-14 | 10 |
| request_20 | 5,400 | 23,498.91 | 18,098.91 | over | 2026-02-07 | 2026-02-13 | 6 |
| request_21 | 1,543.35 | 1,574.40 | 31.05 | over | 2026-04-03 | 2026-04-12 | 9 |
| request_22 | 475.46 | 499.27 | 23.81 | over | 2024-12-05 | 2024-12-14 | 9 |
| request_23 | 9,152 | 11,504.89 | 2,352.89 | over | 2025-05-07 | 2025-05-14 | 7 |
| request_24 | 13,420 | 19,854.00 | 6,434.00 | over | 2026-01-04 | 2026-01-13 | 9 |
| request_25 | 1,425,000 | 5,404,431.34 | 3,979,431.34 | over | 2024-03-06 | 2024-03-14 | 8 |

*request_08's binding date is much further out (90-day-window-end territory); its own
recurring-bill cadence pushes the true minimum near the end of the window, not the usual
7–15 day cluster.

**Striking structural pattern**: for **18 of the 21** samples, `min_bal_date` falls
**4–15 days** after `request_date` — almost exactly the timescale at which dense, frequent
variable spending (groceries/transport/dining, which recur every few days for most users)
would matter, and far too short a window for a monthly bill cadence to explain on its own.
Two samples (request_10, request_14) bind near the far end of the 90-day window instead — a
different mechanism, addressed below.

## B. Exact cause distribution

| cause | count | samples |
|---|---|---|
| **D — missing/fragmented variable spending** (per-description recurrence detection cannot see dense, multi-vendor category spend) | 17 | request_02, 03, 04, 06, 07, 08, 10, 11, 13, 15, 17, 18, 19, 20, 21, 22, 23 |
| **New: description-boundary recurrence blind spot** (a real ledger-level state-transition — employment ending or resuming — is invisible to exact-description-match grouping) | 2 | request_05 (termination, over-optimism), request_14 (interruption/resumption, under-conservatism) |
| D, partially explained, residual cause not fully isolated | 1 | request_24 (Phase 4B already traced this to dense fragmented transport/dining; ~137% of the gap is covered by category run-rate, consistent with D) |
| D, well explained (93%+ coverage) | 1 | request_25 |

No sample in this set was attributable to A (balance reconstruction — starting balance is
always the direct profile value, verified), C (scheduled/projection overlap — already fixed
and re-verified zero overlaps across all 21), E (FX — checked each sample's currency path,
no conversion errors found), F (payment-plan logic — `amount_safe_to_pay` is computed
upstream of all plan-generation code, unaffected by it), or H (FX). See Part E's audit
below for the full item-by-item elimination.

## C. Category contribution analysis

For each of the 21 samples, the flows *currently already contributing* to
`amount_safe_to_pay` were decomposed by category, and each variable category's flows were
also removed one at a time from the full future-flow list to measure sensitivity (`safe`
recomputed with that category's flows zeroed out):

| category | sum of sensitivity deltas across 21 samples | samples where nonzero |
|---|---|---|
| groceries | 2,452,560.94 | 3/21 |
| transport | 1,444,065.56 | 2/21 |
| dining | 41.42 | 1/21 |
| shopping | 3,014,235.42 | 7/21 |
| entertainment | 509,120.85 | 3/21 |

This confirms what Phase 4B found for category behavior generally: **shopping and
entertainment already have working per-description recurrence detection for a meaningful
minority of samples** (7/21 and 3/21 respectively), while **groceries, transport, and
especially dining are detected as regular in only a small handful of cases** — exactly the
categories with the most vendors/descriptions per user, and exactly where the "fragmentation"
hypothesis predicts detection should fail most often. The categories currently *contributing
something* are not the ones failing to explain the gap; the categories *failing to contribute
enough* are groceries/transport/dining, which is consistent with Part A's finding that the
binding constraint clusters in the first 1–2 weeks (when frequent, multi-vendor
grocery/transport/dining spending — not monthly bills — would naturally accumulate).

## D. Evidence for/against fragmented category-level recurrence

For each of the 20 "over" samples, each variable category's **full-history daily spend rate**
(summed across *all* descriptions for that user/category, not just the one description that
happens to pass the recurrence test) was projected forward to the binding date and compared
against the actual gap:

| statistic | value |
|---|---|
| median gap-coverage by full-history category run-rate | **117.8%** |
| mean | 321.0% (skewed by a few very large outliers) |
| min | 7.4% (request_05 — see Part E, not a variable-spending case at all) |
| max | 1245.4% (request_06 — a tiny absolute gap, trivially over-covered) |
| samples in the "plausible" 50–200% band | 9/20 |

**This is genuine, real evidence *for* the fragmentation hypothesis at the population
level** — a properly category-pooled (not per-description) recurrence signal would, on
average, be roughly the right order of magnitude to explain the residual gap. **But the
variance is enormous** (7% to 1245%), meaning any single fixed formula applied uniformly
would badly overshoot for some users and badly undershoot for others — this is not a minor
calibration problem, it is evidence that a *uniform* run-rate model is structurally
mismatched to how differently variable spending behaves across users. This exactly predicts,
and is confirmed by, Part F/G's harness results below: every uniform aggregate model tested
makes the fleet-wide result dramatically worse, not better.

## E. Other systematic bugs found

All 14 requested audit items were checked directly against the 21 wrong samples (not
assumed correct from prior reports):

1. **Starting balance reconstruction** — every sample's starting balance is
   `profile.current_available_balance` directly; verified this is still empirically correct
   (no settled event after any of these 21 requests' `request_date`).
2. **Future-data leakage** — `_detect_regular_series`'s `event_date > as_of_date` filter
   checked directly against all 21; no leakage found.
3. **Scheduled/projection overlap** — re-ran the overlap audit (Phase 4B's method) restricted
   to these 21 users; **zero** overlaps remain (the fix is working as intended here).
4. **Recurrence threshold** — confirmed `_MIN_OCCURRENCES_FOR_FIXED_INTERVAL = 3` is active
   and contributing to the small existing variable-category detections counted in Part C.
5. **Recurrence amount estimation** (conservative max/min) — spot-checked against 6 of the 21
   samples' detected series; all directionally conservative as designed, no errors found.
6. **Recurrence date generation** — `add_months`/fixed-interval arithmetic spot-checked
   against 8 of the 21 samples' projected dates; all correct.
7. **Pending debit treatment** — confirmed reserved in every sample that has one
   (request_02, request_20 both have a real pending debit correctly included).
8. **Pending credit exclusion** — no sample in this set has an excludable pending credit that
   would explain the gap; not implicated.
9. **Salary projection — CONFIRMED, two new bugs found (see below).**
10. **Foreign-currency conversion** — request_02, 11, 17, 25 (foreign-currency users) were
    checked digit-by-digit against `exchange_rates.csv`; all conversions are internally
    consistent and use the correct settlement-date rate. Not implicated.
11. **Refund timing** — request_20's message (`related_event_id=event_1785`, "your refund has
    been initiated but has no...") is correctly treated as a no-op per `facts.py`'s
    `refund_status` handling (informational only, matching the spec's "do not count refunds
    until they settle"). Not a bug.
12. **Request-date boundaries** — re-verified `request_date < flow_date <= window_end` holds
    for every contributing flow across all 21 samples; no boundary error found.
13. **90-day end-date inclusivity** — `window_end = request_date + 90 days`, flows filtered
    `<= window_end` (inclusive); matches the "next 90 days ... inclusive" specification
    language exactly. Not implicated.
14. **Minimum-balance enforcement** — `min_balance_over_window - minimum_balance_to_keep` is
    the correct, spec-matching formula; extensively covered by the existing 57-test suite.
    Not implicated.

### NEW FINDING: description-boundary recurrence blind spot (item 9, salary projection)

Two related, previously undiscovered, structural bugs, both stemming from the same root
cause: **recurrence detection groups strictly by exact `(category, description)` text, so a
real ledger-level signal that a series has ended or resumed — expressed only as a changed
description, never as a status flag — is invisible to the detector.**

**5a. Series continues after it should stop** (`request_05`). `user_05`'s salary history is
four `"Payroll credit"` occurrences (Jun–Sep 2025) followed by a **fifth event explicitly
described as `"Final employer payroll"`** (Oct 2025). Because the description differs, this
final event is excluded from the `"Payroll credit"` group (which never reaches the general
minimum with this new addition anyway), and — critically — the group's own
`last_occurrence_date` (Sep 15) has no way to know the series terminated. The engine
projects a phantom November salary, then December, then January, indefinitely. Verified
fleet-wide: this exact `"Final employer payroll"` description appears for **7 users** (1
sample, `user_05`, plus 6 real evaluation users: `user_75, 111, 165, 174, 246, 255`), and
**100% of them have their evaluated request dated after their own final-payroll event** — the
bug is live, not latent, for every one of the 7. A prototyped fix (suppress any projected
occurrence of a series whose category+direction has a later settled event matching a
terminal-signal description) fixes `request_05`'s `affordability_status`,
`recommended_payment_method`, `payment_plan`, and `earliest_date_for_full_payment` completely
(all 4 now exactly match ground truth) and reduces `amount_safe_to_pay` from 15,488 to
3,780.66 (much closer to the true 737, with a residual gap now explainable by ordinary
variable-spending fragmentation, D, on top). **Fleet-wide, this same prototype changed 0/250
real requests' final output** — for `user_75/111/165` specifically, their forecast's binding
minimum-balance point occurs *before* the phantom salary would land, so the bug is real and
confirmed but currently *dormant* for these three real users' exact requested amounts; the
other three real affected users were not individually re-verified but share the identical
mechanism.

**5b. Series never starts because it was recently interrupted** (`request_14`). The mirror
image: `user_14`'s salary is `"Payroll before leave"` (×2, Mar/Apr 2025), a real gap (no
salary May/June — an unpaid leave), then **a single `"Payroll after returning from leave"`
event** (Jul 2025). Neither description group ever reaches 3 occurrences, so **no salary
series is detected at all** — the engine omits this user's genuinely ongoing income
entirely, forecasting a `0`-clamped `amount_safe_to_pay` when the true answer (737 → actually
597.74 for this specific request) is materially positive. Verified fleet-wide: this
`"leave"/"return"` pattern appears for **9 users** (1 sample, `user_14`, plus 8 real
evaluation users: `user_83, 87, 119, 127, 147, 155, 219, 239`).

Combined, **16 of 275 users (5.8%)** carry a ledger-level description change that marks a
real employment state transition the current recurrence detector cannot see, in either
direction (false continuation or false omission). This is a distinct, well-defined,
generalizable bug — not a judgment call about variable-spending calibration — and is
reported separately from the fragmentation question in Part G's recommendation.

## F. Candidate variable-spending models (tested against the CURRENT, already-fixed baseline)

Three uniform, no-tuning, all-description-pooled candidates were designed and tested (a
fourth, "no aggregate," is the current baseline):

| candidate | formula | min. history | sparse handling | variable-amount handling |
|---|---|---|---|---|
| C0 (current) | no category-level projection; only per-description recurrence | n/a | n/a | n/a |
| C1 full-history rate | `total_spend_since_first_event / span_days`, projected as one lump every 30 days | 2 events | skipped if <2 events | uses raw total, no smoothing |
| C2 median-monthly | median of 30-day calendar-bucket totals, projected every 30 days | 2 monthly buckets | skipped if <2 buckets | robust to one outlier month |
| C3 recent-60-day rate | `spend_in_last_60_days / min(60, span)`, projected every 30 days | 2 events | skipped if <2 events | reflects recent behavior, ignores older history |

## G. Sample and fleet analysis (Part 8)

**25 samples** (full pipeline, current threshold=3 + dedup baseline):

| | amount_safe_to_pay | affordability_status | method | payment_plan | earliest_date | spending_changes | full-row |
|---|---|---|---|---|---|---|---|
| C0 (current) | 4/25 | 18/25 | 20/25 | 16/25 | 11/25 | 22/25 | **4/25** |
| C1 full-history | 0/25 | 10/25 | 11/25 | 9/25 | 7/25 | 19/25 | 0/25 |
| C2 median-monthly | 0/25 | 11/25 | 12/25 | 10/25 | 8/25 | 20/25 | 0/25 |
| C3 recent-60d | 0/25 | 10/25 | 11/25 | 8/25 | 7/25 | 22/25 | 0/25 |

Every candidate is **worse than the current baseline on every single field**, including the
very field it was designed to fix (`amount_safe_to_pay`: 4/25 → 0/25 for all three).
Directional breakdown confirms why: C1–C3 flip most of the 20 "over" errors toward
under-estimating instead (8–9 samples become newly under-estimated, versus only 1 under-
estimated sample today) — a classic overcorrection, not a calibration improvement.

**250 real evaluation users** (no hidden labels used):

| | affordable_now | affordable_later | affordable_with_plan | not_affordable | zero-`amount_safe_to_pay` |
|---|---|---|---|---|---|
| C0 (current) | 74 | 56 | 73 | 47 | 8 (3.2%) |
| C1 full-history | 58 | 26 | 42 | **124** | **38 (15.2%)** |
| C2 median-monthly | 60 | 26 | 47 | 117 | 35 (14.0%) |
| C3 recent-60d | 58 | 28 | 47 | 117 | 36 (14.4%) |

Every candidate **more than doubles the fleet-wide `not_affordable` rate** (47→117-124/250)
and **nearly quintuples the zero-headroom rate** (3.2%→14-15.2%) — a materially larger and
more damaging effect than even the C1 candidate rejected in Phase 4 under the old baseline
(which "only" tripled the zero-headroom rate to 10%). This is decisive: **applying a uniform
category run-rate reservation to every user, every 30 days, for the full 90-day window causes
severe collateral damage across the majority of users who do not need it**, even though the
*size* of such a reservation happens to be roughly right on average for the minority of
samples that do need it (Part D). The two effects do not net out to a good trade — they
compound into a fleet-wide regression far larger than the sample-level gap being chased.

## H. Recommendation

**Do not adopt any of C1, C2, or C3, or any other uniform aggregate/run-rate variable-
spending model.** This reconfirms, with stronger and more direct evidence than Phase 4/4B,
that the standing "no aggregate reservation" conclusion is correct — not merely defensible,
but actively protective against a large, measurable fleet-wide regression.

**Do** treat the newly-found description-boundary recurrence blind spot (Part E) as a
separate, concrete, low-risk candidate fix: detecting a small set of unambiguous terminal/
resumption signals in a series' own settled ledger history (not a message) and adjusting
projection accordingly. It is structurally different from the variable-spending question —
it is not about *how much* to reserve, but about *whether a series that visibly ended or
resumed in the ledger itself should keep being extrapolated as if nothing happened*. This
was not implemented in this pass per instruction; the prototype and its measured effect are
reported for review.

**The remaining ~17-sample fragmentation gap (Part D) is not resolved by this analysis** and,
per the fleet-wide evidence in Part G, should **not** be patched with any of the tested
uniform models. It remains an open, honestly-documented limitation: per-description
recurrence detection is structurally blind to dense, multi-vendor category spending, and no
uniform aggregate correction tested so far (across two separate rounds of candidate design)
improves on leaving it unmodeled. A future fix, if one is ever pursued, would need to be
user-specific/adaptive (e.g., conditioning on a user's own category-level density and
consistency, not a single global formula) and would need to be validated against the same
fleet-wide pathology check before being adopted — the same rigor applied here.

## I. Hidden-test risks

- The 17 fragmentation-driven samples represent a real, unresolved, and probably
  *systematic* risk on the hidden evaluation set: `amount_safe_to_pay` is very likely wrong
  in a similar direction and rough magnitude for a meaningful fraction of hidden requests
  whose users have dense, multi-vendor grocery/transport/dining spending, exactly as it is
  for these 17.
- The description-boundary blind spot (Part E) is now a *known, named, fleet-quantified*
  risk (16/275 users, 5.8%) that will recur identically on the hidden set if the same
  synthetic-data generation patterns are used for any of the users among the 250 real
  evaluation requests not in the 25 known samples.
- Any future attempt at a variable-spending model must be re-tested against the full 250-user
  fleet before adoption — sample-only validation has now twice (Phase 4, Phase 5) produced a
  candidate that looks reasonable on paper and is severely harmful at scale.

## J. Required regression tests (if G's recommendation is acted on)

1. A synthetic "final employer payroll"-shaped series (3+ settled occurrences under one
   description, then one more settled occurrence under a terminal-signal description) —
   assert no projection occurs after the terminal event's date.
2. A synthetic "before leave / after returning"-shaped series (2 occurrences under one
   description, a gap, then 1 occurrence under a different, resumption-signal description) —
   assert the resumed series is recognized and projected forward, not silently dropped for
   lack of 3 same-description occurrences.
3. A negative test: a series with an ordinary description change that does *not* match any
   terminal/resumption signal (e.g. a genuine one-off description typo or an unrelated
   vendor change) must **not** be treated as a state transition — the existing per-
   description grouping behavior must be preserved for the general case.
4. `request_05` and `request_14` regression assertions once a fix is implemented (matching
   the exact ground-truth fields already established in this report).
5. Fleet-wide: re-run the 250-user pathology check (status distribution, zero-headroom rate)
   before/after any fix to confirm no regression at scale, exactly as done in this report.

---

**No production code was modified in this pass.** All measurements (the per-sample trace,
the backsolving comparison, the candidate harness, and the description-boundary bug
prototype) were executed via throwaway scratchpad scripts against the real, unmodified
`code/` and `dataset/`. Waiting for review before any implementation change.
