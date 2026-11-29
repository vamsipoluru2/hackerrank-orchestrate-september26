"""Capture production decisions and forecast inputs at the existing entry points."""

import csv
from contextlib import ExitStack
from dataclasses import dataclass
from decimal import InvalidOperation
from pathlib import Path
from shutil import copyfile, copytree
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from unittest.mock import patch

import llm_provider
import main as csv_engine
import message_extraction
import structured_adapter
import vision_extraction
from data_loader import REQUIRED_COLUMNS
from fx import MissingExchangeRate
from plans import spending_change_ineligibility

from .reference import Flow, Terms


@dataclass(frozen=True)
class Forecast:
    terms: Terms
    flows: tuple
    change_rules: dict
    offers: tuple


def _capture_forecast(request, financials, flows, options, fx, debits_first, changes):
    profile = financials.profile
    terms = Terms(
        request.request_date, request.desired_completion_date, profile.home_currency,
        profile.current_available_balance, profile.minimum_balance_to_keep, request.requested_amount,
        frozenset(profile.payment_methods_user_will_consider), request.allows_partial_payment,
        profile.max_installment_months, not debits_first,
    )
    rules, anchors = {}, {}
    reductions = {change.event_id for change in changes if change.kind == "reduce_to"}
    for series in financials.regular_series:
        if series.direction != "debit":
            continue
        actions = [action for action in ("stop", "reduce_to")
                   if spending_change_ineligibility(profile, series, action) is None]
        anchor = series.last_occurrence_event_id
        anchors[(series.category, series.description)] = anchor
        check_reduction = anchor in reductions and "reduce_to" in actions
        rules[anchor] = {
            "recurring": True, "protected": series.category in profile.expense_categories_to_protect,
            "allowed": actions,
            "original": fx.convert(series.typical_amount, series.currency, terms.currency, terms.start)
                if check_reduction else None,
            "minimum": fx.convert(series.minimum_allowed_amount, series.currency, terms.currency, terms.start)
                if check_reduction else None,
        }
    relevant_flows = tuple(
        Flow(row.flow_date, row.amount,
             row.reference_event_id if row.reference_event_id in rules else anchors.get((row.category, row.description)))
        for row in flows if terms.start < row.flow_date <= terms.end
    )
    offers = tuple(vars(option) for option in options)
    return Forecast(terms, relevant_flows, rules, offers)


def _observe_calculation(module, forecasts):
    original = module.calculate_decision

    def observe(request, financials, flows, options, fx, **kwargs):
        result = original(request, financials, flows, options, fx, **kwargs)
        forecasts[request.request_id] = _capture_forecast(
            request, financials, flows, options, fx, kwargs.get("debits_before_credits", False),
            result.best.spending_changes if result.best else ())
        return result

    return patch.object(module, "calculate_decision", observe)


def _forbidden_model(*args, **kwargs):
    raise AssertionError("An evaluation attempted to call a model.")


def _offline(stack, cache_dir, *, public):
    """Give the forecast its own writable caches and prevent any live call."""
    for module in (message_extraction, vision_extraction):
        cache = cache_dir / module.CACHE_PATH.name
        if public:
            cache.write_bytes(module.CACHE_PATH.read_bytes())
        stack.enter_context(patch.object(module, "CACHE_PATH", cache))
    stack.enter_context(patch.object(llm_provider, "is_configured", return_value=False))
    for name in ("call_text", "call_vision", "call_llama_cpp"):
        stack.enter_context(patch.object(llm_provider, name, side_effect=_forbidden_model))


def _write_inputs(directory, visible):
    case_id = visible["request_id"]
    rows = {
        "financial_profiles.csv": [dict(visible["profile"], user_id=case_id)],
        "requests.csv": [dict(visible["purchase"], request_id=case_id, user_id=case_id)],
        "financial_events.csv": [dict(row, user_id=case_id) for row in visible["events"]],
        "request_payment_options.csv": [dict(row, request_id=case_id) for row in visible["payment_options"]],
        "messages.csv": [
            dict(row, user_id=case_id, message_id=f"{case_id}-{row['message_id']}") for row in visible["messages"]
        ],
        "exchange_rates.csv": visible["exchange_rates"],
        "images.csv": [],
    }
    for filename, records in rows.items():
        with (directory / filename).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, REQUIRED_COLUMNS[filename], lineterminator="\n")
            writer.writeheader()
            writer.writerows(records)


