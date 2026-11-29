#!/usr/bin/env python3
"""
test_hardening.py
-------------------

Regression tests for the correctness-hardening audit (PHASE3_REPORT.md).
Each test class corresponds to one numbered item from that audit.

Run with:
    cd code && python -m unittest tests.test_hardening -v
or:
    python code/tests/test_hardening.py -v
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from data_loader import Dataset, Event, ImageRef, PaymentOption, Profile, Request, load_dataset
from events import (
    CashFlow,
    build_user_financials,
    deduplicate_recurring_projections,
    project_protected_spending,
    project_recurring_cashflows,
    normalize_event,
)
from facts import MessageFact, apply_facts_to_flows
from fx import FxConverter, MissingExchangeRate
from main import (
    decide_for_request,
    fmt_amount_safe_to_pay,
    quantize_money,
    resolve_blank_amounts,
    run,
    validate_row,
    RowValidationError,
)
from plans import generate_candidate_plans, choose_best_plan, _apply_changes_to_future_flows, SpendingChange
from simulate import build_timeline, window_end_for, amount_safe_to_pay, earliest_date_for_full_payment


def _profile(user_id="user_h", balance=Decimal("100000"), min_balance=Decimal("5000"),
             methods=frozenset({"full_payment", "partial_payment", "installments"}),
             max_installment_months=6, willing_stop=frozenset(), willing_reduce=frozenset(),
             home_currency="USD") -> Profile:
    return Profile(
        user_id=user_id, home_currency=home_currency, current_available_balance=balance,
        minimum_balance_to_keep=min_balance, financial_priorities=[],
        expense_categories_to_protect=set(), expense_categories_user_is_willing_to_reduce=set(willing_reduce),
        expense_categories_user_is_willing_to_stop=set(willing_stop),
        payment_methods_user_will_consider=set(methods), max_installment_months=max_installment_months,
    )


def _request(request_id="request_h", user_id="user_h", request_date=date(2025, 1, 1),
             requested_amount=Decimal("5000"), desired_completion_date=date(2025, 6, 1),
             allows_partial_payment=True) -> Request:
    return Request(
        request_id=request_id, user_id=user_id, request_date=request_date, request_type="purchase",
        requested_amount=requested_amount, desired_completion_date=desired_completion_date,
        allows_partial_payment=allows_partial_payment, request_text="test",
    )


def _event(event_id, user_id, category, direction, amount, event_date, settlement_date=None,
           status="settled", currency="USD", description="e", flexibility="fixed",
           minimum_allowed_amount=None, event_type="expense") -> Event:
    return Event(
        event_id=event_id, user_id=user_id, event_type=event_type, description=description,
        category=category, direction=direction, amount=amount, currency=currency,
        event_date=event_date, settlement_date=settlement_date if settlement_date is not None else event_date,
        status=status, linked_event_id=None, flexibility=flexibility,
        minimum_allowed_amount=minimum_allowed_amount,
    )


def _dataset(profile, events, request, payment_options=None) -> Dataset:
    events_by_user = {profile.user_id: list(events)}
    events_by_id = {e.event_id: e for e in events}
    payment_options_by_request = {}
    if payment_options:
        payment_options_by_request[request.request_id] = list(payment_options)
    return Dataset(
        profiles={profile.user_id: profile}, events_by_user=events_by_user, events_by_id=events_by_id,
        events_by_linked_id={}, exchange_rates=[], payment_options_by_request=payment_options_by_request,
        messages_by_user={}, messages_by_request={}, messages_by_event={},
        images_by_event={}, images_by_request={},
        requests=[request], requests_by_id={request.request_id: request}, dataset_dir=None,
    )


def _flow(flow_date, amount, category, source, event_id=None, reference_event_id=None):
    return CashFlow(
        flow_date=flow_date,
        amount=amount,
        category=category,
        description=category,
        event_id=event_id,
        source=source,
        flexibility="fixed",
        minimum_allowed_amount=None,
        original_amount=abs(amount),
        original_currency="USD",
        reference_event_id=reference_event_id,
    )


class ProjectionDeduplicationTests(unittest.TestCase):
    """Only exact future ledger/projection counterparts are collapsed."""

    window_start = date(2025, 1, 1)
    window_end = date(2025, 4, 1)

    def dedup(self, *flows):
        return deduplicate_recurring_projections(
            list(flows), self.window_start, self.window_end,
        )

    def test_scheduled_salary_overlap_keeps_real_ledger_flow(self):
        ledger = _flow(date(2025, 2, 15), Decimal("2000"), "salary", "ledger", "event_salary")
        projection = _flow(
            date(2025, 2, 15), Decimal("2000"), "salary", "recurring_projection",
            reference_event_id="event_salary_history",
        )
        self.assertEqual(self.dedup(ledger, projection), [ledger])

    def test_scheduled_expense_overlap_keeps_real_ledger_flow(self):
        ledger = _flow(date(2025, 2, 15), Decimal("-300"), "utilities", "ledger", "event_bill")
        projection = _flow(
            date(2025, 2, 15), Decimal("-250"), "utilities", "recurring_projection",
            reference_event_id="event_bill_history",
        )
        self.assertEqual(self.dedup(ledger, projection), [ledger])

    def test_same_category_different_date_is_not_suppressed(self):
        ledger = _flow(date(2025, 2, 15), Decimal("-300"), "utilities", "ledger", "event_bill")
        projection = _flow(
            date(2025, 2, 16), Decimal("-300"), "utilities", "recurring_projection",
            reference_event_id="event_bill_history",
        )
        self.assertEqual(self.dedup(ledger, projection), [ledger, projection])

    def test_same_date_different_category_is_not_suppressed(self):
        ledger = _flow(date(2025, 2, 15), Decimal("-300"), "utilities", "ledger", "event_bill")
        projection = _flow(
            date(2025, 2, 15), Decimal("-300"), "rent", "recurring_projection",
            reference_event_id="event_rent_history",
        )
        self.assertEqual(self.dedup(ledger, projection), [ledger, projection])

    def test_same_date_different_direction_is_not_suppressed(self):
        ledger = _flow(date(2025, 2, 15), Decimal("300"), "salary", "ledger", "event_salary")
        projection = _flow(
            date(2025, 2, 15), Decimal("-300"), "salary", "recurring_projection",
            reference_event_id="event_salary_history",
        )
        self.assertEqual(self.dedup(ledger, projection), [ledger, projection])

    def test_five_day_offset_event_is_not_suppressed(self):
        ledger = _flow(date(2025, 2, 20), Decimal("-300"), "utilities", "ledger", "event_bill")
        projection = _flow(
            date(2025, 2, 15), Decimal("-300"), "utilities", "recurring_projection",
            reference_event_id="event_bill_history",
        )
        self.assertEqual(self.dedup(ledger, projection), [ledger, projection])

    def test_historical_settled_event_does_not_suppress_future_projection(self):
        historical = _flow(date(2024, 12, 15), Decimal("2000"), "salary", "ledger", "event_old")
        projection = _flow(
            date(2025, 2, 15), Decimal("2000"), "salary", "recurring_projection",
            reference_event_id="event_old",
        )
        self.assertEqual(self.dedup(historical, projection), [historical, projection])

    def test_domestic_salary_projection_deduplicates(self):
        ledger = _flow(date(2025, 2, 15), Decimal("50000"), "salary", "ledger", "event_domestic")
        projection = _flow(
            date(2025, 2, 15), Decimal("50000"), "salary", "recurring_projection",
            reference_event_id="event_domestic_history",
        )
        result = self.dedup(ledger, projection)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].event_id, "event_domestic")

    def test_foreign_salary_projection_deduplicates_after_conversion(self):
        # Deduplication operates on normalized home-currency CashFlows, so it
        # is intentionally currency-agnostic once FX conversion has occurred.
        ledger = _flow(date(2025, 2, 15), Decimal("83000"), "salary", "ledger", "event_foreign")
        projection = _flow(
            date(2025, 2, 15), Decimal("83000"), "salary", "recurring_projection",
            reference_event_id="event_foreign_history",
        )
        self.assertEqual(self.dedup(ledger, projection), [ledger])

    def test_request_25_no_longer_double_counts_next_salary(self):
        repo_root = Path(__file__).resolve().parents[2]
        dataset = load_dataset(repo_root / "dataset", requests_filename="sample_requests.csv")
        request = dataset.requests_by_id["request_25"]
        fx = FxConverter(dataset.exchange_rates)
        resolve_blank_amounts(dataset, repo_root / "dataset" / "media" / "images")
        row = decide_for_request(dataset, fx, request, {})
        self.assertEqual(row["affordability_status"], "not_affordable")
        self.assertEqual(row["recommended_payment_method"], "not_recommended")
        self.assertEqual(row["payment_plan"], "none")
        self.assertEqual(row["earliest_date_for_full_payment"], "")


class FixedIntervalThresholdTests(unittest.TestCase):
    """Regression coverage for the 3-occurrence fixed-interval threshold."""

    def test_two_occurrences_do_not_establish_fixed_interval_recurrence(self):
        profile = _profile(user_id="user_threshold_two")
        events = [
            _event("event_two_1", profile.user_id, "groceries", "debit", Decimal("100"),
                   date(2025, 1, 1), description="Market purchase"),
            _event("event_two_2", profile.user_id, "groceries", "debit", Decimal("110"),
                   date(2025, 1, 11), description="Market purchase"),
        ]
        request = _request(user_id=profile.user_id, request_date=date(2025, 2, 1))
        financials = build_user_financials(
            _dataset(profile, events, request), profile.user_id, FxConverter([]), request.request_date,
        )
        self.assertFalse(any(s.cadence == "fixed_interval" for s in financials.regular_series))

    def test_three_sufficiently_regular_occurrences_establish_fixed_interval(self):
        profile = _profile(user_id="user_threshold_three")
        events = [
            _event("event_three_1", profile.user_id, "groceries", "debit", Decimal("100"),
                   date(2025, 1, 1), description="Market purchase"),
            _event("event_three_2", profile.user_id, "groceries", "debit", Decimal("110"),
                   date(2025, 1, 11), description="Market purchase"),
            _event("event_three_3", profile.user_id, "groceries", "debit", Decimal("105"),
                   date(2025, 1, 21), description="Market purchase"),
        ]
        request = _request(user_id=profile.user_id, request_date=date(2025, 2, 1))
        financials = build_user_financials(
            _dataset(profile, events, request), profile.user_id, FxConverter([]), request.request_date,
        )
        series = [s for s in financials.regular_series if s.category == "groceries"]
        self.assertEqual(len(series), 1)
        self.assertEqual(series[0].cadence, "fixed_interval")
        self.assertEqual(series[0].interval_days, 10)

    def test_future_occurrence_cannot_establish_recurrence_before_request_date(self):
        profile = _profile(user_id="user_threshold_future")
        events = [
            _event("event_future_1", profile.user_id, "groceries", "debit", Decimal("100"),
                   date(2025, 1, 1), description="Market purchase"),
            _event("event_future_2", profile.user_id, "groceries", "debit", Decimal("110"),
                   date(2025, 1, 11), description="Market purchase"),
            _event("event_future_3", profile.user_id, "groceries", "debit", Decimal("105"),
                   date(2025, 1, 21), description="Market purchase"),
        ]
        request = _request(user_id=profile.user_id, request_date=date(2025, 1, 15))
        financials = build_user_financials(
            _dataset(profile, events, request), profile.user_id, FxConverter([]), request.request_date,
        )
        self.assertFalse(any(s.cadence == "fixed_interval" for s in financials.regular_series))

    def test_variable_category_three_occurrences_still_use_regularity_check(self):
        profile = _profile(user_id="user_threshold_variable")
        regular_events = [
            _event("event_variable_1", profile.user_id, "dining", "debit", Decimal("100"),
                   date(2025, 1, 1), description="Family dinner"),
            _event("event_variable_2", profile.user_id, "dining", "debit", Decimal("120"),
                   date(2025, 1, 11), description="Family dinner"),
            _event("event_variable_3", profile.user_id, "dining", "debit", Decimal("110"),
                   date(2025, 1, 21), description="Family dinner"),
        ]
        request = _request(user_id=profile.user_id, request_date=date(2025, 2, 1))
        regular_financials = build_user_financials(
            _dataset(profile, regular_events, request), profile.user_id, FxConverter([]), request.request_date,
        )
        self.assertEqual(
            [s.cadence for s in regular_financials.regular_series if s.category == "dining"],
            ["fixed_interval"],
        )

        irregular_events = [
            _event("event_irregular_1", profile.user_id, "dining", "debit", Decimal("100"),
                   date(2025, 1, 1), description="Family dinner"),
            _event("event_irregular_2", profile.user_id, "dining", "debit", Decimal("120"),
                   date(2025, 1, 10), description="Family dinner"),
            _event("event_irregular_3", profile.user_id, "dining", "debit", Decimal("110"),
                   date(2025, 1, 30), description="Family dinner"),
        ]
        irregular_financials = build_user_financials(
            _dataset(profile, irregular_events, request), profile.user_id, FxConverter([]), request.request_date,
        )
        self.assertFalse(any(s.category == "dining" for s in irregular_financials.regular_series))


# --------------------------------------------------------------------------- #
# Item 1: partial-payment second leg must use the BASE earliest_date
# --------------------------------------------------------------------------- #

class PartialPaymentDateTests(unittest.TestCase):

    def test_second_leg_uses_base_earliest_date_not_a_recomputed_one(self):
        profile = _profile(balance=Decimal("4500"), min_balance=Decimal("1000"),
                            methods=frozenset({"partial_payment"}))
        # A confirmed future credit that alone determines the base
        # earliest_date_for_full_payment for the FULL requested amount.
        salary = _event("event_sal", profile.user_id, "salary", "credit", Decimal("4000"),
                         date(2025, 2, 1), status="scheduled", event_type="income")
        request = _request(user_id=profile.user_id, requested_amount=Decimal("5000"),
                            desired_completion_date=date(2025, 3, 1))
        dataset = _dataset(profile, [salary], request)
        fx = FxConverter([])
        row = decide_for_request(dataset, fx, request, {})

        self.assertEqual(row["recommended_payment_method"], "partial_payment")
        entries = [p.split(":") for p in row["payment_plan"].split("|")]
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[1][0], row["earliest_date_for_full_payment"])
        # amount_safe_to_pay (3500) is the starting headroom (4500-1000),
        # strictly less than the 5000 requested; the base
        # earliest_date_for_full_payment for the FULL 5000 is when the
        # 4000 salary lands (2025-02-01), since 4500+4000-1000=7500 >= 5000.
        # The second leg must be that date, not some other date re-derived
        # from a balance already reduced by the first payment.
        self.assertEqual(row["earliest_date_for_full_payment"], "2025-02-01")
        self.assertEqual(entries[1][0], "2025-02-01")

    def test_validator_rejects_a_mismatched_second_leg_date(self):
        profile = _profile()
        request = _request(user_id=profile.user_id)
        dataset = _dataset(profile, [], request)
        financials = build_user_financials(dataset, profile.user_id, FxConverter([]), request.request_date)
        row = {
            "request_id": request.request_id, "amount_safe_to_pay": "2000",
            "affordability_status": "affordable_with_plan", "recommended_payment_method": "partial_payment",
            "payment_plan": "2025-01-01:2000|2025-01-10:3000",  # wrong second date on purpose
            "earliest_date_for_full_payment": "2025-02-01",  # base field says Feb 1, not Jan 10
            "spending_changes_needed": "none", "decision_explanation": "x",
        }
        with self.assertRaises(RowValidationError):
            validate_row(row, request, profile, financials, [], None)


# --------------------------------------------------------------------------- #
# Item 2: request-date leakage
# --------------------------------------------------------------------------- #

class RequestDateLeakageTests(unittest.TestCase):

    def test_future_transaction_does_not_create_a_recurring_series_for_an_earlier_request(self):
        """Two settled occurrences of a subscription exist before an early
        request's request_date; a THIRD occurrence settles only after that
        date (but before a later request's date). The series must not be
        detected for the earlier request (only 2 occurrences were knowable
        then) but must be detected for the later one (3 are knowable)."""
        profile = _profile(user_id="user_leak")
        events = [
            _event("event_s1", profile.user_id, "streaming", "debit", Decimal("15"),
                   date(2025, 1, 1), flexibility="stoppable"),
            _event("event_s2", profile.user_id, "streaming", "debit", Decimal("15"),
                   date(2025, 2, 1), flexibility="stoppable"),
            # This third occurrence only exists/settles AFTER the early
            # request's request_date -- it must be invisible to that
            # request's recurrence detection.
            _event("event_s3", profile.user_id, "streaming", "debit", Decimal("15"),
                   date(2025, 3, 1), flexibility="stoppable"),
        ]
        early_request = _request(request_id="request_early", user_id=profile.user_id,
                                  request_date=date(2025, 2, 15))
        late_request = _request(request_id="request_late", user_id=profile.user_id,
                                 request_date=date(2025, 3, 15))
        fx = FxConverter([])

        dataset_early = _dataset(profile, events, early_request)
        fin_early = build_user_financials(dataset_early, profile.user_id, fx, early_request.request_date)
        streaming_series_early = [s for s in fin_early.regular_series if s.category == "streaming"]
        self.assertEqual(
            streaming_series_early, [],
            "a series must not be detected using a transaction that settled after this request's own date",
        )

        dataset_late = _dataset(profile, events, late_request)
        fin_late = build_user_financials(dataset_late, profile.user_id, fx, late_request.request_date)
        streaming_series_late = [s for s in fin_late.regular_series if s.category == "streaming"]
        self.assertEqual(len(streaming_series_late), 1,
                          "the same series must be detected once all 3 occurrences are knowable")

    def test_financials_cache_is_keyed_by_request_date_not_just_user(self):
        """Two requests for the same user at different dates must not share
        a cached UserFinancials built from the wrong date's history."""
        profile = _profile(user_id="user_cache")
        events = [
            _event("event_c1", profile.user_id, "streaming", "debit", Decimal("15"), date(2025, 1, 1)),
            _event("event_c2", profile.user_id, "streaming", "debit", Decimal("15"), date(2025, 2, 1)),
            _event("event_c3", profile.user_id, "streaming", "debit", Decimal("15"), date(2025, 3, 1)),
        ]
        r1 = _request(request_id="request_c1", user_id=profile.user_id, request_date=date(2025, 2, 15))
        r2 = _request(request_id="request_c2", user_id=profile.user_id, request_date=date(2025, 3, 15))
        dataset = Dataset(
            profiles={profile.user_id: profile},
            events_by_user={profile.user_id: list(events)},
            events_by_id={e.event_id: e for e in events},
            events_by_linked_id={}, exchange_rates=[], payment_options_by_request={},
            messages_by_user={}, messages_by_request={}, messages_by_event={},
            images_by_event={}, images_by_request={},
            requests=[r1, r2], requests_by_id={r1.request_id: r1, r2.request_id: r2}, dataset_dir=None,
        )
        fx = FxConverter([])
        cache = {}
        decide_for_request(dataset, fx, r1, cache)
        decide_for_request(dataset, fx, r2, cache)
        self.assertEqual(len(cache), 2, "each (user, request_date) pair must get its own financials entry")


# --------------------------------------------------------------------------- #
# Item 3: settlement_date=None must never crash
# --------------------------------------------------------------------------- #

class SettlementDateFallbackTests(unittest.TestCase):

    def test_missing_settlement_date_falls_back_to_event_date(self):
        profile = _profile()
        event = _event("event_ns", profile.user_id, "utilities", "debit", Decimal("100"),
                        date(2025, 1, 5), settlement_date=None, status="scheduled")
        cf = normalize_event(event, profile, FxConverter([]))
        self.assertIsNotNone(cf)
        self.assertEqual(cf.flow_date, date(2025, 1, 5))

    def test_pipeline_does_not_crash_with_a_null_settlement_date(self):
        profile = _profile()
        event = _event("event_ns2", profile.user_id, "utilities", "debit", Decimal("100"),
                        date(2025, 1, 5), settlement_date=None, status="scheduled")
        request = _request(user_id=profile.user_id)
        dataset = _dataset(profile, [event], request)
        row = decide_for_request(dataset, FxConverter([]), request, {})
        self.assertIn(row["affordability_status"], {"affordable_now", "affordable_with_plan",
                                                      "affordable_later", "not_affordable"})


# --------------------------------------------------------------------------- #
# Item 4: foreign-currency income -- regular is projected, irregular is not
# --------------------------------------------------------------------------- #

class ForeignCurrencyIncomeTests(unittest.TestCase):

    def test_regular_foreign_salary_is_projected(self):
        profile = _profile(home_currency="INR")
        events = [
            _event(f"event_fs{i}", profile.user_id, "salary", "credit", Decimal("1000"),
                   date(2024, 10 + i, 15), currency="USD", event_type="income")
            for i in range(3)
        ]
        from data_loader import ExchangeRate
        dates = [event.settlement_date for event in events] + [date(2025, month, 15) for month in (1, 2, 3)]
        fx = FxConverter([ExchangeRate(day, "USD", "INR", Decimal("83")) for day in dates])
        request = _request(user_id=profile.user_id, request_date=date(2025, 1, 1))
        dataset = _dataset(profile, events, request)
        fin = build_user_financials(dataset, profile.user_id, fx, request.request_date)
        salary_series = [s for s in fin.regular_series if s.category == "salary"]
        self.assertEqual(len(salary_series), 1, "a genuinely regular foreign salary must be detected")
        window_end = window_end_for(request.request_date)
        projected = project_recurring_cashflows(fin, fx, request.request_date, window_end)
        self.assertTrue(any(cf.category == "salary" for cf in projected),
                         "a regular foreign salary must be projected forward like any domestic one")

    def test_irregular_foreign_income_is_not_projected(self):
        profile = _profile(home_currency="INR")
        # Same 3 occurrences, but at haphazard, non-regular dates/amounts.
        events = [
            _event("event_fi1", profile.user_id, "salary", "credit", Decimal("400"),
                   date(2024, 10, 3), currency="USD", event_type="income", description="Gig payout"),
            _event("event_fi2", profile.user_id, "salary", "credit", Decimal("1200"),
                   date(2024, 10, 21), currency="USD", event_type="income", description="Gig payout"),
            _event("event_fi3", profile.user_id, "salary", "credit", Decimal("700"),
                   date(2024, 12, 2), currency="USD", event_type="income", description="Gig payout"),
        ]
        from data_loader import ExchangeRate
        fx = FxConverter([ExchangeRate(event.settlement_date, "USD", "INR", Decimal("83")) for event in events])
        request = _request(user_id=profile.user_id, request_date=date(2025, 1, 1))
        dataset = _dataset(profile, events, request)
        fin = build_user_financials(dataset, profile.user_id, fx, request.request_date)
        self.assertEqual(
            [s for s in fin.regular_series if s.category == "salary"], [],
            "an irregular foreign credit must fail the same regularity test an irregular domestic one would",
        )


# --------------------------------------------------------------------------- #
# Item 5: FX before the first available rate date
# --------------------------------------------------------------------------- #

class FxPreHistoryTests(unittest.TestCase):

    def test_rate_before_history_is_unavailable(self):
        from data_loader import ExchangeRate
        fx = FxConverter([
            ExchangeRate(date(2024, 6, 1), "USD", "INR", Decimal("83")),
            ExchangeRate(date(2024, 7, 1), "USD", "INR", Decimal("84")),
        ])
        # Requesting a rate for a date before any rate was ever published.
        with self.assertRaisesRegex(MissingExchangeRate, "USD to INR on 2020-01-01"):
            fx.get_rate("USD", "INR", date(2020, 1, 1))


# --------------------------------------------------------------------------- #
# Item 6: spending-change search generalization
# --------------------------------------------------------------------------- #

class SpendingChangeGeneralizationTests(unittest.TestCase):

    def test_installments_can_be_rescued_by_a_spending_change(self):
        profile = _profile(
            balance=Decimal("10000"), min_balance=Decimal("9000"),
            methods=frozenset({"installments"}), max_installment_months=6,
            willing_stop=frozenset({"streaming"}),
        )
        # A stoppable subscription whose next occurrence would otherwise
        # breach the minimum right when the first installment is due.
        sub_history = [
            _event(f"event_sub{i}", profile.user_id, "streaming", "debit", Decimal("500"),
                   date(2024, 10 + i, 10), flexibility="stoppable", description="Video plan")
            for i in range(3)
        ]
        request = _request(user_id=profile.user_id, requested_amount=Decimal("300"),
                            request_date=date(2025, 1, 1), desired_completion_date=date(2025, 3, 1))
        option = PaymentOption(
            payment_option_id="payment_option_01", request_id=request.request_id,
            payment_method="installments", payment_amount=Decimal("150"), number_of_payments=2,
            first_payment_date=date(2025, 1, 5), payment_frequency_days=28,
            financing_fee=Decimal("0"), total_payable_amount=Decimal("300"),
        )
        dataset = _dataset(profile, sub_history, request, [option])
        fx = FxConverter([])
        financials = build_user_financials(dataset, profile.user_id, fx, request.request_date)
        window_end = window_end_for(request.request_date)
        future_ledger = [cf for cf in financials.ledger_cashflows_by_event_id.values()
                          if request.request_date < cf.flow_date <= window_end]
        projected = project_recurring_cashflows(financials, fx, request.request_date, window_end)
        future_flows = future_ledger + projected
        timeline = build_timeline(request.request_date, profile.current_available_balance,
                                   profile.minimum_balance_to_keep, future_flows)
        base_safe = amount_safe_to_pay(timeline, request.requested_amount)
        base_earliest = earliest_date_for_full_payment(timeline, request.requested_amount)
        candidates = generate_candidate_plans(
            request, financials, timeline, future_flows, [option], base_safe, base_earliest, fx,
        )
        installment_plans = [p for p in candidates if p.method == "installments"]
        self.assertTrue(any(p.spending_changes for p in installment_plans),
                         "an installment plan rescued by a spending change must appear as a candidate")
        for p in installment_plans:
            # The schedule itself is never altered by the spending change.
            self.assertEqual(p.payments, [(date(2025, 1, 5), Decimal("150")), (date(2025, 2, 2), Decimal("150"))])

    def test_stop_suppresses_a_matching_scheduled_ledger_occurrence_too(self):
        """A future SCHEDULED (already-ledger, not merely projected)
        occurrence of the same subscription must also be suppressed by a
        stop action targeting that series -- not just projected ones."""
        profile = _profile(willing_stop=frozenset({"streaming"}))
        history = [
            _event(f"event_h{i}", profile.user_id, "streaming", "debit", Decimal("15"),
                   date(2024, 10 + i, 10), flexibility="stoppable", description="Video plan")
            for i in range(3)
        ]
        # A real future ledger row for the SAME series (not a projection).
        scheduled = _event("event_future_sched", profile.user_id, "streaming", "debit", Decimal("15"),
                            date(2025, 1, 10), status="scheduled", flexibility="stoppable",
                            description="Video plan")
        request = _request(user_id=profile.user_id, request_date=date(2025, 1, 1))
        dataset = _dataset(profile, history + [scheduled], request)
        fx = FxConverter([])
        financials = build_user_financials(dataset, profile.user_id, fx, request.request_date)
        window_end = window_end_for(request.request_date)
        future_ledger = [cf for cf in financials.ledger_cashflows_by_event_id.values()
                          if request.request_date < cf.flow_date <= window_end]
        projected = project_recurring_cashflows(financials, fx, request.request_date, window_end)
        future_flows = future_ledger + projected
        series = next(s for s in financials.regular_series if s.category == "streaming")
        stop = SpendingChange("stop", series.last_occurrence_event_id)
        adjusted = _apply_changes_to_future_flows(future_flows, [stop], financials.regular_series)
        self.assertFalse(any(cf.category == "streaming" for cf in adjusted),
                          "both the projected and the scheduled-ledger occurrence must be suppressed")


# --------------------------------------------------------------------------- #
# Item 9: malformed installment options
# --------------------------------------------------------------------------- #

class MalformedInstallmentTests(unittest.TestCase):

    def _base_setup(self, option: PaymentOption):
        profile = _profile(methods=frozenset({"installments"}), max_installment_months=6)
        request = _request(user_id=profile.user_id, requested_amount=Decimal("300"))
        dataset = _dataset(profile, [], request, [option])
        fx = FxConverter([])
        financials = build_user_financials(dataset, profile.user_id, fx, request.request_date)
        window_end = window_end_for(request.request_date)
        timeline = build_timeline(request.request_date, profile.current_available_balance,
                                   profile.minimum_balance_to_keep, [])
        base_safe = amount_safe_to_pay(timeline, request.requested_amount)
        base_earliest = earliest_date_for_full_payment(timeline, request.requested_amount)
        return generate_candidate_plans(request, financials, timeline, [], [option],
                                         base_safe, base_earliest, fx)

    def test_zero_payments_option_is_skipped_not_crashed(self):
        opt = PaymentOption(
            payment_option_id="payment_option_bad1", request_id="request_h",
            payment_method="installments", payment_amount=Decimal("100"), number_of_payments=0,
            first_payment_date=date(2025, 1, 5), payment_frequency_days=28,
            financing_fee=Decimal("0"), total_payable_amount=Decimal("0"),
        )
        plans = self._base_setup(opt)  # must not raise
        self.assertFalse(any(p.payment_option_id == "payment_option_bad1" for p in plans))

    def test_negative_frequency_option_is_skipped_not_crashed(self):
        opt = PaymentOption(
            payment_option_id="payment_option_bad2", request_id="request_h",
            payment_method="installments", payment_amount=Decimal("100"), number_of_payments=3,
            first_payment_date=date(2025, 1, 5), payment_frequency_days=-10,
            financing_fee=Decimal("0"), total_payable_amount=Decimal("300"),
        )
        plans = self._base_setup(opt)  # must not raise
        self.assertFalse(any(p.payment_option_id == "payment_option_bad2" for p in plans))


# --------------------------------------------------------------------------- #
# Item 10: output validation
# --------------------------------------------------------------------------- #

class OutputValidationTests(unittest.TestCase):

    def _minimal(self):
        profile = _profile()
        request = _request(user_id=profile.user_id)
        dataset = _dataset(profile, [], request)
        financials = build_user_financials(dataset, profile.user_id, FxConverter([]), request.request_date)
        return request, profile, financials

    def test_rejects_wrong_column_set(self):
        request, profile, financials = self._minimal()
        row = {"request_id": request.request_id, "amount_safe_to_pay": "0"}  # missing columns
        with self.assertRaises(RowValidationError):
            validate_row(row, request, profile, financials, [], None)

    def test_rejects_mismatched_request_id(self):
        request, profile, financials = self._minimal()
        row = {
            "request_id": "request_other", "amount_safe_to_pay": "0",
            "affordability_status": "not_affordable", "recommended_payment_method": "not_recommended",
            "payment_plan": "none", "earliest_date_for_full_payment": "",
            "spending_changes_needed": "none", "decision_explanation": "x",
        }
        with self.assertRaises(RowValidationError):
            validate_row(row, request, profile, financials, [], None)

    def test_rejects_inconsistent_status_method_pair(self):
        request, profile, financials = self._minimal()
        row = {
            "request_id": request.request_id, "amount_safe_to_pay": "0",
            "affordability_status": "affordable_now",  # inconsistent with not_recommended
            "recommended_payment_method": "not_recommended",
            "payment_plan": "none", "earliest_date_for_full_payment": request.request_date.isoformat(),
            "spending_changes_needed": "none", "decision_explanation": "x",
        }
        with self.assertRaises(RowValidationError):
            validate_row(row, request, profile, financials, [], None)

    def test_rejects_spending_change_on_an_unknown_event(self):
        request, profile, financials = self._minimal()
        row = {
            "request_id": request.request_id, "amount_safe_to_pay": "100",
            "affordability_status": "affordable_now", "recommended_payment_method": "full_payment",
            "payment_plan": f"{request.request_date.isoformat()}:100",
            "earliest_date_for_full_payment": request.request_date.isoformat(),
            "spending_changes_needed": "stop:event_not_a_real_series", "decision_explanation": "x",
        }
        with self.assertRaises(RowValidationError):
            validate_row(row, request, profile, financials, [], None)


# --------------------------------------------------------------------------- #
# Item 11: Decimal / money precision
# --------------------------------------------------------------------------- #

class MoneyPrecisionTests(unittest.TestCase):

    def test_long_repeating_decimal_is_quantized_to_cents(self):
        # 1/0.92 does not terminate in base 10.
        long_decimal = Decimal(1) / Decimal("0.92")
        self.assertGreater(len(str(long_decimal)), 10)
        rounded = quantize_money(long_decimal)
        self.assertEqual(rounded, Decimal("1.09"))

    def test_amount_safe_to_pay_rounds_down_never_over_the_bound(self):
        requested = Decimal("100.00")
        # A hypothetical raw headroom just a hair over 99.995 -- rounding
        # half-up would report 100.00 even though the true safe amount is
        # marginally less; ROUND_DOWN must never overstate it.
        raw = Decimal("99.999")
        result = fmt_amount_safe_to_pay(raw, requested)
        self.assertEqual(result, Decimal("99.99"))
        self.assertLessEqual(result, requested)

    def test_amount_safe_to_pay_clamped_to_requested_amount(self):
        requested = Decimal("50.00")
        result = fmt_amount_safe_to_pay(Decimal("500"), requested)
        self.assertEqual(result, requested)


# --------------------------------------------------------------------------- #
# Phase 5A: salary lifecycle boundaries (termination / resumption under a
# changed description, purely structural -- no description-text matching)
# --------------------------------------------------------------------------- #

class SalaryLifecycleTests(unittest.TestCase):

    def test_terminal_event_with_new_description_caps_projection(self):
        profile = _profile(user_id="user_terminal", home_currency="ZAR")
        events = [
            _event(f"event_pc{m}", profile.user_id, "salary", "credit", Decimal("5000"),
                   date(2025, m, 15), currency="ZAR", description="Payroll credit", event_type="income")
            for m in (6, 7, 8, 9)
        ] + [
            _event("event_final", profile.user_id, "salary", "credit", Decimal("5000"),
                   date(2025, 10, 15), currency="ZAR", description="Final employer payroll", event_type="income"),
        ]
        request = _request(user_id=profile.user_id, request_date=date(2025, 11, 6))
        fx = FxConverter([])
        fin = build_user_financials(_dataset(profile, events, request), profile.user_id, fx, request.request_date)
        salary_series = [s for s in fin.regular_series if s.category == "salary"]
        self.assertEqual(len(salary_series), 1)
        self.assertEqual(salary_series[0].lifecycle_cap_date, date(2025, 10, 15))
        window_end = window_end_for(request.request_date)
        projected = project_recurring_cashflows(fin, fx, request.request_date, window_end)
        self.assertEqual([cf for cf in projected if cf.category == "salary"], [],
                          "no phantom salary should be projected once a terminal event caps the series")

    def test_description_renamed_without_losing_or_doubling_income(self):
        """A payroll line is relabeled (not ended): the old description caps
        exactly at the rename point, and once the new description accumulates
        enough evidence of its own, it forms its own series and projection
        continues under the new identity -- never zero, never doubled."""
        profile = _profile(user_id="user_renamed", home_currency="ZAR")
        old_events = [
            _event(f"event_old{m}", profile.user_id, "salary", "credit", Decimal("5000"),
                   date(2025, m, 15), currency="ZAR", description="Payroll credit", event_type="income")
            for m in (6, 7, 8, 9)
        ]
        new_events = [
            _event(f"event_new{m}", profile.user_id, "salary", "credit", Decimal("5000"),
                   date(2025, m, 15), currency="ZAR", description="Salary payment", event_type="income")
            for m in (10, 11, 12)
        ]
        request = _request(user_id=profile.user_id, request_date=date(2026, 1, 5))
        fx = FxConverter([])
        fin = build_user_financials(
            _dataset(profile, old_events + new_events, request), profile.user_id, fx, request.request_date,
        )
        salary_series = {s.description: s for s in fin.regular_series if s.category == "salary"}
        self.assertEqual(set(salary_series), {"Payroll credit", "Salary payment"})
        self.assertEqual(salary_series["Payroll credit"].lifecycle_cap_date, date(2025, 10, 15))
        self.assertIsNone(salary_series["Salary payment"].lifecycle_cap_date)

        window_end = window_end_for(request.request_date)
        projected = project_recurring_cashflows(fin, fx, request.request_date, window_end)
        salary_flows = [cf for cf in projected if cf.category == "salary"]
        salary_dates = sorted(cf.flow_date for cf in salary_flows)
        self.assertEqual(len(salary_dates), len(set(salary_dates)), "no date should be projected twice")
        self.assertTrue(salary_dates, "the renamed stream must keep projecting under its new description")
        self.assertTrue(all(cf.description == "Salary payment" for cf in salary_flows))

    def test_unrelated_income_stream_does_not_cap_the_series(self):
        profile = _profile(user_id="user_two_streams", home_currency="USD")
        events = [
            _event(f"event_pc{m}", profile.user_id, "salary", "credit", Decimal("5000"),
                   date(2025, m, 15), currency="USD", description="Payroll credit", event_type="income")
            for m in (6, 7, 8, 9)
        ] + [
            # A much smaller, differently-described credit in the same
            # category+direction -- a side gig, not the same job relabeled.
            _event("event_gig", profile.user_id, "salary", "credit", Decimal("60"),
                   date(2025, 9, 20), currency="USD", description="Freelance payout", event_type="income"),
        ]
        request = _request(user_id=profile.user_id, request_date=date(2025, 10, 1))
        fx = FxConverter([])
        fin = build_user_financials(_dataset(profile, events, request), profile.user_id, fx, request.request_date)
        salary_series = [s for s in fin.regular_series if s.description == "Payroll credit"]
        self.assertEqual(len(salary_series), 1)
        self.assertIsNone(salary_series[0].lifecycle_cap_date,
                           "an unrelated, differently-sized income stream must never cap an established series")

    def test_termination_before_request_date_prevents_future_projection(self):
        profile = _profile(user_id="user_term_past", home_currency="USD")
        events = [
            _event(f"event_pc{m}", profile.user_id, "salary", "credit", Decimal("2000"),
                   date(2025, m, 15), currency="USD", description="Payroll credit", event_type="income")
            for m in (1, 2, 3)
        ] + [
            _event("event_final", profile.user_id, "salary", "credit", Decimal("2000"),
                   date(2025, 4, 15), currency="USD", description="Final employer payroll", event_type="income"),
        ]
        request = _request(user_id=profile.user_id, request_date=date(2025, 6, 1))
        fx = FxConverter([])
        fin = build_user_financials(_dataset(profile, events, request), profile.user_id, fx, request.request_date)
        window_end = window_end_for(request.request_date)
        projected = project_recurring_cashflows(fin, fx, request.request_date, window_end)
        self.assertEqual([cf for cf in projected if cf.category == "salary"], [])

    def test_termination_after_request_date_stops_projection_at_the_correct_point(self):
        """The terminal event settles shortly BEFORE request_date (unlike
        test_termination_before_request_date_prevents_future_projection,
        where it is months in the past) -- the request arrives right on the
        heels of the termination. Projection into the forecast window (which
        necessarily starts after request_date) must still stop at exactly
        that point, with nothing generated at all."""
        profile = _profile(user_id="user_term_recent", home_currency="USD")
        events = [
            _event(f"event_pc{m}", profile.user_id, "salary", "credit", Decimal("2000"),
                   date(2025, m, 15), currency="USD", description="Payroll credit", event_type="income")
            for m in (1, 2, 3)
        ] + [
            # Settles exactly on the series' own predicted next date, five
            # days before the request -- a termination discovered "just in
            # time" rather than months ago.
            _event("event_final", profile.user_id, "salary", "credit", Decimal("2000"),
                   date(2025, 4, 15), currency="USD", description="Final employer payroll", event_type="income"),
        ]
        request = _request(user_id=profile.user_id, request_date=date(2025, 4, 20))
        fx = FxConverter([])
        fin = build_user_financials(_dataset(profile, events, request), profile.user_id, fx, request.request_date)
        salary_series = [s for s in fin.regular_series if s.category == "salary"]
        self.assertEqual(salary_series[0].lifecycle_cap_date, date(2025, 4, 15))
        window_end = window_end_for(request.request_date)
        projected = project_recurring_cashflows(fin, fx, request.request_date, window_end)
        self.assertEqual([cf for cf in projected if cf.category == "salary"], [])

    def test_same_period_restatement_does_not_cap(self):
        """A settled, differently-described, same-magnitude entry shortly
        AFTER the last occurrence but NOT on the series' predicted next
        date (e.g. a same-month adjustment/13th-month-style restatement,
        16 days after the regular payslip) is not a lifecycle boundary --
        only an anchor landing exactly on the predicted next date is."""
        profile = _profile(user_id="user_restatement", home_currency="IDR")
        events = [
            _event(f"event_pc{m}", profile.user_id, "salary", "credit", Decimal("4365000"),
                   date(2019, m, 15), currency="IDR", description="Payroll credit", event_type="income")
            for m in (4, 5, 6, 7, 8)
        ] + [
            _event("event_restatement", profile.user_id, "salary", "credit", Decimal("4365000"),
                   date(2019, 8, 31), currency="IDR", description="August 2019 net salary",
                   event_type="income"),
        ]
        request = _request(user_id=profile.user_id, request_date=date(2019, 9, 3))
        fx = FxConverter([])
        fin = build_user_financials(_dataset(profile, events, request), profile.user_id, fx, request.request_date)
        salary_series = [s for s in fin.regular_series if s.description == "Payroll credit"]
        self.assertEqual(len(salary_series), 1)
        self.assertIsNone(salary_series[0].lifecycle_cap_date)
        window_end = window_end_for(request.request_date)
        projected = project_recurring_cashflows(fin, fx, request.request_date, window_end)
        self.assertIn(date(2019, 9, 15), [cf.flow_date for cf in projected if cf.category == "salary"])

    def test_on_cadence_scheduled_next_payment_does_not_cap(self):
        """The dataset's own real, common pattern: a scheduled "next
        confirmed salary" row uses a different, generic description but
        lands exactly on the series' predicted next date. This must never
        be read as a lifecycle boundary -- an earlier version of this fix
        wrongly capped every user with this ordinary pattern."""
        profile = _profile(user_id="user_next_confirmed", home_currency="INR")
        events = [
            _event(f"event_pc{m}", profile.user_id, "salary", "credit", Decimal("206000"),
                   date(2025, m, 15), currency="INR", description="Payroll credit", event_type="income")
            for m in (12,)
        ] + [
            _event("event_pc_jan", profile.user_id, "salary", "credit", Decimal("206000"),
                   date(2026, 1, 15), currency="INR", description="Payroll credit", event_type="income"),
            _event("event_pc_feb", profile.user_id, "salary", "credit", Decimal("206000"),
                   date(2026, 2, 15), currency="INR", description="Payroll credit", event_type="income"),
        ] + [
            _event("event_next_confirmed", profile.user_id, "salary", "credit", Decimal("206000"),
                   date(2026, 3, 15), currency="INR", description="Next confirmed salary",
                   status="scheduled", event_type="income"),
        ]
        request = _request(user_id=profile.user_id, request_date=date(2026, 3, 1))
        fx = FxConverter([])
        fin = build_user_financials(_dataset(profile, events, request), profile.user_id, fx, request.request_date)
        salary_series = [s for s in fin.regular_series if s.category == "salary"]
        self.assertEqual(len(salary_series), 1)
        self.assertIsNone(salary_series[0].lifecycle_cap_date)
        window_end = window_end_for(request.request_date)
        projected = project_recurring_cashflows(fin, fx, request.request_date, window_end)
        salary_dates = sorted(cf.flow_date for cf in projected if cf.category == "salary")
        self.assertIn(date(2026, 4, 15), salary_dates, "projection must continue past the scheduled next payment")

    def test_scheduled_same_description_renewal_still_deduplicates(self):
        """A normal scheduled next occurrence (same description) must never
        be treated as a lifecycle boundary, and the existing dedup fix must
        still collapse it against the projection exactly once."""
        profile = _profile(user_id="user_normal_schedule", home_currency="USD")
        events = [
            _event(f"event_pc{m}", profile.user_id, "salary", "credit", Decimal("2000"),
                   date(2025, m, 15), currency="USD", description="Payroll credit", event_type="income")
            for m in (1, 2, 3)
        ] + [
            _event("event_scheduled_next", profile.user_id, "salary", "credit", Decimal("2000"),
                   date(2025, 4, 15), currency="USD", description="Payroll credit",
                   status="scheduled", event_type="income"),
        ]
        request = _request(user_id=profile.user_id, request_date=date(2025, 4, 1))
        fx = FxConverter([])
        fin = build_user_financials(_dataset(profile, events, request), profile.user_id, fx, request.request_date)
        salary_series = [s for s in fin.regular_series if s.category == "salary"]
        self.assertIsNone(salary_series[0].lifecycle_cap_date)
        window_end = window_end_for(request.request_date)
        ledger = [normalize_event(e, profile, fx) for e in events]
        ledger = [cf for cf in ledger if cf is not None and request.request_date < cf.flow_date <= window_end]
        projected = project_recurring_cashflows(fin, fx, request.request_date, window_end)
        combined = deduplicate_recurring_projections(ledger + projected, request.request_date, window_end)
        salary_on_apr15 = [cf for cf in combined if cf.category == "salary" and cf.flow_date == date(2025, 4, 15)]
        self.assertEqual(len(salary_on_apr15), 1)

    def test_foreign_currency_termination_capped_without_special_casing(self):
        profile = _profile(user_id="user_foreign_term", home_currency="INR")
        events = [
            _event(f"event_pc{m}", profile.user_id, "salary", "credit", Decimal("1000"),
                   date(2025, m, 15), currency="USD", description="Payroll credit", event_type="income")
            for m in (6, 7, 8, 9)
        ] + [
            _event("event_final", profile.user_id, "salary", "credit", Decimal("1000"),
                   date(2025, 10, 15), currency="USD", description="Final employer payroll", event_type="income"),
        ]
        request = _request(user_id=profile.user_id, request_date=date(2025, 11, 6))
        from data_loader import ExchangeRate
        fx = FxConverter([ExchangeRate(event.settlement_date, "USD", "INR", Decimal("83")) for event in events])
        fin = build_user_financials(_dataset(profile, events, request), profile.user_id, fx, request.request_date)
        salary_series = [s for s in fin.regular_series if s.category == "salary"]
        self.assertEqual(salary_series[0].lifecycle_cap_date, date(2025, 10, 15))
        window_end = window_end_for(request.request_date)
        projected = project_recurring_cashflows(fin, fx, request.request_date, window_end)
        self.assertEqual([cf for cf in projected if cf.category == "salary"], [])

    def test_confirmed_termination_via_message_fact_still_works(self):
        """Regression: the existing message-based salary_end path (Phase 2)
        is unaffected by the new structural cap mechanism."""
        profile = _profile(user_id="user_msg_end", home_currency="USD")
        events = [
            _event(f"event_pc{m}", profile.user_id, "salary", "credit", Decimal("2000"),
                   date(2025, m, 15), currency="USD", description="Payroll credit", event_type="income")
            for m in (1, 2, 3)
        ]
        request = _request(user_id=profile.user_id, request_date=date(2025, 4, 1))
        fx = FxConverter([])
        fin = build_user_financials(_dataset(profile, events, request), profile.user_id, fx, request.request_date)
        window_end = window_end_for(request.request_date)
        projected = project_recurring_cashflows(fin, fx, request.request_date, window_end)
        self.assertTrue(any(cf.category == "salary" for cf in projected), "sanity: normally projects forward")

        fact = MessageFact(
            message_id="message_end", user_id=profile.user_id, request_id=None, related_event_id=None,
            fact_type="salary_end", amount=None, currency=None, percentage_change=None,
            effective_date=None, settlement_date=None, target_category="salary", confirmed=True,
            source_type="employer", sent_at="2025-03-20T00:00:00Z", confidence=0.9, note="",
        )
        after_facts = apply_facts_to_flows(
            [fact], projected, fin.regular_series, request.request_date, window_end,
            profile.home_currency, fx,
        )
        self.assertFalse(any(cf.category == "salary" for cf in after_facts))

    def test_ambiguous_wording_does_not_terminate_a_series(self):
        """A non-actionable fact (the existing catch-all for unclear wording)
        must never affect the forecast."""
        profile = _profile(user_id="user_ambiguous", home_currency="USD")
        events = [
            _event(f"event_pc{m}", profile.user_id, "salary", "credit", Decimal("2000"),
                   date(2025, m, 15), currency="USD", description="Payroll credit", event_type="income")
            for m in (1, 2, 3)
        ]
        request = _request(user_id=profile.user_id, request_date=date(2025, 4, 1))
        fx = FxConverter([])
        fin = build_user_financials(_dataset(profile, events, request), profile.user_id, fx, request.request_date)
        window_end = window_end_for(request.request_date)
        projected = project_recurring_cashflows(fin, fx, request.request_date, window_end)

        fact = MessageFact(
            message_id="message_vague", user_id=profile.user_id, request_id=None, related_event_id=None,
            fact_type="other_relevant_financial_fact", amount=None, currency=None, percentage_change=None,
            effective_date=None, settlement_date=None, target_category="salary", confirmed=False,
            source_type="employer", sent_at="2025-03-20T00:00:00Z", confidence=0.4,
            note="Vague mention of 'some changes coming' -- not actionable.",
        )
        after_facts = apply_facts_to_flows(
            [fact], projected, fin.regular_series, request.request_date, window_end,
            profile.home_currency, fx,
        )
        self.assertEqual(after_facts, projected)

    def test_interrupted_salary_resumes_via_message_fact(self):
        """Mirrors request_14: a real gap (leave) breaks BOTH description
        groups below the detection minimum, but a validated salary_change
        fact confirming resumption (amount + date) must re-establish
        projection -- the facts.py half of the fix, independent of the
        structural cap in events.py."""
        profile = _profile(user_id="user_leave", home_currency="EUR")
        events = [
            _event("event_before1", profile.user_id, "salary", "credit", Decimal("2717"),
                   date(2025, 3, 15), currency="EUR", description="Payroll before leave", event_type="income"),
            _event("event_before2", profile.user_id, "salary", "credit", Decimal("2717"),
                   date(2025, 4, 15), currency="EUR", description="Payroll before leave", event_type="income"),
            _event("event_after1", profile.user_id, "salary", "credit", Decimal("2717"),
                   date(2025, 7, 15), currency="EUR", description="Payroll after returning from leave",
                   event_type="income"),
        ]
        request = _request(user_id=profile.user_id, request_date=date(2025, 8, 4))
        fx = FxConverter([])
        fin = build_user_financials(_dataset(profile, events, request), profile.user_id, fx, request.request_date)
        self.assertFalse(any(s.category == "salary" for s in fin.regular_series),
                          "sanity: neither description alone reaches the detection minimum")
        window_end = window_end_for(request.request_date)
        projected = project_recurring_cashflows(fin, fx, request.request_date, window_end)
        self.assertFalse(any(cf.category == "salary" for cf in projected), "sanity: no income projected yet")

        fact = MessageFact(
            message_id="message_resume", user_id=profile.user_id, request_id=None, related_event_id=None,
            fact_type="salary_change", amount=Decimal("2717"), currency="EUR", percentage_change=None,
            effective_date=date(2025, 8, 15), settlement_date=None, target_category="salary",
            confirmed=True, source_type="employer", sent_at="2025-07-27T00:00:00Z", confidence=0.85, note="",
        )
        after_facts = apply_facts_to_flows(
            [fact], projected, fin.regular_series, request.request_date, window_end,
            profile.home_currency, fx,
        )
        salary_flows = [cf for cf in after_facts if cf.category == "salary"]
        self.assertTrue(salary_flows, "a confirmed resumption must create a real future income flow")
        self.assertIn(date(2025, 8, 15), [cf.flow_date for cf in salary_flows])
        self.assertTrue(any(cf.flow_date > date(2025, 8, 15) for cf in salary_flows),
                         "with no existing series for this category, resumption should continue monthly")


# --------------------------------------------------------------------------- #
# Phase 5A-hardening B1: a lifecycle-capped (terminated) series must not
# block its own message-confirmed resumption from continuing monthly.
# --------------------------------------------------------------------------- #

class SalaryResumptionAfterTerminationTests(unittest.TestCase):

    def _terminated_series_financials(self, profile, request, extra_events=()):
        events = [
            _event(f"event_pc{m}", profile.user_id, "salary", "credit", Decimal("2000"),
                   date(2025, m, 15), currency=profile.home_currency, description="Payroll credit",
                   event_type="income")
            for m in (1, 2, 3)
        ] + [
            _event("event_final", profile.user_id, "salary", "credit", Decimal("2000"),
                   date(2025, 4, 15), currency=profile.home_currency, description="Final employer payroll",
                   event_type="income"),
        ] + list(extra_events)
        fx = FxConverter([])
        fin = build_user_financials(_dataset(profile, events, request), profile.user_id, fx, request.request_date)
        return fin, fx, events

    def test_terminated_series_resumes_and_continues_monthly(self):
        profile = _profile(user_id="user_resume1", home_currency="USD")
        request = _request(user_id=profile.user_id, request_date=date(2025, 6, 1))
        fin, fx, _events = self._terminated_series_financials(profile, request)
        salary_series = [s for s in fin.regular_series if s.category == "salary"]
        self.assertEqual(salary_series[0].lifecycle_cap_date, date(2025, 4, 15), "sanity: series is terminated")
        window_end = window_end_for(request.request_date)
        projected = project_recurring_cashflows(fin, fx, request.request_date, window_end)
        self.assertFalse(any(cf.category == "salary" for cf in projected), "sanity: nothing projects once capped")

        fact = MessageFact(
            message_id="message_resume", user_id=profile.user_id, request_id=None, related_event_id=None,
            fact_type="salary_change", amount=Decimal("2100"), currency="USD", percentage_change=None,
            effective_date=date(2025, 7, 15), settlement_date=None, target_category="salary",
            confirmed=True, source_type="employer", sent_at="2025-06-15T00:00:00Z", confidence=0.9, note="",
        )
        after_facts = apply_facts_to_flows(
            [fact], projected, fin.regular_series, request.request_date, window_end, profile.home_currency, fx,
        )
        salary_flows = sorted(cf.flow_date for cf in after_facts if cf.category == "salary")
        self.assertEqual(salary_flows[0], date(2025, 7, 15))
        self.assertGreater(len(salary_flows), 1,
                            "a resumption after a terminated series must continue monthly, not stop at one payment")
        self.assertEqual(salary_flows[1], date(2025, 8, 15))

    def test_terminated_series_with_no_resume_message_remains_stopped(self):
        profile = _profile(user_id="user_resume2", home_currency="USD")
        request = _request(user_id=profile.user_id, request_date=date(2025, 6, 1))
        fin, fx, _events = self._terminated_series_financials(profile, request)
        window_end = window_end_for(request.request_date)
        projected = project_recurring_cashflows(fin, fx, request.request_date, window_end)
        after_facts = apply_facts_to_flows(
            [], projected, fin.regular_series, request.request_date, window_end, profile.home_currency, fx,
        )
        self.assertFalse(any(cf.category == "salary" for cf in after_facts),
                          "with no resumption evidence at all, a terminated series must remain stopped")

    def test_termination_and_unrelated_new_salary_are_not_merged(self):
        """A genuinely different, unrelated new salary stream (a small side
        income, clearly a different magnitude) that has already accumulated
        its own regular series must not be conflated with a message resuming
        the OLD terminated stream -- the new stream's own series already
        covers the category, so the message only adds its one confirmed
        anchor, never a duplicate, differently-sized continuation on top of
        the real series. Kept deliberately SMALLER than the terminated
        stream so it stays out of the dominant-series scope (see events.py's
        "dominant series" guard against a rotating commission-style
        component) -- this test is about non-merging, not about re-deriving
        that separate, already-covered guard."""
        profile = _profile(user_id="user_resume3", home_currency="USD")
        request = _request(user_id=profile.user_id, request_date=date(2025, 11, 1))
        unrelated_new_job = [
            _event(f"event_newjob{m}", profile.user_id, "salary", "credit", Decimal("800"),
                   date(2025, m, 20), currency="USD", description="New employer payroll", event_type="income")
            for m in (7, 8, 9, 10)
        ]
        fin, fx, _events = self._terminated_series_financials(profile, request, extra_events=unrelated_new_job)
        by_desc = {s.description: s for s in fin.regular_series if s.category == "salary"}
        self.assertEqual(set(by_desc), {"Payroll credit", "New employer payroll"})
        self.assertEqual(by_desc["Payroll credit"].lifecycle_cap_date, date(2025, 4, 15))
        self.assertIsNone(by_desc["New employer payroll"].lifecycle_cap_date)

        window_end = window_end_for(request.request_date)
        projected = project_recurring_cashflows(fin, fx, request.request_date, window_end)
        new_job_flows = [cf for cf in projected if cf.category == "salary" and cf.description == "New employer payroll"]
        self.assertTrue(new_job_flows, "the unrelated new stream must keep projecting on its own")

        # Effective date deliberately does NOT coincide with the unrelated
        # stream's own monthly date (the 20th) -- same-day collision between
        # two independently-evidenced income events is a separate, already
        # out-of-scope corner case; this test is specifically about not
        # merging into (overwriting) the wrong series.
        fact = MessageFact(
            message_id="message_old_resume", user_id=profile.user_id, request_id=None, related_event_id=None,
            fact_type="salary_change", amount=Decimal("2100"), currency="USD", percentage_change=None,
            effective_date=date(2025, 11, 25), settlement_date=None, target_category="salary",
            confirmed=True, source_type="employer", sent_at="2025-11-10T00:00:00Z", confidence=0.9, note="",
        )
        after_facts = apply_facts_to_flows(
            [fact], projected, fin.regular_series, request.request_date, window_end, profile.home_currency, fx,
        )
        anchor_flows = [cf for cf in after_facts if cf.flow_date == date(2025, 11, 25) and cf.category == "salary"]
        self.assertEqual(len(anchor_flows), 1, "the message's own confirmed anchor is still recorded")
        self.assertEqual(anchor_flows[0].amount, Decimal("2100"),
                          "the anchor must carry the message's own amount, not be silently dropped")
        unrelated_flows = [cf for cf in after_facts if cf.description == "New employer payroll"]
        self.assertTrue(unrelated_flows, "the real unrelated series must keep projecting untouched")
        self.assertTrue(
            all(cf.amount == Decimal("800") for cf in unrelated_flows),
            "the unrelated stream's own flows must never be overwritten by a message about the OLD terminated stream",
        )

    def test_resume_with_no_existing_series_still_continues_monthly(self):
        """Regression for the user_14-style case (no series at all, not just
        a capped one): the refactor to check every series' cap date must not
        break the plain 'no series yet' path."""
        profile = _profile(user_id="user_resume4", home_currency="EUR")
        events = [
            _event("event_before1", profile.user_id, "salary", "credit", Decimal("2717"),
                   date(2025, 3, 15), currency="EUR", description="Payroll before leave", event_type="income"),
            _event("event_before2", profile.user_id, "salary", "credit", Decimal("2717"),
                   date(2025, 4, 15), currency="EUR", description="Payroll before leave", event_type="income"),
        ]
        request = _request(user_id=profile.user_id, request_date=date(2025, 8, 4))
        fx = FxConverter([])
        fin = build_user_financials(_dataset(profile, events, request), profile.user_id, fx, request.request_date)
        self.assertFalse(any(s.category == "salary" for s in fin.regular_series))
        window_end = window_end_for(request.request_date)
        projected = project_recurring_cashflows(fin, fx, request.request_date, window_end)

        fact = MessageFact(
            message_id="message_resume4", user_id=profile.user_id, request_id=None, related_event_id=None,
            fact_type="salary_change", amount=Decimal("2717"), currency="EUR", percentage_change=None,
            effective_date=date(2025, 8, 15), settlement_date=None, target_category="salary",
            confirmed=True, source_type="employer", sent_at="2025-07-27T00:00:00Z", confidence=0.85, note="",
        )
        after_facts = apply_facts_to_flows(
            [fact], projected, fin.regular_series, request.request_date, window_end, profile.home_currency, fx,
        )
        salary_dates = sorted(cf.flow_date for cf in after_facts if cf.category == "salary")
        self.assertGreater(len(salary_dates), 1)
        self.assertEqual(salary_dates[0], date(2025, 8, 15))

    def test_capped_series_object_is_not_revived_by_resumption(self):
        """The fix must not 'blindly revive every terminated series': the old
        capped RecurringSeries object itself stays capped (its own cadence
        loop still yields nothing) -- the resumption's continuation comes
        entirely from facts.py's own message-driven flows, never from
        mutating or reactivating the old series."""
        profile = _profile(user_id="user_resume5", home_currency="USD")
        request = _request(user_id=profile.user_id, request_date=date(2025, 6, 1))
        fin, fx, _events = self._terminated_series_financials(profile, request)
        old_series = next(s for s in fin.regular_series if s.category == "salary")
        window_end = window_end_for(request.request_date)

        fact = MessageFact(
            message_id="message_resume5", user_id=profile.user_id, request_id=None, related_event_id=None,
            fact_type="salary_change", amount=Decimal("2050"), currency="USD", percentage_change=None,
            effective_date=date(2025, 7, 15), settlement_date=None, target_category="salary",
            confirmed=True, source_type="employer", sent_at="2025-06-15T00:00:00Z", confidence=0.9, note="",
        )
        projected = project_recurring_cashflows(fin, fx, request.request_date, window_end)
        apply_facts_to_flows(
            [fact], projected, fin.regular_series, request.request_date, window_end, profile.home_currency, fx,
        )
        # The series object itself is untouched (frozen dataclass -- this
        # also just re-confirms the cap survives fact application).
        self.assertEqual(old_series.lifecycle_cap_date, date(2025, 4, 15))
        reprojected = project_recurring_cashflows(fin, fx, request.request_date, window_end)
        self.assertFalse(any(cf.category == "salary" for cf in reprojected),
                          "the old series must still independently project nothing -- it was never revived")

    def test_resume_with_foreign_currency(self):
        profile = _profile(user_id="user_resume6", home_currency="INR")
        request = _request(user_id=profile.user_id, request_date=date(2025, 6, 1))
        events = [
            _event(f"event_pc{m}", profile.user_id, "salary", "credit", Decimal("1000"),
                   date(2025, m, 15), currency="USD", description="Payroll credit", event_type="income")
            for m in (1, 2, 3)
        ] + [
            _event("event_final", profile.user_id, "salary", "credit", Decimal("1000"),
                   date(2025, 4, 15), currency="USD", description="Final employer payroll", event_type="income"),
        ]
        from data_loader import ExchangeRate
        dates = [event.settlement_date for event in events] + [date(2025, month, 15) for month in (7, 8)]
        fx = FxConverter([ExchangeRate(day, "USD", "INR", Decimal("83")) for day in dates])
        fin = build_user_financials(_dataset(profile, events, request), profile.user_id, fx, request.request_date)
        window_end = window_end_for(request.request_date)
        projected = project_recurring_cashflows(fin, fx, request.request_date, window_end)

        fact = MessageFact(
            message_id="message_resume6", user_id=profile.user_id, request_id=None, related_event_id=None,
            fact_type="salary_change", amount=Decimal("1050"), currency="USD", percentage_change=None,
            effective_date=date(2025, 7, 15), settlement_date=None, target_category="salary",
            confirmed=True, source_type="employer", sent_at="2025-06-15T00:00:00Z", confidence=0.9, note="",
        )
        after_facts = apply_facts_to_flows(
            [fact], projected, fin.regular_series, request.request_date, window_end, profile.home_currency, fx,
        )
        salary_flows = sorted(cf.flow_date for cf in after_facts if cf.category == "salary")
        self.assertGreater(len(salary_flows), 1, "foreign-currency resumption must also continue monthly")
        first_flow = next(cf for cf in after_facts if cf.flow_date == date(2025, 7, 15))
        self.assertEqual(first_flow.amount, Decimal("1050") * Decimal("83"), "converted at the resumption's own rate")

    def test_resume_interacting_with_scheduled_future_salary_dedupes_once(self):
        """The dataset's ordinary generic 'Next confirmed salary' scheduled
        row can land on the exact date a message also confirms a resumption
        -- B1's continuation and B2's dedup fix must compose so the payment
        is counted exactly once, not twice."""
        profile = _profile(user_id="user_resume7", home_currency="USD")
        request = _request(user_id=profile.user_id, request_date=date(2025, 6, 1))
        extra = [
            _event("event_scheduled_same_day", profile.user_id, "salary", "credit", Decimal("2100"),
                   date(2025, 7, 15), currency="USD", description="Next confirmed salary",
                   status="scheduled", event_type="income"),
        ]
        fin, fx, events = self._terminated_series_financials(profile, request, extra_events=extra)
        window_end = window_end_for(request.request_date)
        ledger = [normalize_event(e, profile, fx) for e in events]
        ledger = [cf for cf in ledger if cf is not None and request.request_date < cf.flow_date <= window_end]
        projected = project_recurring_cashflows(fin, fx, request.request_date, window_end)
        future_flows = ledger + projected

        fact = MessageFact(
            message_id="message_resume7", user_id=profile.user_id, request_id=None, related_event_id=None,
            fact_type="salary_change", amount=Decimal("2100"), currency="USD", percentage_change=None,
            effective_date=date(2025, 7, 15), settlement_date=None, target_category="salary",
            confirmed=True, source_type="employer", sent_at="2025-06-15T00:00:00Z", confidence=0.9, note="",
        )
        after_facts = apply_facts_to_flows(
            [fact], future_flows, fin.regular_series, request.request_date, window_end, profile.home_currency, fx,
        )
        deduped = deduplicate_recurring_projections(after_facts, request.request_date, window_end)
        on_jul15 = [cf for cf in deduped if cf.category == "salary" and cf.flow_date == date(2025, 7, 15)]
        self.assertEqual(len(on_jul15), 1, "the same real payment must not be counted twice")
        self.assertEqual(on_jul15[0].source, "ledger", "the real scheduled ledger row wins over the message estimate")


# --------------------------------------------------------------------------- #
# Phase 5A-hardening B2: a message-created future flow (no reference_event_id)
# must still deduplicate against a real ledger flow on the exact same date,
# category, and direction -- it was previously exempt from the check that
# already applied to true recurring-series projections.
# --------------------------------------------------------------------------- #

class MessageFlowLedgerDeduplicationTests(unittest.TestCase):

    def _dedupe(self, ledger_flow, message_flow):
        return deduplicate_recurring_projections(
            [ledger_flow, message_flow], date(2025, 1, 1), date(2025, 12, 31)
        )

    def test_message_created_salary_dedupes_against_same_date_scheduled_salary(self):
        ledger = _flow(date(2025, 3, 15), Decimal("2100"), "salary", "ledger", event_id="event_scheduled")
        message_flow = _flow(date(2025, 3, 15), Decimal("2100"), "salary", "recurring_projection",
                              reference_event_id=None)
        result = self._dedupe(ledger, message_flow)
        self.assertEqual(result, [ledger])

    def test_message_created_confirmed_income_dedupes_against_same_date_scheduled_credit(self):
        ledger = _flow(date(2025, 5, 1), Decimal("1500"), "consulting", "ledger", event_id="event_invoice")
        message_flow = _flow(date(2025, 5, 1), Decimal("1500"), "consulting", "recurring_projection",
                              reference_event_id=None)
        result = self._dedupe(ledger, message_flow)
        self.assertEqual(result, [ledger])

    def test_same_category_different_date_both_retained(self):
        ledger = _flow(date(2025, 3, 15), Decimal("2100"), "salary", "ledger", event_id="event_scheduled")
        message_flow = _flow(date(2025, 3, 20), Decimal("2100"), "salary", "recurring_projection",
                              reference_event_id=None)
        result = self._dedupe(ledger, message_flow)
        self.assertEqual(set(result), {ledger, message_flow})

    def test_same_date_different_category_both_retained(self):
        ledger = _flow(date(2025, 3, 15), Decimal("-300"), "utilities", "ledger", event_id="event_bill")
        message_flow = _flow(date(2025, 3, 15), Decimal("2100"), "salary", "recurring_projection",
                              reference_event_id=None)
        result = self._dedupe(ledger, message_flow)
        self.assertEqual(set(result), {ledger, message_flow})

    def test_same_date_different_direction_both_retained(self):
        ledger = _flow(date(2025, 3, 15), Decimal("2100"), "salary", "ledger", event_id="event_scheduled")
        message_flow = _flow(date(2025, 3, 15), Decimal("-2100"), "salary", "recurring_projection",
                              reference_event_id=None)
        result = self._dedupe(ledger, message_flow)
        self.assertEqual(set(result), {ledger, message_flow})

    def test_two_genuinely_distinct_same_day_obligations_both_retained(self):
        """A real recurring-series projection (rent, debit) and a message-
        created confirmed income (salary, credit) happen to land on the same
        calendar day -- distinct by category and direction, so both must
        survive dedup untouched."""
        series_projection = _flow(date(2025, 3, 15), Decimal("-1200"), "rent", "recurring_projection",
                                   reference_event_id="event_rent_history")
        message_flow = _flow(date(2025, 3, 15), Decimal("2100"), "salary", "recurring_projection",
                              reference_event_id=None)
        result = deduplicate_recurring_projections(
            [series_projection, message_flow], date(2025, 1, 1), date(2025, 12, 31)
        )
        self.assertEqual(set(result), {series_projection, message_flow})

    def test_salary_end_message_and_ledger_termination_together_leave_no_duplicate_state(self):
        """Combining events.py's structural cap (a real terminal ledger
        event) with a message-based salary_end fact for the same category
        must not crash or produce duplicate/corrupted flows -- both signal
        the same ending, and the result must simply have no salary income."""
        profile = _profile(user_id="user_double_end", home_currency="USD")
        events = [
            _event(f"event_pc{m}", profile.user_id, "salary", "credit", Decimal("2000"),
                   date(2025, m, 15), currency="USD", description="Payroll credit", event_type="income")
            for m in (1, 2, 3)
        ] + [
            _event("event_final", profile.user_id, "salary", "credit", Decimal("2000"),
                   date(2025, 4, 15), currency="USD", description="Final employer payroll", event_type="income"),
        ]
        request = _request(user_id=profile.user_id, request_date=date(2025, 6, 1))
        fx = FxConverter([])
        fin = build_user_financials(_dataset(profile, events, request), profile.user_id, fx, request.request_date)
        window_end = window_end_for(request.request_date)
        projected = project_recurring_cashflows(fin, fx, request.request_date, window_end)
        self.assertFalse(any(cf.category == "salary" for cf in projected), "sanity: already capped structurally")

        fact = MessageFact(
            message_id="message_end_too", user_id=profile.user_id, request_id=None, related_event_id=None,
            fact_type="salary_end", amount=None, currency=None, percentage_change=None,
            effective_date=None, settlement_date=None, target_category="salary", confirmed=True,
            source_type="employer", sent_at="2025-04-16T00:00:00Z", confidence=0.95, note="",
        )
        after_facts = apply_facts_to_flows(
            [fact], projected, fin.regular_series, request.request_date, window_end, profile.home_currency, fx,
        )
        deduped = deduplicate_recurring_projections(after_facts, request.request_date, window_end)
        self.assertFalse(any(cf.category == "salary" for cf in deduped),
                          "both signals agree the stream ended -- no salary income, no duplicate/corrupt rows")


class ConservativeCsvForecastTests(unittest.TestCase):
    def test_today_headroom_covers_same_day_debit_before_payroll(self):
        profile = _profile(balance=Decimal("1000"), min_balance=Decimal("400"))
        request = _request(requested_amount=Decimal("100"), allows_partial_payment=False)
        same_day = request.request_date + timedelta(days=2)
        events = [
            _event("bill", profile.user_id, "rent", "debit", Decimal("550"), same_day, status="scheduled"),
            _event("payroll", profile.user_id, "salary", "credit", Decimal("1000"), same_day, status="scheduled"),
        ]
        row = decide_for_request(_dataset(profile, events, request), FxConverter([]), request, {})
        self.assertEqual(row["amount_safe_to_pay"], "50")
        self.assertEqual(row["earliest_date_for_full_payment"], str(same_day))
        self.assertEqual(row["affordability_status"], "affordable_later")

    def test_regular_platform_payout_history_does_not_create_future_income(self):
        profile = _profile()
        request = _request(request_date=date(2025, 4, 1))
        events = [
            _event(f"{description}-{month}", profile.user_id, "salary", "credit", Decimal("500"),
                   date(2025, month, 12), description=description, event_type="income")
            for month in (1, 2, 3)
            for description in ("Weekly platform payout", "Payroll credit")
        ]
        fx = FxConverter([])
        financials = build_user_financials(_dataset(profile, events, request), profile.user_id, fx, request.request_date)
        projected = project_recurring_cashflows(financials, fx, request.request_date, window_end_for(request.request_date))
        self.assertEqual({flow.description for flow in projected}, {"Payroll credit"})

    def test_protected_spending_reserves_only_uncovered_amount_in_each_week(self):
        profile = replace(_profile(balance=Decimal("2000"), min_balance=Decimal("500")),
                          expense_categories_to_protect={"groceries"})
        request = _request(requested_amount=Decimal("800"))
        start = request.request_date
        events = [
            _event(f"{category}-{offset}", profile.user_id, category, "debit", Decimal("70"),
                   start - timedelta(days=offset), description=f"{category} trip {offset}")
            for offset in (2, 6, 9, 13, 16, 20, 25, 30)
            for category in ("groceries", "dining")
        ]
        events.append(_event("scheduled", profile.user_id, "groceries", "debit", Decimal("30"),
                             start + timedelta(days=4), status="scheduled"))
        dataset = _dataset(profile, events, request)
        fx = FxConverter([])
        financials = build_user_financials(dataset, profile.user_id, fx, start)
        reserves = project_protected_spending(financials, [financials.ledger_cashflows_by_event_id["scheduled"]],
                                              start, window_end_for(start))
        self.assertEqual({flow.category for flow in reserves}, {"groceries"})
        self.assertEqual((reserves[0].flow_date, reserves[0].amount), (start + timedelta(days=1), Decimal("-40")))
        self.assertEqual(reserves[-1].amount, Decimal("-60"))
        self.assertEqual(decide_for_request(dataset, fx, request, {})["amount_safe_to_pay"], "600")


class OutputSerializationTests(unittest.TestCase):
    """The production CSV writer must use stable LF line endings."""

    def test_generated_output_uses_lf_line_endings(self):
        repo_root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "sample_output.csv"
            run(repo_root / "dataset", "sample_requests.csv", output_path)
            raw = output_path.read_bytes()

        self.assertNotIn(b"\r", raw)
        self.assertEqual(raw.count(b"\n"), 26)  # header plus 25 sample rows
        self.assertTrue(raw.endswith(b"\n"))


if __name__ == "__main__":
    unittest.main()
