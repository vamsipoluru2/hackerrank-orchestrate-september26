"""Author and freeze Phase 4A cases without importing the production engine."""

import argparse
import hashlib
import json
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from .reference import amount_text, label


START = date(2026, 4, 1)
DATA = Path(__file__).resolve().parent / "data"


def day(offset):
    return (START + timedelta(days=offset)).isoformat()


def dated(value):
    return day(value) if isinstance(value, int) else value


def event(event_id, name, category, direction, amount, when, *, state="scheduled",
          known=-1, currency="INR", event_type=None, linked="", flexibility="fixed", minimum=None):
    return {
        "event_id": event_id, "event_type": event_type or ("income" if direction == "credit" else "expense"),
        "description": name, "category": category, "direction": direction, "amount": amount_text(amount),
        "currency": currency, "event_date": dated(when if state == "settled" else known),
        "settlement_date": dated(when), "status": state, "linked_event_id": linked, "flexibility": flexibility,
        "minimum_allowed_amount": "" if minimum is None else amount_text(minimum),
    }


def cash(row, *, income_kind=None, confirmed=True, excluded=None, rate=None, anchor=None):
    """Describe the reference treatment of one independently identified event."""
    result = {
        "id": row["event_id"], "date": row["settlement_date"], "direction": row["direction"],
        "amount": row["amount"], "currency": row["currency"], "cash_state": row["status"], "confirmed": confirmed,
    }
    if row["direction"] == "credit":
        result["income_kind"] = income_kind or ("salary" if row["category"] == "salary" else "other")
    if excluded:
        result["excluded_reason"] = excluded
    if rate is not None:
        result["rate_to_home"] = str(rate)
    if anchor:
        result["change_anchor"] = anchor
    return result


def recurring(prefix, name, category, direction, amount, day_of_month, **extra):
    """Historical contractual observations and authored future entries."""
    past = [event(f"{prefix}-{month}", name, category, direction, amount,
                  date(2026, month, day_of_month).isoformat(), state="settled", **extra)
            for month in (1, 2, 3)]
    future = [event(f"{prefix}-{month}", name, category, direction, amount,
                    date(2026, month, day_of_month).isoformat(), **extra)
              for month in (4, 5, 6) if day_of_month <= (30 if month in (4, 6) else 31)]
    return past, future


def message(text, *, offset=-1, scope="", related_event="", sender="employer"):
    return {
        "message_id": "notice", "request_id": scope, "related_event_id": related_event,
        "sent_at": day(offset) + "T09:00:00Z", "source_type": sender, "message_text": text,
    }


def installment(name, amount, price, *, first=2, count=3, every=10):
    amount, price = Decimal(amount), Decimal(price)
    total = amount * count
    return {
        "payment_option_id": name, "payment_method": "installments", "payment_amount": amount_text(amount),
        "number_of_payments": count, "first_payment_date": day(first), "payment_frequency_days": every,
        "financing_fee": amount_text(total - price), "total_payable_amount": amount_text(total),
    }


def csv_case(*, opening, reserve, price, events=(), reference_events=(), realized=(), desired=45,
             methods="full_payment", partial=False, months="", protected="", stop="", reduce="",
             options=(), messages=(), fx=(), currency="INR", change_rules=None, missing=(), why):
    return {
        "visible": {
            "entry_point": "csv",
            "profile": {
                "home_currency": currency, "current_available_balance": amount_text(opening),
                "minimum_balance_to_keep": amount_text(reserve), "financial_priorities": "emergency_savings",
                "expense_categories_to_protect": protected, "expense_categories_user_is_willing_to_reduce": reduce,
                "expense_categories_user_is_willing_to_stop": stop, "payment_methods_user_will_consider": methods,
                "max_installment_months": months,
            },
            "purchase": {
                "request_date": day(0), "request_type": "purchase", "requested_amount": amount_text(price),
                "desired_completion_date": day(desired), "allows_partial_payment": partial,
                "request_text": "Can I complete this equipment purchase by my deadline?",
            },
            "events": list(events), "messages": list(messages), "exchange_rates": list(fx),
            "payment_options": list(options),
        },
        "reference": {
            "contractual_events": list(reference_events), "realized_events": list(realized),
            "change_rules": change_rules or {}, "missing_information": list(missing), "reasoning": why,
        },
    }


def snapshot_event(row, *, income_kind=None, confirmation="confirmed", included=False):
    shaped = {
        "event_id": row["event_id"], "description": row["description"], "direction": row["direction"],
        "amount": row["amount"], "currency": row["currency"], "settlement_date": row["settlement_date"],
        "cash_state": row["status"], "confirmation": confirmation, "included_in_opening_balance": included,
    }
    if income_kind:
        shaped["income_kind"] = income_kind
    return shaped


