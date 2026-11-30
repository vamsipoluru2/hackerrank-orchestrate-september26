"""In-memory structured_full_payment_v1 adapter. No I/O, extraction or shared cache.

Call evaluate_snapshot with a JSON-shaped dictionary. Expected input problems
return structured outcomes; unexpected engine failures propagate to the future
service boundary rather than becoming a financial decision.
"""
from __future__ import annotations

import json
import re
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Context, Decimal, ROUND_HALF_UP, localcontext

from data_loader import Profile, Request
from decision_core import calculate_decision
from events import CashFlow, UserFinancials
from explain import generate_explanation
from fx import FxConverter
from simulate import build_timeline, is_payment_schedule_safe, window_end_for

SCHEMA_VERSION = "1.0"
ENGINE_VERSION = "structured-v1.1.0"
CAPABILITY = "structured_full_payment_v1"
SUPPORTED_CURRENCIES = frozenset({"INR", "USD", "EUR", "ZAR", "IDR"})
MAX_BYTES = 1024 * 1024
MAX_EVENTS = 1000
_MONEY = re.compile(r"(?:0|[1-9][0-9]{0,16})(?:\.[0-9]{1,2})?\Z")
_REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")


class InputIssue(Exception):
    def __init__(self, path, reason, outcome="inputs_incomplete"):
        self.path, self.reason, self.outcome = path, reason, outcome
        super().__init__(outcome)  # never include raw financial input


def _invalid(path, reason):
    raise InputIssue(path, reason, "invalid_input")


def _object(value, path, fields):
    if value is None:
        raise InputIssue(path, "required")
    if not isinstance(value, dict) or any(not isinstance(k, str) for k in value):
        _invalid(path, "expected_object")
    if set(value) - set(fields):
        _invalid(path, "unknown_fields")
    return value


def _text(value, path, maximum=160):
    if value is None:
        raise InputIssue(path, "required")
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        _invalid(path, "invalid_text")
    return value


def _reference(value, path):
    if not isinstance(value, str) or not _REF.fullmatch(value):
        _invalid(path, "invalid_reference")
    return value


def _money(value, path, positive=False):
    if value is None:
        raise InputIssue(path, "required")
    if not isinstance(value, str) or not _MONEY.fullmatch(value):
        _invalid(path, "expected_decimal_string_with_at_most_two_fractional_digits")
    amount = Decimal(value)
    if positive and amount <= 0:
        _invalid(path, "must_be_positive")
    return amount


def _day(value, path):
    if value is None:
        raise InputIssue(path, "required")
    if not isinstance(value, str) or not _DATE.fullmatch(value):
        _invalid(path, "expected_iso_date")
    try:
        return date.fromisoformat(value)
    except ValueError:
        _invalid(path, "invalid_date")


def _enum(value, path, allowed):
    if value is None:
        raise InputIssue(path, "required")
    if not isinstance(value, str) or value not in allowed:
        _invalid(path, "unsupported_value")
    return value


def _boolean(value, path):
    if value is None:
        raise InputIssue(path, "required")
    if type(value) is not bool:
        _invalid(path, "expected_boolean")
    return value


def _format(amount):
    return format(amount.quantize(Decimal("0.01")), "f")


def _envelope(snapshot):
    result = {"schema_version": SCHEMA_VERSION}
    for key in ("request_id", "snapshot_id"):
        value = snapshot.get(key) if isinstance(snapshot, dict) else None
        result[key] = value if isinstance(value, str) and _REF.fullmatch(value) else None
    return result


def evaluate_snapshot(snapshot: object, *, planner_mode="off") -> dict:
    """Evaluate one snapshot without modifying the input or process Decimal state.

    Outputs: completed, inputs_incomplete, invalid_input, unsupported_capability.
    HTTP mapping, persistence, authentication and execution deadlines are outside
    this module. Unexpected calculation exceptions are intentionally not caught.
    """
    envelope = _envelope(snapshot)
    try:
        # A fresh context also isolates callers/threads using non-default precision.
        with localcontext(Context(prec=64, rounding=ROUND_HALF_UP)):
            return _evaluate(snapshot, envelope, planner_mode)
    except InputIssue as issue:
        return {**envelope, "outcome": issue.outcome, "decision": None, "error": {
            "code": issue.outcome,
            "message": "Confirm the required financial information." if issue.outcome == "inputs_incomplete"
                       else "The snapshot does not match the supported input contract.",
            "fields": [{"path": issue.path, "reason": issue.reason}],
        }}