def _csv_decision(row):
    plan = []
    if row["payment_plan"] != "none":
        for entry in row["payment_plan"].split("|"):
            day, amount = entry.split(":")
            plan.append({"date": day, "amount": amount})
    changes = []
    if row["spending_changes_needed"] != "none":
        for entry in row["spending_changes_needed"].split("|"):
            action, anchor, *amount = entry.split(":")
            change = {"action": action, "event_id": anchor}
            if amount:
                (change["new_amount"],) = amount
            changes.append(change)
    return {
        "amount_safe_to_pay": row["amount_safe_to_pay"],
        "affordability_status": row["affordability_status"],
        "recommended_payment_method": row["recommended_payment_method"],
        "payment_plan": plan,
        "earliest_date_for_full_payment": row["earliest_date_for_full_payment"] or None,
        "spending_changes_needed": changes,
        "decision_explanation": row["decision_explanation"],
    }


def csv_prediction(row, missing_fx=None):
    if missing_fx is not None:
        return {"outcome": "inputs_incomplete", "decision": None,
                "error": {"code": "inputs_incomplete", "message": str(missing_fx),
                          "fields": [{"path": missing_fx.path, "reason": "missing_exchange_rate"}]}}
    try:
        if not row["decision_explanation"].strip():
            return {"outcome": "invalid_output", "decision": None}
        return {"outcome": "completed", "decision": _csv_decision(row)}
    except (KeyError, ValueError, TypeError):
        return {"outcome": "invalid_output", "decision": None}


def _measure_csv(data, filename, output, *, public, cache_dir):
    forecasts, latencies, missing_fx = {}, {}, {}
    decide = csv_engine.decide_for_request

    def measured(dataset, fx, request, financials_cache):
        start = perf_counter_ns()
        try:
            return decide(dataset, fx, request, financials_cache)
        except MissingExchangeRate as error:
            missing_fx[request.request_id] = error
            raise
        finally:
            latencies[request.request_id] = (perf_counter_ns() - start) / 1_000_000

    with ExitStack() as stack:
        _offline(stack, cache_dir, public=public)
        stack.enter_context(_observe_calculation(csv_engine, forecasts))
        stack.enter_context(patch.object(csv_engine, "decide_for_request", measured))
        started = perf_counter_ns()
        rows = csv_engine.run(data, filename, output)
        wall_ms = (perf_counter_ns() - started) / 1_000_000
    return rows, forecasts, latencies, wall_ms, missing_fx


def predict_public_csv(data, filename, output):
    """Generate CSV through the unchanged batch entry point with offline evidence."""
    with TemporaryDirectory(prefix="buyorwait-phase4a-cache-") as tmp:
        cache_dir = Path(tmp)
        if filename == "sample_requests.csv":
            # Give the predictor a request CSV with input fields only. The
            # labels are read separately by the comparison stage.
            stripped = cache_dir / "input"
            stripped.mkdir()
            for name in REQUIRED_COLUMNS:
                if name != "requests.csv":
                    copyfile(data / name, stripped / name)
            if (data / "media").is_dir():
                copytree(data / "media", stripped / "media")
            with (data / filename).open(encoding="utf-8-sig", newline="") as handle, (
                stripped / "requests.csv"
            ).open("w", encoding="utf-8", newline="") as target:
                writer = csv.DictWriter(target, REQUIRED_COLUMNS["requests.csv"], extrasaction="ignore", lineterminator="\n")
                writer.writeheader()
                writer.writerows(csv.DictReader(handle))
            data, filename = stripped, "requests.csv"
        return _measure_csv(data, filename, output, public=True, cache_dir=cache_dir)


def predict_visible(visible):
    """Predict using only a case's visible payload, irrespective of its split."""
    if visible["entry_point"] == "csv":
        with TemporaryDirectory(prefix="buyorwait-phase4a-case-") as tmp:
            path = Path(tmp)
            _write_inputs(path, visible)
            started = perf_counter_ns()
            try:
                rows, forecasts, latencies, _, missing_fx = _measure_csv(
                    path, "requests.csv", path / "predictions.csv", public=False, cache_dir=path)
            except (ValueError, InvalidOperation) as error:
                timing = (perf_counter_ns() - started) / 1_000_000
                return {"outcome": "invalid_output", "decision": None,
                        "failure_class": type(error).__name__}, None, timing
        (row,) = rows
        identifier = visible["request_id"]
        return csv_prediction(row, missing_fx.get(identifier)), forecasts.get(identifier), latencies[identifier]
    if visible["entry_point"] != "structured":
        raise ValueError(f"Unknown entry point: {visible['entry_point']}")
    forecasts = {}
    snapshot = visible["snapshot"]
    with _observe_calculation(structured_adapter, forecasts):
        started = perf_counter_ns()
        predicted = structured_adapter.evaluate_snapshot(snapshot, planner_mode="off")
        latency = (perf_counter_ns() - started) / 1_000_000
    return predicted, forecasts.get(snapshot["request_id"]), latency