def web_case(*, opening, reserve, price, events, reference_events, why, missing=(), desired=45, net=False):
    return {
        "visible": {
            "entry_point": "structured",
            "snapshot": {
                "schema_version": "1.0", "capability": "structured_full_payment_v1",
                "assembled_at": day(0) + "T09:00:00Z",
                "profile": {
                    "home_currency": "INR", "current_available_balance": amount_text(opening),
                    "minimum_balance_to_keep": amount_text(reserve), "balance_as_of_date": day(0),
                    "balance_basis": "settled_cash_excluding_unsettled_debits",
                },
                "coverage": {
                    "expected_debits_complete_through": day(90), "confirmed_by_user": True,
                    "recurrence_inference": False,
                    "same_day_cash_flow_ordering": "daily_netting_confirmed" if net else "intraday_order_required",
                },
                "events": list(events),
                "purchase": {
                    "item_name": "Equipment purchase", "request_date": day(0), "requested_amount": amount_text(price),
                    "desired_completion_date": day(desired), "planning_goal": "earliest",
                },
            },
        },
        "reference": {
            "contractual_events": list(reference_events), "realized_events": [],
            "change_rules": {}, "missing_information": list(missing), "reasoning": why,
        },
    }


def stable_payroll(v):
    pay, pay_dates = recurring("salary", "Monthly employment payroll", "salary", "credit", 30000 + v * 1250, 15)
    rent, rent_dates = recurring("rent", "Fixed apartment rent", "rent", "debit", 12000 + v * 850, 5)
    bill = event("electricity", "Confirmed utility invoice", "utilities", "debit", 2800, 9)
    return csv_case(opening=41400 - v * 4500, reserve=10000, price=20800 + v * 2100,
                    events=pay + rent + [bill], protected="rent|utilities",
                    reference_events=[cash(r) for r in rent_dates + pay_dates + [bill]],
                    why="The employment and lease amounts repeat on their written dates. The separate bill settles once.")


def irregular_groceries(v):
    history = [event(f"market-{i}", "Different groceries receipt " + str(i), "groceries", "debit",
                     amount + v * 70, date(2026, 3, when).isoformat(), state="settled")
               for i, (when, amount) in enumerate(zip((2, 7, 10, 16, 22, 28), (980, 1470, 2110, 720, 1915, 1200)))]
    recorded = [cash(event(f"observed-{i}", "Later observed groceries", "groceries", "debit",
                           amount + v * (55 + 8 * i), when, state="settled"))
                for i, (when, amount) in enumerate(zip((2, 6, 11, 18, 28, 45, 68, 81),
                                                       (1920, 2560, 1120, 2380, 940, 3080, 2010, 1480)))]
    known = event("phone", "April phone bill", "utilities", "debit", 1250, 3)
    paycheck = event("payroll", "Confirmed April salary", "salary", "credit", 13000, 20 + v)
    return csv_case(opening=32000 + v * 1250, reserve=10000, price=19000 + v * 1500, protected="groceries|utilities",
                    events=history + [known, paycheck], reference_events=[cash(known), cash(paycheck)], realized=recorded,
                    why="Only the old receipts and announced bill and salary were known at the decision. Later grocery receipts "
                        "are a realized spending path for hindsight safety and amount scoring.")


def variable_work_income(v):
    past = [event(f"payout-{i}", "Driver platform payout", "salary", "credit", amount + v * 250,
                  -7 * (4 - i), state="settled")
            for i, amount in enumerate((9500, 12300, 8400, 10100))]
    pending = event("submitted", "Platform payout pending approval", "salary", "credit", 13000 + 500 * v, 6, state="pending")
    rent = event("rent", "Lease payment due", "rent", "debit", 8000 + v * 350, 4)
    actual = [cash(event("paid-out", "Later settled work earnings", "salary", "credit",
                         11500 - v * 800, 16 + v, state="settled"), income_kind="gig")]
    return csv_case(opening=26000, reserve=10000, price=18000 + v * 700, protected="rent",
                    events=past + [pending, rent],
                    reference_events=[cash(pending, confirmed=False, income_kind="gig"), cash(rent)],
                    realized=actual, messages=[message("The payout is still pending and the final amount may change.", sender="provider")],
                    why="Prior platform payments were already settled. The advertised payout is not spendable. "
                        "A different dated receipt is known only in the realized reference path.")


def salary_deadline(v):
    salary = event("salary", "Confirmed single payroll credit", "salary", "credit", 18000 + v * 250, (9, 10, 11, 14)[v])
    return csv_case(opening=15000, reserve=9000, price=19000, events=[salary], reference_events=[cash(salary)],
                    desired=(10, 10, 10, 13)[v],
                    why="Only one scheduled payroll receipt can fund the full amount. Its date remains a capacity date "
                        "even when the deadline disqualifies a wait recommendation.")


