# Website and engine API

Spring Boot authenticates account-scoped requests, reads financial facts from PostgreSQL, and assembles a fresh snapshot. It calls the private Python engine and validates the response before storing a completed forecast with its original inputs.

| Interface | Purpose |
| --- | --- |
| `/api/auth/*` and Google OAuth | Account, password, email verification, OTP, session refresh, and logout |
| `/api/v1/financial-facts/*` | Balance observation, coverage, records, and readiness preview |
| `POST /api/v1/engine-decisions` | Evaluate a purchase against saved facts and save a validated result |
| `GET /api/v1/engine-decisions` and `GET /api/v1/engine-decisions/{id}` | List or open forecasts owned by the current account |
| `/api/decisions/check` and `/api/decisions` | Legacy calculation returns HTTP 410. Legacy owner-scoped history is readable. |
| `POST /internal/engine/v1/decisions` | Private Python endpoint authenticated with a shared service token |

[Auth configuration](../backend/README.md) ? [Financial facts](FINANCIAL_FACTS.md) ? [Forecast routes and transactions](ENGINE_DECISIONS.md) ? [Java HTTP client](ENGINE_CLIENT.md)

## Private contract

The wire schema is `1.0`, the engine identifier is `structured-v1.1.0`, and the capability is `structured_full_payment_v1`. Money is decimal text with at most 17 whole digits and two fractional digits. Cash dates use `YYYY-MM-DD` and assembly timestamps use UTC ISO format. The request needs a saved balance observation and basis, same-currency dated events, and confirmed coverage through day 90.

The adapter validates salary evidence, reserves unpaid same-day and overdue debits at opening, and checks same-day debits before credits by default. Explicit daily netting adds a warning. The website supports full payments only and accepts supplied dated flows. The CSV workflow has a separate evidence and payment-option contract. [Adapter rules](../../code/docs/STRUCTURED_ADAPTER.md) ? [Service authentication, limits, and errors](../../code/docs/ENGINE_SERVICE.md)

The optional `planner` reports the selected timing. Its choices are
`earliest`, `deadline`, and `defer` from the options verified by the
engine. `source: "llm"` means the provider returned an eligible choice.
`source: "offline"` with `ai_plan_unavailable` identifies the deterministic
fallback. The `decision` still reports capacity and the earliest feasible
date. The website shows the selected timing separately from those figures.

### Java -> Python request

```json
{
  "schema_version": "1.0",
  "capability": "structured_full_payment_v1",
  "request_id": "purchase-001",
  "snapshot_id": "snapshot-001",
  "subject_ref": "subject-opaque-001",
  "assembled_at": "2026-10-19T10:00:00Z",
  "profile": {
    "home_currency": "INR",
    "current_available_balance": "50000.00",
    "minimum_balance_to_keep": "10000.00",
    "balance_as_of_date": "2026-10-19",
    "balance_basis": "settled_cash_excluding_unsettled_debits"
  },
  "coverage": {
    "expected_debits_complete_through": "2027-01-17",
    "confirmed_by_user": true,
    "recurrence_inference": false
  },
  "events": [
    {
      "event_id": "record-001",
      "description": "Upcoming expense",
      "direction": "debit",
      "amount": "20000.00",
      "currency": "INR",
      "settlement_date": "2026-10-25",
      "cash_state": "scheduled",
      "confirmation": "confirmed",
      "included_in_opening_balance": false
    },
    {
      "event_id": "record-002",
      "description": "Explicitly confirmed future income",
      "direction": "credit",
      "amount": "10000.00",
      "currency": "INR",
      "settlement_date": "2026-11-01",
      "cash_state": "scheduled",
      "confirmation": "confirmed",
      "income_kind": "salary",
      "included_in_opening_balance": false
    }
  ],
  "purchase": {
    "item_name": "Synthetic purchase",
    "request_date": "2026-10-19",
    "requested_amount": "15000.00",
    "desired_completion_date": "2026-11-15"
  }
}
```

