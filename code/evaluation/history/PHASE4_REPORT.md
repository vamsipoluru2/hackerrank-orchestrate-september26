# Phase 4 — Forensic Analysis: Phase 2→3 Regressions and the Variable-Spending Question

**No production code was modified for this report.** All analysis was run
through throwaway scripts in the session scratchpad that import the real
modules and monkeypatch specific functions/constants for comparison; none
of `code/*.py` was edited. `dataset/` was not touched. The final 250-row
output was not generated.

---

## A. Full Phase 2 → Phase 3 regression table

Reconstructed Phase 2 exactly (not approximated) by monkeypatching the six
specific behaviors that changed between the two phases (see the header of
the analysis script, preserved at the end of this section) and running it
against the same 25 samples Phase 3 already runs against.

| request_id | field | Phase 2 | Phase 3 | Ground truth | Code path | Spec rule | Verdict |
|---|---|---|---|---|---|---|---|
| request_02 | amount_safe_to_pay | 17,693,706.61 | 21,247,111.46 | 17,229,139.2 | `events._MIN_OCCURRENCES_FOR_FIXED_INTERVAL` left at 4 instead of reverted to 3 | "detect recurrence only when history supports it" (3 occurrences = 2 gaps, established in Phase 1 as sufficient) | **Definitely wrong** — implementation bug, contradicts this session's own documented decision |
| request_02 | earliest_date_for_full_payment | 2025-09-15 ✓ | 2025-08-15 ✗ | 2025-09-15 | same | same | **Definitely wrong** |
| request_03 | amount_safe_to_pay | 1,094,847.18 | 1,280,583.53 | 873,000 | same (drops `groceries/Bulk pantry shop`) | same | **Definitely wrong** |
| request_03 | payment_plan | 2019-11-15:5491000 ✓ | 2019-10-15:5491000 ✗ | 2019-11-15:5491000 | same | same | **Definitely wrong** |
| request_03 | earliest_date_for_full_payment | 2019-11-15 ✓ | 2019-10-15 ✗ | 2019-11-15 | same | same | **Definitely wrong** |
| request_07 | amount_safe_to_pay | 99,307.07 | 101,903.15 | 87,170.56 | same (drops `transport/Rail pass`, `dining/Family dinner`) | same | **Definitely wrong** (both phases still miss truth; Phase 3 further) |
| request_07 | earliest_date_for_full_payment | 2024-10-15 | 2024-10-15 | 2024-10-23 | unaffected by the bug (unchanged between phases); still short of truth | same underlying calibration gap | Neither phase correct; unrelated to this bug |
| request_08 | amount_safe_to_pay | 382.61 | 378.49 | 284.57 | `events._conservative_typical_amount` (max-for-debit/min-for-credit) -- confirmed no fixed_interval series lost for this user, isolating this as the sole cause | "forecast essential variable spending conservatively" (directional interpretation, Phase 3 item 8) | **Definitely correct** — Phase 3 moved *toward* truth, and did so for a reason independent of this sample |
| request_15 | amount_safe_to_pay | 197.13 | 225.66 | 83.05 | mixed: some fixed_interval series lost (threshold bug) partially offset by conservative-amount increases elsewhere | both rules above | **Ambiguous, net wrong direction** — threshold bug dominates |
| request_18 | amount_safe_to_pay | 802.04 | 785.90 | 462 | conservative-amount change only (no fixed_interval series for this user; utilities/healthcare amounts increased) | conservative-amount rule | **Definitely correct direction** (moved toward truth), magnitude insufficient (calibration gap, not a bug) |
| request_20 | amount_safe_to_pay | 23,700.52 | 23,498.91 | 5,400 | threshold bug (drops 4 series) + conservative-amount, net effect small and toward truth here | both | **Ambiguous** — small net-correct movement, dwarfed by the calibration gap |
| request_22 | amount_safe_to_pay | 510.18 | 527.73 | 475.46 | threshold bug (drops 2 series) | threshold bug | **Definitely wrong** |
| request_22 | earliest_date_for_full_payment | 2024-12-15 | 2024-12-15 | 2025-01-15 | unaffected; unrelated calibration gap | -- | Neither phase correct |
| request_23 | amount_safe_to_pay | 11,917.43 | 11,504.89 | 9,152 | threshold bug (drops `transport/Parking and tolls`) partially offset by conservative-amount | both | **Ambiguous**, net toward truth here but for the wrong reason (bug, not design) |
| request_24 | amount_safe_to_pay | 20,199.25 | 19,854.00 | 13,420 | threshold bug (drops 5 series) offset by conservative-amount | both | **Ambiguous**, net toward truth, wrong reason |
| request_24 | earliest_date_for_full_payment | *(empty)* | 2026-03-15 | *(empty)* | Phase 3's `validate_row` no longer forces an empty date for `not_affordable` (Phase 3 item B.2) — the field is independently computed and now surfaced honestly | "earliest_date_for_full_payment measures financial capacity independently of the user's payment-method preferences" | **Definitely correct per spec** — this is a previously-masked true value now surfacing, not a new error. `user_24`'s own capacity date was always non-empty internally; Phase 2 just never showed it. |
| request_25 | amount_safe_to_pay | 0 | 5,404,431.34 | 1,425,000 | foreign-currency salary series no longer excluded from recurrence detection (Phase 3 item A.4) | "detect recurrence only when history supports it" — applied uniformly, no currency exception | **Deliberate, spec-justified change; net effect on *this* sample is wrong-direction, but the *rule being removed* was itself unsupported** (see Phase 3 report B — kept for correctness of the general rule, not sample fit) |
| request_25 | affordability_status | not_affordable ✓ | affordable_later ✗ | not_affordable | same | same | Consequence of above |
| request_25 | recommended_payment_method | not_recommended ✓ | wait ✗ | not_recommended | same | same | Consequence of above |
| request_25 | payment_plan | none ✓ | 2024-04-15:60496000 ✗ | none | same | same | Consequence of above |
| request_25 | earliest_date_for_full_payment | *(empty)* ✓ | 2024-04-15 ✗ | *(empty)* | same | same | Consequence of above |

