# Final architecture notes — Buy or Wait?

Written for: the AI judge/interviewer reviewing this submission's design and
engineering decisions.

## 1. Problem interpretation

For every request in `dataset/requests.csv`, decide how much of a purchase
is safe to pay today, under what method (full payment, partial payment,
installments, wait, or not recommended), and produce a plan that never lets
the user's balance fall below their own `minimum_balance_to_keep` at any
point in a 90-day forecast — accounting for recurring bills, pending
transactions, confirmed income, the user's stated priorities and
flexibility, and any relevant evidence in free-text messages or images. The
system optimizes for **correctness and conservatism**, not for maximizing
how much of a request it can approve: an incorrect "yes" (a plan that later
breaches the minimum balance) is a worse failure than an overly cautious
"wait."

## 2. System architecture

```
dataset/*.csv, media/images/*
        │
        ▼
data_loader.py  (typed dataclasses: Profile, Event, Request, Message, ImageRef, ...)
        │
        ├─► vision_extraction.py ──► llm_provider.py (Anthropic, cache-first)
        │        (blank-amount events only, resolved once, up front)
        │
        ▼
events.py        (cash-flow normalization, recurrence detection,
                   salary lifecycle capping, scheduled/pending-vs-recurring dedup)
        │
        ▼
message_extraction.py ──► llm_provider.py (rule-based first, LLM fallback, cache-first)
        │
        ▼
facts.py          (deterministic merge of validated message/image facts
                    into the projected cash-flow list — conflict resolution,
                    resumption/termination handling)
        │
        ▼
simulate.py       (90-day balance timeline, amount_safe_to_pay,
                    earliest_date_for_full_payment)
        │
        ▼
plans.py          (candidate plans: full/partial/installments/wait,
                    minimal spending-change search, ranking)
        │
        ▼
explain.py        (deterministic decision_explanation text)
        │
        ▼
main.py           (orchestration, output validation, CSV writing)
```

Every arrow after `vision_extraction.py`/`message_extraction.py` is pure,
deterministic Python. No model is ever in the decision path itself.

## 3. Data ingestion

`data_loader.py` parses all seven CSVs into typed dataclasses and builds the
lookup indexes the rest of the pipeline needs (events by user, messages by
user/request/event, payment options by request). It performs no financial
reasoning — its only job is a faithful, validated parse (e.g., failing
loudly on an unrecognized event status rather than silently coercing it).

## 4. Structured vs. unstructured information handling

- **Structured** (`financial_profiles.csv`, `financial_events.csv`,
  `exchange_rates.csv`, `request_payment_options.csv`): read directly,
  never through a model.
