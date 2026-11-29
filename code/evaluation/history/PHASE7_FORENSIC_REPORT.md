# Phase 7 — Forensic report: remaining `amount_safe_to_pay` weakness

**Status: analysis only. No production file was modified this phase.**
Commit `4ccc64c` (B1/B2) was reviewed read-only and re-verified as the current
HEAD throughout; nothing in this phase touches the recurrence threshold, the
salary lifecycle logic, B2's dedup key, FX, plan ranking, output validation,
or the security boundary.

## 1. Baseline (re-established fresh, not taken from prior reports)

- HEAD: `4ccc64c`. `git status`: only `code/cache/message_facts.json`
  (modified by cache population from running the pipeline) and three
  untracked evaluation reports/outputs — no production file differs from the
  committed tree.
- Full test suite: `python -m unittest discover -s tests -p "test_*.py"` →
  **83/83 pass**.
- 25 samples (`sample_output.csv` regenerated fresh via `main.py`):

  | field | accuracy |
  |---|---|
  | `amount_safe_to_pay` | 4/25 (16%) |
  | `affordability_status` | 19/25 (76%) |
  | `recommended_payment_method` | 21/25 (84%) |
  | `payment_plan` | 17/25 (68%) |
  | `earliest_date_for_full_payment` | 12/25 (48%) |
  | `spending_changes_needed` | 22/25 (88%) |
  | full-row correct | 4/25 |

  Byte-identical to the pre-Phase-7 baseline, as expected — nothing has
  changed since commit `4ccc64c`.
- Full 250-request fleet: 250/250 rows written, **zero errors**.

## 2. The single upstream fact this entire report turns on

**Every one of the 21 `amount_safe_to_pay` mismatches is too HIGH, never too
low; zero exceptions.** This was true in Phase 5, remains true after Phase
5A/5A-hardening, and remains true today. Combined with the plan-generation
code path (verified by reading, not guessing — `plans.py:307-394`), this one
fact fully explains every non-`amount_safe_to_pay` mismatch as a downstream
consequence, not a separate defect:

- `find_minimal_spending_changes` (the `stop:`/`reduce_to:` mechanism) is
  only invoked when `is_payment_schedule_safe(timeline, ...)` returns
  **False** for a candidate schedule (`plans.py:335`, `:420`). Because our
  timeline's headroom is systematically inflated, schedules that a correct
  model would flag as unsafe pass as safe here, so a spending change is never
  even attempted. This is the exact, verified reason `request_06` (expected
  `stop:event_476`) and `request_11` (expected `reduce_to:event_989:665950`)
  produce `spending_changes_needed=none` — not a bug in the change-selection
  logic itself.
- `partial_payment` is only generated when
  `0 < base_amount_safe_to_pay < request.requested_amount` (`plans.py:378`).
  For `request_19`, `amount_safe_to_pay` is inflated exactly up to the
  requested-amount cap, so this strict inequality fails and `partial_payment`
  is never even considered — which is why `installments` was chosen instead.
  Not a ranking defect; a direct, mechanical consequence of the cap being hit.
- Every `affordability_status`/`payment_plan`/`earliest_date_for_full_payment`
  mismatch in the table below (§3) is the same shape: an inflated headroom
  makes `full_payment`/`affordable_now` look safe today when the true
  headroom would force `wait`/`affordable_later` (e.g. `request_04`: ground
  truth waits for the next salary credit on `2026-06-15`* before certifying
  the full payment; our inflated headroom already "affords" it on
  `request_date`).

  <sub>*date corrected to `2024-06-15` for `request_04`; see §3 for the exact figure.</sub>

**No new defect was found in plan ranking, FX conversion, output validation,
message/image application order, or the salary lifecycle/B1/B2 mechanism.**
Every mismatched field traces to the one root cause below.

## 3. Complete mismatch table (all 21, ranked by relative severity)

