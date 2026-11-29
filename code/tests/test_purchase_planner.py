import json
import unittest
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from events import CashFlow
from purchase_planner import choose_plan
from simulate import build_timeline, earliest_date_for_full_payment, is_payment_schedule_safe
from test_structured_adapter import snapshot
from structured_adapter import evaluate_snapshot

DAY = date(2026, 1, 1)


class ScheduleRegressionTests(unittest.TestCase):
    def test_payment_between_cash_flows_is_checked_before_later_salary(self):
        cash = CashFlow(DAY + timedelta(days=8), Decimal(200), "salary", "Synthetic salary",
                        None, "ledger", "fixed", None, Decimal(200), "USD")
        timeline = build_timeline(DAY, Decimal(100), Decimal(20), [cash])
        self.assertFalse(is_payment_schedule_safe(timeline, [(DAY + timedelta(days=4), Decimal(90))]))

    def test_installments_after_last_cash_flow_cannot_spend_protected_reserve(self):
        timeline = build_timeline(DAY, Decimal(100), Decimal(20), [])
        self.assertFalse(is_payment_schedule_safe(timeline, [
            (DAY + timedelta(days=10), Decimal(60)), (DAY + timedelta(days=20), Decimal(60))]))

    def test_wait_does_not_ignore_an_existing_reserve_breach(self):
        debit = CashFlow(DAY + timedelta(days=1), Decimal(-90), "rent", "Synthetic rent",
                         None, "ledger", "fixed", None, Decimal(90), "USD")
        credit = CashFlow(DAY + timedelta(days=2), Decimal(200), "salary", "Synthetic salary",
                          None, "ledger", "fixed", None, Decimal(200), "USD")
        timeline = build_timeline(DAY, Decimal(100), Decimal(20), [debit, credit])
        self.assertIsNone(earliest_date_for_full_payment(timeline, Decimal(50)))


class PlannerTests(unittest.TestCase):
    def test_verified_model_can_select_different_plans_for_same_numbers(self):
        value = snapshot()
        value["purchase"]["planning_goal"] = "flexibility"
        with patch("purchase_planner.llm_provider.call_text", return_value='{"choice":"deadline"}') as model:
            result = evaluate_snapshot(value, planner_mode="live")
        self.assertEqual(result["planner"], {"choice": "deadline",
            "payment_date": value["purchase"]["desired_completion_date"], "source": "llm"})
        sent = json.loads(model.call_args.args[1])
        self.assertEqual(sent["goal"], "flexibility")
        self.assertNotIn(value["purchase"]["item_name"], model.call_args.args[1])
        self.assertEqual(result["decision"]["affordability_status"], "affordable_now")

    def test_invalid_model_reply_preserves_forecast_without_creating_ai_plan(self):
        with patch("purchase_planner.llm_provider.call_text", return_value='{"choice":"today","amount":"1"}'):
            result = evaluate_snapshot(snapshot(), planner_mode="live")
        self.assertEqual(result["outcome"], "completed")
        self.assertNotIn("planner", result)
        self.assertIn("ai_plan_unavailable", result["warnings"])

    def test_model_cannot_select_option_that_misses_deadline(self):
        options = [{"id": "earliest", "date": "2026-01-05", "by_deadline": False}]
        with patch("purchase_planner.llm_provider.call_text", return_value='{"choice":"earliest"}'):
            with self.assertRaises(ValueError):
                choose_plan("earliest", options, mode="live")

    def test_local_model_uses_same_verified_option_contract(self):
        settings = {"PLANNER_PROVIDER": "llama_cpp", "PLANNER_MODEL": "test-model",
                    "PLANNER_LOCAL_URL": "http://127.0.0.1:18081"}
        with patch.dict("os.environ", settings), patch(
            "purchase_planner.llm_provider.call_llama_cpp", return_value='{"choice":"earliest"}'
        ) as local_model:
            result = evaluate_snapshot(snapshot(), planner_mode="live")
        self.assertEqual(result["planner"]["source"], "llm")
        self.assertEqual(result["planner"]["choice"], "earliest")
        self.assertEqual(local_model.call_args.kwargs["model"], "test-model")
        self.assertEqual(local_model.call_args.kwargs["origin"], settings["PLANNER_LOCAL_URL"])
