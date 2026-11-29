# Phase 4B — Forensic Verification of OpenCode Audit

Analysis-only. No production code was modified while producing this report. All scripts
used are throwaway analysis harnesses run from the session scratchpad; none were saved to
the repository and none edited `code/` or `dataset/`.

---

## A. Recurrence threshold evidence (3 vs 4 occurrences for the `fixed_interval` cadence)

**Population-level (all 275 users, full settled history, no as-of-date restriction):**

| bucket | groups | pass `monthly_day_of_month` | pass `fixed_interval` regularity |
|---|---|---|---|
| 2 occurrences (1 gap) | 1599 | 67 (85% salary/bill-like) | 1532 (98% variable-category) |
| 3 occurrences (2 gaps) | 1194 | 8 (100% salary) | 517 (99% variable-category) |
| 4+ occurrences (3+ gaps) | 5003 | 1860 (87% bill-like) | 74 (97% variable-category) |

If the threshold dropped from 4 to 3, **517 new (category, description) groups would qualify
fleet-wide, and 511 of them (98.8%) are groceries/transport/dining** with real amount
variability (mean CoV ≈ 12–20%, not identical charges) and non-canonical gap lengths (18, 45,
48, 55, 66 days). Bill-like categories (rent, utilities, insurance, subscriptions) **never
rely on the `fixed_interval` path at n=3** — they are essentially always caught by the
`monthly_day_of_month` path instead, which has no length requirement beyond the general
minimum of 3. **This confirms the OpenCode concern is real at the population level**: a
population-level view alone would argue for staying at 4 (or higher).

**Sample-level (the only available ground truth):** re-running the full pipeline with only
this one constant toggled (3 vs 4), for all 25 samples:

| request | field | thr=4 | thr=3 | truth | thr=4 match | thr=3 match |
|---|---|---|---|---|---|---|
| request_02 | earliest_date | 2025-08-15 | 2025-09-15 | 2025-09-15 | no | **yes** |
| request_03 | payment_plan | 2019-10-15:... | 2019-11-15:... | 2019-11-15:... | no | **yes** |
| request_03 | earliest_date | 2019-10-15 | 2019-11-15 | 2019-11-15 | no | **yes** |
| request_24 | earliest_date | 2026-03-15 | (blank) | (blank) | no | **yes** |

Plus 5 `amount_safe_to_pay` instances (request_02/03/07/15/22) that differ between thr=3/4 but
are wrong under **both** settings (a separate, unrelated issue — see Part D/E). **Zero
instances favor thr=4; four independent field instances across three samples favor thr=3;
none regress.** Fleet-wide (250 real users), switching to 3 causes no pathology: status
distribution shifts modestly (`affordable_now` 78→74, `not_affordable` 40→44, 4 flips each
way), zero-amount rate unchanged at 3.2%, 27.2% of requests touch some field (expected, given
how common a coincidental 3-occurrence match is).

**Recommendation: adopt threshold=3** (i.e., use the same general minimum uniformly for both
cadence paths, removing the ad hoc +1 for `fixed_interval`). Reasoning, explicitly not "3 wins
the sample count":
- The module's own stated design principle is "one uniform rule... applied to every
  category" (see `events.py`'s docstring) — the +1 exception was a heuristic bolted onto that
  principle after the fact, not derived from problem_statement.md.
- Every available piece of hidden-answer evidence (4 field instances, 3 independent samples,
  0 counterexamples) points the same direction.
- The fleet-wide effect of adopting 3 is bounded and non-pathological, unlike the aggregate
  variable-spending candidates rejected in Phase 4 (compare: C1 tripled the zero-headroom
  rate; threshold=3 leaves it exactly unchanged).
- The "coincidence" risk is real but bounded: the reservations it adds are for single
  detected series (max one extra debit projection per matched group), not a systemic
  over-forecast — a very different risk profile from an aggregate category reservation.

This is a judgment call under genuine ambiguity, not a clean-cut bug fix like Part B below.
Flagging that explicitly rather than dressing it up as certain.

