#!/usr/bin/env python3
"""Ad-hoc debugging helper: dump the full simulated timeline for one request_id
against sample_requests.csv. Not part of the submission pipeline."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from data_loader import load_dataset
from events import build_user_financials, project_recurring_cashflows
from fx import FxConverter
from simulate import build_timeline, window_end_for, amount_safe_to_pay, earliest_date_for_full_payment

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def main(request_id: str):
    dataset = load_dataset(REPO_ROOT / "dataset", requests_filename="sample_requests.csv")
    fx = FxConverter(dataset.exchange_rates)
    request = dataset.requests_by_id[request_id]
    profile = dataset.profiles[request.user_id]
    financials = build_user_financials(dataset, request.user_id, fx, request.request_date)

    print(f"Request {request_id}  user={request.user_id}  request_date={request.request_date}")
    print(f"  home_currency={profile.home_currency} balance={profile.current_available_balance} min_balance={profile.minimum_balance_to_keep}")
    print(f"  requested_amount={request.requested_amount}")
    print()
    print("Regular series detected:")
    for s in financials.regular_series:
        interval_str = s.cadence if s.cadence == "monthly_day_of_month" else f"{s.interval_days}d"
        print(f"  {s.category:20s} {s.description:35s} dir={s.direction:6s} cadence={interval_str:22s} "
              f"amt={s.typical_amount} {s.currency} last={s.last_occurrence_date} flex={s.flexibility}")
    print()

    window_end = window_end_for(request.request_date)
    future_ledger = [cf for cf in financials.ledger_cashflows_by_event_id.values()
                      if request.request_date < cf.flow_date <= window_end]
    projected = project_recurring_cashflows(financials, fx, request.request_date, window_end)
    print(f"Future ledger flows ({len(future_ledger)}):")
    for cf in sorted(future_ledger, key=lambda c: c.flow_date):
        print(f"  {cf.flow_date}  {cf.amount:>14.2f}  {cf.category:15s} {cf.description} [{cf.source}]")
    print()
    print(f"Projected recurring flows ({len(projected)}):")
    for cf in sorted(projected, key=lambda c: c.flow_date):
        print(f"  {cf.flow_date}  {cf.amount:>14.2f}  {cf.category:15s} {cf.description} [{cf.source}]")
    print()

    future_flows = future_ledger + projected
    timeline = build_timeline(request.request_date, profile.current_available_balance, profile.minimum_balance_to_keep, future_flows)
    print("Checkpoints (date, balance):")
    for d, bal in timeline.checkpoints():
        flag = "  <-- BELOW MIN" if bal < profile.minimum_balance_to_keep else ""
        print(f"  {d}  {bal:>16.2f}{flag}")

    print()
    print("amount_safe_to_pay =", amount_safe_to_pay(timeline, request.requested_amount))
    print("earliest_date_for_full_payment =", earliest_date_for_full_payment(timeline, request.requested_amount))


if __name__ == "__main__":
    main(sys.argv[1])
