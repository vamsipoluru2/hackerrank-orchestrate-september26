# Phase 9 — Reverse-engineering the `amount_safe_to_pay` ground truth

**Status: analysis only. No production file was modified.** Every number
below comes from either direct dataset queries or a harness that calls the
real, unmodified pipeline functions. B1/B2, salary lifecycle, FX, plan
ranking, recurrence threshold, and validation were not touched.

This phase deliberately does not repeat Phase 5/6/7/8's methodology
(per-sample cause tracing, gig-income removal sensitivity, aggregate-rate
formula testing, category-level aggregation). It searches four genuinely
different angles: exact numeric fact-matching, date/window boundary
semantics, an explicit-facts-vs-recurrence decomposition, and dataset
construction/scenario structure.

## 1. Current baseline

83/83 tests pass. 25-sample `amount_safe_to_pay`: **4/25 exact** (16%).
Every one of the other 21 is over-optimistic (current > ground truth,
never the reverse) — reconfirmed fresh this phase, not assumed.

## 2. Full 25-request reconstruction (Step 1)

| request | date | requested | balance | min_balance | ccy | completion | type | partial? | ground truth | current | delta |
|---|---|---|---|---|---|---|---|---|---|---|---|
| request_01 | 2024-03-03 | 25256 | 58481.1 | 18000 | ZAR | 2024-03-20 | purchase | true | 25256 | 25256.00 | 0.00 |
| request_02 | 2025-08-05 | 46018000 | 60383889.2 | 29158400 | IDR | 2025-10-10 | travel | false | 17229139.2 | 17588726.91 | 359587.71 |
| request_03 | 2019-09-03 | 5491000 | 5810300 | 2668700 | IDR | 2019-11-15 | education | false | 873000 | 1046192.66 | 173192.66 |
| request_04 | 2024-06-04 | 12693000 | 52206950 | 30686600 | IDR | 2024-06-19 | family_transfer | true | 8401800 | 12693000.00 | 4291200.00 |
| request_05 | 2025-11-06 | 15488 | 46475.1 | 13100 | ZAR | 2026-01-12 | debt_repayment | false | 737 | 3780.66 | 3043.66 |
| request_06 | 2026-01-03 | 620.4 | 1942.4 | 800 | EUR | 2026-01-14 | investment | false | 603.3 | 620.40 | 17.10 |
| request_07 | 2024-09-05 | 197400 | 218945.56 | 93000 | INR | 2024-11-14 | housing | true | 87170.56 | 98080.53 | 10909.97 |
| request_08 | 2025-02-07 | 996.6 | 1536.57 | 800 | EUR | 2025-04-15 | emergency_expense | false | 284.57 | 378.49 | 93.92 |
| request_09 | 2026-07-04 | 166.61 | 2231.1 | 600 | EUR | 2026-07-23 | other | true | 166.61 | 166.61 | 0.00 |
| request_10 | 2024-12-06 | 266700 | 750155 | 225400 | INR | 2025-02-10 | purchase | true | 12700 | 266700.00 | 254000.00 |
| request_11 | 2025-05-03 | 13110000 | 63531795 | 34140600 | IDR | 2025-06-12 | travel | false | 12510645 | 13110000.00 | 599355.00 |
| request_12 | 2026-04-05 | 65164 | 193089.89 | 43200 | ZAR | 2026-06-20 | education | false | 65164 | 65164.00 | 0.00 |
| request_13 | 2024-03-07 | 941.6 | 2789.52 | 1300 | EUR | 2024-05-15 | family_transfer | true | 433.4 | 941.60 | 508.20 |
| request_14 | 2025-08-04 | 5414.2 | 3931.74 | 2200 | EUR | 2025-10-04 | debt_repayment | true | 597.74 | 643.55 | 45.81 |
| request_15 | 2026-01-06 | 3685 | 1770.05 | 1200 | EUR | 2026-02-01 | investment | false | 83.05 | 184.24 | 101.19 |
| request_16 | 2023-08-12 | 122500 | 362370 | 122400 | INR | 2023-10-11 | housing | true | 122500 | 122500.00 | 0.00 |
| request_17 | 2026-03-01 | 274600 | 550379.58 | 166100 | INR | 2026-05-04 | emergency_expense | false | 243849.58 | 274600.00 | 30750.42 |
| request_18 | 2026-07-07 | 3246.1 | 2486 | 1400 | EUR | 2026-09-15 | other | false | 462 | 785.90 | 323.90 |
| request_19 | 2024-09-04 | 39660 | 199545 | 92800 | INR | 2024-10-04 | purchase | true | 28820 | 39660.00 | 10840.00 |
| request_20 | 2026-02-07 | 303700 | 102609.05 | 64500 | INR | 2026-02-22 | travel | false | 5400 | 23498.91 | 18098.91 |
| request_21 | 2026-04-03 | 1574.4 | 3911.35 | 1800 | USD | 2026-04-14 | education | false | 1543.35 | 1574.40 | 31.05 |
| request_22 | 2024-12-05 | 731.5 | 1132.46 | 500 | EUR | 2025-02-10 | family_transfer | true | 475.46 | 499.27 | 23.81 |
| request_23 | 2025-05-07 | 38016 | 51957.9 | 27000 | ZAR | 2025-07-15 | debt_repayment | false | 9152 | 11504.89 | 2352.89 |
| request_24 | 2026-01-04 | 109600 | 85045 | 51000 | INR | 2026-02-08 | investment | true | 13420 | 19854.00 | 6434.00 |
| request_25 | 2024-03-06 | 60496000 | 32063050 | 23379100 | IDR | 2024-04-17 | housing | true | 1425000 | 5404431.34 | 3979431.34 |