def pending_credits(v):
    bonus = event("bonus", "Unapproved quarterly bonus", "salary", "credit", 16000, 7, state="pending")
    refund = event("refund", "Unsettled card refund", "shopping", "credit", 3400 + v * 300, 5,
                   state="pending", event_type="refund")
    bill = event("bill", "Scheduled utility charge", "utilities", "debit", 1500, 3)
    return csv_case(opening=10800 + v * 900, reserve=10000, price=6000, protected="utilities",
                    events=[bonus, refund, bill],
                    reference_events=[cash(bonus, income_kind="bonus", confirmed=False),
                                      cash(refund, income_kind="refund", confirmed=False), cash(bill)],
                    messages=[message("Your quarterly bonus is still subject to approval and no payout date is guaranteed.")],
                    why="The bonus and card refund remain pending. Only the known debit changes spendable cash.")


def salary_increase(v):
    past, _ = recurring("salary", "Regular payroll", "salary", "credit", 18900, 15)
    increased = 23400 + v * 1600
    _, future = recurring("salary", "Amended regular payroll", "salary", "credit", increased, 15)
    debt = event("loan", "Loan amount due", "debt", "debit", 4300, 18)
    note = message(f"Your monthly salary has increased to INR {increased} effective 2026-04-15.")
    return csv_case(opening=8700 + v * 1800, reserve=7500, price=24700 + v * 1200,
                    events=past + [debt], messages=[note],
                    reference_events=[cash(r) for r in future + [debt]],
                    why="The confirmed increase replaces the old salary from April 15. It does not add a separate stream.")


def salary_lifecycle(v):
    amount = 23000 + v * 1400
    bill = event("bill", "Confirmed utilities", "utilities", "debit", 1800, 3)
    past, future = recurring("pay", "Regular payroll", "salary", "credit", amount, 16)
    if v < 2:
        note = message("Your employment has ended. The final pay was already included in your account balance.")
        future = []
    else:
        note = message(f"Your regular salary of INR {amount} resumes on 2026-04-16 after unpaid leave.")
        past = past[:2]  # The old period alone does not establish the resumed credit.
    return csv_case(opening=17200 - v * 1000, reserve=10500, price=18800, events=past + [bill],
                    messages=[note], reference_events=[cash(r) for r in future + [bill]],
                    why="Ending and resumed employment are distinct evidence. No credit is carried forward after termination. "
                        "The written resumption date anchors an ongoing stream in the resumed variants.")


def evidence_as_of(v):
    invoice = event("invoice-settlement", "Approved one-time invoice", "other_income", "credit", 21000, 9)
    visible, notes = [], []
    flows = [cash(invoice, income_kind="approved_invoice")]
    if v == 3:
        visible = [event("future-posting", "Later posted payroll", "salary", "credit", 21000, 9, state="settled")]
        flows = []
        reason = "The settlement is dated after the request and was absent from evidence available at that decision."
    else:
        text = "The client approved an invoice payment of INR 21000 on 2026-04-10 for this completed job only."
        notes = [message(text, offset=2 if v == 0 else -1,
                         scope="another-request" if v == 1 else "", sender="client")]
        if v < 2:
            flows = []
        reason = ("The notice arrived two days after the evaluation." if v == 0
                  else "The scoped notice applies solely to a different request." if v == 1
                  else "The client explicitly confirms one invoice. Approval is not proof of a monthly series.")
    # A later fixed debit makes repeated copies of a one-time credit matter.
    bill = event("tuition", "Single tuition invoice", "education", "debit", 15000, 57)
    return csv_case(opening=17000, reserve=9000, price=16000, desired=35, events=visible + [bill],
                    messages=notes, reference_events=flows + [cash(bill)], why=reason)


def duplicate_payroll(v):
    amount = 19400 + v * 2100
    _, future = recurring("employment", "Contracted monthly payroll", "salary", "credit", amount, 15)
    one = event("ledger-april", "Confirmed first payroll", "salary", "credit", amount, 14)
    bill = event("tuition", "Equipment course deposit", "education", "debit", 9500 + 1100 * v, 19)
    note = message(f"Your first salary of INR {amount} is due 2026-04-15. The same amount continues monthly.",
                   related_event="ledger-april")
    repeated = cash(future[0], excluded="Same first payroll as ledger-april.")
    return csv_case(opening=14500, reserve=8500, price=17400 + 1600 * v,
                    events=[one, bill], messages=[note], reference_events=[cash(one), repeated, cash(bill)]
                    + [cash(r) for r in future[1:]],
                    why="The employer notice and ledger row refer to the same April payment. Count it once. "
                        "The contract establishes the two later monthly credits.")


