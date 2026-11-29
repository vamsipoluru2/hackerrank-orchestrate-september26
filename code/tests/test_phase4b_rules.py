"""Regression checks for strict CSV deadlines and optional spending changes."""

import unittest
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

from data_loader import ExchangeRate
from evaluation.phase4a.build_fixtures import day, load_split
from evaluation.phase4a.production import predict_visible
from events import RecurringSeries, UserFinancials
from fx import FxConverter
from main import RowValidationError, validate_row
from plans import _candidate_change_actions
from test_hardening import _profile, _request


class CsvRuleIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.cases = {case["id"]: case["visible"] for case in load_split("development")}

    def test_on_time_offer_remains_available_when_cheaper_offer_is_late(self):
        visible = self.cases["D18-03"]
        late_offer, = visible["payment_options"]
        visible["payment_options"].append(dict(
            late_offer, payment_option_id="offer_02", payment_amount="6350",
            payment_frequency_days=9, financing_fee="1050", total_payable_amount="19050",
        ))
        result, _, _ = predict_visible(visible)
        decision = result["decision"]
        self.assertEqual(decision["recommended_payment_method"], "installments")
        self.assertEqual(decision["payment_plan"][-1], {"date": day(20), "amount": "6350"})

    def test_protected_childcare_cannot_be_reduced_even_with_user_permission(self):
        visible = self.cases["D19-04"]
        visible["profile"]["expense_categories_user_is_willing_to_reduce"] = "education"
        visible["profile"]["expense_categories_user_is_willing_to_stop"] = ""
        for event in visible["events"]:
            if event["category"] == "education":
                event.update(flexibility="reducible", minimum_allowed_amount="500")
        result, _, _ = predict_visible(visible)
        decision = result["decision"]
        self.assertEqual(decision["recommended_payment_method"], "not_recommended")
        self.assertEqual(decision["spending_changes_needed"], [])

    def test_other_flexible_expenses_can_still_fund_a_purchase(self):
        result, _, _ = predict_visible(self.cases["D19-01"])
        decision = result["decision"]
        self.assertEqual(decision["affordability_status"], "affordable_with_plan")
        self.assertEqual(decision["spending_changes_needed"], [
            {"action": "reduce_to", "event_id": "stream-3", "new_amount": "400"},
        ])

    def test_csv_deadline_is_still_required(self):
        visible = self.cases["D04-01"]
        visible["purchase"]["desired_completion_date"] = ""
        result, _, _ = predict_visible(visible)
        self.assertEqual(result["outcome"], "invalid_output")
        self.assertIsNone(result["decision"])


class CsvRowRuleTests(unittest.TestCase):
    def setUp(self):
        self.profile = _profile(willing_stop={"streaming"}, willing_reduce={"streaming"})
        self.request = _request(user_id=self.profile.user_id)
        self.series = RecurringSeries(
            user_id=self.profile.user_id, category="streaming", description="subscription",
            direction="debit", cadence="monthly_day_of_month", interval_days=None,
            last_occurrence_date=self.request.request_date, last_occurrence_event_id="stream-1",
            typical_amount=Decimal("100"), currency="USD", flexibility="reducible_or_stoppable",
            minimum_allowed_amount=Decimal("40"),
        )
        self.financials = UserFinancials(self.profile, [], {}, [self.series], {}, {})
        self.row = {
            "request_id": self.request.request_id, "amount_safe_to_pay": "100",
            "affordability_status": "affordable_with_plan", "recommended_payment_method": "full_payment",
            "payment_plan": f"{self.request.request_date.isoformat()}:5000",
            "earliest_date_for_full_payment": "", "spending_changes_needed": "reduce_to:stream-1:40",
            "decision_explanation": "Use allowed subscription savings.",
        }

    def validate(self, *, fx=None):
        validate_row(self.row, self.request, self.profile, self.financials, [], None, fx=fx)

    def test_final_validation_rejects_late_wait(self):
        due = self.request.request_date + timedelta(days=2)
        self.request = replace(self.request, desired_completion_date=due - timedelta(days=1))
        self.row.update(affordability_status="affordable_later", recommended_payment_method="wait",
                        earliest_date_for_full_payment=due.isoformat(), payment_plan=f"{due.isoformat()}:5000",
                        spending_changes_needed="none")
        with self.assertRaisesRegex(RowValidationError, "desired_completion_date"):
            self.validate()

    def test_final_validation_rejects_either_protected_change(self):
        self.profile.expense_categories_to_protect.add("streaming")
        for change in ("reduce_to:stream-1:40", "stop:stream-1"):
            with self.subTest(change=change), self.assertRaisesRegex(RowValidationError, "protected"):
                self.row["spending_changes_needed"] = change
                self.validate()

    def test_final_validation_rejects_fixed_expenses(self):
        self.financials.regular_series = [replace(self.series, flexibility="fixed")]
        with self.assertRaises(RowValidationError):
            self.validate()

    def test_final_validation_enforces_minimum_amount(self):
        self.validate()
        self.row["spending_changes_needed"] = "reduce_to:stream-1:39.99"
        with self.assertRaisesRegex(RowValidationError, "minimum"):
            self.validate()

    def test_reduction_meets_minimum_after_fx_and_csv_rounding(self):
        day = self.request.request_date
        fx = FxConverter([ExchangeRate(day, "EUR", "USD", Decimal("1.0001"))])
        self.financials.regular_series = [replace(self.series, currency="EUR")]
        choices = _candidate_change_actions(self.financials, fx, day)
        reduction, = [choice for choice, _ in choices if choice.kind == "reduce_to"]
        self.assertEqual(reduction.new_amount, Decimal("40.01"))
        with self.assertRaisesRegex(RowValidationError, "minimum"):
            self.validate(fx=fx)
        self.row["spending_changes_needed"] = "reduce_to:stream-1:40.01"
        self.validate(fx=fx)

    def test_final_validation_rejects_conflicting_changes(self):
        self.row["spending_changes_needed"] = "stop:stream-1|reduce_to:stream-1:40"
        with self.assertRaisesRegex(RowValidationError, "more than one"):
            self.validate()
