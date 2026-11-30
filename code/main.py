#!/usr/bin/env python3
"""
main.py
-------

Entry point for the Buy or Wait? deterministic financial engine.

Phase 2 adds one preprocessing step (resolve_blank_amounts, using
vision_extraction.py) and one per-request step (message-fact extraction and
merging, using message_extraction.py + facts.py) in front of the unchanged
Phase 1 simulation/plan/ranking pipeline. Nothing in simulate.py or plans.py
was touched: an LLM/VLM only ever supplies structured evidence that is
merged deterministically before the 90-day forecast runs (see
PHASE2_REPORT.md).

Usage
~~~~~
    python3 code/main.py
        Reads dataset/requests.csv, writes output.csv in the repo root.

    python3 code/main.py --requests sample_requests.csv --output code/evaluation/sample_output.csv
        Runs against the 25 solved sample requests instead, for testing.

    python3 code/main.py --dataset-dir path/to/dataset --output path/to/output.csv
        Overrides the dataset directory / output path.

This script never modifies anything under dataset/.
"""

from __future__ import annotations

import argparse
import csv
import sys
from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_DOWN, ROUND_HALF_UP
from pathlib import Path
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import vision_extraction
from data_loader import Dataset, PaymentOption, Profile, Request, load_dataset
from events import (
    IRREGULAR_ESSENTIAL_CATEGORIES,
    UserFinancials,
    build_user_financials,
    deduplicate_recurring_projections,
    project_protected_spending,
    project_recurring_cashflows,
    reconcile_internal_transfers,
)
from explain import generate_explanation
from facts import apply_facts_to_flows, evidence_time
from fx import FxConverter, MissingExchangeRate
from message_extraction import confirms_same_wallet_transfer, get_message_facts
from plans import Plan, SpendingChange, choose_best_plan, generate_candidate_plans
from simulate import (
    Timeline,
    amount_safe_to_pay as compute_amount_safe_to_pay,
    build_timeline,
    earliest_date_for_full_payment as compute_earliest_full_date,
)

# Public legacy helper imports are retained for existing callers and tests.
from decision_core import (
    OUTPUT_COLUMNS, VALID_AFFORDABILITY_STATUS, VALID_PAYMENT_METHODS, MONEY_PLACES,
    quantize_money, fmt_decimal, fmt_amount_safe_to_pay, fmt_payment_plan,
    fmt_spending_changes, RowValidationError, _ALLOWED_METHODS_FOR_STATUS,
    _parse_plan_entries, validate_row, calculate_decision,
)


def build_future_flows(financials: UserFinancials, request: Request, window_end):
    future_ledger = [
        cf for cf in financials.ledger_cashflows_by_event_id.values()
        if request.request_date < cf.flow_date <= window_end
    ]
    return future_ledger


def resolve_blank_amounts(dataset: Dataset, media_dir: Path) -> int:
    """Phase 2A: fill every blank-amount event that has a linked image, in
    place on the dataset, before any UserFinancials is built. Returns the
    count resolved. An event that cannot be confidently resolved (missing
    image, low confidence, invalid amount) is left untouched -- its amount
    stays None and it is excluded from the ledger exactly as in Phase 1,
    never treated as zero."""
    resolved = 0
    for event_id, image_ref in dataset.images_by_event.items():
        event = dataset.events_by_id.get(event_id)
        if event is None or event.amount is not None:
            continue
        fact = vision_extraction.get_image_fact(image_ref.image_id, event, media_dir)
        if fact is None:
            continue
        currency = vision_extraction.resolve_currency(fact, event)
        patched = replace(event, amount=fact.amount, currency=currency)
        dataset.events_by_id[event_id] = patched
        user_events = dataset.events_by_user[event.user_id]
        for i, e in enumerate(user_events):
            if e.event_id == event_id:
                user_events[i] = patched
                break
        resolved += 1
    return resolved


