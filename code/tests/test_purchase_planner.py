import json
import unittest
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from events import CashFlow
from llm_provider import LlmNotConfigured
from purchase_planner import choose_plan
from simulate import build_timeline, earliest_date_for_full_payment, is_payment_schedule_safe
from test_structured_adapter import DAY as REQUEST_DAY, event, snapshot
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

    def test_invalid_model_reply_uses_the_verified_offline_option(self):
        value = snapshot()
        value["purchase"]["planning_goal"] = "flexibility"
        baseline = evaluate_snapshot(value, planner_mode="off")
        for raw in ('not JSON', '{"choice":"today","amount":"1"}', '{"choice":"unknown"}',
                    '{"choice":"earliest","choice":"deadline"}'):
            with self.subTest(raw=raw), patch("purchase_planner.llm_provider.call_text", return_value=raw):
                result = evaluate_snapshot(value, planner_mode="live")
            self.assertEqual(result["decision"], baseline["decision"])
            self.assertEqual(result["planner"], {"source": "offline", "choice": "deadline",
                "payment_date": value["purchase"]["desired_completion_date"]})
            self.assertIn("ai_plan_unavailable", result["warnings"])

    def test_missing_key_timeout_and_provider_error_use_the_same_fallback(self):
        value = snapshot()
        offline = evaluate_snapshot(value, planner_mode="offline")
        for error in (LlmNotConfigured(), TimeoutError(), RuntimeError()):
            with self.subTest(error=type(error)), patch("purchase_planner.llm_provider.call_text", side_effect=error):
                result = evaluate_snapshot(value, planner_mode="live")
            self.assertEqual(result["planner"], offline["planner"])
            self.assertEqual(result["decision"], offline["decision"])
            self.assertIn("ai_plan_unavailable", result["warnings"])

    def test_late_payment_is_never_sent_to_live_provider(self):
        value = snapshot(balance="10000.00", events=[event(direction="credit", offset=10)])
        value["purchase"]["desired_completion_date"] = (REQUEST_DAY + timedelta(days=5)).isoformat()
        with patch("purchase_planner.llm_provider.call_text") as model:
            result = evaluate_snapshot(value, planner_mode="live")
        model.assert_not_called()
        self.assertEqual(result["decision"]["payment_plan"], [])
        self.assertEqual(result["decision"]["earliest_date_for_full_payment"],
                         (REQUEST_DAY + timedelta(days=10)).isoformat())
        self.assertEqual(result["planner"], {"source": "offline", "choice": "defer", "payment_date": None})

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