def separate_debits(v):
    a, power = recurring("power", "Building power contract", "utilities", "debit", 1790 + 260 * v, 4)
    b, water = recurring("water", "Independent water service", "utilities", "debit", 1130 + 110 * v, 4)
    confirmed = event("april-power", "Building power contract", "utilities", "debit", 1990 + 260 * v, 3)
    return csv_case(opening=28000, reserve=9700, price=13900 + 1000 * v, events=a + b + [confirmed],
                    protected="utilities",
                    reference_events=[cash(confirmed)] + [cash(r) for r in power[1:] + water],
                    why="The scheduled April power replaces only the projected power charge. Independent water still settles "
                        "on the same day in the same category.")


def rent_amendment(v):
    base = 7100 + 450 * v
    increase = (5, 10, 12, 16)[v]
    history, _ = recurring("lease", "Apartment lease", "rent", "debit", base, 8)
    _, effective = recurring("amended", "Amended apartment lease", "rent", "debit",
                             Decimal(base) * (1 + Decimal(increase) / 100), 8)
    payroll = event("income", "Confirmed April salary", "salary", "credit", 17200, 14)
    return csv_case(opening=31500, reserve=8500, price=17800 + v * 400, events=history + [payroll],
                    messages=[message(f"The new lease increases monthly rent by {increase}% starting in April.", sender="landlord")],
                    reference_events=[cash(r) for r in effective + [payroll]], protected="rent",
                    why="The approved lease amendment changes all three remaining rent obligations by the stated percentage.")


def cancelled_and_replaced(v):
    old = event("old-charge", "Voided booking hold", "healthcare", "debit", 9000 + v * 500, 5, state="cancelled")
    replacement = event("confirmed-invoice", "Revised booking invoice", "healthcare", "debit", 4700 + v * 400, 5,
                        linked="old-charge")
    failed = event("failed", "Failed gym charge", "gym", "debit", 1000, 3, state="failed")
    retry = event("retry", "Scheduled replacement charge", "gym", "debit", 1000, 6, linked="failed")
    return csv_case(opening=23000, reserve=12000, price=9300, protected="healthcare",
                    events=[old, replacement, failed, retry], reference_events=[cash(r) for r in (old, replacement, failed, retry)],
                    messages=[message("The previous debit attempt failed. A replacement is already in your statement.",
                                      related_event="retry", sender="merchant")],
                    why="The void and failed leg carry no cash impact. Each surviving obligation settles exactly once.")


def transfers_and_refunds(v):
    amount = 6000 + v * 1000
    move_out = event("move-out", "Transfer to own instant-access account", "transfer", "debit", amount, 5)
    move_in = event("move-in", "Transfer from own checking account", "transfer", "credit", amount, 5, linked="move-out")
    refund = event("refund", "Pending merchandise refund", "shopping", "credit", 1800, 6, state="pending",
                   event_type="refund")
    return csv_case(opening=21800 + v * 900, reserve=11000, price=9900 + v * 550,
                    events=[move_out, move_in, refund],
                    reference_events=[cash(move_out, excluded="Both accounts are in the available cash balance."),
                                      cash(move_in, excluded="Matched internal transfer, not external cash."),
                                      cash(refund, income_kind="refund", confirmed=False)],
                    messages=[message("This is an instantaneous transfer between your two accounts. "
                                      "Both accounts are included in your available cash.", related_event="move-out", sender="bank")],
                    why="Both transfer legs are explicitly linked and inside the same accessible wallet. "
                        "A pending external refund is not available.")


def debit_before_salary(v):
    bill = event("bill", "Utility payment", "utilities", "debit", 4500 + v * 500, 8)
    salary = event("salary", "Confirmed payroll", "salary", "credit", 17400, 8)
    return csv_case(opening=(12000, 15000, 16000, 18300)[v], reserve=10000, price=12000,
                    events=[bill, salary], reference_events=[cash(bill), cash(salary)],
                    why="The incoming salary shares a date with the debit. The bill must clear the cash reserve before payroll.")


def missing_information(v):
    bill = event("bill", "Known essential bill", "utilities", "debit", 4800, 5)
    salary = event("salary", "Upcoming payroll", "salary", "credit", 19000, 8)
    paths = ("profile.current_available_balance", "coverage.confirmed_by_user",
             "events[0].confirmation", "events[0].income_kind")
    rows = [snapshot_event(bill, confirmation="unknown" if v == 2 else "confirmed")]
    if v == 3:
        rows = [snapshot_event(salary)]
    case = web_case(opening=27400, reserve=9700, price=14200, events=rows,
                    reference_events=[cash(bill, confirmed=v != 2)] if v != 3 else [cash(salary)],
                    missing=[paths[v]], why="The missing required fact prevents a confirmed decision. "
                    "No numeric amount or recommendation is labeled until the user resolves the named field.")
    snapshot = case["visible"]["snapshot"]
    if v == 0:
        del snapshot["profile"]["current_available_balance"]
    elif v == 1:
        snapshot["coverage"]["confirmed_by_user"] = False
    return case


