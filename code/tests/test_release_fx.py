"""Evidence and batch-contract regressions for dated currency conversion."""

import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from data_loader import ExchangeRate
from evaluation.phase4a.build_fixtures import csv_case, day, event
from evaluation.phase4a.production import _write_inputs, predict_visible
from evaluation.phase4a.run import OUTPUT_HEADER, read_csv
from fx import FxConverter, MissingExchangeRate
from main import run


class SettlementQuoteTests(unittest.TestCase):
    def test_direct_decimal_and_independently_supplied_reverse_quotes(self):
        settlement = date(2026, 4, 7)
        fx = FxConverter([ExchangeRate(settlement, "EUR", "INR", Decimal("91.237")),
                          ExchangeRate(settlement, "INR", "EUR", Decimal("0.0104"))])
        self.assertEqual(fx.convert(Decimal("117.35"), "EUR", "INR", settlement), Decimal("10706.66195"))
        self.assertEqual(fx.get_rate("INR", "EUR", settlement), Decimal("0.0104"))
        self.assertEqual(fx.get_rate("INR", "INR", None), Decimal(1))

    def test_missing_date_direction_and_pivot_are_reported_incomplete(self):
        cases = {
            "prior": [("EUR", "INR", day(2))],
            "future": [("EUR", "INR", day(4))],
            "inverse_only": [("INR", "EUR", day(3))],
            "pivot_only": [("EUR", "USD", day(3)), ("USD", "INR", day(3))],
        }
        for name, quotes in cases.items():
            with self.subTest(quotes=name):
                bill = event("euro-bill", "Utility debit", "utilities", "debit", "117.35", 3, currency="EUR")
                rates = [dict(rate_date=when, from_currency=source, to_currency=target, rate="89.5")
                         for source, target, when in quotes]
                case = csv_case(opening=30000, reserve=12000, price=9000, events=[bill], fx=rates, why="test")
                prediction, forecast, _ = predict_visible(dict(case["visible"], request_id="fx-test"))
                self.assertIsNone(forecast)
                self.assertIsNone(prediction["decision"])
                self.assertEqual(prediction["outcome"], "inputs_incomplete")
                self.assertEqual(prediction["error"]["fields"][0]["path"], "events.euro-bill.settlement_date_fx")
                self.assertIn(f"EUR to INR on {day(3)}", prediction["error"]["message"])

    def test_missing_settlement_date_does_not_use_event_date_as_fx_date(self):
        settlement = date(2026, 4, 7)
        fx = FxConverter([ExchangeRate(settlement, "EUR", "INR", Decimal("91.237"))])
        with self.assertRaisesRegex(MissingExchangeRate, "settlement date is missing"):
            fx.get_rate("EUR", "INR", None)

    def test_missing_quote_keeps_csv_shape_and_does_not_block_next_request(self):
        bill = event("euro-bill", "Utility debit", "utilities", "debit", "117.35", 8, currency="EUR")
        case = csv_case(opening=30000, reserve=12000, price=9000, events=[bill], why="test")
        visible = dict(case["visible"], request_id="missing-quote")
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            _write_inputs(path, visible)
            other = path / "other"
            other.mkdir()
            _write_inputs(other, dict(visible, request_id="valid", events=[]))
            for name in ("financial_profiles.csv", "requests.csv"):
                with (path / name).open("ab") as handle:
                    handle.write((other / name).read_bytes().split(b"\n", 1)[1])
            result = run(path, "requests.csv", path / "predictions.csv")
            header, exported = read_csv(path / "predictions.csv")
        self.assertEqual(header, OUTPUT_HEADER)
        self.assertEqual(result, exported)
        missing, valid = result
        self.assertEqual(missing["request_id"], "missing-quote")
        self.assertEqual(missing["recommended_payment_method"], "not_recommended")
        self.assertEqual(missing["payment_plan"], "none")
        self.assertEqual(missing["amount_safe_to_pay"], "0")
        self.assertIn("Payment capacity could not be verified", missing["decision_explanation"])
        self.assertEqual(valid["request_id"], "valid")
        self.assertEqual(valid["recommended_payment_method"], "full_payment")