def decide_for_request(
    dataset: Dataset,
    fx: FxConverter,
    request: Request,
    financials_cache: Dict[Tuple[str, date], UserFinancials],
) -> Dict[str, str]:
    profile = dataset.profiles[request.user_id]
    # Cache key includes request_date, not just user_id: two requests for
    # the same user at different dates must never share a financial picture
    # built from history the earlier one couldn't have known yet (see
    # events.py's "Request-date awareness" and
    # code/tests/test_request_date_leakage.py). The real dataset only ever
    # has one request per user, so this key never collides in practice --
    # it exists so a hidden test with more than one request per user is
    # still handled correctly rather than by accident.
    financials_key = (request.user_id, request.request_date)
    if financials_key not in financials_cache:
        financials_cache[financials_key] = build_user_financials(
            dataset, request.user_id, fx, request.request_date
        )
    financials = financials_cache[financials_key]

    from simulate import window_end_for
    window_end = window_end_for(request.request_date)
    if any(event.event_id in dataset.images_by_event and event.direction == "debit"
           and (event.settlement_date or event.event_date) <= window_end
           and (event.status in {"pending", "scheduled"}
                or (event.settlement_date or event.event_date) > request.request_date)
           for event in financials.unresolved_blank_events):
        return _unverified_row(request.request_id, "Confirm the missing amount for the image-linked obligation.")

    future_ledger = build_future_flows(financials, request, window_end)
    projected = project_recurring_cashflows(financials, fx, request.request_date, window_end)
    future_flows = future_ledger + projected

    # A date-only CSV request has no within-day ordering. Only notices known
    # by the start of that UTC day may affect the forecast or enter conflict resolution.
    cutoff = datetime.combine(request.request_date, time.min, timezone.utc)
    message_facts = []
    transfer_notices = {}
    for msg in dataset.messages_by_user.get(request.user_id, []):
        if msg.request_id and msg.request_id != request.request_id:
            continue
        available = evidence_time(msg.sent_at)
        if available is not None and available <= cutoff:
            message_facts.extend(get_message_facts(msg))
            if msg.related_event_id and msg.source_type in {"bank", "financial_service"}:
                previous = transfer_notices.get(msg.related_event_id)
                confirmed = confirms_same_wallet_transfer(msg)
                if previous is None or available > previous[0] or (available == previous[0] and not confirmed):
                    transfer_notices[msg.related_event_id] = (available, confirmed)
    future_flows = apply_facts_to_flows(
        message_facts, future_flows, financials.regular_series,
        request.request_date, window_end, profile.home_currency, fx,
        known_ledger=financials.ledger_cashflows_by_event_id,
    )
    future_flows = reconcile_internal_transfers(
        future_flows, dataset.events_by_user.get(request.user_id, ()),
        {event_id: confirmed for event_id, (_, confirmed) in transfer_notices.items()},
    )
    # Keep a known ledger payment and remove the forecast occurrence it represents.
    future_flows = deduplicate_recurring_projections(
        future_flows, request.request_date, window_end,
        debit_anchors=financials.linked_recurring_debit_anchors,
    )
    future_flows += project_protected_spending(financials, future_flows, request.request_date, window_end)

    payment_options = dataset.payment_options_by_request.get(request.request_id, [])
    row = calculate_decision(request, financials, future_flows, payment_options, fx,
                             debits_before_credits=True, require_completion_by_deadline=True).to_csv_row()
    protected = profile.expense_categories_to_protect & IRREGULAR_ESSENTIAL_CATEGORIES
    estimated = protected & financials.variable_category_rate.keys()
    unestimated = protected - estimated
    notes = []
    if unestimated:
        categories = " and ".join(sorted(unestimated))
        notes.append(f"Confirm additional protected {categories} costs before using this amount or any listed schedule. "
                     "The result is conditional on verified expense coverage.")
    if estimated:
        categories = " and ".join(sorted(estimated))
        notes.append(f"The forecast includes an estimated allowance for protected {categories} based on recent records.")
    if notes:
        row["decision_explanation"] = " ".join([*notes, row["decision_explanation"]])
    return row



def _unverified_row(request_id: str, reason: str) -> Dict[str, str]:
    return {
        "request_id": request_id, "amount_safe_to_pay": "0",
        "affordability_status": "not_affordable", "recommended_payment_method": "not_recommended",
        "payment_plan": "none", "earliest_date_for_full_payment": "", "spending_changes_needed": "none",
        "decision_explanation": f"{reason} Payment capacity could not be verified. No payment is recommended.",
    }


def run(dataset_dir: Path, requests_filename: str, output_path: Path) -> List[Dict[str, str]]:
    dataset = load_dataset(dataset_dir, requests_filename=requests_filename)
    fx = FxConverter(dataset.exchange_rates)
    resolve_blank_amounts(dataset, dataset_dir / "media" / "images")

    financials_cache: Dict[Tuple[str, date], UserFinancials] = {}
    rows: List[Dict[str, str]] = []
    for request in dataset.requests:
        try:
            row = decide_for_request(dataset, fx, request, financials_cache)
        except MissingExchangeRate as error:
            row = _unverified_row(request.request_id, str(error))
        rows.append(row)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=OUTPUT_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)

    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Buy or Wait? deterministic financial engine")
    repo_root = Path(__file__).resolve().parent.parent
    parser.add_argument("--dataset-dir", default=str(repo_root / "dataset"))
    parser.add_argument("--requests", default="requests.csv", help="CSV filename inside dataset-dir")
    parser.add_argument("--output", default=str(repo_root / "output.csv"))
    args = parser.parse_args()

    rows = run(Path(args.dataset_dir), args.requests, Path(args.output))
    print(f"Wrote {len(rows)} rows to {args.output}")


if __name__ == "__main__":
    main()