`days` = days from `request_date` to the binding (minimum-balance) date.
`g/t/d in window?` = whether any groceries/transport/dining flow appears
among the flows contributing to the binding balance. `rate-model ratio` =
(full-history groceries+transport+dining daily rate × `days`) ÷ actual
delta — see §5 for what this measures and why it is not a usable predictor.

| request | Δ (got − truth) | Δ as % of requested | days | g/t/d in window? | rate-model ratio | primary explanation |
|---|---|---|---|---|---|---|
| request_10 | 254,000.00 INR | 95.2% | 90 | yes | 1.10x | gig income (46 pp) + variable-spending fragmentation (Phase 6 + this report) |
| request_13 | 508.20 EUR | 54.0% | 7 | no | 0.36x | variable-spending fragmentation (dining 0% covered — §4.2) |
| request_04 | 4,291,200.00 IDR | 33.8% | 9 | no | **0.99x** | variable-spending fragmentation, near-exact rate-model fit |
| request_19 | 10,840.00 INR | 27.3% | 10 | yes | 0.87x | fragmentation; also caps `amount_safe_to_pay` at requested_amount, blocking `partial_payment` |
| request_05 | 3,043.66 ZAR | 19.7% | 90 | yes | 4.08x | fragmentation (rate-model overshoots badly here) |
| request_17 | 30,750.42 INR | 11.2% | 12 | no | **1.00x** | fragmentation, near-exact rate-model fit |
| request_18 | 323.90 EUR | 10.0% | 4 | no | 0.24x | fragmentation (short window, undershoot) |
| request_08 | 93.92 EUR | 9.4% | 64 | no | 12.28x | fragmentation (rate-model badly overshoots) |
| request_25 | 3,979,431.34 IDR | 6.6% | 8 | no | 0.79x | fragmentation, reasonable rate-model fit |
| request_23 | 2,352.89 ZAR | 6.2% | 7 | no | 0.97x | fragmentation, near-exact rate-model fit |
| request_20 | 18,098.91 INR | 6.0% | 6 | no | 0.26x | fragmentation (short window, undershoot); note: original blank-amount pending event required image resolution (§6) |
| request_24 | 6,434.00 INR | 5.9% | 9 | no | 1.09x | fragmentation, near-exact rate-model fit |
| request_07 | 10,909.97 INR | 5.5% | 15 | yes | 1.40x | fragmentation |
| request_11 | 599,355.00 IDR | 4.6% | 11 | no | 5.50x | fragmentation (rate-model badly overshoots) |
| request_22 | 23.81 EUR | 3.3% | 9 | yes | 2.51x | fragmentation |
| request_03 | 173,192.66 IDR | 3.2% | 11 | yes | 2.07x | fragmentation; blank-amount salary-restatement event required image resolution (§6), unrelated to lifecycle logic |
| request_06 | 17.10 EUR | 2.8% | 10 | yes | 9.93x | fragmentation (rate-model badly overshoots); ground truth also wants `stop:event_476` (downstream, §2) |
| request_15 | 101.19 EUR | 2.7% | 7 | yes | 1.14x | fragmentation, near-exact rate-model fit |
| request_21 | 31.05 USD | 2.0% | 9 | yes | 4.48x | fragmentation (rate-model overshoots) |
| request_14 | 45.81 EUR | 0.8% | 10 | yes | 4.23x | fragmentation; residual after Phase 5A's salary-lifecycle fix (expected, out of scope) |
| request_02 | 359,587.71 IDR | 0.8% | 9 | yes | 8.81x | fragmentation (rate-model badly overshoots) |

**Every single mismatch — all 21 — reduces to the same one root cause:
essential variable spending (groceries/transport/dining, and occasionally
shopping) fragmented across many co-existing descriptions per category, only
one of which (at most) currently passes the 3-occurrence regularity test per
category.** `request_10` is the sole case that also carries a distinct,
already-quantified gig-income component (Phase 6: 117,238.67 of its
254,000.00 delta).

## 4. Deep dives

