# Structured adapter V1

`structured_adapter.evaluate_snapshot(snapshot)` accepts a JSON-shaped in-memory
dictionary and returns a new JSON-serializable dictionary. Import it with
`code/` on Python's module path. Its default planner mode is off.

```python
from structured_adapter import evaluate_snapshot

result = evaluate_snapshot(snapshot)
if result["outcome"] == "completed":
    decision = result["decision"]  # can legitimately be not_affordable
else:
    fields = result["error"]["fields"]  # no financial verdict
```

The base request/response examples and ownership design are in
`product/docs/engine-integration.md`. Schema version is `1.0`, engine version is
`structured-v1.1.0`, and capability is `structured_full_payment_v1`. This is an
in-memory entry point. The [private service](ENGINE_SERVICE.md) exposes the
adapter to the Java client used by the website's forecast endpoint.

## Explicit guards resolving gaps in the proposed contract

- Future scheduled credits count only with `confirmation: "confirmed"` and
  **`income_kind: "salary"`**. Missing future income type returns incomplete.
  Bonus, commission, refund, investment gain, and other future income are
  excluded until settled, with a warning. Pending/unconfirmed/today-or-overdue
  unsettled credits never increase cash. Settled income must already be in the
  observed balance; it is not added again or projected into another payday.
- Missing `coverage.same_day_cash_flow_ordering`, or `intraday_order_required`,
  selects conservative checking: supplied future debits run before that day's
  credits. Missing acknowledgement alone never makes input incomplete. A reserve
  breach before a credit cannot be repaired by netting it. A discretionary later
  purchase can follow that day's actually settled salary, provided earlier
  obligations already preserved the reserve. Input array order is irrelevant.
  This is a date-only policy, not a claim to know bank transaction timestamps.
  Explicit `daily_netting_confirmed` enables daily netting and always adds
  `same_day_flows_netted_as_confirmed` to warnings. The default adds
  `same_day_debits_before_credits`.
- The adapter also applies the existing `is_payment_schedule_safe` check to a
  selected plan across the entire window, including before a wait date.
  An after-deadline capacity date is returned separately from the payment plan.

These are conservative capability guards, not inferred income or event timing.
Other future-income classes and actual intraday timestamps need a separately agreed
contract. Unknown fields are rejected so deferred features cannot be silently
ignored. Supported home currencies are INR, USD, EUR, ZAR, IDR; every event must
use that same currency. No exchange-rate conversion is attempted.

## Input and result rules

- Money is an unsigned decimal string with at most 17 integer and two fractional
  digits; no float, exponent, NaN, infinity, whitespace, or implied zero.
  Balance/reserve may intentionally be zero. Purchase/event amounts must be
  positive. Normalization can produce a negative effective opening balance;
  this is a valid unfavorable financial position.
- Request date and same-date balance observation are explicit ISO dates;
  assembly time is an explicit UTC ISO timestamp. The clock is never read by
  calculation. The deadline is required within the fixed 90-day horizon.
  A later capacity date is informational and has an empty payment plan.
- Explicit settled-cash basis, essential/expected-debit coverage through day 90,
  and a real event list (possibly empty) are required. Historical settled events
  must be included in the balance; unsettled events must not be included.
- Confirmed same-day/overdue unpaid debits are reserved once at opening. Future
  flows run on days 1..90 inclusive. Later events are excluded with a warning.
  Confirmation, balance inclusion, missing amounts/dates, or expense coverage
  that cannot be understood returns incomplete, not an unsafe financial guess.
- Debit-first checkpoints, optional daily netting and reserve checks reuse the simulator. Full payment
  now/later and `not_affordable` are supported. Recurrence inference,
  installments, partial payments, spending changes, and FX are outside this contract.
  The optional planner receives only engine-validated purchase options.
- Input problems return `inputs_incomplete`, `invalid_input`, or
  `unsupported_capability`, always with `decision: null`. Errors include fixed
  field paths/reasons without echoing submitted values. Unexpected engine
  exceptions propagate for the separate service boundary to handle as a service
  failure; they are never converted into “not affordable”.
- Successful results have decimal-string amounts, ISO dates, arrays for plans
  and spending changes, limitations, warnings, and a `normalization` object:
  effective opening balance, reserved opening-debit IDs, and excluded IDs.
  The raw snapshot remains unchanged. Each call has fresh financial objects and
  a fresh Decimal context (precision 64); no cross-request caches are involved.
- Inputs are bounded to 1 MiB JSON encoding and 1,000 events. Bounded text and
  reference IDs are enforced. Transport deadlines, process isolation, service
  authentication belong to the HTTP layer; owner authorization remains Java's role.

## Code boundaries and verification

`decision_core.py` owns deterministic timeline/plan selection, typed
`DecisionEvaluation`, legacy formatting, and row validation. `main.py` retains
CSV loading, extraction, recurrence preparation, CLI flags, and CSV writes, and
re-exports existing helper names used by the tests. The adapter imports the
core directly, not the CLI or extraction pipeline.

Run from the repository root:

```powershell
python code/tests/run_offline.py --pattern test_structured_adapter.py
python code/tests/run_offline.py
```

The offline runner blocks model calls and redirects extraction caches to a
temporary directory, checking that submission/cache file hashes remain intact.
CSV compatibility tests run both `main.run` and actual CLI argument processing
against existing sample inputs, with output only in temporary directories.
They match the existing 25-row fixture (normalizing its CRLF to the CLI's LF).
Before refactoring, the current sample run was additionally captured and matched
byte-for-byte after refactoring. These are compatibility checks, not evidence of
correct predictions on unseen requests.

The website's [financial facts API](../../product/docs/FINANCIAL_FACTS.md) supplies
owner-scoped data for the structured evaluator.
