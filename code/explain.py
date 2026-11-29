"""
explain.py
----------

Phase 1 deterministic explanation templating. No LLM here yet -- these are
plain string templates driven entirely by the numbers the deterministic
engine already computed, matching the concise, concrete style observed in
dataset/sample_requests.csv (cite the concrete amount/date and the minimum
balance being protected, in one or two sentences).

This module is expected to be superseded/extended by an LLM-generated
explanation in a later phase; keeping it isolated here means that swap won't
touch any financial-calculation code.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import List, Optional

from data_loader import Profile, Request
from events import UserFinancials
from plans import Plan, SpendingChange


def _fmt_money(amount: Decimal, currency: str) -> str:
    q = amount.quantize(Decimal("0.01")) if amount != amount.to_integral_value() else amount.to_integral_value()
    s = f"{q:,}"
    return f"{currency} {s}"


def _describe_change(change: SpendingChange, financials: UserFinancials, currency: str) -> str:
    description = change.event_id
    for s in financials.regular_series:
        if s.last_occurrence_event_id == change.event_id:
            description = s.description
            break
    if change.kind == "stop":
        return f"Stop the {description.lower()}"
    return f"Reduce the {description.lower()} to {_fmt_money(change.new_amount, currency)}"


def generate_explanation(
    request: Request,
    profile: Profile,
    financials: UserFinancials,
    plan: Optional[Plan],
    base_amount_safe_to_pay: Decimal,
    *,
    missed_deadline: bool = False,
    full_payment_date: Optional[date] = None,
) -> str:
    currency = profile.home_currency
    min_bal = _fmt_money(profile.minimum_balance_to_keep, currency)

    if plan is None:
        if missed_deadline:
            deadline = request.desired_completion_date
            explanation = f"No safe eligible plan completes the request by {deadline.isoformat()}."
            if full_payment_date is not None and full_payment_date > deadline:
                explanation += f" The earliest financially safe date for full payment is {full_payment_date.isoformat()}."
            return explanation
        if base_amount_safe_to_pay > 0:
            return (
                f"Do not proceed with the {_fmt_money(request.requested_amount, currency)} request. "
                f"Although {_fmt_money(base_amount_safe_to_pay, currency)} is available today, the full "
                f"amount cannot be completed safely within 90 days."
            )
        return (
            f"Do not make this payment by {request.desired_completion_date.isoformat()}. None of the "
            f"available options keeps the {min_bal} minimum protected."
        )

    if plan.method == "full_payment" and not plan.spending_changes:
        return (
            f"Pay {_fmt_money(request.requested_amount, currency)} today. This leaves at least "
            f"{min_bal} available over the next 90 days."
        )

    if plan.method == "full_payment" and plan.spending_changes:
        change_text = ", then ".join(
            _describe_change(c, financials, currency) for c in plan.spending_changes
        )
        return (
            f"{change_text}, then pay {_fmt_money(request.requested_amount, currency)} today. "
            f"This leaves at least {min_bal} available."
        )

    if plan.method == "wait":
        date_str = plan.payments[0][0].isoformat()
        return (
            f"Pay {_fmt_money(request.requested_amount, currency)} in full on {date_str}. Paying "
            f"earlier would take the balance below the {min_bal} minimum."
        )

    if plan.method == "partial_payment":
        first_date, first_amt = plan.payments[0]
        second_date, second_amt = plan.payments[1]
        return (
            f"Pay {_fmt_money(first_amt, currency)} today and the remaining "
            f"{_fmt_money(second_amt, currency)} on {second_date.isoformat()}. This completes the full "
            f"request and keeps the {min_bal} minimum protected."
        )

    if plan.method == "installments":
        first_date, amt = plan.payments[0]
        return (
            f"Use {plan.num_payments} installments of {_fmt_money(amt, currency)}, starting "
            f"{first_date.isoformat()}. This leaves at least {min_bal} available."
        )

    return "No safe recommendation could be generated."
