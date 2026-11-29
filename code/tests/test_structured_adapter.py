"""Synthetic contract/rule/isolation tests. No database, files, HTTP or model calls."""
import copy
import json
import re
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal, getcontext, localcontext
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from structured_adapter import evaluate_snapshot

DAY = date(2026, 10, 19)


def event(eid="event-1", amount="20000.00", offset=6, direction="debit", **changes):
    result = {"event_id": eid, "description": "Synthetic financial event", "direction": direction,
              "amount": amount, "currency": "INR", "settlement_date": (DAY + timedelta(days=offset)).isoformat(),
              "cash_state": "scheduled", "confirmation": "confirmed", "included_in_opening_balance": False}
    if direction == "credit":
        result["income_kind"] = "salary"
    result.update(changes)
    return result


def snapshot(balance="50000.00", reserve="10000.00", amount="15000.00", events=None):
    return {"schema_version": "1.0", "capability": "structured_full_payment_v1",
            "request_id": "request-synthetic", "snapshot_id": "snapshot-synthetic", "subject_ref": "subject-synthetic",
            "assembled_at": "2026-10-19T10:00:00Z",
            "profile": {"home_currency": "INR", "current_available_balance": balance,
                        "minimum_balance_to_keep": reserve, "balance_as_of_date": DAY.isoformat(),
                        "balance_basis": "settled_cash_excluding_unsettled_debits"},
            "coverage": {"expected_debits_complete_through": (DAY + timedelta(days=90)).isoformat(),
                         "confirmed_by_user": True, "recurrence_inference": False},
            "events": [] if events is None else events,
            "purchase": {"item_name": "Synthetic purchase", "request_date": DAY.isoformat(),
                         "requested_amount": amount, "desired_completion_date": (DAY + timedelta(days=30)).isoformat()}}