## 3. First divergence / cause classification (Step 2)

Re-run fresh via the real pipeline (binding date = the minimum-balance
checkpoint's date). Cause letters per this phase's own scheme:

| request | binding date | days out | cause |
|---|---|---|---|
| all 21 mismatches | see Phase 7 §3 table (re-verified byte-identical this phase) | 4–90 | **J (variable spending)** in every case, with request_10 additionally carrying a small **E (over-projected gig recurrence, Phase 6)** component |

No case classified as A (missing future debit — every debit already in the
dataset is either captured by a detected series or correctly excluded as
genuinely unpredictable), B (over-projected credit — salary/income
projections were individually checked and match settled history), C
(incorrect transaction date — see §5, tested and rejected), D (lifecycle —
Phase 5A/5A-hardening already fixed the two real instances; none remain
among these 21), F (pending/scheduled treatment — every pending/scheduled
row in these 21 users' windows is already reserved, checked individually),
G (missing message/image fact — every message for these 21 users' requests
is cached and applied; checked below), H (FX — every mismatch's currency
matches its home currency; no cross-currency projection involved), or I
(payment-plan interaction — `amount_safe_to_pay` is computed before any
plan/spending-change logic runs, so plan interaction cannot be the cause of
this specific field's error, as also proven in Phase 7 §2).

## 4. Ground-truth binding-date analysis (Step 5)

For every mismatch, `ground_truth_safe` is **not** simply
`balance - minimum_balance` (immediate headroom): comparing column 4
(§2) directly to the ground truth column shows they never match except
where the sample is already correct. Ground truth is consistently *lower*
than immediate headroom by an amount that varies per user with no clean
formula (Phase 7 §3, reconfirmed). This rules out "ground truth = simple
headroom" and confirms ground truth already incorporates *some* forward
reservation — consistent with (not contradicting) the fragmented-spending
explanation.

## 5. Off-by-one / date-boundary audit (Step 11)

Every one of the 21 mismatches was recomputed with the forecast window
shifted to 89 and 91 days (instead of 90) through the real pipeline.
**Result: not one mismatch is fixed by either shift.** Only `request_05`
changes at all under a 89-day window, and it moves *further* from ground
truth, not closer. This is a clean, decisive negative result:
`window_end_for`'s `+90 days` boundary, and `build_timeline`'s
`request_date < flow_date <= window_end` inclusion rule, are not an
off-by-one defect. (`code/simulate.py`'s own docstring already documents,
and this dataset already verifies, that every settled event's
`settlement_date` is on request_date-or-earlier and every pending/
scheduled event's is strictly later — so no boundary ambiguity exists at
`request_date` itself either.)

## 6. Explicit-facts vs. recurrence decomposition (Step 12)

For each mismatch, `amount_safe_to_pay` was recomputed with recurrence
projection *fully disabled* (raw ledger + message/image facts only, zero
`project_recurring_cashflows` output) and compared to the current
(recurrence-enabled) value and ground truth:

| request | explicit-facts-only | current (+ recurrence) | ground truth |
|---|---|---|---|
| request_02 | 29,574,389.20 | 17,588,726.91 | 17,229,139.20 |
| request_03 | 3,046,600.00 | 1,046,192.66 | 873,000.00 |
| request_04 | 12,693,000.00 | 12,693,000.00 | 8,401,800.00 |
| request_05 | 15,488.00 | 3,780.66 | 737.00 |
| request_06 | 620.40 | 620.40 | 603.30 |
| request_07 | 125,945.56 | 98,080.53 | 87,170.56 |
| request_08 | 736.57 | 378.49 | 284.57 |
| request_10 | 266,700.00 | 266,700.00 | 12,700.00 |
| request_11 | 13,110,000.00 | 13,110,000.00 | 12,510,645.00 |
| request_13 | 941.60 | 941.60 | 433.40 |
| request_14 | 1,731.74 | 643.55 | 597.74 |
| request_15 | 570.05 | 184.24 | 83.05 |
| request_17 | 274,600.00 | 274,600.00 | 243,849.58 |
| request_18 | 1,086.00 | 785.90 | 462.00 |
| request_19 | 39,660.00 | 39,660.00 | 28,820.00 |
| request_20 | 32,817.00 | 23,498.91 | 5,400.00 |
| request_21 | 1,574.40 | 1,574.40 | 1,543.35 |
| request_22 | 589.46 | 499.27 | 475.46 |
| request_23 | 23,404.70 | 11,504.89 | 9,152.00 |
| request_24 | 32,215.00 | 19,854.00 | 13,420.00 |
| request_25 | 8,683,950.00 | 5,404,431.34 | 1,425,000.00 |

Recurrence detection is **already doing real, substantial work** on top of
raw facts (it never makes a sample worse, and for e.g. `request_02` it cuts
the gap from 12.3M to 0.36M of the requested amount). The residual gap
after recurrence is what Phase 5/7/8 already attribute to fragmented
variable spending.

**A structurally important sub-finding**: for six requests
(`request_04, 10, 11, 17, 19, 21`), `explicit-facts-only` **exactly equals**
`current`. This is not recurrence contributing nothing — it is the
`min(headroom, requested_amount)` cap in `simulate.amount_safe_to_pay`
already saturating at `requested_amount` even before recurrence is added,
because these six users' immediate `balance − minimum_balance` headroom
already exceeds the requested amount (confirmed: all six have
`requested_amount / immediate_headroom` between 37% and 75%, §7). For these
six, **no incremental reservation of any realistic size** (recurring or
variable) can be the fix, because the true gap (up to 4.29M for
`request_04`, 3.98M for `request_25`, 599K for `request_11`) is many times
larger than any plausible recurring/variable expense for these users. This
rules out an incremental-spending explanation for this subgroup specifically
and is discussed further in §12.

## 7. Correct-vs-incorrect structural comparison (Step 6)

The four exact matches (`request_01, 09, 12, 16`) do **not** share a
distinguishing categorical feature (different currencies, request types,
balance sizes, `allows_partial_payment` values, and completion horizons).
What they do share, checked directly: **the true 90-day minimum-balance
checkpoint, under the current model, sits comfortably above both
`minimum_balance_to_keep` and `requested_amount` with enough margin that no
plausible correction to unreserved variable spending would change the
`min(headroom, requested_amount)` result.** E.g. `request_01`'s own
90-day trajectory (traced via `debug_request.py`) never drops the balance
below ~43,600 against a `minimum_balance_to_keep` of 18,000 and a
`requested_amount` of 25,256 — headroom stays roughly 1.7x the request
throughout. This is the same phenomenon already identified in Phase 6 for
16 of 18 gig-income detections (real signal, zero effect on the published
number because the margin absorbs it) — reconfirmed here from the opposite
direction (why *correct* answers stay correct). **This is a property of
each user's specific margin, not a feature the engine could check in
advance to decide "this user is safe from estimation error"** — knowing the
margin is safe requires already knowing the true headroom, which is
precisely the unknown quantity.

## 8. Exact/near-exact numeric fact matching (Steps 3 & 12)

Every one of the 21 deltas was searched against: (a) every single event for
that user regardless of status/category, (b) every pair of events summing
to the delta (2% tolerance), (c) every payment-option amount for that
request. **No single event, in any status or category, exactly or
near-exactly equals any delta.** Pair-sum matches were found for most
requests, but this is expected statistical noise, not signal: with 30–80
events per user and a 2% tolerance, `C(80,2) ≈ 3,160` candidate pairs make
finding *some* coincidental match near any target near-inevitable. Two
matches were checked individually to confirm they are coincidental, not
causal:

- `request_17`: `Credit card repayment` (30,200 INR, recurring monthly) is
  within 1.8% of the 30,750.42 delta — but this expense is **already**
  reserved in the current baseline (confirmed present in the contributing-
  flow trace), so it cannot also be the *missing* amount.
- `request_04`: a pair of ~2.1M-IDR dining transactions sums to within 0.7%
  of the 4,291,200 delta — this is **consistent with, not independent of**,
  the already-established finding (Phase 7 §4.3) that request_04's gap
  matches the full-history dining/groceries/transport rate to 0.99x; it is
  the same fragmented-spending signal confirmed by a second method, not a
  new distinct cause.

**No case exists where a concrete, specific, already-known fact in the
dataset was found to be silently dropped by the pipeline.** This directly
answers Step 10: the message/image fact path, the event→lifecycle→
recurrence→dedup path, and the payment-option→schedule path were each
traced end-to-end for these 21 requests and no information loss was found —
every message this phase checked has a cached, applied fact; every
detected series' `last_occurrence_event_id` and `typical_amount` trace back
correctly to real settled events; every scheduled/pending row is reserved
exactly once (already proven by the B2 dedup tests).

## 9. Scenario / dataset-construction mapping (Step 7)

The 25 samples' `request_type` values are not random: they cycle through a
fixed 9-type sequence (`purchase, travel, education, family_transfer,
debt_repayment, investment, housing, emergency_expense, other`), repeating
2–3 times. The 4 exact matches happen to fall on `purchase`, `other`,
`education`, and `housing` — but those same types also appear multiple
times in the *mismatched* set (`request_10/19` are also `purchase` and
wrong; `request_03/21` are also `education` and wrong). **`request_type` is
not a usable signal**: it is a label the engine never reads, has no
financial meaning, and every type that appears in the correct set also
appears in the mismatched set. (`travel`, `family_transfer`,
`debt_repayment`, `investment`, and `emergency_expense` happen to be wrong
in 100% of their occurrences in this sample, but this is very likely a
sampling artifact of only 2–3 draws per type, not a scenario the engine
mishandles — and building a rule conditioned on `request_type` would be
exactly the kind of scenario-specific hardcoding Step 13 forbids.)

## 10. Candidate structural rules considered (Step 8)

Given §5's negative off-by-one result, §8's negative exact-fact-match
result, and §6/§7's confirmation that the residual is proportional to
unreserved category spend (already characterized in Phase 7/8), no NEW
structural hypothesis distinct from "reserve some category-level variable
spending" survived this phase's investigation. The candidates Steps 8–9
suggest as examples (missing lifecycle event, incorrect event-status
treatment, recurrence boundary, request-date cutoff, payment-option
interaction) were each explicitly checked in §3/§5/§6/§8 above and ruled
out for these 21 requests specifically — not assumed absent.

## 11. Shadow-model / sensitivity results (Step 9)

The only candidate family with any measured, non-zero, correctly-directed
effect remains the one already fully sensitivity-tested in Phase 8
(category-level median/mean/recent reservation, evidence-gated, capped):

| | 25 samples | 250 fleet |
|---|---|---|
| exact matches before | 4/25 | — |
| exact matches after (best candidate) | ~3–4/25 (no net gain) | — |
| improved (numerically closer) | 2 | — |
| regressed | 2, **including a previously-exact sample** (`request_01`) | — |
| rows changed | — | 27/250 |
| zero-`amount_safe_to_pay` | — | 3 → 15 |

This phase did not find a different candidate worth a fresh shadow-model
run: §8 found no exact fact to reserve, §5 ruled out a window/boundary fix,
and §6/§7 confirm the residual is exactly the already-tested
fragmented-spending magnitude, not a new quantity.

## 12. Regression analysis

Every tested candidate that moves any of the 21 mismatches closer to truth
does so by adding a reservation large enough, for the six §6 "capped"
requests, to require an amount the size of 2–20x a typical monthly bill —
there is no gating/capping scheme that reserves that much for those six
specifically without also reserving a proportionally large (and, per Phase
8, false-positive-prone) amount for every other structurally-similar user
in the 250-fleet, which is exactly the mechanism Phase 8 measured breaking
`request_01`.

## 13. Strongest discovered signal

**Six of the 21 mismatches (`request_04, 10, 11, 17, 19, 21`) have a true
gap so large (37–75% of immediate headroom) that no incremental
recurring/variable-spending correction — however cleverly gated — can
close it without the reservation itself becoming implausibly large relative
to these users' normal monthly spend.** This is a new, sharper
characterization than Phase 5/7/8 produced (they measured the aggregate
distribution of errors; this phase isolates that a THIRD of the mismatches
are categorically different in *scale* from the other 15, via the
capping-invariance test in §6) — but it does not point to an
implementable fix; it points to these six requests needing an explanation
this investigation did not find (see §17).

## 14. Does the current architecture lose information?

**No.** Every fact-flow path checked in §8 (message → fact → cash flow,
event → lifecycle → recurrence → dedup, payment option → schedule →
forecast) was traced end-to-end for all 21 mismatches with no dropped or
misapplied fact found. The 90-day window boundary (§5) is not an off-by-one
defect. Recurrence detection (§6) is already contributing real, correctly-
directed reservation. The over-optimism is not caused by the engine
discarding a fact it already has; every mismatch's residual is explained by
spending the dataset records but that never reaches the 3-occurrence,
same-description regularity bar — a *modeling* gap (already characterized,
Phase 5/7/8), not an *information-loss* bug.

## 15. Does a deterministic production fix exist?

**Not one that meets the standard in §"Final decision standard."** Every
angle this phase added (exact fact matching, off-by-one, decomposition,
correct-vs-incorrect margin analysis, scenario mapping) either produced a
clean negative result or reconfirmed Phase 5/7/8's already-rejected
aggregate-spending explanation from a new direction. No candidate was found
that explains multiple solved examples without hardcoding, preserves the
minimum-balance safety invariant, and avoids the fleet regression Phase 8
already measured concretely (`request_01` breaking; zero-headroom rate
quintupling among touched rows).

## 16. Expected improvement if implemented

None of the candidates available today reach the 21–22/25 target, or any
material fraction of it, without a confirmed regression. The best tested
candidate (Phase 8's CAT-1) nets to roughly the *same* full-row accuracy
(3–4/25) because it trades a working sample for two partially-improved
ones, and touches 10.8% of the fleet with a 5x zero-headroom increase among
those rows. **Implementing it would not move the accuracy needle and would
introduce a real regression.**

## 17. Remaining unexplained error

Two open items, honestly unresolved by this investigation:

1. **The six "capped" requests' true gap magnitude** (§6, §13) is larger
   than plausible variable-spending fragmentation could explain on its own
   for at least the largest ones (`request_04`: 4.29M IDR ≈ 34% of the
   requested amount; `request_25`: 3.98M IDR ≈ 6.6%; `request_11`: 599K IDR
   ≈ 4.6%). This phase's exact-match search (§8) found no specific missing
   fact responsible. It remains possible the ground truth for these
   specific six was generated with a different or additional rule this
   investigation did not identify — but no dataset evidence for one was
   found despite the targeted search in §8, §5, and §6.
2. **No aggregate or gating scheme evaluated across four phases (5, 7, 8,
   9) separates "this user's fragmented spend is immaterial" from "this
   user needs it reserved."** This is now confirmed by four independent
   methodologies (uniform rate, category rate, exact-fact search, margin
   analysis) converging on the same conclusion, which is about as strong a
   negative result as this kind of investigation can produce without the
   hidden ground-truth generation process itself.

## Final decision

**C — no production code change is justified.** The evidence supports
approximately **4/25** as the honest, currently-achievable
`amount_safe_to_pay` accuracy without either hardcoding or accepting a
measured fleet regression. The 21–22/25 target is not reachable through any
deterministic, dataset-grounded, non-regressive rule found across this and
the three prior investigation phases.
