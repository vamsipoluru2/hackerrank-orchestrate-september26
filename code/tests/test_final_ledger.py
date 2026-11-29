"""Ledger identity and transfer safety through the CSV entry point."""

import unittest
from decimal import Decimal

from evaluation.phase4a.build_fixtures import csv_case, day, event, load_split, message, recurring
from evaluation.phase4a.production import predict_visible
from evaluation.phase4a.run import assess_case


class LedgerIdentityTests(unittest.TestCase):
    def test_distinct_power_and_water_cases_match_the_reference(self):
        for case in load_split("development"):
            if case["id"].startswith("D10-"):
                with self.subTest(case=case["id"]):
                    self.assertTrue(assess_case(case)["comparison"]["all_six"])

    def test_renamed_link_to_older_occurrence_replaces_only_its_own_bill(self):
        power, _ = recurring("power", "Power provider", "utilities", "debit", 100, 5)
        water, _ = recurring("water", "Water provider", "utilities", "debit", 100, 5)
        done = event("booked", "Renamed power provider", "utilities", "debit", 120, 4, linked="power-2")
        distinct = event("meter", "Separate meter fee", "utilities", "debit", 100, 4)
        case = csv_case(opening=5000, reserve=1000, price=1500, events=power + water + [done, distinct],
                        why="An identified bill replaces its own occurrence. A separate fee and water still settle.")
        _, forecast, _ = predict_visible(dict(case["visible"], request_id="ledger-link"))
        amounts = sorted(flow.amount for flow in forecast.flows if flow.day.isoformat() == day(4))
        self.assertEqual(amounts, [Decimal("-120"), Decimal("-100"), Decimal("-100")])


class InternalTransferTests(unittest.TestCase):
    notice = "This is an instantaneous transfer between your two accounts. Both accounts are included in your available cash."

    def forecast(self, *, incoming=(), outgoing=True, notices=None):
        debit = event("out", "Transfer from checking", "transfer", "debit", 1000, 4)
        bill = event("bill", "Real utility bill", "utilities", "debit", 700, 4)
        bonus = event("bonus", "Pending credit", "salary", "credit", 9000, 4, state="pending")
        case = csv_case(opening=5000, reserve=1000, price=1500,
                        events=([debit] if outgoing else []) + [bill, bonus, *incoming],
                        messages=[message(self.notice, related_event="out", sender="bank")] if notices is None else notices,
                        why="Only a verified internal movement can leave the combined forecast cash unchanged.")
        _, forecast, _ = predict_visible(dict(case["visible"], request_id="internal-transfer"))
        return [flow.amount for flow in forecast.flows]

    def test_matching_same_wallet_pair_leaves_only_real_obligations(self):
        credit = event("in", "Transfer to savings", "transfer", "credit", 1000, 4, linked="out")
        self.assertEqual(self.forecast(incoming=[credit]), [Decimal("-700")])

    def test_distinct_delay_pending_amount_mismatch_or_multiple_legs_keep_debit(self):
        credit = event("in", "Transfer to savings", "transfer", "credit", 1000, 4, linked="out")
        for incoming in ([], [dict(credit, settlement_date=day(5))], [dict(credit, status="pending")],
                         [dict(credit, amount="900")], [credit, dict(credit, event_id="extra")]):
            with self.subTest(incoming=incoming):
                self.assertEqual(sorted(self.forecast(incoming=incoming)), [Decimal("-1000"), Decimal("-700")])

    def test_unconfirmed_cash_scope_late_or_other_request_cannot_release_debit(self):
        credit = event("in", "Transfer to savings", "transfer", "credit", 1000, 4, linked="out")
        for notice in (
            message(self.notice.replace("are included", "are not included"), related_event="out", sender="bank"),
            message(self.notice, related_event="out", sender="bank", offset=1),
            message(self.notice, related_event="out", sender="bank", scope="another-request"),
            message(self.notice, related_event="out", sender="seller"),
        ):
            with self.subTest(notice=notice):
                self.assertEqual(sorted(self.forecast(incoming=[credit], notices=[notice])),
                                 [Decimal("-1000"), Decimal("-700")])

    def test_incoming_transfer_without_matching_debit_is_not_income(self):
        credit = event("in", "Transfer to savings", "transfer", "credit", 1000, 4, linked="out")
        self.assertEqual(self.forecast(incoming=[credit], outgoing=False), [Decimal("-700")])

    def test_newer_conflicting_bank_notice_keeps_the_outgoing_obligation(self):
        credit = event("in", "Transfer to savings", "transfer", "credit", 1000, 4, linked="out")
        approved = message(self.notice, related_event="out", sender="bank", offset=-2)
        correction = dict(message("The transfer was delayed.", related_event="out", sender="bank"),
                          message_id="correction")
        self.assertEqual(sorted(self.forecast(incoming=[credit], notices=[correction, approved])),
                         [Decimal("-1000"), Decimal("-700")])
