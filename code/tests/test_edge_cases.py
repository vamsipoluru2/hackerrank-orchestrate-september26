#!/usr/bin/env python3
"""
test_edge_cases.py
-------------------

Regression tests for the "unexpected expenses" policy:

1. The current request itself (emergency/medical, travel, or any other
   one-time purchase) is evaluated through the ordinary deterministic
   safety rules -- request_type never changes the arithmetic or the
   decision, and never bypasses minimum_balance_to_keep.
2. A future unusual expense that is a real financial_events.csv row
   (settled/pending/scheduled) is reserved in the 90-day forecast like any
   other cash flow, regardless of its category.
3. A future expense that is *not* backed by any ledger row (standing in for
   a message that only mentions something as possible/tentative/
   speculative -- Phase 1 has no message layer yet, so the strongest
   guarantee testable today is that nothing is fabricated absent a ledger
   fact) is never invented or reserved. A cancelled/failed ledger row that
   represents an expense that ultimately did not happen is likewise
   excluded.
4. An emergency request whose full amount would breach
   minimum_balance_to_keep is correctly constrained -- being an emergency
   does not make it automatically safe.

These tests build small, synthetic in-memory scenarios (no dependency on
dataset/ or on any particular sample/request id) so they exercise the real
pipeline (`main.decide_for_request`) deterministically and will not be
affected by future dataset changes.

Run with (from the code/ directory -- "code" as a top-level package name
collides with the stdlib `code` module, so run from inside it):
    cd code && python -m unittest tests.test_edge_cases -v
or simply, from anywhere:
    python code/tests/test_edge_cases.py -v
"""

from __future__ import annotations

import sys
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from data_loader import Dataset, Event, PaymentOption, Profile, Request
from fx import FxConverter
from main import decide_for_request


def make_profile(
    user_id="user_test",
    home_currency="USD",
    balance=Decimal("10000"),
    min_balance=Decimal("1000"),
    methods=frozenset({"full_payment", "partial_payment", "installments"}),
    max_installment_months=None,
) -> Profile:
    return Profile(
        user_id=user_id,
        home_currency=home_currency,
        current_available_balance=balance,
        minimum_balance_to_keep=min_balance,
        financial_priorities=[],
        expense_categories_to_protect=set(),
        expense_categories_user_is_willing_to_reduce=set(),
        expense_categories_user_is_willing_to_stop=set(),
        payment_methods_user_will_consider=set(methods),
        max_installment_months=max_installment_months,
    )


def make_event(
    event_id, user_id, category, direction, amount, event_date, settlement_date,
    status, event_type="expense", currency="USD", description="test event",
    flexibility="fixed", minimum_allowed_amount=None, linked_event_id=None,
) -> Event:
    return Event(
        event_id=event_id, user_id=user_id, event_type=event_type,
        description=description, category=category, direction=direction,
        amount=amount, currency=currency, event_date=event_date,
        settlement_date=settlement_date, status=status,
        linked_event_id=linked_event_id, flexibility=flexibility,
        minimum_allowed_amount=minimum_allowed_amount,
    )


def make_request(
    request_id="request_test", user_id="user_test", request_date=date(2025, 1, 1),
    request_type="purchase", requested_amount=Decimal("5000"),
    desired_completion_date=date(2025, 3, 1), allows_partial_payment=False,
    request_text="test request",
) -> Request:
    return Request(
        request_id=request_id, user_id=user_id, request_date=request_date,
        request_type=request_type, requested_amount=requested_amount,
        desired_completion_date=desired_completion_date,
        allows_partial_payment=allows_partial_payment, request_text=request_text,
    )


def make_dataset(profile: Profile, events, request: Request,
                  payment_options=None) -> Dataset:
    events_by_user = {profile.user_id: list(events)}
    events_by_id = {e.event_id: e for e in events}
    events_by_linked_id = {}
    for e in events:
        if e.linked_event_id:
            events_by_linked_id.setdefault(e.linked_event_id, []).append(e)
    payment_options_by_request = {}
    if payment_options:
        payment_options_by_request[request.request_id] = list(payment_options)
    return Dataset(
        profiles={profile.user_id: profile},
        events_by_user=events_by_user,
        events_by_id=events_by_id,
        events_by_linked_id=events_by_linked_id,
        exchange_rates=[],
        payment_options_by_request=payment_options_by_request,
        messages_by_user={}, messages_by_request={}, messages_by_event={},
        images_by_event={}, images_by_request={},
        requests=[request],
        requests_by_id={request.request_id: request},
        dataset_dir=None,
    )


def evaluate(profile: Profile, events, request: Request, payment_options=None):
    dataset = make_dataset(profile, events, request, payment_options)
    fx = FxConverter([])
    return decide_for_request(dataset, fx, request, {})