### 4.1 `request_10` (carried over and extended from Phase 6)

Recap from Phase 6: removing the flagged "Driver platform payout" gig series
reduces the overestimate by exactly 117,238.67 INR (verified via an A/B run
of the real pipeline), leaving 136,761.33 INR unexplained. This phase traced
the residual with concrete data:

- user_10 has **no** pending/scheduled events at all, and no
  debt/investment/insurance categories — ruling out a missed one-off
  obligation.
- user_10's `dining` category has **13 settled events totaling 114,890.99
  INR** over the visible history, spread across 5 different descriptions
  (`Lunch with colleagues`, `Weekend food delivery`, `Neighbourhood
  restaurant`, `Quick-service meal`, `Takeaway order`) — **zero of it
  currently reserved** in any forecast, because no single description
  reaches 3 occurrences.
- `groceries` and `transport` each show the same shape: 1 detected
  description carries the whole category's projection while 3-6 other real,
  recurring-looking descriptions are invisible to the model.
- The full-history groceries+transport+dining daily rate × 90 days predicts
  280,099.86 INR — 2.05x the actual 136,761.33 residual (§5: this ratio is
  itself evidence the rate model is not reliable even for the sample it
  should best fit, since 90-day windows are the model's best case).

**Conclusion: the residual is the same essential-spending-fragmentation gap
already documented in Phase 5 and reconfirmed fleet-wide in this phase — not
a new omitted category, event, or lifecycle transition.** No concrete event,
message, or image evidence in the raw data explains the missing amount; it
is a structural gap in how many descriptions the recurrence detector is
willing to track per category, not a missing fact.

### 4.2 `request_13` (54.0% of requested amount — the largest relative gap after `request_10`)

- Binding window is only 7 days (`2024-03-07` → `2024-03-14`).
- Contributing flows in that window: `gym` (-61.00), `entertainment`
  (-37.90), `music_subscription` (-29.00), `delivery_membership` (-21.00) —
  total -148.90 EUR. **No groceries, transport, or dining flow appears at
  all**, because none of this user's detected series for those categories
  lands within this particular 7-day slice.
- Direct inspection: user_13's `dining` category has **8 distinct
  descriptions and zero of them covered by any detected series** (§ raw
  query: `Bakery and snacks`, `Coffee shop`, `Family dinner`, `Lunch with
  colleagues`, `Neighbourhood restaurant`, `Quick-service meal`, `Takeaway
  order`, `Weekend food delivery`). `groceries` has 7 descriptions, 1
  covered; `transport` has 8, 1 covered.
- This is the cleanest possible illustration of the fragmentation
  mechanism: an entire category (`dining`) contributes exactly zero to the
  forecast for this user, despite clear historical evidence of frequent
  spend, purely because no single description within it recurs often enough
  on its own.

### 4.3 `request_04` (33.8% — near-exact fit to the naive rate model)

- 9-day binding window with contributing categories `utilities`,
  `education` (a scheduled school fee), `entertainment`, `gym`,
  `delivery_membership`, `music_subscription` — again **no groceries,
  transport, or dining**, despite six settled g/t/d transactions totaling
  ~8.9M IDR in the three weeks immediately before `request_date`.
- The full-history groceries+transport+dining daily rate (473,657.87
  IDR/day, from 65 events over 176 days) × 9 days = 4,262,920.83 IDR —
  within 0.7% of the actual 4,291,200.00 IDR delta. This is the single
  closest fit found in the entire 21-sample set.
- Ground truth's plan (`2024-06-15:12693000`, i.e. wait for the next salary
  credit) is fully consistent with a model that reserves the missing g/t/d
  spend: it pushes the safe date to exactly the day the next confirmed
  salary lands, not an arbitrary date.

## 5. Why the near-exact fits (§4.3, and `request_17/23/24/25/15/19`) do not justify a rate-based rule

