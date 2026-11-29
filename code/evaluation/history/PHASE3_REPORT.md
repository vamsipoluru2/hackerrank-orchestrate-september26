# Phase 3 — Correctness-Hardening Audit: Findings

Scope: verify every OpenCode audit hypothesis against AGENTS.md,
problem_statement.md, the actual code, and the actual dataset before acting
on it; fix what the evidence supports, reject what it doesn't, and never
tune to the 25 samples. Files touched: `code/events.py`, `code/plans.py`,
`code/simulate.py`, `code/fx.py`, `code/main.py`. No file under `dataset/`
was touched; no request/user id is referenced anywhere in the fixes.

## How to reproduce

```
cd code && python -m unittest tests.test_edge_cases tests.test_message_image_facts tests.test_hardening -v
python code/main.py --requests sample_requests.csv --output code/evaluation/sample_output.csv
python code/evaluation/tools/compare_samples.py
```

---

## A. Bugs fixed

1. **Partial-payment second-leg date (CRITICAL).** problem_statement.md is
   exact: the second leg is paid on `earliest_date_for_full_payment` --
   the *base*, independent field, computed on the *unmodified* forecast.
   Confirmed against the dataset's one partial_payment sample
   (`request_19`): its second leg date is exactly its
   `earliest_date_for_full_payment` value. `plans.py` was instead
   re-deriving a second date from a timeline with the first payment
   already deducted -- a different number whenever the deduction shifted
   which date first became safe. Fixed to use `base_earliest_full_date`
   directly; `validate_row` now asserts this exactly.

2. **Request-date leakage.** `build_user_financials`/`_detect_regular_series`
   had no lower/upper bound tying recurrence detection to the request being
   evaluated -- they used *all* of a user's settled history regardless of
   date. In the real dataset this never surfaces (every user has exactly
   one request, and settled history is already <= that request's own
   date), but the architecture itself didn't enforce it. Fixed: both
   functions take an explicit `as_of_date`, filter settled history to
   `event_date <= as_of_date`, and `main.py`'s financials cache is now
   keyed by `(user_id, request_date)`, not `user_id` alone. Verified with
   a synthetic fixture: a subscription's 3rd occurrence, settling after an
   earlier request's own date but before a later request's, is invisible
   to the earlier request's recurrence detection and visible to the later
   one's.

