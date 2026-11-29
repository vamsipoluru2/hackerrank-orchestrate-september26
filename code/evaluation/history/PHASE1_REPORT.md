# Phase 1 — Deterministic Financial Engine: Findings

Scope: `code/data_loader.py`, `code/fx.py`, `code/events.py`, `code/simulate.py`,
`code/plans.py`, `code/explain.py`, `code/main.py`. No messages, images, or
LLM/VLM calls. Structured data only (`financial_profiles.csv`,
`financial_events.csv`, `exchange_rates.csv`, `request_payment_options.csv`,
and `requests.csv`/`sample_requests.csv`).

## How to reproduce

```
python code/main.py --requests sample_requests.csv --output code/evaluation/sample_output.csv
python code/evaluation/tools/compare_samples.py
```

`code/evaluation/tools/debug_request.py <request_id>` dumps one request's detected
recurring series, projected cash flows, and day-by-day balance checkpoints
against `sample_requests.csv` -- used throughout this investigation.

## Current sample accuracy (25/25 solved examples)

| Field | Match |
|---|---|
| `amount_safe_to_pay` (±0.05 tolerance) | 4/25 |
| `affordability_status` | 18/25 |
| `recommended_payment_method` | 20/25 |
| `payment_plan` | 16/25 |
| `earliest_date_for_full_payment` | 11/25 |
| `spending_changes_needed` | 22/25 |
| **All 6 fields exactly** | **4/25** |

## Bugs found and fixed during this investigation

1. **Calendar day-of-month drift.** Recurring bills (rent, utilities,
   salary, subscriptions, ...) land on the *same calendar day every month*,
   not a fixed day-count interval. Projecting with a fixed interval (e.g. a
   30-day step derived from the median historical gap) drifts against real
   months (28-31 days) and compounds over multiple projected cycles within
   the 90-day window -- this was shifting `earliest_date_for_full_payment`
   by anywhere from 1 day to a full month. Fixed by detecting a
   `monthly_day_of_month` cadence (identical day-of-month across every
   historical occurrence) and projecting with calendar-correct month
   addition (`events.add_months`) instead of a day-count step.

2. **False-positive recurrence on 2-occurrence series.** With only one gap
   between two dates, "regularity" (deviation from the median gap) is
   trivially zero, so several genuinely one-off variable-category
   transactions that happened to occur exactly twice (a fuel refill, a taxi
   ride) were being detected as recurring series and projected forward.
   Fixed by requiring at least 3 occurrences (2 gaps) before a fixed-interval
   series is accepted.

3. **Foreign-currency income should not be extrapolated.** Two users in the
   dataset (`user_25`, `user_39`, and likely others in the hidden 250) have
   salary paid in a currency other than their home currency. Extrapolating
   that income forward via the same pattern-detection used for domestic
   recurring bills produced a balance ~4x too high for `request_25` and
   flipped a `not_affordable` case to `affordable_later`. Restricting
   recurring-series detection so that foreign-currency **credits** are never
   projected past what the ledger already explicitly supplies (a real
   settled/scheduled/pending row) fixed this and is consistent with "do not
   invent unsupported future income" for a materially less certain income
   source.

## The central open question: essential variable spending

The dataset instructs forecasting essential *variable* spending (groceries,
transport, dining, shopping, entertainment) "conservatively." Two clean
strategies were tried and directly A/B tested against all 25 samples:

- **No reservation at all** (only project categories with a clean, provable
  recurring pattern -- which these never show, even per-description: gaps
  vary by 2-10x with no consistent cadence). Result: **4/25 fully correct**.
- **A category-level conservative aggregate** (historical total spend in the
  category divided by the user's full observed history span, projected as a
  monthly lump reservation). Result: **1/25 fully correct** -- it recovered
  one sample's date exactly (`request_18`) but flipped several clearly
  `affordable_now` samples to false `not_affordable` results (`request_01`,
  `request_09`, `request_12`), a net regression.

Neither extreme is right, and they fail on *different* users: some users'
true answers tolerate large, un-reserved variable spending relative to
their balance (`request_01`); others need some reservation the "no
aggregate" model doesn't provide (`request_18`, and this is very likely the
same reason several `wait`/`affordable_later` samples still come back as
`affordable_now`/`full_payment`, and why the `spending_changes_needed` cases
`request_06`/`request_11`/`request_21` never trigger the change search --
our headroom estimate is a bit too generous for full payment to look unsafe
in the first place). No simple, generalizable rule that reconciles both
directions was found under the time available for this phase. Per the
instruction not to hand-tune against individual sample requests, the "no
reservation" state was kept (it is the better-performing, simpler, more
defensible default) and this is flagged as the primary open item rather
than papered over with a rule fitted to 2-3 samples.

Nearly every remaining field mismatch across the 25 samples traces back to
this one open question (the headroom the engine computes runs consistently
a little too generous), rather than to 25 independent bugs -- which is a
reasonable sign the surrounding architecture (FX, event normalization,
fixed-bill recurrence, plan generation/ranking, spending-change search,
output formatting/validation) is sound.

## Unexpected-expense policy and regression tests

`request_type` (`emergency_expense`, `travel`, `purchase`, ...) is
descriptive only -- confirmed by grep, it is read nowhere in `simulate.py`
or `plans.py`. An emergency or travel request goes through the identical
90-day safety check, candidate generation, and ranking as any other
request; it never bypasses `minimum_balance_to_keep` and never forces
`affordable_now`. A future unusual expense only ever enters the forecast
when it is a real `financial_events.csv` row (settled/pending/scheduled,
reserved on its settlement date like anything else); nothing is invented
for a category just because it sounds unusual, and nothing is invented from
a message that only describes something as possible/tentative (message
parsing itself is Phase 2 -- this phase's guarantee is that the
deterministic layer underneath never fabricates a cash flow on its own,
which is what Phase 2's fact-extraction will build on).

`code/tests/test_edge_cases.py` (10 tests, run with
`cd code && python -m unittest tests.test_edge_cases -v`) locks this in with
synthetic, dataset-independent scenarios:
`RequestTypeInvarianceTests` (emergency/travel/purchase/other all decide
identically given identical financials; an emergency request that would
breach the minimum is constrained exactly like a non-emergency one),
`ConfirmedFutureExpenseTests` (a scheduled repair and a disputed-but-pending
charge are both correctly reserved), `SpeculativeExpenseTests` (no ledger
row means no reservation; cancelled/failed rows and pending credits are
excluded), and `EmergencyBreachesMinimumBalanceTests` (an emergency request
is capped by the minimum balance, and any recommended plan still respects
it).

## Verified robust

- Deterministic engine runs cleanly (no exceptions, no output-validation
  failures) across **all 250 real evaluation requests** in
  `dataset/requests.csv`, not just the 25 samples.
- `0 <= amount_safe_to_pay <= requested_amount` holds for every row.
- Balance-at-`request_date` reconstruction needs no historical ledger
  replay: verified for all 275 users that every `settled` event's
  settlement_date is on/before that user's own `request_date`, and every
  `pending`/`scheduled` event's is strictly after -- so
  `current_available_balance` already *is* the balance at `request_date`.
- The 16 blank-amount events (image-only, unresolved in Phase 1) do not
  crash or corrupt the ledger; they are simply excluded pending Phase 2.