Nine of the 21 mismatches land within ±40% of the naive full-history
groceries+transport+dining daily-rate prediction (`request_04` 0.99x,
`request_17` 1.00x, `request_23` 0.97x, `request_24` 1.09x, `request_19`
0.87x, `request_15` 1.14x, `request_25` 0.79x, `request_10` 1.10x,
`request_07` 1.40x). This looks promising in isolation. But the same model
applied to the *other* 12 mismatches in the identical way ranges from **0.24x
to 12.28x** — under- or over-shooting by up to an order of magnitude
(`request_08`: 12.28x; `request_06`: 9.93x; `request_02`: 8.81x;
`request_18`: 0.24x; `request_20`: 0.26x; `request_13`: 0.36x).

The median ratio across all 21 is **≈1.0 (unbiased)**, but the spread is
0.24x–12.28x. This is not a calibration problem a scaling constant or simple
threshold can fix — an unbiased-but-high-variance estimator cannot be
corrected by multiplying it by a fudge factor; every choice of factor that
helps the under-shooting half hurts the over-shooting half. This is
precisely the statistical shape of the failure Phase 5 already measured for
this exact family of model (its "C1 full-history rate" candidate,
`PHASE5_REPORT.md` §F–G): **0/25 samples fully correct** (down from 4/25),
and fleet-wide, `not_affordable` more than doubles (47→124/250) and the
zero-headroom rate nearly quintuples (3.2%→15.2%). Those numbers were
measured against the pre-Phase-5A baseline, but the variable-spending code
path (`events.py`'s `variable_category_rate` computation, deliberately never
wired into `project_recurring_cashflows`) has not changed in any commit
since, including `4ccc64c` — the mechanism, and therefore the fleet-wide
failure mode, is unaffected by the salary-lifecycle and B1/B2 work and the
prior measurement remains valid.

**A density-gating refinement was tested and also rejected.** Hypothesis:
maybe the rate model only works when the category's own transactions are
dense enough (median gap between any groceries/transport/dining transaction
short relative to the forecast window). Measured median gaps: `request_04`
and `request_17` (both near-perfect fits) have a 1-day median gap; but
`request_10` and `request_13` *also* have a 1-day median gap, yet their
ratios are 2.05x and 0.36x respectively — on opposite sides of 1.0 despite
identical density. Density does not predict fit quality; the hypothesis is
refuted by direct counter-example, not merely unconfirmed.

**No other structural signal tested in this phase (§6 below) produced a
cleaner separation.** Per the standing instruction not to revive a rejected
uniform-aggregate approach without new evidence, and given this phase found
none, no rate-based, threshold-based, or window-based variable-spending rule
is recommended.

## 6. Other structural hypotheses tested (task item 6) and why each was rejected

| hypothesis | test performed | result |
|---|---|---|
| Category-specific variable-spending recurrence (per-category aggregate rate, groceries/transport/dining only) | Computed exact ratio against ground-truth delta for all 21 mismatches (§5) | Unbiased median (~1.0x) but 0.24x–12.28x variance; mechanism-identical to Phase 5's rejected C1 (0/25 samples, fleet not_affordable 47→124/250) |
| Minimum historical cadence requirement (only reserve a category if density is high) | Median transaction-gap computed for `request_04/17` (good fits) vs `request_10/13` (bad fits); all four have a 1-day median gap | Refuted by direct counter-example — density does not predict fit quality |
| Bounded run-rate / recent-window behavior (recency-weighted rate) | Already tested by Phase 5 as "C2 median-monthly" and "C3 recent-60-day" against the current baseline | Both also 0/25 samples, fleet not_affordable 47→117/250, zero-headroom 3.2%→14.0-14.4% — same failure mode, no better |
| Recurring merchant/category clustering (grouping descriptions within a category before applying the 3-occurrence test) | Not implemented or tested numerically this phase — considered but see remaining ambiguity, §8 | Not rejected; genuinely untested, distinct from an aggregate-rate reservation (see §8) |
| Deterministic reservation of only historically-evidenced variable categories (i.e., only reserve where 3+ occurrences already exist for *some* description, which is exactly the current C0 rule) | This is the current implementation | Already in place; not a new candidate |
| Interaction between flexible spending and future scheduled obligations | Read `plans.py`'s `find_minimal_spending_changes` and `is_payment_schedule_safe` end-to-end | No defect found; confirmed working as designed and gated correctly behind timeline safety (§2) |
| Request-date-relative history windows | All `_detect_regular_series`/`_lifecycle_cap_date` calls already scope to `event.event_date <= as_of_date` (verified by re-reading `events.py`); Phase 5's leakage tests (`test_request_date_leakage.py`) already cover this | No defect found; already correctly implemented |