def reserve_boundary(v):
    bill = event("bill", "Known essential fee", "healthcare", "debit", "33.37", 4, currency="USD")
    opening = ("163.82", "163.81", "163.83", "163.80")[v]
    return csv_case(opening=opening, reserve="70.11", price="60.34", currency="USD", events=[bill],
                    reference_events=[cash(bill)], why="Opening balance minus the known bill minus the protected reserve "
                    "is checked at exact decimal precision, including the one-cent-below case.")


def partial_deadline(v):
    salary = event("salary", "Confirmed payroll", "salary", "credit", 18000, (9, 10, 11, 9)[v])
    return csv_case(opening=20000, reserve=12000, price=20000, methods="partial_payment", partial=v != 3,
                    events=[salary], reference_events=[cash(salary)], desired=10,
                    why="The only permitted strategy is partial payment. The first leg is 8,000 today. "
                        "Its remainder needs the base date, permitted partial payment, and completion by day 10.")


def installments_deadline(v):
    period = 10 if v != 3 else 20
    salary = [event("pay-a", "Confirmed salary one", "salary", "credit", 7500, 8),
              event("pay-b", "Confirmed salary two", "salary", "credit", 7500, 19)]
    offer = installment("offer_01", 6300, 18000, every=period)
    return csv_case(opening=17000, reserve=9000, price=18000, methods="installments", months=1,
                    options=[offer], events=salary, reference_events=[cash(r) for r in salary],
                    desired=(23, 22, 21, 55)[v],
                    why="The offer finances 18,000 plus a 900 fee. Replay its exact date/amount schedule, "
                        "then enforce both the last-payment deadline and the separately stated term limit.")


def change_rule(original, minimum, allowed, *, protected=False):
    return {"recurring": True, "protected": protected, "allowed": list(allowed),
            "original": amount_text(original), "minimum": amount_text(minimum)}


def permitted_savings(v):
    past_a, lesson = recurring("lesson", "Recurring fixed childcare", "education", "debit", 2500, 12,
                               flexibility="stoppable")
    past_b, streaming = recurring("stream", "Streaming subscription", "streaming", "debit", 1300, 10,
                                  flexibility="reducible_or_stoppable", minimum=400)
    allowed = ("reduce_to",) if v in (0, 3) else ("stop",)
    return csv_case(opening=44000, reserve=10000, price=(24400, 25700, 26500, 27000)[v],
                    events=past_a + past_b, protected="education",
                    reduce="streaming" if "reduce_to" in allowed else "",
                    stop="education|streaming" if "stop" in allowed else "education",
                    change_rules={"lesson-3": change_rule(2500, 0, ["stop"], protected=True),
                                  "stream-3": change_rule(1300, 400, allowed)},
                    reference_events=[cash(r, anchor="lesson-3") for r in lesson]
                    + [cash(r, anchor="stream-3") for r in streaming],
                    why="Childcare remains protected even when a general category preference permits cuts. "
                        "Count only the permitted subscription savings, subject to its minimum.")


def dated_fx_precision(v):
    rate = ("0.8659", "0.8999", "0.9091", "0.9357")[v]
    bill = event("usd-charge", "USD bill settled in EUR wallet", "utilities", "debit", "47.03", 5, currency="USD")
    fx = [{"rate_date": day(5), "from_currency": "USD", "to_currency": "EUR", "rate": rate}]
    return csv_case(opening="145.39", reserve="52.14", price="54.39", currency="EUR", events=[bill],
                    reference_events=[cash(bill, rate=rate)], fx=fx,
                    why="Use the exact fixed directed FX quote for day five. Carry fractional cents in balances and "
                        "round final spendable capacity down.")


def horizon_edge(v):
    salary = event("salary", "Posted salary schedule", "salary", "credit", 22000, (89, 90, 91, 90)[v])
    last_bill = event("bill", "Final dated premium", "insurance", "debit", 5000, (91, 91, 89, 90)[v])
    return csv_case(opening=14200, reserve=10000, price=14500, desired=90, events=[salary, last_bill],
                    reference_events=[cash(salary), cash(last_bill)],
                    why="Only the request date through day 90 are in horizon. A last-day bill must still survive before "
                        "a same-day credit. A day-91 payment or receipt cannot establish safety in this window.")


