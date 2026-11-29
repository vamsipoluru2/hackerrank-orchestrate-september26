"""Independent Phase 4A evaluation and explicit baseline mismatches."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evaluation.phase4a import reference
from evaluation.phase4a.build_fixtures import DATA, day, load_split, write_fixtures
from evaluation.phase4a.metrics import audit_prediction, summarize
from evaluation.phase4a.production import Forecast
from evaluation.phase4a.run import assess_case, main


def read_development():
    return {case["id"]: case for case in load_split("development")}


class FrozenCaseTests(unittest.TestCase):
    def test_families_and_ids_are_disjoint_and_canonical(self):
        development, holdout = load_split("development"), load_split("holdout")
        self.assertEqual((len(development), len(holdout)), (80, 40))
        self.assertFalse({c["family"] for c in development} & {c["family"] for c in holdout})
        self.assertFalse({c["id"] for c in development} & {c["id"] for c in holdout})
        self.assertEqual(len({c["family"] for c in development + holdout}), 30)
        for case in development + holdout:
            with self.subTest(case=case["id"]):
                self.assertTrue(case["reference"]["reasoning"])
                self.assertTrue(case["invariants"])
                visible = case["visible"].get("snapshot", case["visible"])
                visible_ids = {row["event_id"] for row in visible["events"]}
                realized_ids = {row["id"] for row in case["reference"]["realized_events"]}
                self.assertFalse(visible_ids & realized_ids)
                self.assertEqual(bool(realized_ids), case["kind"] == "realized_forecast")

    def test_reference_fixtures_rebuild_byte_for_byte_without_production(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "fixture-copy"
            with patch("evaluation.phase4a.run.predict_visible", side_effect=AssertionError("Production not allowed")):
                write_fixtures(target)
            for name in ("manifest.json", "development.jsonl", "holdout.jsonl"):
                self.assertEqual((target / name).read_bytes(), (DATA / name).read_bytes().replace(b"\r\n", b"\n"))
            with self.assertRaises(FileExistsError):
                write_fixtures(target)

    def test_scoring_hands_only_visible_payload_to_predictor(self):
        case = read_development()["D02-01"]
        with patch("evaluation.phase4a.run.predict_visible") as predictor:
            predictor.return_value = ({"outcome": "inputs_incomplete", "decision": None}, None, 0)
            assess_case(case)
        predictor.assert_called_once_with(case["visible"])
        payload = json.dumps(predictor.call_args.args[0])
        self.assertNotIn("realized_events", payload)
        self.assertNotIn("balance_trace", payload)
        for item in case["reference"]["realized_events"]:
            self.assertNotIn(item["id"], payload)

    def test_holdout_cli_requires_explicit_final_run_before_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "holdout-report"
            args = ["phase4a", "--suite", "holdout", "--output-dir", str(destination)]
            with patch.object(sys, "argv", args), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    main()
            self.assertEqual(error.exception.code, 2)
            self.assertFalse(destination.exists())


class ReferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = read_development()

    def test_credit_exclusion_and_opening_hold_are_independent_of_engine(self):
        terms = reference.Terms(reference.as_day(day(0)), reference.as_day(day(20)), "INR", Decimal("120.00"),
                                Decimal("60.00"), Decimal("60.00"), frozenset({"full_payment"}))

        def row(identifier, when, amount, direction, state, **kwargs):
            return dict(id=identifier, date=day(when), amount=amount, direction=direction, cash_state=state,
                        confirmed=True, **kwargs)

        records = [
            row("old", -4, "50.00", "debit", "settled", included_in_opening_balance=True),
            row("due-at-opening", -1, "20.00", "debit", "pending"),
            row("pending-credit", 2, "100.00", "credit", "pending", income_kind="salary"),
            row("bonus", 3, "100.00", "credit", "scheduled", income_kind="bonus"),
            row("cancelled", 3, "25.00", "debit", "cancelled"),
            row("bill", 5, "40.00", "debit", "scheduled"),
            row("payroll", 5, "100.00", "credit", "scheduled", income_kind="salary"),
        ]
        flows = reference.reference_flows(terms, {"contractual_events": records})
        self.assertEqual([(flow.day.isoformat(), flow.amount) for flow in flows], [
            (day(0), Decimal("-20.00")), (day(5), Decimal("-40.00")), (day(5), Decimal("100.00")),
        ])
        safe, earliest, _ = reference.capacity(terms, flows)
        self.assertEqual(safe, Decimal("0.00"))
        self.assertEqual(earliest.isoformat(), day(5))

    def test_reference_deadline_changes_eligibility_without_changing_financial_capacity(self):
        for family, method, earliest_days in (
            ("D04", "wait", (9, 10, 11)),
            ("D17", "partial_payment", (9, 10, 11)),
            ("D18", "installments", (19, 19, 19)),
        ):
            for ordinal, when in enumerate(earliest_days, 1):
                identifier = f"{family}-{ordinal:02}"
                with self.subTest(identifier=identifier):
                    expected = reference.label(self.cases[identifier])
                    self.assertEqual(expected["earliest_date_for_full_payment"], day(when))
                    self.assertEqual(expected["acceptable_recommendations"][0]["recommended_payment_method"],
                                     method if ordinal < 3 else "not_recommended")

    def test_plan_date_and_amount_must_match_an_eligible_installment_offer(self):
        case = self.cases["D18-01"]
        terms = reference.case_terms(case["visible"])
        flows = reference.reference_flows(terms, case["reference"])
        expected = case["expected"]
        decision = dict(expected, **expected["acceptable_recommendations"][0])
        offers = case["visible"]["payment_options"]
        good = reference.validate_plan(terms, flows, decision, offers, {})
        self.assertFalse(good["deadline_violation"])
        self.assertTrue(good["reserve_safe"])
        self.assertEqual(good["eligibility"], [])
        payments = [dict(entry) for entry in decision["payment_plan"]]
        payments[0]["amount"] = "6299.99"
        altered = reference.validate_plan(terms, flows, dict(decision, payment_plan=payments), offers, {})
        self.assertEqual(altered["eligibility"], ["no_exact_eligible_installment_offer"])

    def test_protected_changes_cannot_improve_independent_reserve_replay(self):
        case = self.cases["D19-04"]
        terms = reference.case_terms(case["visible"])
        flows = reference.reference_flows(terms, case["reference"])
        decision = dict(case["expected"], **reference.recommendation(
            "affordable_with_plan", "full_payment", ((terms.start, terms.price),),
            [{"action": "stop", "event_id": "lesson-3"}],
        ))
        rules = case["reference"]["change_rules"]
        self.assertTrue(reference.validate_plan(terms, flows, decision, (), rules, assume_emitted_changes=True)["reserve_safe"])
        checked = reference.validate_plan(terms, flows, decision, (), rules)
        self.assertFalse(checked["reserve_safe"])
        self.assertEqual(checked["eligibility"], ["ineligible_spending_change"])

    def test_payment_outside_horizon_fails_eligibility_without_fabricating_a_reserve_breach(self):
        case = self.cases["D04-03"]
        terms = reference.case_terms(case["visible"])
        flows = reference.reference_flows(terms, case["reference"])
        decision = dict(case["expected"], **reference.recommendation(
            "affordable_later", "wait", ((reference.as_day(day(91)), terms.price),),
        ))
        decision["decision_explanation"] = "Pay in full after the forecast."
        audit = audit_prediction(
            {"outcome": "completed", "decision": decision}, forecast=Forecast(terms, flows, {}, ()),
        )
        findings = audit["production"]
        self.assertIsNone(findings["reserve_safe"])
        self.assertTrue(findings["deadline_violation"])
        self.assertIn("payment_outside_forecast", findings["eligibility"])
        row = {"comparison": None, "prediction": {"outcome": "completed", "decision": decision},
               "validation": audit, "latency_ms": 0}
        totals = summarize([row])["compliance"]["production"]
        self.assertEqual(totals["schedules_checked"], 1)
        self.assertEqual(totals["reserve_schedules_checked"], 0)
        self.assertEqual(totals["reserve_violations"], 0)

    def test_output_shape_rejects_non_array_schedules_and_empty_explanations(self):
        case = self.cases["D04-03"]
        terms = reference.case_terms(case["visible"])
        expected = case["expected"]
        valid = dict(expected, **expected["acceptable_recommendations"][0], decision_explanation="Wait.")
        forecast = Forecast(terms, reference.reference_flows(terms, case["reference"]), {}, ())
        for changes in ({"payment_plan": {}}, {"spending_changes_needed": ""}, {"decision_explanation": " "}):
            with self.subTest(changes=changes):
                prediction = {"outcome": "completed", "decision": dict(valid, **changes)}
                self.assertTrue(audit_prediction(prediction, forecast=forecast)["invalid_output"])

    def test_zero_requested_amount_excluded_from_normalized_metrics(self):
        row = assess_case(self.cases["D02-01"])
        row["requested_amount"] = "0.00"
        accuracy = summarize([row])["amount_accuracy"]
        self.assertEqual(accuracy["comparable"], 1)
        self.assertEqual(accuracy["normalization"]["nonpositive_price_excluded"], 1)
        self.assertIsNone(accuracy["normalization"]["mean_absolute_error_pct"])


class ProductionDeadlineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cases = read_development()
        ids = [f"{family}-{index:02}" for family in ("D04", "D17", "D18") for index in (1, 2, 3, 4)]
        cls.rows = {identifier: assess_case(cases[identifier]) for identifier in ids}
        for identifier, row in cls.rows.items():
            if row["prediction"]["outcome"] != "completed" or row["validation"]["invalid_output"]:
                raise AssertionError(f"Invalid baseline prediction in {identifier}")

    def test_all_three_methods_before_and_on_the_deadline(self):
        for family, method in (("D04", "wait"), ("D17", "partial_payment"), ("D18", "installments")):
            for ordinal in (1, 2):
                with self.subTest(family=family, ordinal=ordinal):
                    row = self.rows[f"{family}-{ordinal:02}"]
                    self.assertEqual(row["prediction"]["decision"]["recommended_payment_method"], method)
                    self.assertTrue(row["comparison"]["all_six"])
                    self.assertFalse(row["validation"]["independent"]["deadline_violation"])

    def test_capacity_date_remains_visible_after_deadline(self):
        for identifier, when in (("D04-03", 11), ("D17-03", 11), ("D18-03", 19)):
            with self.subTest(identifier=identifier):
                self.assertEqual(self.rows[identifier]["prediction"]["decision"]["earliest_date_for_full_payment"], day(when))

    def test_partial_after_deadline_or_without_permission_is_rejected(self):
        for identifier in ("D17-03", "D17-04"):
            with self.subTest(identifier=identifier):
                row = self.rows[identifier]
                self.assertTrue(row["comparison"]["all_six"])
                self.assertIsNone(row["validation"]["independent"]["deadline_violation"])

    def test_installment_longer_than_the_accepted_term_is_rejected(self):
        self.assertTrue(self.rows["D18-04"]["comparison"]["all_six"])

    def test_late_wait_is_ineligible_even_when_financially_safe(self):
        row = self.rows["D04-03"]
        self.assertEqual(row["prediction"]["decision"]["recommended_payment_method"], "not_recommended")
        self.assertTrue(row["comparison"]["all_six"])
        self.assertIn(day(10), row["prediction"]["decision"]["decision_explanation"])
        self.assertIn(day(11), row["prediction"]["decision"]["decision_explanation"])

    def test_installment_final_payment_after_deadline_is_ineligible(self):
        row = self.rows["D18-03"]
        self.assertEqual(row["prediction"]["decision"]["recommended_payment_method"], "not_recommended")
        self.assertTrue(row["comparison"]["all_six"])


class KnownForecastRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cases = read_development()
        ids = ("D02-01", "D08-01", "D08-02", "D08-03", "D08-04", "D10-01", "D13-01", "D19-04")
        cls.rows = {identifier: assess_case(cases[identifier]) for identifier in ids}
        for identifier, row in cls.rows.items():
            if row["prediction"]["outcome"] != "completed" or row["validation"]["invalid_output"]:
                raise AssertionError(f"Invalid baseline prediction in {identifier}")

    @unittest.expectedFailure
    def test_grocery_realization_preserves_reserve(self):
        row = self.rows["D02-01"]["validation"]["independent"]
        self.assertIsNot(row["reserve_safe"], False)

    def test_later_dated_notice_is_not_used(self):
        self.assertTrue(self.rows["D08-01"]["comparison"]["all_six"])

    def test_notice_scoped_to_another_request_is_not_used(self):
        self.assertTrue(self.rows["D08-02"]["comparison"]["all_six"])

    def test_confirmed_one_time_invoice_is_not_repeated(self):
        self.assertTrue(self.rows["D08-03"]["comparison"]["all_six"])

    def test_later_settled_posting_is_not_known_at_request(self):
        self.assertTrue(self.rows["D08-04"]["comparison"]["all_six"])

    def test_confirmation_of_power_bill_retains_separate_water_debit(self):
        self.assertTrue(self.rows["D10-01"]["comparison"]["fields"]["amount_safe_to_pay"])

    def test_linked_internal_transfer_leaves_combined_cash_unchanged(self):
        self.assertTrue(self.rows["D13-01"]["comparison"]["all_six"])

    def test_protected_childcare_cannot_be_stopped(self):
        row = self.rows["D19-04"]
        self.assertEqual(row["validation"]["independent"]["eligibility"], [])
        self.assertEqual(row["prediction"]["decision"]["recommended_payment_method"], "not_recommended")
        self.assertTrue(row["comparison"]["all_six"])


if __name__ == "__main__":
    unittest.main()