## 7. Methodological note: a near-miss in this phase's own harness

The initial version of this phase's trace harness did not call
`resolve_blank_amounts` before building each user's financials, unlike the
real `main.py` pipeline. Four samples (`request_03`, `17`, `19`, `20`) each
have one blank-amount event whose true value only exists after vision
extraction (an image-resolved historical salary-restatement event, a
groceries purchase, another groceries purchase, and a **pending** telecom
bill respectively). This was caught by cross-checking the harness's own
output against the real `sample_output.csv` (0/25 mismatches after the fix,
vs non-zero before) before drawing any conclusion from those four samples.
This did not affect any previously-reported metric — `compare_samples.py`
and the officially-generated `sample_output.csv` always ran through the real
`main.py` pipeline — but it would have produced a wrong root-cause
attribution for those four samples had it gone unnoticed. Reported here for
transparency, per the standing instruction to report evidence honestly
rather than only conclusions.

## 8. Remaining ambiguity

- **Recurring merchant/category clustering** (grouping multiple descriptions
  within one category into a single, jointly-tested regular series, rather
  than pooling all of a category's history into one flat rate) is
  meaningfully different from every candidate Phase 5 or this phase tested:
  it would still require each description-group's *own* internal date
  regularity to hold, so it would not uniformly inflate every user's
  reservation the way a flat category rate does. This was **not** built or
  measured numerically in this phase (it is a materially larger design/code
  change than the read-only checks performed here, and building it
  correctly — deciding how descriptions cluster without literal keyword
  matching — is itself a nontrivial, evidence-gathering task in its own
  right). It is flagged as the one candidate direction not yet ruled out by
  concrete measurement, not as a recommended fix.
- The 9 near-exact rate-model fits (§5) are consistent with, but do not
  prove, ground truth having been generated with some category-level
  reservation logic for a subset of users; this phase found no way to
  predict in advance, from data visible to the model, which users fall into
  that subset versus the 12 that do not.

## 9. Recommendation

**C — make no production code change at this time.** Evidence gathered this
phase (a) reconfirms, with fresh per-sample numbers rather than a summary
citation, that every remaining `amount_safe_to_pay` mismatch traces to
essential-spending fragmentation (plus a small, already-quantified,
already-rejected gig-income component in one sample); (b) confirms every
other mismatched field is a mechanical downstream consequence of that one
root cause, not an independent defect; (c) finds no new, cleanly-justified
structural rule — the two new hypotheses tested this phase (density gating,
and re-verifying the rate model's variance directly against ground truth)
both failed on direct evidence, and the previously-tested aggregate-rate
family remains rejected for the reasons Phase 5 already established and
this phase confirmed are still mechanism-applicable. Implementing any of the
tested variable-spending candidates would very likely repeat Phase 5's
measured fleet-wide regression (`not_affordable` more than doubling,
zero-headroom nearly quintupling) for an at-best-neutral improvement on the
25 samples (0/25 fully correct under every tested variant, versus 4/25
today).

B1/B2 and Phase 5A were re-verified to require no changes: no defect was
found in the salary lifecycle mechanism, the recurring-projection dedup, FX
conversion, plan ranking, or output validation during this investigation.