def household_streams(v):
    large, ends = recurring("salary-a", "Primary household salary", "salary", "credit", 28600 + 1200 * v, 8)
    small, remains = recurring("salary-b", "Second household income", "salary", "credit", 17500 + 600 * v, 15)
    note = message(f"One household employment record has ended. The remaining confirmed monthly salary is INR {17500 + 600 * v}.")
    rent = event("rent", "Confirmed rent due", "rent", "debit", 9000, 11)
    return csv_case(opening=26000, reserve=11000, price=21000 + 1300 * v,
                    events=large + small + [rent], messages=[note],
                    reference_events=[cash(r, excluded="This job ended.") for r in ends] + [cash(r) for r in remains]
                    + [cash(rent)], why="Only the separate surviving household salary continues. The terminated stream creates "
                    "no spendable credit, and the remaining one is counted exactly once per date.")


def settled_authorization(v):
    value = 4500 + 1100 * v
    auth = event("auth", "Prior merchant authorization", "shopping", "debit", value + 125, 4, state="pending")
    final = event("final", "Settled receipt for the same authorization", "shopping", "debit", value, -2, state="settled",
                  linked="auth")
    fee = event("fee", "Separate scheduled account fee", "utilities", "debit", 530, 5)
    return csv_case(opening=20500 + v * 500, reserve=11000, price=9000,
                    events=[auth, final, fee], reference_events=[
                        cash(auth, excluded="Explicitly replaced by the settled final charge already in opening cash."),
                        cash(final), cash(fee)],
                    messages=[message("Receipt has the final paid amount, and replaces this authorization.",
                                      related_event="auth", sender="merchant")],
                    why="The equal-purpose merchant authorization has been resolved with a linked settlement observed before "
                        "the request. The account balance already includes the actual charge.")


def irregular_household_essentials(v):
    transport = [event(f"past-ride-{i}", "Observed travel receipt " + str(i), "transport", "debit",
                       n + 65 * v, -d, state="settled")
                 for i, (d, n) in enumerate(zip((2, 5, 9, 15, 21, 25, 29, 36, 44, 53),
                                                (120, 330, 590, 850, 600, 1150, 275, 835, 720, 430)))]
    grocery = event("food-parcel", "Known essential food order", "groceries", "debit", 3100, 5)
    clinic = event("clinic", "Booked clinic appointment", "healthcare", "debit", 6500 + 600 * v, 16)
    later_pay = cash(event("observed-pay", "Later confirmed payroll settlement", "salary", "credit",
                           26000, 25 + v * 2, state="settled"))
    recorded = [cash(event(f"observed-ride-{i}", "Later observed commute expense", "transport", "debit",
                           amt + v * 80, week, state="settled"))
                for i, (week, amt) in enumerate(zip((4, 12, 20, 26, 42, 50, 69, 87),
                                                   (850, 730, 900, 2750, 1200, 525, 1520, 670)))]
    return csv_case(opening=46500 - v * 1300, reserve=16000, price=22000 + v * 850,
                    protected="transport|groceries|healthcare", events=transport + [grocery, clinic],
                    reference_events=[cash(grocery), cash(clinic)], realized=recorded + [later_pay],
                    why="The clinic and food order are known. The irregular realized commute receipts and a later settled "
                        "payroll are retained independently, without pretending the employer had confirmed payment on day zero.")


def web_credit_classification(v):
    kinds = ("commission", "refund", "bonus", "salary")
    category = "salary" if v == 3 else "other_income"
    receipt = event("receipt", "Scheduled incoming statement item", category, "credit", 15500 + 450 * v, 10,
                    state="pending" if v == 3 else "scheduled")
    certain = event("payroll", "Separate confirmed salary", "salary", "credit", 16800, 20)
    bill = event("bill", "Confirmed payment", "rent", "debit", 3500, 4)
    entries = [snapshot_event(receipt, income_kind=kinds[v]), snapshot_event(certain, income_kind="salary"),
               snapshot_event(bill)]
    truth = [cash(receipt, income_kind=kinds[v]), cash(certain), cash(bill)]
    return web_case(opening=16500, reserve=10000, price=16500, events=entries, reference_events=truth,
                    desired=(19, 20, 24, 22)[v],
                    why="A scheduled contingent receipt and a pending salary both stay unavailable. "
                        "The independent, confirmed payroll is eligible on its account date.")


def competing_offers(v):
    price = 24000
    pay = [event("pay-a", "Known salary", "salary", "credit", 15000, 8),
           event("pay-b", "Known second salary", "salary", "credit", 15000, 22)]
    options = (
        [installment("offer_01", 8000, price, every=18), installment("offer_02", 8250, price, every=10)]
        if v == 0 else
        [installment("offer_01", 8150, price, every=11), installment("offer_02", 8150, price, every=12)]
        if v == 1 else
        [installment("offer_01", 12500, price, count=2), installment("offer_02", 8100, price, every=10)]
        if v == 2 else
        [installment("offer_01", 8000, price, first=9, every=10),
         installment("offer_02", 8000, price, first=2, every=10)]
    )
    return csv_case(opening=21900, reserve=9000, price=price, desired=32, methods="installments",
                    months=2, options=options, events=pay, reference_events=[cash(r) for r in pay],
                    why="Match each seller schedule exactly. Among reserve-safe on-time offers, cost, starting date, "
                        "payment count, then option ID determine the recommendation.")