The capability fixes full-payment-only permissions, no spending changes, and the
90-day horizon. It does not need arbitrary seller-option or AI configuration
fields. Reject attempts to enable deferred capabilities. Require the same
subject context for every input; no foreign IDs are resolved from any store.

### Completed decision: HTTP 200, including an affordable result

```json
{
  "schema_version": "1.0",
  "engine_version": "structured-v1.1.0",
  "request_id": "purchase-001",
  "snapshot_id": "snapshot-001",
  "outcome": "completed",
  "forecast_end_date": "2027-01-17",
  "decision": {
    "currency": "INR",
    "amount_safe_to_pay": "15000.00",
    "affordability_status": "affordable_now",
    "recommended_payment_method": "full_payment",
    "payment_plan": [{"date": "2026-10-19", "amount": "15000.00"}],
    "earliest_date_for_full_payment": "2026-10-19",
    "spending_changes_needed": [],
    "completes_by_deadline": true,
    "decision_explanation": "Pay INR 15,000 today. The supplied dated flows keep the INR 10,000 reserve protected throughout the forecast."
  },
  "limitations": ["supplied_data_only", "no_recurrence_inference", "full_payment_only"],
  "warnings": ["same_day_debits_before_credits"]
}
```

The example's lowest balance after this purchase and the supplied expense is
INR 15,000, above the INR 10,000 reserve. `amount_safe_to_pay` is capped at the
requested INR 15,000; it is not a new name for the website's uncapped headroom.
A wait decision includes a payment only when it meets the requested deadline.
If capacity is first reached after the deadline, the engine returns
`affordable_later` with the informational `earliest_date_for_full_payment`,
`not_recommended`, an empty `payment_plan`, and
`completes_by_deadline: false`. The response includes
`desired_completion_date_not_met` and the planner receives no late payment option.

### Valid unfavorable decision: still HTTP 200

For the same snapshot with request ID `purchase-002` and price `40000.00`:

```json
{
  "schema_version": "1.0",
  "engine_version": "structured-v1.1.0",
  "request_id": "purchase-002",
  "snapshot_id": "snapshot-001",
  "outcome": "completed",
  "forecast_end_date": "2027-01-17",
  "decision": {
    "currency": "INR",
    "amount_safe_to_pay": "20000.00",
    "affordability_status": "not_affordable",
    "recommended_payment_method": "not_recommended",
    "payment_plan": [],
    "earliest_date_for_full_payment": null,
    "spending_changes_needed": [],
    "completes_by_deadline": false,
    "decision_explanation": "The supplied forecast does not support a safe full payment of INR 40,000 within 90 days while retaining the reserve."
  },
  "limitations": ["supplied_data_only", "no_recurrence_inference", "full_payment_only"],
  "warnings": ["same_day_debits_before_credits"]
}
```

### Incomplete inputs: HTTP 422, no financial verdict

```json
{
  "schema_version": "1.0",
  "request_id": "purchase-003",
  "snapshot_id": "snapshot-002",
  "outcome": "inputs_incomplete",
  "decision": null,
  "error": {
    "code": "inputs_incomplete",
    "message": "Confirm the balance date and expected expenses before checking this purchase.",
    "fields": [
      {"path": "profile.balance_as_of_date", "reason": "required"},
      {"path": "coverage.expected_debits_complete_through", "reason": "not_confirmed"}
    ]
  }
}
```

### Engine/service failure: HTTP 503 example

```json
{
  "schema_version": "1.0",
  "request_id": "purchase-004",
  "snapshot_id": "snapshot-003",
  "outcome": "service_error",
  "decision": null,
  "error": {
    "code": "engine_unavailable",
    "message": "The purchase check is temporarily unavailable. Please try again."
  }
}
```

`null` and empty arrays are deliberate JSON representations; the existing CSV
serializer continues to use empty dates and `none`. JSON result enums retain
the engine's lowercase values, not the current frontend's uppercase conventions.