class RequestTypeInvarianceTests(unittest.TestCase):
    """1. The current request: emergency/medical, travel, and an ordinary
    purchase must all be evaluated identically by the same financial rules
    -- request_type must never change the numbers or the decision."""

    def test_emergency_travel_and_purchase_decide_identically(self):
        profile = make_profile(balance=Decimal("10000"), min_balance=Decimal("1000"))
        # No recurring events at all: headroom is purely balance - minimum.
        events = []
        rows = {}
        for rtype in ("emergency_expense", "travel", "purchase", "other"):
            request = make_request(
                request_id=f"request_{rtype}", request_type=rtype,
                requested_amount=Decimal("5000"),
                desired_completion_date=date(2025, 3, 1),
            )
            rows[rtype] = evaluate(profile, events, request)

        # All four must reach the same affordability decision...
        for rtype in ("emergency_expense", "travel", "purchase", "other"):
            row = rows[rtype]
            self.assertEqual(row["affordability_status"], "affordable_now")
            self.assertEqual(row["recommended_payment_method"], "full_payment")
            self.assertEqual(row["amount_safe_to_pay"], "5000")
            self.assertEqual(row["earliest_date_for_full_payment"], "2025-01-01")
            self.assertEqual(row["payment_plan"], "2025-01-01:5000")

        # ...and be byte-for-byte identical on every field except request_id.
        baseline = {k: v for k, v in rows["purchase"].items() if k != "request_id"}
        for rtype in ("emergency_expense", "travel", "other"):
            other = {k: v for k, v in rows[rtype].items() if k != "request_id"}
            self.assertEqual(other, baseline, f"{rtype} diverged from purchase")

    def test_emergency_expense_does_not_relax_the_safety_check(self):
        """An emergency request that would breach minimum_balance_to_keep
        must be constrained exactly like a non-emergency one would be."""
        profile = make_profile(balance=Decimal("10000"), min_balance=Decimal("1000"))
        events = []
        emergency = make_request(
            request_id="request_emergency", request_type="emergency_expense",
            requested_amount=Decimal("20000"),  # far more than headroom (9000)
            desired_completion_date=date(2025, 3, 1),
        )
        purchase = make_request(
            request_id="request_purchase", request_type="purchase",
            requested_amount=Decimal("20000"),
            desired_completion_date=date(2025, 3, 1),
        )
        row_emergency = evaluate(profile, events, emergency)
        row_purchase = evaluate(profile, events, purchase)
        self.assertEqual(row_emergency["amount_safe_to_pay"], row_purchase["amount_safe_to_pay"])
        self.assertEqual(row_emergency["affordability_status"], row_purchase["affordability_status"])
        self.assertEqual(row_emergency["amount_safe_to_pay"], "9000")
        self.assertNotEqual(row_emergency["affordability_status"], "affordable_now")


class ConfirmedFutureExpenseTests(unittest.TestCase):
    """2. A future unusual expense that IS backed by a real financial_events
    row must be reserved in the 90-day forecast, regardless of its
    category or how "unusual" it sounds."""

    def test_confirmed_scheduled_repair_is_reserved(self):
        profile = make_profile(balance=Decimal("10000"), min_balance=Decimal("1000"))
        request = make_request(
            request_date=date(2025, 1, 1), requested_amount=Decimal("3500"),
            desired_completion_date=date(2025, 3, 1),
        )
        # A confirmed (status=scheduled -> a real, dated commitment) large
        # one-time home-repair debit landing inside the 90-day window.
        repair = make_event(
            event_id="event_repair", user_id=profile.user_id, category="housing",
            direction="debit", amount=Decimal("6000"), event_date=date(2025, 1, 5),
            settlement_date=date(2025, 1, 10), status="scheduled",
            description="Emergency roof repair",
        )
        row = evaluate(profile, [repair], request)
        # Headroom without the repair would be 10000-1000=9000 (>= requested);
        # with the confirmed 6000 repair reserved, the tightest point is
        # 10000-6000=4000, giving headroom 4000-1000=3000 -- strictly below
        # the 3500 requested, proving the repair was actually reserved.
        self.assertEqual(row["amount_safe_to_pay"], "3000")
        self.assertNotEqual(row["affordability_status"], "affordable_now")

    def test_confirmed_pending_expense_is_reserved_even_if_disputed(self):
        """A pending debit must be reserved even when it looks like a
        duplicate/disputed charge -- see events.py's normalization rule."""
        profile = make_profile(balance=Decimal("10000"), min_balance=Decimal("1000"))
        request = make_request(requested_amount=Decimal("9000"))
        pending_charge = make_event(
            event_id="event_pending", user_id=profile.user_id, category="shopping",
            direction="debit", amount=Decimal("2000"), event_date=date(2025, 1, 3),
            settlement_date=date(2025, 1, 6), status="pending",
            description="Possible duplicate card charge",
        )
        row = evaluate(profile, [pending_charge], request)
        # headroom = (10000-2000) - 1000 = 7000 < 9000 requested
        self.assertEqual(row["amount_safe_to_pay"], "7000")


