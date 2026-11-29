"""Protected allowance evidence and scheduled expense reconciliation."""

import unittest
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

from events import build_user_financials, project_protected_spending
from evaluation.phase4a.build_fixtures import load_split
from evaluation.phase4a.production import predict_visible
from fx import FxConverter
from main import decide_for_request
from structured_adapter import evaluate_snapshot
from test_hardening import _dataset, _event, _profile, _request
from test_structured_adapter import snapshot


class EssentialAllowanceTests(unittest.TestCase):
    def setUp(self):
        self.profile = replace(_profile(), expense_categories_to_protect={"groceries", "transport"})
        self.request = _request(user_id=self.profile.user_id)
        self.start = self.request.request_date
        self.fx = FxConverter([])

    def receipt(self, event_id, days, amount, category="groceries", *, status="settled", description=None):
        return _event(event_id, self.profile.user_id, category, "debit", Decimal(amount),
                      self.start + timedelta(days=days), status=status, description=description or event_id)

    def history(self, category="groceries"):
        return [self.receipt(f"{category}-{i}", -7 * i - 1, "70", category) for i in range(8)]

    def build(self, events):
        dataset = _dataset(self.profile, events, self.request)
        return dataset, build_user_financials(dataset, self.profile.user_id, self.fx, self.start)

    def allowance(self, financials, *, horizon=7):
        future = list(financials.ledger_cashflows_by_event_id.values())
        return project_protected_spending(financials, future, self.start, self.start + timedelta(days=horizon))

    def test_same_period_known_debits_reduce_only_the_remaining_allowance(self):
        for known, expected in ((0, ["70"]), (30, ["40"]), (70, []), (7000, [])):
            with self.subTest(known=known):
                events = self.history()
                if known:
                    events.append(self.receipt("booking", 4, known, status="scheduled"))
                _, financials = self.build(events)
                reserves = self.allowance(financials)
                self.assertEqual([-flow.amount for flow in reserves], [Decimal(value) for value in expected])
                if known:
                    self.assertEqual(financials.ledger_cashflows_by_event_id["booking"].amount, -Decimal(known))

    def test_equal_same_day_costs_are_distinct_and_other_categories_do_not_offset(self):
        events = self.history() + self.history("transport") + self.history("dining")
        events.extend(self.receipt(name, 6, "20", status="scheduled") for name in ("market-a", "market-b"))
        events.append(self.receipt("trip", 7, "35", "transport", status="scheduled"))
        events.append(self.receipt("lunch", 6, "50", "dining", status="scheduled"))
        _, financials = self.build(events)
        self.assertEqual({flow.category: flow.amount for flow in self.allowance(financials)},
                         {"groceries": Decimal("-30"), "transport": Decimal("-35")})

    def test_window_boundary_prorates_and_ignores_future_rows_after_the_horizon(self):
        events = self.history() + [
            self.receipt("week-one", 7, "20", status="scheduled"),
            self.receipt("week-two", 8, "20", status="scheduled"),
            self.receipt("last-day", 15, "4", status="scheduled"),
            self.receipt("beyond", 16, "70", status="scheduled"),
        ]
        _, financials = self.build(events)
        reserves = self.allowance(financials, horizon=15)
        self.assertEqual([((flow.flow_date - self.start).days, flow.amount) for flow in reserves],
                         [(1, Decimal("-50")), (8, Decimal("-50")), (15, Decimal("-6"))])

    def test_renamed_scheduled_payment_of_a_linked_fixed_series_does_not_cover_irregular_spending(self):
        history = self.history()
        history += [
            _event(f"fixed-{month}", self.profile.user_id, "groceries", "debit", Decimal("80"),
                   date(2024, month, 5), description="Fixed delivery")
            for month in (10, 11, 12)
        ]
        booked = replace(self.receipt("booked", 4, "80", status="scheduled"), linked_event_id="fixed-12")
        unrelated = self.receipt("other", 4, "20", status="scheduled")
        _, financials = self.build(history + [booked, unrelated])
        self.assertEqual([(series.category, series.description) for series in financials.regular_series],
                         [("groceries", "Fixed delivery")])
        self.assertEqual([flow.amount for flow in self.allowance(financials)], [Decimal("-50")])
        self.assertEqual(financials.ledger_cashflows_by_event_id["booked"].amount, Decimal("-80"))

    def test_named_fixed_bill_already_in_its_own_series_is_kept_separate(self):
        history = self.history()
        history += [
            _event(f"fixed-{month}", self.profile.user_id, "groceries", "debit", Decimal("80"),
                   date(2024, month, 5), description="Fixed delivery")
            for month in (10, 11, 12)
        ]
        booked = self.receipt("booked", 4, "80", status="scheduled", description="Fixed delivery")
        _, financials = self.build(history + [booked])
        self.assertEqual([flow.amount for flow in self.allowance(financials)], [Decimal("-70")])

    def test_sparse_history_is_not_described_as_zero_or_emitted_as_a_guessed_charge(self):
        events = [self.receipt("only-a", -2, "70"), self.receipt("only-b", -30, "7000"),
                  self.receipt("booked", 4, "20", status="scheduled")]
        dataset, financials = self.build(events)
        self.assertEqual(self.allowance(financials), [])
        row = decide_for_request(dataset, self.fx, self.request, {})
        self.assertIn("confirm", row["decision_explanation"].lower())
        self.assertIn("protected groceries", row["decision_explanation"].lower())
        self.assertEqual(financials.ledger_cashflows_by_event_id["booked"].amount, Decimal("-20"))

    def test_existing_allowance_is_identified_as_an_estimate(self):
        dataset, _ = self.build(self.history())
        row = decide_for_request(dataset, self.fx, self.request, {})
        self.assertIn("estimated allowance", row["decision_explanation"].lower())
        self.assertIn("protected groceries", row["decision_explanation"].lower())

    def test_d02_forecast_exposes_the_missing_grocery_allowance(self):
        for case in load_split("development"):
            if not case["id"].startswith("D02-"):
                continue
            with self.subTest(case=case["id"]):
                prediction, _, _ = predict_visible(case["visible"])
                self.assertIn("confirm additional protected groceries costs",
                              prediction["decision"]["decision_explanation"].lower())

    def test_confirmed_zero_future_expenses_in_structured_workflow_remain_valid(self):
        result = evaluate_snapshot(snapshot(events=[]), planner_mode="off")
        self.assertEqual(result["outcome"], "completed")
        self.assertEqual(result["decision"]["recommended_payment_method"], "full_payment")