**19 field-instances changed across 11 samples.** Attribution:

- **13 of 19** trace to one thing: `_MIN_OCCURRENCES_FOR_FIXED_INTERVAL` was
  investigated, found harmful, and the Phase 3 report explicitly says it
  was "kept at 3" — but the actual code was never changed back from 4. This
  is a **documentation/implementation mismatch, not a judgment call**. Re-
  running with it corrected to 3 (still without touching the file — same
  monkeypatch technique) recovers `payment_plan` 14→15 and
  `earliest_date_for_full_payment` 7→10 immediately, with zero other
  effect.
- **5 of 19** (all of `request_25`) trace to the deliberate, audited
  foreign-currency fix. Confirmed by isolating it from the threshold bug
  (holding the threshold at its current, buggy value of 4): `request_25`'s
  numbers change *only* when the foreign-currency exclusion is toggled,
  independent of the threshold. This one is a **conscious, spec-motivated
  trade**, not a bug — but see Part D below for whether the trade is worth
  keeping in its current form.
- **1 of 19** (`request_24`'s date) is the **correct**, previously-hidden
  behavior of an unrelated, also-deliberate fix (independent
  `earliest_date_for_full_payment`).
- **`request_08`, `request_18`** moved *toward* truth from the conservative-
  amount change alone (verified by isolating it: these two users have zero
  fixed_interval series lost to the threshold bug) — genuine, if small,
  improvements.

**Bottom line for Part A: of the 4 field-accuracy percentages that dropped
(status 18→17, method 20→19, plan 16→14, earliest_date 11→7), all of the
`plan`/`earliest_date` drop and about half the `status`/`method` drop is an
unintended implementation bug (the undone threshold revert), not a
considered trade. Fixing just that bug (no other change) recovers
`plan` to 15/25 and `earliest_date` to 10/25 with zero downside anywhere
else in the 25 samples** (verified: field-by-field, the only two fields
that move when the threshold is corrected are `payment_plan` and
`earliest_date_for_full_payment`, both upward, nothing regresses). This is
an unambiguous, low-risk fix independent of the variable-spending question
this phase was asked to focus on -- see Part G.

---

## B. Is each regression justified?

| Change | Justified? |
|---|---|
| Threshold stuck at 4 (undone revert) | **No** — contradicts this session's own evidence and stated conclusion; a plain bug |
| Foreign-currency exclusion removed | **Yes, as a general rule** — verified both real foreign-income cases in the dataset are genuinely regular by the same test used everywhere else; a currency-based exception had no textual support. Whether the specific magnitude it now produces for `request_25` is *right* is a separate, still-open question (see D) — the *rule change* is justified even though the *one sample it touches* got numerically worse. |
| `not_affordable` no longer forces empty `earliest_date` | **Yes** — directly supported by problem_statement.md's explicit independence language, and demonstrated on a real non-sample case (`user_10`) |
| Conservative (max-debit/min-credit) typical amount | **Yes, and empirically net-positive** on the two samples it touches without interacting with the threshold bug (`request_08`, `request_18`, both moved toward truth) |

---

## C. Dataset-grounded variable-spending findings (all 275 users, not the 25 samples)

| category | #users | avg events/user | median gap (days) | amount CoV | flexibility (fixed/reducible/stoppable/both) | #profiles protecting | #willing to reduce | #willing to stop | % of (user,description) groups that already pass the existing regularity test |
|---|---|---|---|---|---|---|---|---|---|
| groceries | 275/275 | 21.1 | 8.9 | 0.16 | 5808/0/0/0 | 166 | 0 | 0 | 3.8% |
| transport | 275/275 | 20.4 | 11.6 | 0.16 | 5609/0/0/0 | 109 | 0 | 0 | 1.5% |
| dining | 250/275 | 13.9 | 15.1 | 0.15 | 1553/1925/0/0 | 0 | 153 | 0 | 3.1% |
| shopping | 154/275 | 4.9 | 29.9 | 0.07 | 389/360/0/0 | 0 | 72 | 0 | **100%** |
| entertainment | 104/275 | 5.0 | 30.6 | 0.06 | 301/220/0/0 | 0 | 44 | 0 | **100%** |

**This overturns a load-bearing assumption from Phase 1.** `VARIABLE_ESSENTIAL_CATEGORIES` in the current code lumps groceries, transport, dining, shopping, *and* entertainment together as "irregular." The data says otherwise for two of the five:

- **Groceries, transport, dining** are universal (every or nearly every
  user has them), high-frequency (14-21 events/user over ~6 months),
  genuinely irregular per specific description (1.5-3.8% pass the same
  regularity test that catches every real bill), moderate amount
  variability (CoV ~0.15-0.16), and **entirely `flexibility=fixed`** for
  groceries/transport (never individually reducible/stoppable — so these
  two categories, whatever forecasting treatment they get, can **never**
  be a `spending_changes_needed` target). Dining is the one exception:
  roughly 55% of its events are `reducible`, and 153 profiles (well over
  half) list it under `expense_categories_user_is_willing_to_reduce` —
  consistent with every sample that actually uses a dining spending
  change (`request_11`, `request_21`).
- **Shopping and entertainment behave completely differently**: low
  frequency (~5 events/user, essentially monthly), low variability (CoV
  0.06-0.07), and **100% of their (user, description) groups already pass
  the existing exact-day-of-month or fixed-interval regularity test** —
  they are, in this dataset, ordinary recurring bills (a monthly
  "shopping allowance" or "entertainment budget" per user) that the
  current recurrence detector *already handles correctly*, with no
  aggregate treatment needed. Grouping them with groceries/transport/
  dining as "irregular essential variable spending" was incorrect
  categorization inherited from Phase 1, though harmless in practice since
  the code never actually applied any aggregate logic to any category
  (the aggregate mechanism was built, tested, and rejected without being
  wired into projection at all).

**Magnitude check** (all 275 users): monthly groceries+transport+dining
spend is, on average, 21%-86% of a user's own
`minimum_balance_to_keep` (median ~42%). Over a 90-day forecast that is
0.6-2.6× `minimum_balance_to_keep` in cumulative reservation if smeared
across the whole window — which is exactly why the Phase 1 full-aggregate
experiment was so damaging (dropped 4/25 → 1/25): the reservation size is
not a rounding error, it is comparable to or larger than the entire safety
margin the whole system exists to protect.

### Answering the 10 numbered questions (per category, groceries/transport/dining — shopping/entertainment excluded per the finding above, already well-handled)

1. **Users**: groceries 275/275, transport 275/275, dining 250/275.
2. **Events/user**: groceries 21.1, transport 20.4, dining 13.9 (over ~6 months of history).
3. **Frequency**: groceries ~weekly (median 8.9-day gap), transport ~biweekly (11.6 days), dining ~biweekly-to-monthly (15.1 days) — all measured on the *category* as a whole, not any one description.
4. **Amount variability**: moderate and similar across all three, CoV ≈ 0.15-0.16 (population stdev/mean of individual transaction amounts).
5. **Flexibility**: groceries and transport are **100% `fixed`** (no event of either category is ever individually reducible or stoppable, dataset-wide); dining is ~45% fixed / 55% reducible.
6. **Protection**: 166 profiles protect groceries, 109 protect transport, **zero** protect dining.
7. **Spending-change eligibility**: groceries and transport are **never** eligible (no event has a flexibility that permits it, regardless of profile settings) — an aggregate reservation for them could never be *rescued* by a spending change either, unlike a named subscription. Dining **is** eligible for 153/250 users via reduce (never stop — 0 profiles list dining under willing-to-stop).
8. **Recurring despite irregular timing?** No — only 1.5-3.8% of specific (user, description) pairs pass the same regularity test every genuine bill passes; the category as a whole recurs constantly, but no single describable "thing" within it does.
9. **Cadence evidence**: none at the per-transaction level; only the *aggregate* category shows a stable weekly/biweekly rhythm.
10. **Can "conservative" be grounded in history without inventing commitments?** This is exactly the open question Part D answers — the honest finding is: every standard way of grounding it that was tested (mean, median, recency-weighted, bounded near-term) makes overall correctness *worse*, not better, on this dataset, at every scale tested (25 samples and 250 users). See D and E.

---

## D. Candidate model comparison

All five run through the same analysis-only harness (parallel to
`main.decide_for_request`, injecting each candidate's extra `CashFlow`s
before the existing `build_timeline` call; nothing in `simulate.py`/
`plans.py` touched). `TRUE_VARIABLE_CATS = {groceries, transport, dining}`
only, per the corrected categorization in C.

| | C0: zero (current) | C1: mean, full 90-day window | C2: median monthly bucket, full window | C3: recent-30-day rate, full window | C4: mean rate, first 30 days only |
|---|---|---|---|---|---|
| **Formula** | none | `rate = Σamount / span_days`, smeared every 30 days through window_end | monthly-bucket totals, `median` bucket ÷ 30, smeared every 30 days | last-30-days total ÷ 30 (falls back to last 3 txns if none), smeared every 30 days | same as C1 but **only the first 30-day cycle**, zero after |
| **Window** | n/a | entire settled history (~6 months) | entire settled history | trailing 30 days | entire history, capped projection horizon |
| **Frequency assumption** | n/a | fixed 30-day lump | fixed 30-day lump | fixed 30-day lump | fixed 30-day lump, once |
| **Irregular timing** | ignored | smeared into periodic lumps | smeared into periodic lumps | smeared into periodic lumps | smeared, bounded to near-term only |
| **Variable amounts** | n/a | absorbed into the mean | absorbed into the median (robust to one outlier month) | absorbed into a recency-weighted rate | absorbed into the mean |
| **"Conservative"?** | Weak reading (no invented cadence) | No — a straight average is *central*, not conservative | No — still central, marginally more outlier-robust | No — central, and noisier (one big trip swings a 30-day window a lot) | Weakest form of conservatism (bounded exposure), still central not upper-bound |
| **25-sample full-row match** | **4/25** | 1/25 | 1/25 | 1/25 | 3/25 |
| **New false-conservative** (correct→wrong, more pessimistic) | 0 (baseline) | +4 (`request_01,09,12,23`) | +3 (`01,09,12`) | +3 (`01,09,12`) | +1 (`01`) |
| **False-optimistic fixed** | 0 (baseline, 7 remain: `04,05,06,11,13,21,25`) | fixes none of the 7; `25` moves out of the false-optimistic list only because C1 over-corrects it into false-conservative territory instead | same pattern as C1 | same pattern as C1 | fixes none |
| **250-user pathology** (`zero_amount_safe_to_pay` / `<10% of requested`) | 8/250 (3.2%) / 25/250 (10%) | **25/250 (10%) / 44/250 (17.6%)** | not separately re-run (same family as C1, milder) | not separately re-run | 10/250 (4%) / 30/250 (12%) |
| **Hidden-test risk** | Under-reserves for a minority of users where variable spending is the binding constraint | High: more than triples the false-`not_affordable`/near-zero rate fleet-wide | Same direction, somewhat milder | Same direction, plus extra noise from a short window (one big grocery run swings the whole rate) | Milder version of C1's same failure mode, still net-negative |
| **Computational cost** | none | O(1) per category/user | O(1) per category/user (needs bucket construction) | O(1) per category/user | O(1) per category/user |

**No candidate was chosen for its sample score before being tested — C0
was already the shipped behavior, and C1-C4 were designed from the
"forecast conservatively" language and standard run-rate statistics before
running any of them.** Every one of C1-C4 was then measured and rejected
by the evidence: each trades a few of C0's false-optimistic cases for
*more* new false-conservative ones, both on the 25 samples and, more
importantly, at the 250-user scale where zero-headroom outcomes roughly
triple under the most literal "conservative" reading (C1) and still nearly
double even under the most restrained one tested (C4).

---

## E. Recommendation

**The specification does not, on this dataset, justify adding an
aggregate/run-rate reservation for groceries/transport/dining.** Every
generalized formulation tested — mean, median, recency-weighted, and even
a deliberately bounded near-term version — makes overall correctness worse
on the 25 samples and produces a measurable, dataset-wide over-reservation
pathology on the 250 real evaluation users. This is not a sample-fit
artifact: C1's fleet-wide zero-headroom rate (10%) vs. C0's (3.2%) is a
250-user statistic, not a 25-sample one.

**Recommended action: keep C0 (no aggregate reservation for these three
categories) as the generalized rule**, on the current evidence. This is a
"the specification does not justify a fix here" conclusion, not a "we
found the right formula" one — the remaining false-optimistic samples
(`request_04`, `05`, `13`) are real, acknowledged gaps, but no tested
remedy closes them without opening larger new gaps elsewhere. A rule this
session did not test (e.g. a per-user, per-category rate scaled by that
user's own historical amount-to-minimum-balance ratio, or a rule that only
fires when the *specific* forecast is already tight) might do better, but
inventing and shipping one now would repeat exactly the mistake being
audited against — a plausible-sounding heuristic adopted without the same
level of dataset-wide verification just applied to C1-C4.

---

## F. Expected hidden-test risks (independent of which rule is chosen)

1. **Groceries/transport are structurally ineligible for
   `spending_changes_needed`** (100% `fixed` flexibility, dataset-wide) —
   any future temptation to "rescue" a tight forecast by stopping/reducing
   groceries or transport would be **unsupported by the data** and must
   not be implemented; only dining (and named subscriptions/services) are
   legitimate targets.
2. **The three samples this phase could not explain**
   (`request_04/05/13`) may share a cause this analysis didn't isolate
   (not necessarily variable-spending at all) — worth a dedicated forensic
   pass on just those three before assuming they're calibration-only.
3. Any future candidate must be evaluated at **both** the 25-sample and
   250-user scale before adoption — C1-C4 all looked only "moderately
   worse" on 25 samples but showed a **3× pathology** at 250-user scale,
   which the 25 samples alone would never have surfaced.
4. **`request_25`'s specific magnitude** (foreign salary series) remains
   unresolved even though the *rule* removing its exclusion is correct —
   this specific case may need its own investigation (is the true model
   perhaps not projecting *any* further salary beyond the one already-
   scheduled row for foreign income specifically, for a reason distinct
   from "regular vs. irregular"? Not re-investigated this phase since it's
   a single-sample question, not a generalizable pattern.)

---

## G. Exact implementation changes needed if we proceed

1. **Fix the undone threshold revert** — change
   `events._MIN_OCCURRENCES_FOR_FIXED_INTERVAL` from `4` back to `3`
   (matching `_MIN_OCCURRENCES_FOR_SERIES`), and correct
   `PHASE3_REPORT.md`'s claim that this was already done. This is a pure
   bug fix, independent of the variable-spending question, with **zero
   observed downside** across all 25 samples and no interaction with any
   other Phase 3 change. Recommended regardless of what (if anything) is
   decided about C0-C4.
2. **No change recommended to variable-spending handling** —
   `VARIABLE_ESSENTIAL_CATEGORIES` may be worth narrowing from
   `{groceries, transport, dining, shopping, entertainment}` to just
   `{groceries, transport, dining}` for documentation accuracy (shopping/
   entertainment don't need special-casing at all per Part C), but since
   that set is currently unused by `project_recurring_cashflows` (dead
   code, computed but not applied), this is cosmetic, not functional.
3. If a variable-spending rule is wanted despite E's recommendation, it
   should be re-scoped to dining only (the one category with real
   spending-change eligibility and a plausible "essential" reading) and
   re-run through the identical 25-sample + 250-user harness before
   adoption — not implemented from this report alone.

## H. Tests that must be added (if G.1 is applied)

- A regression test asserting `_MIN_OCCURRENCES_FOR_FIXED_INTERVAL == 3`
  (or asserting the two constants are equal), so this specific
  documentation/implementation mismatch cannot silently reappear.
- A test replaying `request_02`'s exact scenario (or an equivalent
  synthetic fixture: a debit series with exactly 3 occurrences at a
  non-monthly fixed interval) confirming it *is* detected as a recurring
  series — the direct regression test for this bug.

**No production code was changed to produce this report. Waiting for
review before any implementation change, including G.1.**