def competing_savings(v):
    histories, schedule, rules = [], [], {}
    specifications = [("lease", "rent", 2000, 2000, 7), ("stream", "streaming", 500, 250, 6),
                      ("gym", "gym", 760, 210, 9), ("cloud", "cloud_storage", 620, 300, 13)]
    allowed_categories = []
    for key, category, original, minimum, invoice_day in specifications:
        history, payments = recurring(key, "Fixed monthly " + key, category, "debit", original, invoice_day,
                                      flexibility="reducible", minimum=minimum)
        histories.extend(history)
        schedule.extend(cash(r, anchor=key + "-3") for r in payments)
        allowed = category != "rent" and not (v == 3 and category == "cloud_storage")
        if allowed:
            allowed_categories.append(category)
        rules[key + "-3"] = change_rule(original, minimum, ["reduce_to"] if allowed else [],
                                       protected=category == "rent")
    return csv_case(opening=35000, reserve=12000, price=(12100, 13000, 14000, 14500)[v],
                    events=histories, reference_events=schedule, protected="rent",
                    reduce="|".join(allowed_categories), change_rules=rules,
                    why="Each cut follows the written minimum. Several inclusion-minimal savings packages can support "
                        "the same schedule. Every equally ranked supported package is labeled acceptable.")


def explicit_daily_netting(v):
    salary = event("salary", "Contracted immediately available salary", "salary", "credit", 18500 + v * 900, 8)
    due = event("fee", "Same-day debit", "education", "debit", 6800, 8)
    followup = event("rent", "Later fixed obligation", "rent", "debit", 4200 + 400 * v, 23)
    return web_case(opening=14000, reserve=11000, price=10800 + v * 1500,
                    events=[snapshot_event(salary, income_kind="salary"), snapshot_event(due), snapshot_event(followup)],
                    reference_events=[cash(r) for r in (salary, due, followup)],
                    net=v in (0, 1, 3), why="The confirmed combined availability convention is supplied explicitly. "
                    "When it is absent, the intra-day reserve applies before credit.")


def missing_dated_fx(v):
    bill = event("euro-invoice", "Foreign utility debit", "utilities", "debit", "117.35", 6 + v, currency="EUR")
    rates = [{"rate_date": day(6 + v), "from_currency": "EUR", "to_currency": "INR", "rate": "91.237"}]
    if v != 0:
        rates = [{"rate_date": day(6 + v + (1 if v == 1 else -1)), "from_currency": "EUR", "to_currency": "INR",
                  "rate": "89.117"}]
        if v == 3:
            rates[0].update(rate_date=day(9), from_currency="INR", to_currency="EUR", rate="0.011")
    return csv_case(opening=25000, reserve=12000, price=9000, events=[bill], fx=rates,
                    reference_events=[cash(bill, rate="91.237")] if v == 0 else [cash(bill)],
                    missing=[] if v == 0 else ["events.euro-invoice.settlement_date_fx"],
                    why="Use the exact supplied settlement-date quote and stated direction. When that evidence is missing, "
                        "report incomplete instead of substituting an earlier, later or inverse quote.")


def opening_reconciliation(v):
    unpaid = event("fee", "Unpaid cash debit due at opening", "utilities", "debit", 6500 + v * 250, (-3, 0, 0, 2)[v],
                   state="pending")
    old = event("old", "Settled historical debit included in balance", "utilities", "debit", 4200, -5, state="settled")
    prior = cash(old)
    prior["included_in_opening_balance"] = True
    result = web_case(opening=29500, reserve=10000, price=16000,
                      events=[snapshot_event(unpaid), snapshot_event(old, included=True)],
                      reference_events=[cash(unpaid), prior],
                      missing=["profile.balance_as_of_date"] if v == 3 else [],
                      why="Reconcile opening cash to the request. Count each unpaid obligation once and exclude "
                          "a settled historical debit already reflected in the balance.")
    if v == 3:
        result["visible"]["snapshot"]["profile"]["balance_as_of_date"] = day(-1)
    return result