def _evaluate(snapshot, envelope, planner_mode):
    root = _object(snapshot, "$", {"schema_version", "capability", "request_id", "snapshot_id",
                                   "subject_ref", "assembled_at", "profile", "coverage", "events", "purchase"})
    try:
        size = sum(len(part.encode("utf-8")) for part in
                   json.JSONEncoder(allow_nan=False, ensure_ascii=True).iterencode(root))
    except (TypeError, ValueError, RecursionError):
        _invalid("$", "expected_finite_json_values")
    if size > MAX_BYTES:
        _invalid("$", "snapshot_too_large")
    if root.get("schema_version") != SCHEMA_VERSION:
        _invalid("schema_version", "unsupported_version")
    if root.get("capability") != CAPABILITY:
        raise InputIssue("capability", "unsupported_capability", "unsupported_capability")
    for key in ("request_id", "snapshot_id", "subject_ref"):
        _reference(root.get(key), key)
    assembled = _text(root.get("assembled_at"), "assembled_at", 40)
    try:
        instant = datetime.fromisoformat(assembled.replace("Z", "+00:00"))
        if "T" not in assembled or instant.utcoffset() != timedelta(0):
            _invalid("assembled_at", "expected_utc_iso_timestamp")
    except ValueError:
        _invalid("assembled_at", "expected_utc_iso_timestamp")

    profile = _object(root.get("profile"), "profile", {"home_currency", "current_available_balance",
        "minimum_balance_to_keep", "balance_as_of_date", "balance_basis"})
    currency = _enum(profile.get("home_currency"), "profile.home_currency", SUPPORTED_CURRENCIES)
    balance = _money(profile.get("current_available_balance"), "profile.current_available_balance")
    reserve = _money(profile.get("minimum_balance_to_keep"), "profile.minimum_balance_to_keep")
    observed = _day(profile.get("balance_as_of_date"), "profile.balance_as_of_date")
    if profile.get("balance_basis") != "settled_cash_excluding_unsettled_debits":
        raise InputIssue("profile.balance_basis", "settled_cash_basis_must_be_confirmed")

    purchase = _object(root.get("purchase"), "purchase", {"item_name", "request_date", "requested_amount",
                                                        "desired_completion_date", "planning_goal"})
    item = _text(purchase.get("item_name"), "purchase.item_name")
    request_date = _day(purchase.get("request_date"), "purchase.request_date")
    if request_date > date.max - timedelta(days=90):
        _invalid("purchase.request_date", "forecast_date_out_of_range")
    horizon = window_end_for(request_date)
    if observed != request_date:
        raise InputIssue("profile.balance_as_of_date", "must_match_request_date")
    amount = _money(purchase.get("requested_amount"), "purchase.requested_amount", positive=True)
    deadline = _day(purchase.get("desired_completion_date"), "purchase.desired_completion_date")
    if not request_date <= deadline <= horizon:
        _invalid("purchase.desired_completion_date", "must_be_within_forecast")
    goal = _enum(purchase.get("planning_goal", "earliest"), "purchase.planning_goal",
                 {"earliest", "flexibility", "defer"})

    coverage = _object(root.get("coverage"), "coverage", {"expected_debits_complete_through",
        "confirmed_by_user", "recurrence_inference", "same_day_cash_flow_ordering"})
    if not _boolean(coverage.get("confirmed_by_user"), "coverage.confirmed_by_user"):
        raise InputIssue("coverage.confirmed_by_user", "not_confirmed")
    through = _day(coverage.get("expected_debits_complete_through"), "coverage.expected_debits_complete_through")
    if through < horizon:
        raise InputIssue("coverage.expected_debits_complete_through", "does_not_cover_horizon")
    if _boolean(coverage.get("recurrence_inference"), "coverage.recurrence_inference"):
        raise InputIssue("coverage.recurrence_inference", "disabled_in_v1", "unsupported_capability")
    ordering = coverage.get("same_day_cash_flow_ordering")
    if ordering is not None:
        _enum(ordering, "coverage.same_day_cash_flow_ordering",
              {"daily_netting_confirmed", "intraday_order_required"})

    events = root.get("events")
    if events is None:
        raise InputIssue("events", "explicit_list_required")
    if not isinstance(events, list) or len(events) > MAX_EVENTS:
        _invalid("events", "expected_list_of_at_most_1000_events")
    warnings, reserved, excluded, flows, seen = [], [], [], [], set()
    def warn(code):
        if code not in warnings:
            warnings.append(code)

    for index, raw in enumerate(events):
        path = f"events[{index}]"
        event = _object(raw, path, {"event_id", "description", "direction", "amount", "currency",
            "settlement_date", "cash_state", "confirmation", "included_in_opening_balance", "income_kind"})
        eid = _reference(event.get("event_id"), path + ".event_id")
        if eid in seen:
            _invalid(path + ".event_id", "duplicate_event_reference")
        seen.add(eid)
        description = _text(event.get("description"), path + ".description")
        direction = _enum(event.get("direction"), path + ".direction", {"credit", "debit", "non_cash"})
        value = _money(event.get("amount"), path + ".amount", positive=True)
        if _enum(event.get("currency"), path + ".currency", SUPPORTED_CURRENCIES) != currency:
            raise InputIssue(path + ".currency", "fx_not_supported", "unsupported_capability")
        day = _day(event.get("settlement_date"), path + ".settlement_date")
        state = _enum(event.get("cash_state"), path + ".cash_state",
                      {"settled", "pending", "scheduled", "cancelled", "failed", "unrealized"})
        confirmation = _enum(event.get("confirmation"), path + ".confirmation",
                             {"confirmed", "unconfirmed", "unknown"})
        included = _boolean(event.get("included_in_opening_balance"), path + ".included_in_opening_balance")
        income_kind = event.get("income_kind")
        if income_kind is not None:
            _enum(income_kind, path + ".income_kind", {"salary", "bonus", "commission", "refund",
                                                     "investment_gain", "other"})

        if state == "settled":
            if day > observed or not included:
                raise InputIssue(path, "settled_history_must_be_in_observed_balance")
            excluded.append(eid)
            continue
        if included:
            raise InputIssue(path + ".included_in_opening_balance", "contradicts_declared_balance_basis")
        if direction == "non_cash" or state in {"cancelled", "failed", "unrealized"}:
            excluded.append(eid)
            warn("non_spendable_events_excluded")
            continue
        if day > horizon:
            excluded.append(eid)
            warn("events_beyond_horizon_excluded")
            continue
        if confirmation == "unknown":
            raise InputIssue(path + ".confirmation", "cash_meaning_not_confirmed")
        if direction == "credit":
            if state == "pending" or confirmation == "unconfirmed" or day <= request_date:
                excluded.append(eid)
                warn("unsettled_or_unconfirmed_credit_excluded")
                continue
            if income_kind is None:
                raise InputIssue(path + ".income_kind", "future_income_type_required")
            if income_kind != "salary":
                excluded.append(eid)
                warn("unsupported_future_income_excluded_until_settled")
                continue
        else:
            if confirmation != "confirmed":
                raise InputIssue(path + ".confirmation", "debit_obligation_must_be_confirmed")
            if day <= request_date:
                balance -= value
                reserved.append(eid)
                warn("same_day_or_overdue_debits_reserved")
                continue
        flows.append(CashFlow(day, value if direction == "credit" else -value,
                             "uncategorized", description, eid, "ledger", "fixed", None, value, currency))

    debit_first = ordering != "daily_netting_confirmed"
    if not debit_first:
        warn("same_day_flows_netted_as_confirmed")
    else:
        warn("same_day_debits_before_credits")

    model_profile = Profile(root["subject_ref"], currency, balance, reserve, [], set(), set(), set(),
                            {"full_payment"}, None)
    model_request = Request(root["request_id"], root["subject_ref"], request_date, "purchase", amount,
                            deadline, False, item)
    financials = UserFinancials(model_profile, [], {flow.event_id: flow for flow in flows}, [], {}, {})
    result = calculate_decision(model_request, financials, flows, [], FxConverter([]),
                                debits_before_credits=debit_first)
    timeline = build_timeline(request_date, balance, reserve, flows, debits_before_credits=debit_first)
    # Independently verify the returned schedule at the service boundary.
    if result.best and not is_payment_schedule_safe(timeline, result.best.payments):
        result = replace(result, best=None, earliest_date_for_full_payment=None, explanation=generate_explanation(
            model_request, model_profile, financials, None, result.amount_safe_to_pay))
        warn("baseline_reserve_breach")
    plan = result.best
    if not is_payment_schedule_safe(timeline, []):
        warn("baseline_reserve_breach")
    advisory = plan is not None and not plan.completes_by_deadline
    recommendation = None if advisory else plan
    earliest = result.earliest_date_for_full_payment
    explanation = result.explanation
    if advisory:
        warn("desired_completion_date_not_met")
        explanation = (f"Full payment is forecast feasible on {earliest}, after your deadline of {deadline}. "
                       "This is a capacity estimate. No payment is recommended for this deadline.")
    planning = {}
    if planner_mode != "off":
        from purchase_planner import choose_plan
        options = [{"id": "defer", "date": None, "by_deadline": True}]
        for choice, day in (("earliest", earliest), ("deadline", deadline)):
            if goal != "defer" and day and day <= deadline and is_payment_schedule_safe(timeline, [(day, amount)]):
                options.append({"id": choice, "date": day.isoformat(), "by_deadline": True})
        try:
            mode = "offline" if len(options) == 1 else planner_mode
            planning["planner"] = choose_plan(goal, options, mode=mode)
        except Exception:
            warn("ai_plan_unavailable")
            planning["planner"] = choose_plan(goal, options, mode="offline")
    return {**envelope, "engine_version": ENGINE_VERSION, "outcome": "completed",
            "forecast_end_date": horizon.isoformat(), "decision": {
                "currency": currency, "amount_safe_to_pay": _format(result.amount_safe_to_pay),
                "affordability_status": plan.affordability_status if plan else "not_affordable",
                "recommended_payment_method": recommendation.method if recommendation else "not_recommended",
                "payment_plan": [{"date": day.isoformat(), "amount": _format(value)}
                                 for day, value in recommendation.payments] if recommendation else [],
                "earliest_date_for_full_payment": earliest.isoformat() if earliest else None,
                "spending_changes_needed": [], "completes_by_deadline": recommendation is not None,
                "decision_explanation": explanation,
            }, "limitations": ["supplied_data_only", "no_recurrence_inference", "full_payment_only"],
            "warnings": warnings, **planning, "normalization": {
                "effective_opening_balance": _format(balance),
                "reserved_opening_debit_event_ids": reserved, "excluded_event_ids": excluded,
            }}