class StructuredAdapterTests(unittest.TestCase):
    def decision(self, value):
        result = evaluate_snapshot(value)
        self.assertEqual(result["outcome"], "completed", result)
        return result["decision"]

    def problem(self, value, outcome="inputs_incomplete"):
        result = evaluate_snapshot(value)
        self.assertEqual(result["outcome"], outcome, result)
        self.assertIsNone(result["decision"])
        self.assertNotIn("affordability_status", result)
        return result

    def test_affordable_now_and_amount_is_capped(self):
        result = self.decision(snapshot(events=[event()]))
        self.assertEqual(result["affordability_status"], "affordable_now")
        self.assertEqual(result["amount_safe_to_pay"], "15000.00")
        self.assertEqual(result["payment_plan"], [{"date": DAY.isoformat(), "amount": "15000.00"}])

    def test_exact_reserve_boundary_is_safe(self):
        result = self.decision(snapshot(balance="100.00", reserve="40.00", amount="50.00",
                                        events=[event(amount="10.00")]))
        self.assertEqual(result["affordability_status"], "affordable_now")

    def test_one_cent_below_boundary_is_unsafe(self):
        result = self.decision(snapshot(balance="99.99", reserve="40.00", amount="50.00",
                                        events=[event(amount="10.00")]))
        self.assertEqual(result["affordability_status"], "not_affordable")
        self.assertEqual(result["amount_safe_to_pay"], "49.99")

    def test_confirmed_salary_supports_later_full_payment(self):
        result = self.decision(snapshot(balance="12000.00", events=[event(direction="credit", amount="20000.00")]))
        self.assertEqual(result["affordability_status"], "affordable_later")
        self.assertEqual(result["recommended_payment_method"], "wait")
        self.assertEqual(result["earliest_date_for_full_payment"], (DAY + timedelta(days=6)).isoformat())

    def test_no_feasible_full_payment_is_completed_not_service_error(self):
        result = self.decision(snapshot(balance="12000.00"))
        self.assertEqual(result["affordability_status"], "not_affordable")
        self.assertEqual(result["recommended_payment_method"], "not_recommended")
        self.assertEqual(result["payment_plan"], [])
        self.assertIsNone(result["earliest_date_for_full_payment"])

    def test_later_bill_makes_current_headroom_unsafe(self):
        result = self.decision(snapshot(balance="30000.00", events=[event(amount="10000.00")]))
        self.assertEqual(result["affordability_status"], "not_affordable")
        self.assertEqual(result["amount_safe_to_pay"], "10000.00")

    def test_unconfirmed_income_is_excluded_with_warning(self):
        value = snapshot(balance="12000.00", events=[event(direction="credit", confirmation="unconfirmed")])
        result = evaluate_snapshot(value)
        self.assertEqual(result["decision"]["affordability_status"], "not_affordable")
        self.assertIn("unsettled_or_unconfirmed_credit_excluded", result["warnings"])

    def test_pending_credit_is_excluded_even_if_confirmed(self):
        result = self.decision(snapshot(balance="12000.00", events=[event(direction="credit", cash_state="pending")]))
        self.assertEqual(result["affordability_status"], "not_affordable")

    def test_non_salary_future_credits_never_fund_purchase(self):
        for kind in ("bonus", "commission", "refund", "investment_gain", "other"):
            with self.subTest(kind=kind):
                result = evaluate_snapshot(snapshot(balance="12000.00", events=[event(direction="credit", income_kind=kind)]))
                self.assertEqual(result["decision"]["affordability_status"], "not_affordable")
                self.assertIn("unsupported_future_income_excluded_until_settled", result["warnings"])

    def test_unknown_future_income_kind_needs_clarification(self):
        row = event(direction="credit")
        del row["income_kind"]
        self.problem(snapshot(events=[row]))

    def test_decimal_cents_are_exact(self):
        result = self.decision(snapshot(balance="0.30", reserve="0.10", amount="0.10", events=[event(amount="0.10")]))
        self.assertEqual(result["affordability_status"], "affordable_now")
        self.assertEqual(result["payment_plan"][0]["amount"], "0.10")

    def test_money_precision_and_formats_rejected(self):
        for bad in (0.1, 1, True, "NaN", "Infinity", "1e3", "0.001", "-1", " 1.00", "01.00", "100000000000000000.00", Decimal("1.00")):
            with self.subTest(value=repr(bad)):
                self.problem(snapshot(amount=bad), "invalid_input")

    def test_maximum_supported_precision_and_caller_context_isolation(self):
        value = snapshot(balance="99999999999999999.99", reserve="99999999999999999.98", amount="0.01")
        with localcontext() as context:
            context.prec = 3
            result = self.decision(value)
            self.assertEqual(getcontext().prec, 3)
        self.assertEqual(result["affordability_status"], "affordable_now")

    def test_zero_purchase_invalid_but_intentional_zero_balance_is_financial_input(self):
        self.problem(snapshot(amount="0.00"), "invalid_input")
        self.assertEqual(self.decision(snapshot(balance="0.00", reserve="0.00"))["affordability_status"], "not_affordable")

    def test_dates_are_explicit_strict_and_bounded(self):
        for bad in ("2026-2-01", "2026-02-30", "2026-10-19T00:00:00", 20261019, "9999-12-31"):
            with self.subTest(value=bad):
                value = snapshot(); value["purchase"]["request_date"] = bad
                self.problem(value, "invalid_input")

    def test_utc_assembly_timestamp_is_required(self):
        for bad in ("2026-10-19", "2026-10-19T10:00:00+05:30", "not-a-date"):
            with self.subTest(value=bad):
                value = snapshot(); value["assembled_at"] = bad
                self.problem(value, "invalid_input")

    def test_missing_balance_reserve_or_date_never_becomes_zero(self):
        for field in ("current_available_balance", "minimum_balance_to_keep", "balance_as_of_date", "balance_basis"):
            with self.subTest(field=field):
                value = snapshot(); del value["profile"][field]
                self.problem(value)

    def test_stale_or_future_balance_observation_is_incomplete(self):
        for offset in (-1, 1):
            value = snapshot(); value["profile"]["balance_as_of_date"] = (DAY + timedelta(days=offset)).isoformat()
            self.problem(value)

    def test_missing_expense_coverage_is_incomplete(self):
        for field in ("confirmed_by_user", "expected_debits_complete_through"):
            value = snapshot(); del value["coverage"][field]
            self.problem(value)
        value = snapshot(); value["coverage"]["confirmed_by_user"] = False
        self.problem(value)
        value = snapshot(); value["coverage"]["expected_debits_complete_through"] = (DAY + timedelta(days=89)).isoformat()
        self.problem(value)

    def test_missing_event_list_is_not_assumed_empty(self):
        value = snapshot(); del value["events"]
        self.problem(value)

    def test_missing_pending_amount_date_state_or_balance_effect_is_incomplete(self):
        for field in ("amount", "settlement_date", "cash_state", "confirmation", "included_in_opening_balance"):
            with self.subTest(field=field):
                row = event(cash_state="pending"); del row[field]
                self.problem(snapshot(events=[row]))

    def test_unknown_obligation_confirmation_is_incomplete(self):
        for confirmation in ("unknown", "unconfirmed"):
            self.problem(snapshot(events=[event(confirmation=confirmation)]))

    def test_same_day_pending_debit_reserved_once(self):
        value = snapshot(balance="30000.00", events=[event(offset=0, cash_state="pending", amount="10000.00")])
        result = evaluate_snapshot(value)
        self.assertEqual(result["normalization"]["effective_opening_balance"], "20000.00")
        self.assertEqual(result["normalization"]["reserved_opening_debit_event_ids"], ["event-1"])
        self.assertEqual(result["decision"]["amount_safe_to_pay"], "10000.00")

    def test_overdue_unpaid_debit_reserved_at_opening(self):
        result = evaluate_snapshot(snapshot(balance="30000.00", events=[event(offset=-3, amount="10000.00")]))
        self.assertEqual(result["normalization"]["effective_opening_balance"], "20000.00")

    def test_settled_history_not_replayed(self):
        result = evaluate_snapshot(snapshot(events=[event(offset=-1, cash_state="settled", included_in_opening_balance=True)]))
        self.assertEqual(result["normalization"]["effective_opening_balance"], "50000.00")
        self.assertEqual(result["decision"]["affordability_status"], "affordable_now")

    def test_settled_future_or_unreconciled_history_is_incomplete(self):
        self.problem(snapshot(events=[event(cash_state="settled", included_in_opening_balance=True)]))
        self.problem(snapshot(events=[event(offset=-1, cash_state="settled", included_in_opening_balance=False)]))

    def test_pending_included_in_settled_cash_basis_is_incomplete(self):
        self.problem(snapshot(events=[event(cash_state="pending", included_in_opening_balance=True)]))

    def test_unsettled_credit_today_or_overdue_never_increases_cash(self):
        for offset in (0, -2):
            result = self.decision(snapshot(balance="12000.00", events=[event(offset=offset, direction="credit")]))
            self.assertEqual(result["affordability_status"], "not_affordable")

    def test_future_same_day_defaults_to_debits_before_credits(self):
        value = snapshot(balance="100.00", reserve="50.00", amount="100.00",
                         events=[event("credit", "200.00", direction="credit"), event("debit", "150.00")])
        result = evaluate_snapshot(value)
        self.assertEqual(result["outcome"], "completed")
        self.assertEqual(result["decision"]["affordability_status"], "not_affordable")
        self.assertIn("same_day_debits_before_credits", result["warnings"])
        self.assertIsNone(result["decision"]["earliest_date_for_full_payment"])
        value["events"].reverse()
        self.assertEqual(evaluate_snapshot(value), result)
        value["coverage"]["same_day_cash_flow_ordering"] = "intraday_order_required"
        self.assertEqual(evaluate_snapshot(value), result)

    def test_explicit_daily_netting_is_disclosed_and_input_order_independent(self):
        value = snapshot(balance="100.00", reserve="50.00", amount="100.00",
                         events=[event("credit", "200.00", direction="credit"), event("debit", "150.00")])
        value["coverage"]["same_day_cash_flow_ordering"] = "daily_netting_confirmed"
        self.assertIn("same_day_flows_netted_as_confirmed", evaluate_snapshot(value)["warnings"])
        result = self.decision(value)
        self.assertEqual(result["affordability_status"], "affordable_later")
        value["events"].reverse()
        self.assertEqual(self.decision(value), result)

    def test_purchase_can_follow_settled_salary_if_prior_debits_preserve_reserve(self):
        value = snapshot(balance="100.00", reserve="50.00", amount="100.00",
                         events=[event("credit", "200.00", direction="credit"), event("debit", "50.00")])
        result = self.decision(value)
        self.assertEqual(result["affordability_status"], "affordable_later")
        self.assertEqual(result["earliest_date_for_full_payment"], (DAY + timedelta(days=6)).isoformat())

    def test_purchase_persists_before_next_days_debits_even_when_credit_covers_them(self):
        value = snapshot(balance="100.00", reserve="50.00", amount="50.00",
                         events=[event("credit", "200.00", direction="credit"), event("debit", "50.00")])
        result = self.decision(value)
        self.assertEqual(result["amount_safe_to_pay"], "0.00")
        self.assertEqual(result["affordability_status"], "affordable_later")

    def test_multiple_same_day_debits_need_no_intraday_credit_assumption(self):
        value = snapshot(events=[event("a", "10000.00"), event("b", "10000.00")])
        self.assertEqual(self.decision(value)["affordability_status"], "affordable_now")

    def test_reserve_breach_before_wait_cannot_be_certified_safe(self):
        value = snapshot(balance="5000.00", events=[event(direction="credit", amount="50000.00")])
        for ordering in (None, "daily_netting_confirmed"):
            if ordering:
                value["coverage"]["same_day_cash_flow_ordering"] = ordering
            result = evaluate_snapshot(value)
            self.assertEqual(result["decision"]["affordability_status"], "not_affordable")
            self.assertIsNone(result["decision"]["earliest_date_for_full_payment"])
            self.assertIn("baseline_reserve_breach", result["warnings"])

    def test_intermediate_baseline_breach_before_later_income_is_rejected(self):
        value = snapshot(balance="15000.00", events=[event(amount="10000.00", offset=1),
                         event("income", "50000.00", offset=8, direction="credit")])
        self.assertEqual(self.decision(value)["affordability_status"], "not_affordable")

    def test_negative_effective_balance_is_valid_unfavorable_data(self):
        result = evaluate_snapshot(snapshot(balance="100.00", reserve="0.00", events=[event(amount="200.00", offset=0)]))
        self.assertEqual(result["outcome"], "completed")
        self.assertEqual(result["normalization"]["effective_opening_balance"], "-100.00")
        self.assertEqual(result["decision"]["affordability_status"], "not_affordable")

    def test_horizon_day_90_bill_is_included_day_91_is_excluded(self):
        for offset, expected in ((90, "not_affordable"), (91, "affordable_now")):
            value = snapshot(balance="30000.00", events=[event(amount="10000.00", offset=offset)])
            self.assertEqual(self.decision(value)["affordability_status"], expected)
        self.assertIn("events_beyond_horizon_excluded", evaluate_snapshot(value)["warnings"])

    def test_horizon_day_90_salary_can_support_payment_day_91_cannot(self):
        for offset, expected in ((90, "affordable_later"), (91, "not_affordable")):
            value = snapshot(balance="12000.00", events=[event(offset=offset, direction="credit")])
            self.assertEqual(self.decision(value)["affordability_status"], expected)

    def test_capacity_after_the_deadline_has_no_payment_instruction(self):
        value = snapshot(balance="12000.00", events=[event(direction="credit", offset=8)])
        value["purchase"]["desired_completion_date"] = (DAY + timedelta(days=1)).isoformat()
        with patch("purchase_planner.choose_plan", return_value={"choice": "defer"}) as planner:
            result = evaluate_snapshot(value, planner_mode="offline")
        self.assertEqual(planner.call_args.args[1], [{"id": "defer", "date": None, "by_deadline": True}])
        self.assertEqual(result["decision"]["affordability_status"], "affordable_later")
        self.assertEqual(result["decision"]["earliest_date_for_full_payment"], (DAY + timedelta(days=8)).isoformat())
        self.assertEqual(result["decision"]["recommended_payment_method"], "not_recommended")
        self.assertEqual(result["decision"]["payment_plan"], [])
        self.assertIn("No payment is recommended", result["decision"]["decision_explanation"])
        self.assertFalse(result["decision"]["completes_by_deadline"])
        self.assertIn("desired_completion_date_not_met", result["warnings"])
        del value["purchase"]["desired_completion_date"]
        self.problem(value)

    def test_recurring_income_is_not_inferred_from_history(self):
        value = snapshot(balance="12000.00", events=[event(str(i), offset=-30*i, direction="credit",
                         cash_state="settled", included_in_opening_balance=True) for i in (1, 2, 3)])
        self.assertEqual(self.decision(value)["affordability_status"], "not_affordable")

    def test_cancelled_failed_unrealized_non_cash_are_excluded(self):
        for state, direction in (("cancelled", "debit"), ("failed", "credit"), ("unrealized", "credit"), ("scheduled", "non_cash")):
            with self.subTest(state=state, direction=direction):
                result = self.decision(snapshot(events=[event(cash_state=state, direction=direction)]))
                self.assertEqual(result["affordability_status"], "affordable_now")

    def test_duplicate_ids_mixed_currencies_and_unsupported_capability(self):
        self.problem(snapshot(events=[event(), event()]), "invalid_input")
        self.problem(snapshot(events=[event(currency="USD")]), "unsupported_capability")
        value = snapshot(); value["coverage"]["recurrence_inference"] = True
        self.problem(value, "unsupported_capability")
        value = snapshot(); value["capability"] = "installments"
        self.problem(value, "unsupported_capability")

    def test_invalid_object_types_and_unknown_fields(self):
        for value in (None, [], "snapshot", {1: "value"}):
            self.problem(value, "inputs_incomplete" if value is None else "invalid_input")
        for parent, field, bad in (("coverage", "same_day_cash_flow_ordering", []),
                                   ("coverage", "confirmed_by_user", "true"),
                                   ("profile", "bank_password", "must-not-appear-in-errors")):
            value = snapshot(); value[parent][field] = bad
            result = self.problem(value, "invalid_input")
            self.assertNotIn("must-not-appear-in-errors", json.dumps(result))

    def test_input_limits_and_invalid_event_shape(self):
        self.problem(snapshot(events=[event()] * 1001), "invalid_input")
        value = snapshot(); value["events"] = "not-a-list"
        self.problem(value, "invalid_input")
        self.problem(snapshot(events=[None]))
        value = snapshot(); value["purchase"]["item_name"] = "x" * (1024 * 1024)
        self.problem(value, "invalid_input")

    def test_evaluation_has_no_io_network_or_model_path(self):
        value = snapshot(events=[event()])
        with patch("builtins.open", side_effect=AssertionError("No file I/O")), \
             patch("socket.create_connection", side_effect=AssertionError("No network")):
            self.assertEqual(self.decision(value)["affordability_status"], "affordable_now")

    def test_input_is_unchanged_and_result_mutation_does_not_leak(self):
        value = snapshot(events=[event()]); before = copy.deepcopy(value)
        result = evaluate_snapshot(value)
        self.assertEqual(value, before)
        result["decision"]["payment_plan"].clear()
        result["normalization"]["excluded_event_ids"].append("foreign-id")
        self.assertTrue(self.decision(value)["payment_plan"])
        self.assertEqual(evaluate_snapshot(value)["normalization"]["excluded_event_ids"], [])

    def test_same_user_date_and_ids_can_be_reused_without_stale_cache(self):
        for balance, expected in (("12000.00", "not_affordable"), ("50000.00", "affordable_now"), ("12000.00", "not_affordable")):
            self.assertEqual(self.decision(snapshot(balance=balance))["affordability_status"], expected)

    def test_concurrent_independent_requests_with_colliding_local_ids(self):
        values = [snapshot(balance="12000.00" if i % 2 else "50000.00", events=[event(amount="1.00")]) for i in range(80)]
        for i, value in enumerate(values):
            value["subject_ref"] = f"subject-{i % 3}"
        before = copy.deepcopy(values)
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(evaluate_snapshot, values))
        for i, result in enumerate(results):
            self.assertEqual(result["decision"]["affordability_status"], "not_affordable" if i % 2 else "affordable_now")
        self.assertEqual(values, before)

    def test_unexpected_engine_failure_is_not_reported_as_invalid_or_unaffordable(self):
        with patch("structured_adapter.calculate_decision", side_effect=RuntimeError("engine unavailable")):
            with self.assertRaises(RuntimeError):
                evaluate_snapshot(snapshot())

    def test_documented_request_and_completed_decision_examples(self):
        document = Path(__file__).resolve().parents[2] / "product/docs/engine-integration.md"
        if not document.exists():
            self.skipTest("Design document is not included in this code-only package")
        examples = [json.loads(block) for block in re.findall(r"```json\s*\n(.*?)\n```",
                    document.read_text(encoding="utf-8"), re.S)]
        request, positive, negative = examples[:3]
        result = evaluate_snapshot(request)
        for key in ("outcome", "engine_version", "forecast_end_date"):
            self.assertEqual(result[key], positive[key])
        for key in ("amount_safe_to_pay", "affordability_status", "recommended_payment_method", "payment_plan"):
            self.assertEqual(result["decision"][key], positive["decision"][key])
        request["request_id"] = negative["request_id"]
        request["purchase"]["requested_amount"] = "40000.00"
        result = evaluate_snapshot(request)
        for key in ("amount_safe_to_pay", "affordability_status", "recommended_payment_method", "payment_plan"):
            self.assertEqual(result["decision"][key], negative["decision"][key])


if __name__ == "__main__":
    unittest.main()