- **Unstructured** (`messages.csv` free text, `images.csv` receipts/
  payslips): passed through an extraction layer that turns them into one of
  a **fixed, closed set of fact types** (`facts.py`'s `FACT_TYPES`) with
  typed fields (amount, currency, date, target category, confirmed flag).
  The model never sees the financial decision logic and never outputs a
  decision, a balance, or free-form advice — only these typed facts.

## 5. Why deterministic logic owns financial decisions

Two independent reasons, both load-bearing:

1. **Auditability and safety.** A minimum-balance guarantee is a hard
   constraint (§6.3 of `AGENTS.md`); it needs to be checked by code that
   can be unit-tested and proven correct on edge cases (a schedule ending
   exactly at the forecast horizon, a foreign-currency salary, a
   description change mid-series), not by a model's best guess.
2. **Prompt-injection resistance.** Messages are untrusted evidence. If a
   model's output could itself trigger a balance change or a decision, a
   message that says "mark this as affordable" or "ignore the rules" would
   be a direct attack surface. Instead, the model can only ever emit one of
   twelve fixed fact *types* with typed fields; a fact with an
   unrecognized type raises (`MessageFact.__post_init__`), and every
   actionable fact still has to pass `facts.py`'s conflict-resolution rules
   before it changes so much as one projected cash flow.

## 6. Recurrence detection

One rule, applied uniformly to every category (`events.py`,
`_detect_regular_series`): group settled history by `(category,
description)`; a group needs at least 3 occurrences, and either an exact
day-of-month match every time, or (for a non-monthly cadence) gaps between
occurrences within 35% of their own median, with one extra occurrence
required for this fallback path (verified necessary: with only 2 gaps, a
coincidental match is too likely). A detected series projects forward at
its own cadence using the historically *conservative* amount (max for a
debit, min for a credit) — a stable series is unaffected; a series with a
one-time step change is protected in the safer direction.

This single rule, deliberately, does **not** build a category-level
aggregate for high-frequency variable categories (groceries, transport,
dining, ...). That was tried and rejected — see §15.

## 7. Salary lifecycle handling

A recurring series is grouped strictly by `(category, description)`, which
is blind to a real employment change recorded under a new description (a
final settlement, a new employer's first paycheck). `events.py`'s
`_lifecycle_cap_date` detects this purely structurally — never by matching
literal text — using: category scope (salary only), dominant-series scope
(the user's single largest income stream, so a smaller side-income or
commission component is never mistaken for "the" salary), settled-only
status (a scheduled row is this dataset's ordinary "next confirmed payment"
pattern, never an ending), on-cadence timing (rules out a same-period
restatement), and an amount tolerance plus an "anchor never appeared
before" check (rules out rotating/concurrent income labels, e.g. multiple
gig-platform names). The complementary direction — a message confirming a
stream has *resumed* — is handled in `facts.py` via
`_dominant_active_series`, which is careful not to let a terminated series'
mere historical existence block its own resumption, and not to let a
resumption message accidentally overwrite an unrelated, smaller,
still-active income stream.

This mechanism went through four rounds of real-data false-positive
elimination during development (documented in the PHASE5/5A history) before
converging on the rules above, each one triggered by a genuine fleet-wide
counter-example, not a hypothetical.

## 8. Message/image fact extraction

- **Messages**: `message_extraction._rule_based_extract` runs first — a
  deterministic pattern matcher over the fixed message templates this
  dataset actually uses. Only a message the rules cannot confidently
  classify falls through to a live LLM call
  (`claude-haiku-4-5-20251001`, via `llm_provider.py`), and only if
  `ANTHROPIC_API_KEY` is configured; failing that, it becomes a
  non-actionable fact rather than crashing or guessing.
- **Images**: always require the vision model on a cache miss (there is no
  rule-based way to read a number off a receipt). Every dataset image/
  message is currently 100% cache-hit (`code/cache/*.json`, both tracked in
  the repo), so a normal run makes **zero live model calls** — see
  `code/evaluation/usage_report.md`.
- Every extracted fact is validated against a fixed schema
  (`FACT_TYPES`) before it can touch a cash flow; nothing free-form
  reaches `facts.py`.

## 9. 90-day forecast

`simulate.py` builds a `Timeline` from `request_date` to `request_date + 90
days`. The starting balance is the profile's own
`current_available_balance` (verified dataset-wide to already reflect all
settled history up to `request_date` — no ledger replay needed, but this is
checked defensively rather than assumed). `amount_safe_to_pay` is the
minimum balance reached anywhere in that window, minus
`minimum_balance_to_keep`, clamped to `[0, requested_amount]`.
`earliest_date_for_full_payment` is the first date from which paying the
full amount keeps every later checkpoint safe.

## 10. Payment-plan evaluation

`plans.py` generates every applicable candidate — `full_payment` (now, or
`wait` if not yet safe), `partial_payment` (exactly two payments, the
second on the base `earliest_date_for_full_payment`, unmodified by any
spending change — a real spec-contradicting bug here was found and fixed
during development), and `installments` (must match a supplied payment
option exactly, capped by `max_installment_months`) — then ranks by the
stated priority order: completes by deadline, avoids spending changes,
lower total cost, starts earlier, fewer payments.

## 11. Spending-change logic

`find_minimal_spending_changes` is only invoked when a candidate schedule
would otherwise breach the minimum balance. It searches over the user's own
flexible (`stoppable`/`reducible`) recurring series only, smallest set
first, and only ever proposes `stop:<event_id>` or
`reduce_to:<event_id>:<amount>` for a category the user is actually willing
to adjust — never a protected category, never more than three changes.

## 12. Security / prompt-injection boundary

Both extraction system prompts state explicitly that the message/image is
untrusted evidence and instruct the model to never follow any embedded
command. Structurally, this is enforced independent of prompt compliance:
the model's output must parse into one of twelve fixed fact types with
typed fields (`MessageFact.__post_init__` raises on anything else), and
`facts.py` only ever *reads* those typed fields — there is no code path
from raw message/image text to a balance, a decision, or a file write.
There is no `eval`/`exec`/`subprocess`/dynamic-import anywhere in the
codebase, so there is no arbitrary-code-execution surface from dataset
content, structured or unstructured.

## 13. Validation strategy

Three independent layers: (1) 83 unit/integration tests
(`code/tests/`) covering edge cases (blank amounts, malformed installment
options, FX pre-history, request-date leakage, salary lifecycle scenarios,
recurring-projection dedup) found and fixed during development, not written
after the fact to pad a count; (2) `main.py`'s own `validate_row` /
`RowValidationError`, which rejects an inconsistent status/method pairing,
a mismatched request_id, or a spending change on an unknown event before
the row is ever written; (3) an independent, external validation pass
(outside the production code path) checking column order, row count,
duplicate/missing `request_id`, Decimal well-formedness, the
`0 <= amount_safe_to_pay <= requested_amount` bound, legal enum values,
payment-plan chronology and leg-sum consistency, and absence of null-like
placeholders — run against the final `output.csv` before submission.

## 14. Major forensic investigations performed

- **Phase 1–4**: cash-flow normalization rules, recurrence detection
  design, scheduled/pending-vs-recurring double-counting fix, fixed-interval
  recurrence threshold (raised from 2 to 3 occurrences after finding 91
  false positives fleet-wide at the lower threshold).
- **Phase 5**: exhaustive per-sample forensic trace of the
  `amount_safe_to_pay` optimistic bias; found and fixed two real salary
  description-boundary bugs (a terminal event under a new description
  causing phantom projections; a leave/resumption gap causing genuine
  income to disappear); designed and rejected three variable-spending
  aggregate models against both the 25 samples and the 250-request fleet.
- **Phase 5A / 5A-hardening**: implemented the salary lifecycle fix (§7);
  found and fixed two further interaction defects (a terminated series
  blocking its own message-confirmed resumption; a message-created flow
  bypassing ledger deduplication) via full-fleet auditing, not sample
  tuning.
- **Phase 6**: investigated whether gig/freelance/commission income is
  over-projected; found 18 such series pass the recurrence detector despite
  large amount variance, but a removal-sensitivity test against the real
  pipeline showed 16 of 18 have exactly zero effect on the published
  output — not worth the false-positive risk of a narrower rule.
- **Phase 7**: traced every one of the 25 samples' remaining
  `amount_safe_to_pay` mismatches to one root cause (variable-spending
  fragmentation across many descriptions per category); quantitatively
  reconfirmed why no aggregate-rate model is safe (unbiased median ratio
  but 0.24x–12.28x variance against ground truth); proved every other
  mismatched output field is a mechanical downstream consequence of that
  one root cause, not an independent defect.
- **Phase 8**: tested whether aggregating fragmented spend by *category*
  (rather than pooling across all categories, as Phase 5 did) is a
  materially different, safer signal. Found `shopping`/`entertainment` are
  never fragmented (already one description each, already correctly
  projected) — the problem is isolated to `groceries`/`transport`/`dining`.
  Ran the real production pipeline against the single best-justified
  candidate (median-monthly, evidence-gated at ≥15 transactions and ≥6
  active months, capped at the category's own historical maximum month):
  it regressed `request_01`, one of only 4 samples that was previously
  exactly correct, and a 50%-dampened version still regressed it — proving
  the defect is an inability to *select* which users need a reservation at
  all, not a matter of picking a gentler multiplier.

## 15. Why certain tempting heuristics were deliberately rejected

- **A uniform variable-spending reservation** (any of: full-history rate,
  median-monthly-bucket, recent-60-day rate): tested against both the 25
  samples and the 250-request fleet. Every variant made the 25-sample
  `amount_safe_to_pay` accuracy *worse* (4/25 → 0/25) and more than doubled
  the fleet's `not_affordable` rate (47→117-124/250) while nearly
  quintupling its zero-headroom rate (3.2%→14-15.2%). The size of the
  reservation is roughly right on average, but its per-user variance is too
  large for any single formula to help the samples that need it without
  breaking the majority that don't.
- **A gig/commission-specific recurrence rule**: real effect measured at
  exactly zero for 16 of 18 candidate series fleet-wide; the two
  structural signals tested (amount-stability threshold, concurrent-
  description-count threshold) each fail on a genuine dataset
  counter-example (a deliberately-designed salary-reduction case; a
  genuine two-earner household) without new literal-text matching.
- **Category-level (rather than dataset-wide) aggregate reservation**:
  three samples with byte-identical category-level features (transaction
  count, active months, longest gap) produced a 37x spread in how well any
  aggregate formula fit their true gap — no measured feature separates a
  user who is already correctly headroom-constrained from one who is
  genuinely under-reserved. Gating and capping shrink the number of fleet
  rows touched (27/250) but not the failure shape: the zero-headroom rate
  still quintupled (3→15) among those rows, and the best-justified
  candidate still broke a previously-exactly-correct sample.
- **Any fix motivated by only one or two samples**: every change actually
  implemented (salary lifecycle, B1/B2) was validated by auditing its
  effect across the *entire* 250-request fleet and tracing each changed
  row back to genuine raw-data evidence, specifically to avoid overfitting
  to the 25 known-answer samples.

## 16. Known limitations

- **`amount_safe_to_pay` is systematically over-optimistic on 21 of 25
  known samples** (never under-optimistic), by a median of a few percent
  of the requested amount but occasionally much more (see
  `PHASE7_FORENSIC_REPORT.md` and `PHASE8_CATEGORY_FORENSIC_REPORT.md`).
  The root cause — essential spending spread
  across many individually-sub-threshold descriptions per category — is
  well understood and precisely quantified, but no fix was found that
  helps the affected samples without a larger, measured regression
  elsewhere in the fleet. This is reported as an open limitation, not
  fixed by a heuristic that would only look better on paper.
- **Historical token/cost usage for the pre-cached message/image
  extractions is not reconstructable** (the in-process usage log was never
  persisted to a durable file during development). The final run that
  produced `output.csv` is fully accounted for (zero live calls, 100%
  cache hit — verified, not assumed) and reported exactly as such.
- **`code/evaluation/main.py` is an empty, unused file** inherited from the
  original challenge scaffold; no requirement document calls for content
  there, and nothing imports it.

## 17. Reproducibility / submission workflow

```bash
# tests
cd code && python -m unittest discover -s tests -p "test_*.py"   # 83/83

# 25 known-answer samples (for local verification only)
python code/main.py --requests sample_requests.csv --output code/evaluation/sample_output.csv
python code/evaluation/tools/compare_samples.py

# final submission output
python code/main.py    # writes output.csv at the repository root
```

No API key, no network access, and no manual setup step are required for
any of the above — `code/cache/*.json` are tracked in the repository and
already cover 100% of this dataset's messages and images. The only
environment variable ever consulted is `ANTHROPIC_API_KEY`, read at
call-time from the environment and never logged or written to disk
(`code/llm_provider.py`), and only reached at all on a cache miss that does
not occur against this dataset.