class SpeculativeExpenseTests(unittest.TestCase):
    """3. Nothing is ever invented: a hypothetical/speculative future
    expense not backed by any ledger row must not affect the forecast, and
    a ledger row for an expense that was cancelled/failed must be
    excluded. (Message-level "this is only possible/tentative" text is a
    Phase 2 concern once messages are parsed into facts; this test proves
    the deterministic layer underneath never fabricates a cash flow on its
    own, which is the guarantee Phase 2 will build on.)"""

    def test_no_expense_is_fabricated_without_a_ledger_row(self):
        profile = make_profile(balance=Decimal("10000"), min_balance=Decimal("1000"))
        request = make_request(requested_amount=Decimal("9000"))
        row = evaluate(profile, [], request)
        self.assertEqual(row["amount_safe_to_pay"], "9000")
        self.assertEqual(row["affordability_status"], "affordable_now")

    def test_cancelled_expense_is_excluded(self):
        profile = make_profile(balance=Decimal("10000"), min_balance=Decimal("1000"))
        request = make_request(requested_amount=Decimal("9000"))
        cancelled = make_event(
            event_id="event_cancelled", user_id=profile.user_id, category="travel",
            direction="debit", amount=Decimal("4000"), event_date=date(2025, 1, 3),
            settlement_date=date(2025, 1, 6), status="cancelled",
            description="Cancelled booking authorization",
        )
        row = evaluate(profile, [cancelled], request)
        self.assertEqual(row["amount_safe_to_pay"], "9000")

    def test_failed_expense_is_excluded(self):
        profile = make_profile(balance=Decimal("10000"), min_balance=Decimal("1000"))
        request = make_request(requested_amount=Decimal("9000"))
        failed = make_event(
            event_id="event_failed", user_id=profile.user_id, category="utilities",
            direction="debit", amount=Decimal("4000"), event_date=date(2025, 1, 3),
            settlement_date=date(2025, 1, 6), status="failed",
            description="Failed bill payment attempt",
        )
        row = evaluate(profile, [failed], request)
        self.assertEqual(row["amount_safe_to_pay"], "9000")

    def test_pending_credit_is_not_counted_as_available(self):
        """A tentative/unconfirmed future inflow (e.g. a pending refund or
        bonus a message might describe as "still being investigated" or
        "not yet approved") must not inflate the safe-to-pay amount."""
        profile = make_profile(balance=Decimal("5000"), min_balance=Decimal("1000"))
        request = make_request(requested_amount=Decimal("4500"))
        pending_refund = make_event(
            event_id="event_refund", user_id=profile.user_id, category="shopping",
            direction="credit", amount=Decimal("3000"), event_date=date(2025, 1, 3),
            settlement_date=date(2025, 1, 6), status="pending",
            description="Pending merchant refund",
        )
        row = evaluate(profile, [pending_refund], request)
        # If the pending credit were wrongly counted, headroom would be
        # (5000+3000)-1000=7000 (>= requested). It must not be counted, so
        # headroom stays 5000-1000=4000, below the 4500 requested.
        self.assertEqual(row["amount_safe_to_pay"], "4000")


class EmergencyBreachesMinimumBalanceTests(unittest.TestCase):
    """5. An emergency request where paying in full would drop the balance
    below minimum_balance_to_keep must be constrained, and the recommended
    plan (if any) must never breach the minimum."""

    def test_emergency_request_capped_by_minimum_balance(self):
        profile = make_profile(balance=Decimal("5000"), min_balance=Decimal("4000"))
        request = make_request(
            request_type="emergency_expense", requested_amount=Decimal("2000"),
            allows_partial_payment=False,
        )
        row = evaluate(profile, [], request)
        # Paying the full 2000 would leave 3000 < 4000 minimum -- not safe.
        self.assertEqual(row["amount_safe_to_pay"], "1000")
        self.assertNotEqual(row["affordability_status"], "affordable_now")
        self.assertNotEqual(row["recommended_payment_method"], "full_payment")
        # Bounds contract must still hold.
        self.assertGreaterEqual(Decimal(row["amount_safe_to_pay"]), Decimal(0))
        self.assertLessEqual(Decimal(row["amount_safe_to_pay"]), request.requested_amount)

    def test_recommended_plan_never_breaches_minimum_balance(self):
        profile = make_profile(
            balance=Decimal("5000"), min_balance=Decimal("4000"),
            methods=frozenset({"full_payment", "partial_payment"}),
        )
        request = make_request(
            request_type="emergency_expense", requested_amount=Decimal("2000"),
            allows_partial_payment=True, desired_completion_date=date(2025, 6, 1),
        )
        # One future confirmed salary credit so a partial-payment second
        # leg has somewhere safe to land.
        salary = make_event(
            event_id="event_salary", user_id=profile.user_id, category="salary",
            direction="credit", amount=Decimal("3000"), event_date=date(2025, 2, 15),
            settlement_date=date(2025, 2, 15), status="scheduled",
            event_type="income", description="Next confirmed salary",
        )
        row = evaluate(profile, [salary], request)
        if row["payment_plan"] != "none":
            total_paid = sum(
                Decimal(part.split(":")[1]) for part in row["payment_plan"].split("|")
            )
            self.assertLessEqual(total_paid, request.requested_amount)
        # Whatever was decided, the amount safe to pay today alone must
        # never itself breach the minimum balance.
        self.assertLessEqual(
            Decimal(row["amount_safe_to_pay"]),
            profile.current_available_balance - profile.minimum_balance_to_keep,
        )


if __name__ == "__main__":
    unittest.main()