---

## B. Scheduled-vs-projected overlap audit (foreign-currency salary "double counting")

**This is a confirmed, generalized, structural bug — not foreign-currency-specific.**

Root cause: `_detect_regular_series` (events.py) builds a `RecurringSeries` from a user's
**settled** history only and anchors projection at `last_occurrence_date` (the last settled
occurrence). `project_recurring_cashflows` then generates future occurrences purely from
calendar arithmetic (`add_months`/fixed interval), with **no awareness of whether a real
ledger row (a `scheduled` or `pending` event) already represents that exact occurrence**.
The dataset supplies exactly this shape for ~47 users: a multi-month settled salary history
plus one extra `scheduled` row for "the next confirmed salary," under a **different
description** ("Next confirmed salary" vs. e.g. "Payroll credit"). Because recurrence
detection groups by `(category, description)`, that scheduled row is invisible to the series
that would otherwise project the exact same date — so both the real ledger row and the
projection get summed into the same day's cash flow.

**Synthetic proof** (in-memory dataset, never touching `dataset/`): 3 settled monthly
$2000 salary occurrences (Jan/Feb/Mar 15) + one `scheduled` row for Apr 15 at $2000.
Current code counts **$4000** on Apr 15 (2x). A prototyped fix (see below) counts **$2000**
(1x), verified by assertion.

**Full-dataset audit** (matching by category + direction + **exact date**, since amount can
legitimately differ — see below):

| set | detected regular series | also has a same-day real ledger row (double-count) |
|---|---|---|
| 25 samples | 176 domestic + 1 foreign | 4 (all salary) |
| 250 real users | 1740 domestic + 25 foreign | **40** (37 salary, 3 utilities) |

40/250 = 16% of real evaluation users are affected. Of the 40 exact-date matches, 37 have an
**exactly** matching amount (confirming it is literally the same paycheck/bill counted
twice); 3 have a modestly different amount (10–30% off — the real scheduled row's confirmed
figure differs slightly from our own conservative historical estimate, which is expected and
correctly resolved by trusting the real ledger row).

**A broader, amount-agnostic, 5-day-tolerance version of this match was tried first and
rejected**: it produced 25 additional "near matches" (1–5 day gaps) that are **not** the same
event — e.g. request_42's shopping projection (-3534.51) vs. an unrelated pending shopping
debit five days later (-8100.0). Applying a 5-day tolerance would have **wrongly suppressed a
real, legitimate projected debit** — concretely reproduced on `request_24`: an unrelated
`insurance` ledger row 5 days after a projected insurance debit, different amount, incorrectly
treated as "the same bill" under a 5-day tolerance, which inflated `amount_safe_to_pay` by
exactly the suppressed amount (2510). **The correct match key is exact-date, category,
direction — no tolerance window, no amount-equality requirement.**