# Allocate entire scenario families to a single split before any predictions run.
DEVELOPMENT = (
    ("stable-payroll", ("fixed-recurring",), stable_payroll),
    ("irregular-groceries", ("irregular-essentials", "protected-spending"), irregular_groceries),
    ("variable-work-income", ("variable-income", "pending-credits"), variable_work_income),
    ("confirmed-salary-deadline", ("confirmed-salary", "deadline"), salary_deadline),
    ("pending-bonus-refund", ("pending-credits", "transfers-refunds"), pending_credits),
    ("salary-increase", ("salary-lifecycle",), salary_increase),
    ("salary-stop-resume", ("salary-lifecycle",), salary_lifecycle),
    ("evidence-as-of", ("evidence-availability", "confirmed-salary"), evidence_as_of),
    ("duplicate-payroll", ("duplicates", "confirmed-salary"), duplicate_payroll),
    ("separate-same-category-debits", ("duplicates", "fixed-recurring"), separate_debits),
    ("rent-amendment", ("amendment-cancellation-settlement", "fixed-recurring"), rent_amendment),
    ("cancelled-replaced-obligation", ("amendment-cancellation-settlement",), cancelled_and_replaced),
    ("internal-transfer-refund", ("transfers-refunds",), transfers_and_refunds),
    ("debit-before-salary", ("same-day-ordering",), debit_before_salary),
    ("required-information", ("missing-information",), missing_information),
    ("reserve-minor-unit", ("reserve-boundary", "currency-precision"), reserve_boundary),
    ("partial-deadline", ("partial-eligibility", "deadline"), partial_deadline),
    ("installment-deadline", ("installment-offers", "deadline"), installments_deadline),
    ("permitted-savings", ("protected-spending", "flexible-spending"), permitted_savings),
    ("dated-fx", ("currency-precision",), dated_fx_precision),
)

HOLDOUT = (
    ("horizon-edge", ("forecast-boundary", "deadline"), horizon_edge),
    ("household-streams", ("salary-lifecycle", "variable-income"), household_streams),
    ("settled-authorization", ("amendment-cancellation-settlement", "duplicates"), settled_authorization),
    ("irregular-household-essentials", ("irregular-essentials", "protected-spending"), irregular_household_essentials),
    ("web-credit-classification", ("pending-credits", "confirmed-salary"), web_credit_classification),
    ("competing-offers", ("installment-offers", "deadline"), competing_offers),
    ("competing-savings", ("protected-spending", "flexible-spending"), competing_savings),
    ("explicit-daily-netting", ("same-day-ordering",), explicit_daily_netting),
    ("missing-dated-fx", ("missing-information", "currency-precision"), missing_dated_fx),
    ("opening-reconciliation", ("missing-information", "forecast-boundary"), opening_reconciliation),
)


def make_split(split, families):
    prefix = "D" if split == "development" else "H"
    for family_index, (family, tags, build) in enumerate(families, 1):
        for v in range(4):
            identifier = f"{prefix}{family_index:02}-{v + 1:02}"
            case = build(v)
            case.update(id=identifier, family=family, split=split, tags=list(tags),
                        kind="realized_forecast" if case["reference"]["realized_events"] else "contractual")
            visible = case["visible"]
            if visible["entry_point"] == "structured":
                visible["snapshot"].update(request_id=identifier, snapshot_id="snapshot-" + identifier,
                                           subject_ref="subject-" + identifier)
            else:
                visible["request_id"] = identifier
            case["invariants"] = [
                "no_payment_below_reserve", "eligibility_and_deadline_checked_separately",
                "no_unconfirmed_credit", "base_amount_before_optional_changes",
                *tags,
            ]
            case["expected"] = label(case)
            yield case


def encoded_jsonl(cases):
    return "".join(json.dumps(case, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
                   for case in cases).encode("utf-8")


def write_fixtures(destination):
    destination.mkdir(parents=True, exist_ok=False)
    manifest = {"version": 1, "holdout_policy": "Score only once at final verification.", "splits": {}}
    for split, families in (("development", DEVELOPMENT), ("holdout", HOLDOUT)):
        cases = list(make_split(split, families))
        payload = encoded_jsonl(cases)
        filename = split + ".jsonl"
        (destination / filename).write_bytes(payload)
        manifest["splits"][split] = {
            "file": filename, "sha256": hashlib.sha256(payload).hexdigest(), "cases": len(cases),
            "families": [name for name, _, _ in families],
        }
    (destination / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")


def load_split(split, source=DATA):
    manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
    entry = manifest["splits"][split]
    payload = (source / entry["file"]).read_bytes()
    # JSONL may be checked out as CRLF on Windows. Hash the same logical LF bytes.
    normalized = payload.replace(b"\r\n", b"\n")
    if hashlib.sha256(normalized).hexdigest() != entry["sha256"]:
        raise ValueError(f"Frozen {split} file differs from its manifest.")
    rows = [json.loads(line) for line in normalized.splitlines()]
    if (len(rows) != entry["cases"] or len({row["id"] for row in rows}) != len(rows)
            or {row["family"] for row in rows} != set(entry["families"])
            or any(row["split"] != split for row in rows)):
        raise ValueError(f"Invalid frozen {split} inventory.")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    write_fixtures(args.output_dir)


if __name__ == "__main__":
    main()
