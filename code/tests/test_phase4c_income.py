"""End-to-end CSV evidence and income projection regressions."""

import unittest
from decimal import Decimal

from evaluation.phase4a.build_fixtures import csv_case, day, event, load_split, message, recurring
from evaluation.phase4a.production import predict_visible


INVOICE = "The client approved an invoice payment of INR 21000 on 2026-04-10 for this completed job only."


def forecast(**kwargs):
    case = csv_case(opening=17000, reserve=9000, price=16000, why="Synthetic evidence.", **kwargs)
    visible = dict(case["visible"], request_id="income-test")
    return predict_visible(visible)[1].flows


def credits(flows):
    return sorted((flow.day.isoformat(), flow.amount) for flow in flows if flow.amount > 0)


class IncomeEvidenceTests(unittest.TestCase):
    def test_notice_availability_uses_utc_and_the_start_of_request_day(self):
        for sent_at, accepted in (
            ("2026-03-31", True),
            ("2026-04-01T01:00:00+01:00", True),
            ("2026-03-31T20:00:01-04:00", False),
            ("2026-04-01", False),
            ("2026-04-01T09:00:00Z", False),
            ("", False),
            ("not a timestamp", False),
        ):
            with self.subTest(sent_at=sent_at):
                notice = dict(message(INVOICE), sent_at=sent_at)
                self.assertEqual(bool(credits(forecast(messages=[notice]))), accepted)

    def test_unavailable_and_out_of_scope_notices_cannot_replace_eligible_notice(self):
        seen = message(INVOICE, offset=-2)
        late = dict(message(INVOICE.replace("21000", "35000"), offset=2), message_id="late")
        other = dict(message(INVOICE.replace("21000", "45000"), offset=-1, scope="other-request"),
                     message_id="other")
        projected = credits(forecast(messages=[seen, late, other]))
        self.assertTrue(projected)
        self.assertEqual(projected[0], (day(9), Decimal("21000")))

    def test_conflicts_use_actual_timestamp_and_keep_latest_available_change(self):
        history, _ = recurring("work", "Payroll", "salary", "credit", 21000, 15)
        earlier = dict(message("Your monthly salary has increased to INR 22000 effective 2026-04-15."),
                       sent_at="2026-03-31T20:00:00+02:00")
        latest = dict(message("Your monthly salary has increased to INR 23000 effective 2026-04-15."),
                      message_id="latest", sent_at="2026-03-31T19:00:00Z")
        after = dict(latest, message_id="after", sent_at="2026-04-02T00:00:00Z",
                     message_text=latest["message_text"].replace("23000", "90000"))
        self.assertEqual(credits(forecast(messages=[earlier, latest, after], events=history)),
                         [("2026-04-15", Decimal("23000")), ("2026-05-15", Decimal("23000")),
                          ("2026-06-15", Decimal("23000"))])

    def test_later_settled_posting_cannot_replace_confirmed_payroll_or_known_debit(self):
        payroll = event("pay", "Known scheduled payroll", "salary", "credit", 12000, 8)
        later = event("later", "Later settled posting", "salary", "credit", 25000, 9, state="settled")
        pending = event("pending", "Unconfirmed commission", "salary", "credit", 25000, 5, state="pending")
        bill = event("bill", "Known invoice", "rent", "debit", 5000, 15)
        flows = forecast(events=[payroll, later, pending, bill])
        self.assertEqual(credits(flows), [(day(8), Decimal("12000"))])
        self.assertIn((day(15), Decimal("-5000")), [(flow.day.isoformat(), flow.amount) for flow in flows])

    def test_one_time_invoice_does_not_continue_or_replace_payroll_on_same_date(self):
        scheduled = event("pay", "Known scheduled payroll", "salary", "credit", 21000, 9)
        self.assertEqual(credits(forecast(events=[scheduled], messages=[message(INVOICE)])),
                         [(day(9), Decimal("21000"))] * 2)

    def test_linked_payroll_notice_confirms_only_one_ledger_payment(self):
        visible = next(case["visible"] for case in load_split("development") if case["id"] == "D09-01")
        _, result, _ = predict_visible(visible)
        self.assertEqual(credits(result.flows), [(day(14), Decimal("19400")),
                                                ("2026-05-15", Decimal("19400")),
                                                ("2026-06-15", Decimal("19400"))])

    def test_linked_confirmation_does_not_duplicate_a_differently_dated_posting(self):
        payroll = event("pay", "Confirmed first payroll", "salary", "credit", 21000, 8)
        notice = message("Your first salary of INR 21000 is due 2026-04-10.", related_event="pay")
        self.assertEqual(credits(forecast(events=[payroll], messages=[notice])),
                         [(day(8), Decimal("21000")), ("2026-05-10", Decimal("21000")),
                          ("2026-06-10", Decimal("21000"))])

    def test_independent_one_time_credits_in_same_category_both_count(self):
        scheduled = event("other", "Separate confirmed contract", "other_income", "credit", 21000, 9)
        self.assertEqual(credits(forecast(events=[scheduled], messages=[message(INVOICE)])),
                         [(day(9), Decimal("21000"))] * 2)

    def test_scheduled_salary_replaces_only_the_matching_recurring_projection(self):
        primary, _ = recurring("job", "Employer A payroll", "salary", "credit", 21000, 15)
        secondary, _ = recurring("side", "Employer B payroll", "salary", "credit", 21000, 15)
        scheduled = event("pay", "Employer A payroll", "salary", "credit", 21000, 14, linked="job-3")
        result = credits(forecast(events=primary + secondary + [scheduled]))
        self.assertEqual([credit for credit in result if credit[0] == day(14)], [(day(14), Decimal("21000"))] * 2)

    def test_linked_salary_amendment_targets_its_own_series(self):
        primary, _ = recurring("job", "Employer A payroll", "salary", "credit", 24000, 15)
        secondary, _ = recurring("side", "Employer B payroll", "salary", "credit", 20000, 15)
        notice = message("Your monthly salary has increased to INR 25000 effective 2026-04-15.",
                         related_event="side-3")
        result = credits(forecast(events=primary + secondary, messages=[notice]))
        self.assertEqual([credit for credit in result if credit[0] == day(14)],
                         [(day(14), Decimal("24000")), (day(14), Decimal("25000"))])

    def test_specific_confirmed_salary_without_series_is_one_payment(self):
        notice = message("Your salary of INR 21000 is confirmed for 2026-04-10.")
        self.assertEqual(credits(forecast(messages=[notice])), [(day(9), Decimal("21000"))])

    def test_specific_salary_amount_amends_only_the_confirmed_payday(self):
        history, _ = recurring("work", "Payroll", "salary", "credit", 21000, 15)
        notice = message("Your salary of INR 26000 is confirmed for 2026-04-15.")
        self.assertEqual(credits(forecast(events=history, messages=[notice])),
                         [(day(14), Decimal("26000")), ("2026-05-15", Decimal("21000")),
                          ("2026-06-15", Decimal("21000"))])

    def test_linked_amendment_replaces_the_original_scheduled_amount_once(self):
        history, _ = recurring("work", "Payroll", "salary", "credit", 21000, 15)
        scheduled = event("posted", "Payroll", "salary", "credit", 21000, 14, linked="work-3")
        notice = message("Your salary of INR 26000 is confirmed for 2026-04-15.", related_event="posted")
        self.assertEqual(credits(forecast(events=history + [scheduled], messages=[notice])),
                         [(day(14), Decimal("26000")), ("2026-05-15", Decimal("21000")),
                          ("2026-06-15", Decimal("21000"))])

    def test_linked_termination_preserves_other_salary_and_pay_before_effective_date(self):
        primary, _ = recurring("job", "Employer A payroll", "salary", "credit", 24000, 15)
        secondary, _ = recurring("side", "Employer B payroll", "salary", "credit", 20000, 15)
        notice = message("Your employment has ended effective 2026-05-01.", related_event="side-3")
        self.assertEqual(credits(forecast(events=primary + secondary, messages=[notice])),
                         [(day(14), Decimal("20000")), (day(14), Decimal("24000")),
                          ("2026-05-15", Decimal("24000")), ("2026-06-15", Decimal("24000"))])

    def test_simultaneous_linked_change_and_termination_apply_to_separate_jobs(self):
        primary, _ = recurring("job", "Employer A payroll", "salary", "credit", 32000, 10)
        secondary, _ = recurring("side", "Employer B payroll", "salary", "credit", 16000, 22)
        booked = event("booked", "Upcoming payroll", "salary", "credit", 32000, 9, linked="job-3")
        termination = message("Your employment has ended effective 2026-04-02.", related_event="job-1")
        change = dict(message("Your monthly salary has increased to INR 18000 effective 2026-04-22.",
                              related_event="side-2"), message_id="change")
        self.assertEqual(credits(forecast(events=primary + secondary + [booked], messages=[termination, change])),
                         [(f"2026-{month}-22", Decimal("18000")) for month in ("04", "05", "06")])

    def test_same_stream_amendment_cannot_restore_pay_after_termination(self):
        history, _ = recurring("job", "Payroll", "salary", "credit", 19000, 17)
        old = message("Your monthly salary has increased to INR 20000 effective 2026-04-17.",
                      offset=-3, related_event="job-1")
        termination = dict(message("Your employment has ended effective 2026-05-01.",
                                   offset=-2, related_event="job-2"), message_id="termination")
        newer = dict(message("Your monthly salary has increased to INR 22000 effective 2026-04-17.",
                             offset=-1, related_event="job-3"), message_id="newer")
        for notices in ([newer, termination, old], [old, termination, newer]):
            self.assertEqual(credits(forecast(events=history, messages=notices)),
                             [("2026-04-17", Decimal("22000"))])

    def test_household_end_uses_the_only_supported_remaining_salary_date(self):
        primary, _ = recurring("job", "Employer A", "salary", "credit", 31000, 12)
        secondary, _ = recurring("side", "Employer B", "salary", "credit", 14500, 23)
        for amount, projected in (
            (14500, [(f"2026-{month}-23", Decimal("14500")) for month in ("04", "05", "06")]),
            (21000, []),
        ):
            with self.subTest(remaining=amount):
                notice = message(f"One household employment record has ended. "
                                 f"The remaining confirmed monthly salary is INR {amount}.")
                self.assertEqual(credits(forecast(events=primary + secondary, messages=[notice])), projected)

    def test_newer_termination_notice_updates_the_same_stream_end_date(self):
        history, _ = recurring("job", "Payroll", "salary", "credit", 20000, 17)
        first = message("Your employment has ended effective 2026-04-02.", offset=-3, related_event="job-1")
        latest = dict(message("Your employment has ended effective 2026-05-02.",
                              offset=-2, related_event="job-3"), message_id="corrected")
        self.assertEqual(credits(forecast(events=history, messages=[latest, first])),
                         [("2026-04-17", Decimal("20000"))])

    def test_future_termination_notice_does_not_cancel_request_time_payroll(self):
        history, _ = recurring("job", "Payroll", "salary", "credit", 20000, 17)
        notice = message("Your employment has ended effective 2026-04-02.", offset=1, related_event="job-3")
        self.assertEqual(credits(forecast(events=history, messages=[notice])),
                         [(f"2026-{month}-17", Decimal("20000")) for month in ("04", "05", "06")])

    def test_established_payroll_resumes_without_filling_the_gap(self):
        termination = next(case["visible"] for case in load_split("development") if case["id"] == "D07-01")
        resumption = next(case["visible"] for case in load_split("development") if case["id"] == "D07-04")
        _, terminated, _ = predict_visible(termination)
        _, resumed, _ = predict_visible(resumption)
        self.assertEqual(credits(terminated.flows), [])
        self.assertTrue(credits(resumed.flows))
        self.assertEqual(len({date for date, _ in credits(resumed.flows)}), len(credits(resumed.flows)))