3. **`settlement_date=None` could crash.** Only `investment_valuation`
   rows have a null `settlement_date` in the supplied dataset, and they
   were already filtered out before reaching the conversion line -- but
   nothing stopped a differently-shaped null from crashing
   `normalize_event`. Fixed with an explicit, documented fallback to
   `event_date` (verified: `event_date == settlement_date` in 8788/8796,
   essentially all, of this dataset's settled bill-like events, so this
   is not a guess but the dataset's own overwhelming norm).

4. **Foreign-currency income was blanket-excluded from recurrence
   detection.** This Phase 1 rule (justification: "foreign income is less
   certain") was checked against the two actual foreign-income cases in
   the dataset and found unsupported: both are 5-6 months of settled,
   identical-day-of-month, identical-amount salary -- exactly as regular
   as any domestic salary, by the same test already applied to everything
   else. The exclusion had no basis beyond "it happened to fix one
   sample's direction," which is precisely the kind of sample-fitting this
   audit was asked to avoid. Removed; foreign income is now detected and
   projected by the identical rule as domestic income, converted at each
   projected occurrence's own settlement-date rate. An irregular foreign
   credit is still excluded, for the same reason an irregular domestic one
   would be -- verified with a synthetic irregular-foreign-income fixture.

5. **Installment schedules extending past the 90-day forecast window were
   silently approved as safe.** Found by running the full 250 real
   requests (not just the 25 samples) through the hardened validator:
   `request_244`'s chosen installment schedule had a payment beyond
   `window_end`, and `is_payment_schedule_safe` never actually checked
   that payment (it only iterates checkpoints inside the window; a
   later-dated payment was folded into a trailing accumulator without any
   balance check). Fixed: any schedule with a payment past `window_end` is
   now `False` (unverifiable, not "safe") rather than silently unchecked.
   This is exactly the kind of bug the "run against the full 250, not just
   the samples" step exists to catch.

6. **Spending-change suppression missed matching *ledger* occurrences.**
   `_apply_changes_to_future_flows` only matched `reference_event_id`,
   which is set only on *projected* cash flows. A real future *scheduled*
   ledger row for the same series (not merely a projection) would not have
   been stopped/reduced. Fixed to also match by `(category, description)`
   against the targeted series -- the same join key recurrence detection
   itself uses, never a fuzzy amount-based guess. Regression-tested with a
   synthetic scheduled-ledger occurrence of a stopped subscription.

7. **Spending-change rescue was hardcoded to "full payment today" only.**
   Generalized `find_minimal_spending_changes` to accept an arbitrary
   payment schedule to rescue, and wired it into the `installments`
   candidate path: the supplied option's schedule is never altered, but a
   spending change can legitimately make that fixed schedule safe against
   the forecast. `partial_payment` and `wait` were deliberately **not**
   given a spending-change variant -- see item B.3.

8. **Malformed installment options could crash or misbehave.** A
   zero/negative `number_of_payments` would build an empty schedule and
   then crash on `schedule[-1]`; a zero/negative `payment_frequency_days`
   would produce a schedule that never advances or runs backwards. Both
   are now skipped as malformed rather than crashing or being silently
   accepted.

9. **Output validation was materially under-specified.** `validate_row`
   now additionally checks: the output column set/order exactly, the
   row's own `request_id` matches, `recommended_payment_method` is
   compatible with `payment_methods_user_will_consider`,
   `affordability_status`/`recommended_payment_method` pairs are from an
   explicit allowed-combinations table, every `payment_plan` entry parses
   as a valid `YYYY-MM-DD:positive-amount`, an `installments` plan
   reproduces a *supplied* option's schedule exactly (date-for-date,
   amount-for-amount), a `partial_payment` plan's two legs match the
   spec's exact structure (enforces fix #1), every `payment_plan` stays
   within the 90-day window, and every `spending_changes_needed` action
   targets an event that is actually the anchor of a detected recurring
   series with the right flexibility and the user's actual willingness for
   that category. An invalid row now raises immediately during generation
   rather than shipping silently -- verified this doesn't fire spuriously
   across the real 250-request run before being adopted.

10. **Money precision.** Decimal division that doesn't terminate in base
    10 (e.g. inverting a rate the dataset only supplies in one direction,
    such as `1/0.92`) was reaching arithmetic unrounded; nothing collapsed
    it before the CSV. All internal arithmetic is unchanged (still full-
    precision Decimal throughout `simulate.py`/`plans.py`/`facts.py`); one
    documented point (`quantize_money`, called once per output field) now
    rounds every monetary output to standard 2-decimal-place currency
    precision, with `amount_safe_to_pay` specifically using `ROUND_DOWN`
    (re-clamped to `[0, requested_amount]` afterward) so rounding can only
    ever move it down, never overstate the proven-safe amount. Because
    this rounding happens once, before `plans.py` ever computes a
    `partial_payment`'s "remaining" leg, the two legs are guaranteed to
    sum to `requested_amount` by construction, not by coincidence.

## B. Bugs rejected (hypothesis checked, not supported)

1. **Raising the fixed-interval minimum occurrence count (3 to 4).** This
   was actually *tried* first, on the a priori statistical argument that
   2-gap regularity is weak evidence (verified: 91 variable-category series
   were being detected fleet-wide from exactly 3 occurrences). Reverted
   after checking its real effect: it removed genuine, non-noise bill-like
   debit series that happened to have only 3 occurrences in this dataset's
   ~6-month window, making several requests falsely look more affordable
   (dates moved earlier, the wrong direction). The a priori argument didn't
   survive contact with the data; kept the minimum at 3, uniformly.

2. **"`not_affordable` must always report an empty
   `earliest_date_for_full_payment`."** This was the audit's implicit
   framing (and this session's own first attempt at strengthening
   `validate_row`) -- rejected after re-reading problem_statement.md,
   which explicitly defines `earliest_date_for_full_payment` as measuring
   "financial capacity independently of the user's payment-method
   preferences," and after finding a concrete real case: `user_10` does
   not accept `full_payment` in `payment_methods_user_will_consider`, so
   `wait`/`affordable_later` is correctly ineligible for them even when a
   genuine capacity date exists -- exactly the scenario the spec's own
   worked example describes. All 25 known samples happen to pair
   `not_affordable` with an empty date, but asserting that as a general
   rule would reject a spec-valid row shaped like `user_10`'s. Not
   enforced.

3. **"`partial_payment` + spending change" and "`wait` + spending
   change."** Explicitly requested for testing by the audit; checked
   against the spec and rejected. Both methods' reported numbers
   (`amount_safe_to_pay`, `earliest_date_for_full_payment`) are spec-
   defined as computed "before optional spending changes," on the
   unmodified forecast -- there is no coherent second variant of either
   plan that uses *different* numbers than what those already-independent
   fields report. `installments` differs structurally (its schedule is
   fixed by the supplied option regardless of spending changes, so a
   change only ever affects whether that fixed schedule is *safe*, never
   what it reports) -- see fix A.7.

4. **Weekend/holiday-shift tolerance for monthly cadence detection.**
   Checked directly: across all 1672 real `(category, description)` groups
   with 3+ occurrences in bill-like categories, zero show a near-miss (1-3
   day) day-of-month drift. The dataset simply doesn't exhibit this
   behavior, so adding a tolerance band would be an unsupported heuristic,
   not a data-grounded fix. Exact day-of-month match, unchanged.

5. **Reformulating the `max_installment_months` duration formula.** Kept
   the existing interpretation (span from first to last payment, divided
   by 30) -- the spec gives no explicit formula, no sample exercises the
   exact month-boundary, and every option in the real data is either far
   under or far over any user's cap, so the count-based alternative
   (`number_of_payments × frequency / 30`) was checked and gives identical
   accept/reject outcomes everywhere it's been observed. Documented as the
   chosen interpretation rather than silently assumed.

## C. New tests added

`code/tests/test_hardening.py`, 20 tests, one class per audited item:
`PartialPaymentDateTests` (2), `RequestDateLeakageTests` (2),
`SettlementDateFallbackTests` (2), `ForeignCurrencyIncomeTests` (2),
`FxPreHistoryTests` (1), `SpendingChangeGeneralizationTests` (2),
`MalformedInstallmentTests` (2), `OutputValidationTests` (4),
`MoneyPrecisionTests` (3). Combined with the 10 Phase 1 and 13 Phase 2
tests (re-verified unaffected), **43/43 tests pass**.

## D. 25-sample comparison, before vs. after this phase

| Field | Before (Phase 2 final) | After (Phase 3 hardening) |
|---|---|---|
| amount_safe_to_pay | 4/25 | 4/25 |
| affordability_status | 18/25 | 17/25 |
| recommended_payment_method | 20/25 | 19/25 |
| payment_plan | 16/25 | 14/25 |
| earliest_date_for_full_payment | 11/25 | 7/25 |
| spending_changes_needed | 22/25 | 22/25 |
| **Fully correct** | **4/25** | **4/25** |

The **decrease** in several fields is the direct, expected, and accepted
consequence of removing two rules that were not spec-supported (B above
would have called them "unsupported" whether or not they happened to help
the sample score): the foreign-currency exclusion (A.4) and the
`not_affordable`-implies-empty-date assumption (A.9/B.2). Per this
session's explicit instruction not to tune to the 25 samples, both were
removed once the evidence went against them, even though doing so cost
sample-comparison points. `request_25` (the foreign-income sample) and
`request_24`/`request_10` (where the independent `earliest_date` field
now correctly surfaces regardless of status) account for nearly all of the
drop. **Fully-correct count is unchanged.** This phase's 10 genuine bug
fixes (A.1, A.3, A.5-A.10) either don't manifest on these particular 25
samples (request-date leakage, settlement_date=None, malformed options,
ledger-suppression, deadline/validation tightening -- none of the 25 hit
those conditions) or were already latent/inert on them.

## E. Remaining systematic mismatches

Unchanged from Phase 1/2: nearly every remaining mismatch traces to the
same open question -- how much to conservatively reserve for high-
frequency, individually-irregular "essential variable" spending
(groceries/transport/dining/shopping/entertainment). This phase explicitly
did not touch that calibration, per instruction. `request_19`'s method
choice (installments picked over the expected partial_payment) is a
downstream symptom of the same issue: `amount_safe_to_pay` saturates at
`requested_amount` when headroom is over-generous, which makes
`partial_payment` ineligible by its own strict-inequality eligibility rule
(`0 < amount_safe_to_pay < requested_amount`) rather than a ranking bug.

## F. Unresolved ambiguity to investigate before final 250-row generation

1. **The variable-spending calibration question itself** (Phase 1/2's
   flagged item) is still open and is the single biggest lever left on
   overall accuracy. Explicitly out of scope for this phase.
2. **Span vs. count formula for `max_installment_months`** (B.5): both
   formulas agree on every case observed so far, but neither is spec-
   mandated; worth a full-250 spot check for any option where they'd
   actually disagree before relying on it further.
3. **`earliest_date_for_full_payment` independence** (A.9/B.2) is now
   enforced as spec-correct behavior, but it means a `not_affordable` row
   can carry a non-empty date whenever a user's preferences exclude every
   method that could act on a real capacity date. This is a legitimate
   behavior change from Phase 1/2's (incorrect) assumption and should be
   sanity-checked against a few more `not_recommended`/preference-excluded
   cases in the real 250 before final submission, since it's new and only
   directly tested against one synthetic fixture plus `user_10`.
4. The full 250-request run was re-verified error-free (0/250 exceptions,
   0/250 validation failures) with every fix in this phase active, but
   that only proves the pipeline *runs* cleanly end to end -- it says
   nothing about numeric accuracy against the hidden ground truth, which
   remains bounded by item 1 above.

No LLM/VLM logic was added or changed this phase; the security boundary
(untrusted text/image -> fact extraction -> schema validation ->
deterministic engine -> decision) is unchanged, and nothing in this
phase's fixes touches `message_extraction.py` or `vision_extraction.py`.