**Domestic control**: not exempt — this audit deliberately did not special-case currency.
37/40 real matches are domestic salary; only 3 involve a foreign-currency series (the sample
set's 1 foreign-income series, request_25). The bug is general, exactly as instructed.

**Impact of the (exact-date-match) fix**, isolated from the threshold question:

- 25 samples: `request_25` flips **4/4 fields from wrong to exactly matching truth**
  (`affordability_status`, `recommended_payment_method`, `payment_plan`,
  `earliest_date_for_full_payment`), zero regressions elsewhere. This is the sample previously
  reported in Phase 4 as an "open magnitude question" — **it is now fully explained and
  resolved**: the engine was projecting the user's foreign salary a second time on top of the
  real scheduled row, making a genuinely `not_affordable` situation look `affordable_later`.
- 250 real users: 19/250 (7.6%) requests touch some field; only 2 status flips, both toward
  *more* conservative (`affordable_with_plan`→`not_affordable`,
  `affordable_later`→`not_affordable`) — exactly the expected direction when a duplicated
  credit is removed. Zero-amount rate unchanged (3.2%).

**Recommendation: fix this — high priority, low risk, unambiguous.** Unlike Part A, this is
not a judgment call: it is a straightforward double-count of a real, already-confirmed cash
event, which directly contradicts AGENTS.md §6.3 ("do not invent unsupported future income...
count confirmed salary on its settlement date" — implicitly, exactly once).

---

## C. `request_24` forensic balance trace

Profile: INR, `current_available_balance=85045`, `minimum_balance_to_keep=51000`.
Request: `requested_amount=109600`, `request_date=2026-01-04`,
`desired_completion_date=2026-02-08`.

- **Starting balance**: `85045` — directly the profile field, per simulate.py's verified
  invariant (every settled event is on/before request_date, so no replay is needed).
- **Ledger flows in window**: only 1 real future row (`event_2166`, a scheduled -1830
  insurance payment on 2026-01-11 — a *different*, legitimately separate charge from the
  projected -2510 insurance series, not a duplicate; confirmed not touched by the Part B fix
  once matched on exact date rather than a 5-day tolerance).
- **Projected regular series**: 8 series detected (salary +61000, rent -18600, utilities
  -3490.5, insurance -2510, streaming -1200, cloud_storage -355, shopping -2680.78,
  entertainment -2124.72), all `monthly_day_of_month`, all well-supported (5+ settled
  occurrences each).
- **Message facts**: one message (a "PrizeTrack" prize-proceeds notice) resolves to a
  `confirmed=True` fact that "corroborates the existing windfall ledger entry... confirms no
  further payment follows" — verified to add/remove **zero** cash flows (the prize was already
  settled before request_date and the message only confirms closure; correctly a no-op).
- **Running minimum balance**: `70854` on 2026-01-13 → engine's `amount_safe_to_pay = 70854 -
  51000 = 19854`. **Truth says `13420`**, implying `min_balance_over_window` should be `64420`
  — a gap of **6434**, entirely within the first 9 days of the window (Jan 4–13), i.e. before
  any of the fixes in Parts A/B could possibly matter (confirmed: neither the threshold change
  nor the exact-date dedup fix changes `request_24`'s `amount_safe_to_pay` at all).

**Root-cause determination — ruling out A/B/C/E/F, isolating D:**
- **A (balance reconstruction)**: not implicated — starting balance is a direct, verified
  profile read.
- **B (recurrence)**: the 8 detected series and their cadences are all well-supported
  (5+ occurrences, exact day-of-month, near-zero CoV) and correctly projected; not the cause.
- **C (scheduled/projection overlap)**: audited directly — zero overlap for this user/request
  once the fix uses exact-date matching (confirmed no change to `amount_safe_to_pay` with the
  Part B fix applied).
- **E (FX)**: not implicated — user, all events, and forecast are entirely INR; no conversion
  occurs.
- **F (payment-plan logic)**: not implicated — `amount_safe_to_pay` is computed directly from
  `simulate.amount_safe_to_pay(timeline, ...)`, upstream of all plan-generation code.
- **D (variable spending) — confirmed as the cause.** This user has an extremely dense,
  near-continuous transport/dining spending pattern: **26 transport events and 13 dining
  events across the ~6-month history**, fragmented across **7–8 different descriptions per
  category** (Local taxi, Commuter pass, Metro and bus fares, Ride-hailing trip, Fuel refill,
  Parking and tolls, Vehicle charging; Weekend food delivery, Bakery and snacks, Takeaway
  order, Quick-service meal, Neighbourhood restaurant, Coffee shop, Lunch with colleagues,
  Family dinner). A transaction occurs roughly every 2–5 days, but because the per-description
  grouping used by recurrence detection fragments this into many small groups, only a handful
  ever reach even 3 occurrences under the *same* description — the detection mechanism
  structurally under-captures genuinely dense, near-continuous variable spending. The missing
  **6434** over a 9-day gap is closely consistent with ~2 unprojected transport events (~1200–
  1700 each) + ~2 unprojected dining events (~1300–2300 each) that this user's own established
  cadence would predict but that no single description reaches the detection threshold for.

This is not a new, fixable bug — it is the same open "essential variable spending" question
already flagged in Phase 4 (Part E below), now concretely traced to its mechanism for one
sample. **The same fragmentation pattern was checked and confirmed present** in the three
other previously-unexplained "false-optimistic" samples from Phase 4:

| sample | transport events / unique descriptions | dining events / unique descriptions |
|---|---|---|
| request_04 | 26 / 7 | 13 / 7 |
| request_05 | 13 / 7 | 0 / 0 |
| request_13 | 26 / 8 | 13 / 8 |
| request_24 | (same shape) | (same shape) |

All four previously-unexplained samples share the identical mechanism: dense, high-frequency
variable-category spending that per-description recurrence detection cannot see because no
single vendor/description repeats often enough. This is a real, generalizable finding — but
implementing a fix (e.g. detecting recurrence at the category level, aggregating across
descriptions, when a user's own history shows a sufficiently dense and consistent
category-level cadence) would be a new heuristic, explicitly out of scope for this pass per
the instruction to keep Part E's conclusion unless directly contradicted. It is reported here
as a well-evidenced, narrowly-scoped candidate for a **future, separately-designed and
separately-tested** category-density-aware recurrence rule — not something to implement now.

---

## D. Conservative-max scope analysis

`_conservative_typical_amount` (max for a detected debit series, min for a detected credit
series) is applied uniformly to every detected series regardless of category. Checking
whether that uniformity is actually consequential, across all 250 real users' detected
series:

| category | series detected | constant-amount (CoV≈0) | variable-amount |
|---|---|---|---|
| rent, cloud_storage, streaming, debt_repayment, insurance, music_subscription, delivery_membership, education, housing, gym, family_support | 39–211 each | **100%** | 0% |
| salary | 204 | 80.4% | 19.6% |
| utilities, shopping, entertainment, healthcare, groceries, dining, transport | 14–250 each | 0% | **100%** |

For every genuinely fixed-amount bill-like category, the max/min choice is a complete no-op
(there is only one value to choose from) — so uniformity costs nothing there. For every
category that *can* show amount variability when detected as regular (utilities, shopping,
entertainment, healthcare, groceries, dining, transport, and the variable slice of salary),
the max/min choice is exactly where "forecast conservatively" (debit) / "don't assume more
income than confirmed" (credit) needs to apply — and it is category-agnostic by design,
correctly so, since the conservatism principle itself doesn't depend on which category the
series belongs to. **No category was found where max-based conservatism is unjustified or
where a different treatment is needed. No change recommended.**

---

## E. Variable spending (per Part 5 of the request)

No new evidence contradicts the Phase 4 conclusion. Re-affirmed: no aggregate
grocery/transport/dining reservation, no mean/median/percentile reserve, no dining-only
synthetic reserve. Part C above sharpens *why* the current zero-aggregate approach still
under-serves a specific, identifiable subset of users (dense, fragmented-description
spenders) without contradicting the broader finding that an aggregate reservation is net
harmful across the full population.

---

## F. Phase 2 → Phase 3 reconciliation (re-verified, unchanged)

No production file has changed since the original Phase 4 report, so the reconstruction was
re-run to confirm stability rather than to find new information: **19 changed field-instances
across the same 11 samples**, identical to the original Phase 4 finding. 13 trace to the
`_MIN_OCCURRENCES_FOR_FIXED_INTERVAL` bug (Part A), 5 to the deliberate, already-verified
foreign-currency-income fix (`request_25` — now further explained by Part B's dedup bug
sitting on top of it), 1 to `request_24`'s date field (Part C/A territory). No new
reclassification needed; this reconciliation stands.

---

## G. Exact bugs confirmed

1. **Scheduled-vs-projected double counting** (Part B) — a real, generalized structural bug.
   Affects 16% of the real evaluation set, not just foreign-currency users. Verified with a
   synthetic test and a working fix prototype (exact-date + category + direction match,
   dropping the projected occurrence when a real ledger row already represents it).
2. `_MIN_OCCURRENCES_FOR_FIXED_INTERVAL` left at 4 instead of the originally-intended 3 (a
   carry-over from Phase 3/4 — not a new finding, but re-confirmed with much stronger,
   full-dataset-plus-sample evidence this pass, and the earlier proposed 5-day-tolerance dedup
   design was caught and corrected before it could introduce a *new* false-suppression bug
   affecting `request_24`).

## H. Exact claims rejected

1. **"The 3-occurrence threshold naively admits coincidental series"** — true at the
   population level (98.8% of newly-qualifying groups are variable-category with real amount
   variance), but the claim that this is therefore net-harmful is **not supported**: the only
   available ground truth unanimously favors 3, and fleet-wide behavior under 3 shows no
   pathology. Recommendation is still to adopt 3, with the population-level risk explicitly
   named rather than dismissed.
2. **A 5-day (or any nonzero) date-tolerance for the scheduled-vs-projected fix** — rejected;
   produces 25 false-positive suppressions fleet-wide (unrelated coincidental same-category
   events), concretely reproduced as a new bug on `request_24`. Exact-date match only.
3. **Treating `request_24`'s residual `amount_safe_to_pay` gap as a bug in balance
   reconstruction, recurrence detection, FX, or payment-plan logic** — ruled out one by one
   with direct evidence; it is the known, already-flagged variable-spending limitation, not a
   new defect.
4. **Conservative-max scope needing per-category differentiation** — no category was found
   where the current uniform max/min rule is inconsistent with either the category's own data
   behavior or the specification's "forecast conservatively" language.

## I. Recommended fixes, in priority order, with required tests

1. **Fix the scheduled-vs-projected double count** (Part B). In `project_recurring_cashflows`
   (or equivalently, wherever future ledger + projected flows are merged), skip a projected
   occurrence when a real future ledger cash flow of the same category and direction lands on
   the *exact same date* — no tolerance window, no amount-equality requirement. Tests needed:
   - The synthetic 3-settled + 1-scheduled monthly-salary test from Part B (assert the total
     counted on the shared date equals one occurrence, not two).
   - A same-shape test for a **debit** category (e.g. utilities) to confirm the fix is
     symmetric, not credit/salary-specific.
   - A negative test asserting an unrelated same-category event a few days off (different
     amount) is **not** suppressed (guards against re-introducing the 5-day-tolerance false
     positive found on `request_24`).
   - Regression: `request_25` must go from `affordable_later`/`wait` to exactly
     `not_affordable`/`not_recommended`/`none`/blank-date, matching ground truth.
2. **Revert `_MIN_OCCURRENCES_FOR_FIXED_INTERVAL` from 4 to 3.** Tests needed:
   - A constant-value assertion that the fixed-interval and monthly minimums are equal (so a
     future edit to one doesn't silently reintroduce this gap).
   - A `request_02`/`request_03`-shaped regression fixture (3-occurrence variable-category
     series, ~30–40 day gaps, moderate CoV) asserting it is detected and projected.
3. No change recommended for conservative-max scope (Part D) or the variable-spending
   aggregate question (Part E) — both re-confirmed as already correct/already-decided.
4. `request_24`/04/05/13's residual variable-spending gap is intentionally **not** queued as
   an implementation task here — it needs its own dedicated design-and-test pass (a
   category-density-aware recurrence rule), separately scoped and separately validated against
   the full 250-user set before any adoption, consistent with Part E's standing conclusion.

---

**No production code was modified in this pass.** Everything above (the threshold
comparison, the dedup fix prototype, and the request_24 trace) was executed via monkeypatched
constants and standalone functions in throwaway scratchpad scripts, never touching
`code/events.py`, `code/simulate.py`, `code/plans.py`, `code/main.py`, or anything under
`dataset/`. Waiting for review before applying G.1/G.2/I.1/I.2.
