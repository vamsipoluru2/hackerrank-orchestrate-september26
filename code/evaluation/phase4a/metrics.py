"""Score published outputs and summarize accuracy independently of prediction."""

from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from math import ceil
from statistics import median

from .reference import ZERO, as_day, decimal, read_payments, replay, safe_amount, validate_plan


FIELDS = (
    "amount_safe_to_pay", "affordability_status", "recommended_payment_method", "payment_plan",
    "earliest_date_for_full_payment", "spending_changes_needed",
)
PUBLIC_TOLERANCE = Decimal("0.05")
BOUNDARY_ERRORS = (KeyError, IndexError, AttributeError, TypeError, ValueError, InvalidOperation)


def _mean(values):
    return sum(values) / len(values) if values else None


def _reported(value):
    return None if value is None else float(round(value, 6))


def _money_result(value):
    return None if value is None else format(value.quantize(Decimal("0.000001")), "f")


def _mean_text(values):
    return _money_result(_mean(values))


def _score(matches, total):
    return {"matches": matches, "denominator": total, "rate_pct": _reported(100 * matches / total) if total else None}


def _changes_key(changes):
    return sorted((change["event_id"], change["action"],
                   decimal(change["new_amount"]) if change["action"] == "reduce_to" else ZERO)
                  for change in changes)


def _recommendation_matches(decision, expected):
    return {
        "affordability_status": decision["affordability_status"] == expected["affordability_status"],
        "recommended_payment_method": decision["recommended_payment_method"] == expected["recommended_payment_method"],
        "payment_plan": read_payments(decision["payment_plan"]) == read_payments(expected["payment_plan"]),
        "spending_changes_needed": _changes_key(decision["spending_changes_needed"])
        == _changes_key(expected["spending_changes_needed"]),
    }


def _earliest_class(expected, predicted):
    if expected is None:
        return ("both_absent", None) if predicted is None else ("unexpected_date", None)
    if predicted is None:
        return "missing_date", None
    delta = (as_day(predicted) - as_day(expected)).days
    return ("exact_date" if delta == 0 else "different_date"), delta


def audit_prediction(predicted, *, forecast=None, reference=None, expected=None):
    """Replay the same output under each available cash-flow basis."""
    audit = {"invalid_output": False, "production": None, "independent": None}
    outcome, decision = predicted.get("outcome"), predicted.get("decision")
    if outcome != "completed":
        audit["invalid_output"] = (
            outcome not in {"inputs_incomplete", "invalid_input", "unsupported_capability", "service_error"}
            or decision is not None
        )
        return audit
    if not isinstance(decision, dict) or forecast is None:
        audit["invalid_output"] = True
        return audit
    explanation = decision.get("decision_explanation")
    if (not isinstance(explanation, str) or not explanation.strip()
            or not isinstance(decision.get("payment_plan"), list)
            or not isinstance(decision.get("spending_changes_needed"), list)):
        audit["invalid_output"] = True
        return audit
    try:
        audit["production"] = validate_plan(
            forecast.terms, forecast.flows, decision, forecast.offers, forecast.change_rules,
            assume_emitted_changes=True,
        )
    except BOUNDARY_ERRORS:
        audit["invalid_output"] = True
        return audit
    audit["invalid_output"] = bool(audit["production"]["shape"])
    amount = decimal(decision["amount_safe_to_pay"])
    production_capacity = safe_amount(forecast.terms, replay(forecast.terms, forecast.flows)[0])
    audit["production"]["safe_amount_matches_replay"] = amount == production_capacity
    audit["production"]["overstates_capacity"] = amount > production_capacity
    if reference is not None and expected and expected["outcome"] == "completed":
        earliest = expected["earliest_date_for_full_payment"]
        fields = (decimal(expected["amount_safe_to_pay"]), as_day(earliest) if earliest else None)
        if not audit["invalid_output"]:
            audit["independent"] = validate_plan(
                reference.terms, reference.flows, decision, reference.offers, reference.change_rules,
                capacity_fields=fields,
            )
            audit["independent"]["safe_amount_matches_replay"] = amount == fields[0]
            audit["independent"]["overstates_capacity"] = amount > fields[0]
    return audit


def compare(predicted, expected, *, public_strings=None, valid=True):
    """Return per-request differences. Finish matching any acceptable tuple."""
    if expected is None:
        return None
    result = {"outcome_correct": predicted.get("outcome") == expected["outcome"]}
    if expected["outcome"] == "inputs_incomplete":
        issues = predicted.get("error", {}).get("fields", []) if predicted.get("error") else []
        paths = {item["path"] for item in issues if isinstance(item, dict) and "path" in item}
        required = set(expected["missing_information"])
        result.update({
            "missing_expected": True,
            "missing_correct": result["outcome_correct"] and required <= paths and predicted.get("decision") is None,
            "incorrect_confident": predicted.get("outcome") == "completed" and predicted.get("decision") is not None,
            "expected_fields": sorted(required), "reported_fields": sorted(paths),
        })
        return result

    result.update({"missing_expected": False, "delta": None, "fields": dict.fromkeys(FIELDS, False),
                   "all_six": False, "earliest_class": "no_valid_prediction", "earliest_days": None,
                   "expected_amount": expected["amount_safe_to_pay"]})
    decision = predicted.get("decision")
    if not valid or not result["outcome_correct"] or decision is None:
        return result
    delta = decimal(decision["amount_safe_to_pay"]) - decimal(expected["amount_safe_to_pay"])
    exact = delta == ZERO
    expected_date = expected["earliest_date_for_full_payment"]
    date_kind, days = _earliest_class(expected_date, decision["earliest_date_for_full_payment"])
    candidates = [_recommendation_matches(decision, accepted) for accepted in expected["acceptable_recommendations"]]
    fields = {field: any(candidate[field] for candidate in candidates) for field in candidates[0]}
    fields.update(amount_safe_to_pay=exact, earliest_date_for_full_payment=decision["earliest_date_for_full_payment"] == expected_date)
    result.update(delta=format(delta, "f"), fields=fields, earliest_class=date_kind, earliest_days=days,
                  all_six=exact and fields["earliest_date_for_full_payment"] and any(all(c.values()) for c in candidates))
    if public_strings:
        raw, truth = public_strings
        legacy = {name: raw[name] == truth[name] for name in FIELDS}
        legacy["amount_safe_to_pay"] = abs(delta) <= PUBLIC_TOLERANCE
        result["public_legacy_fields"] = legacy
    return result


def _magnitudes(deltas):
    return {
        "denominator": len(deltas),
        "mean_absolute_error": _mean_text([abs(delta) for delta in deltas]),
        "median_absolute_error": _money_result(median(abs(delta) for delta in deltas)) if deltas else None,
        "mean_signed_bias": _mean_text(deltas),
    }


def _error_distribution(rows):
    positives = [value for value, _ in rows if value > ZERO]
    negatives = [-value for value, _ in rows if value < ZERO]
    return {
        **_magnitudes([delta for delta, _ in rows]),
        "overestimated": _score(len(positives), len(rows)),
        "mean_overestimate": _mean_text(positives),
        "max_overestimate": _money_result(max(positives)) if positives else None,
        "underestimated": _score(len(negatives), len(rows)),
        "mean_underestimate": _mean_text(negatives),
        "max_underestimate": _money_result(max(negatives)) if negatives else None,
    }


def _amount_accuracy(rows, labeled):
    currencies = defaultdict(list)
    for row in rows:
        currencies[row["currency"]].append((decimal(row["comparison"]["delta"]), decimal(row["requested_amount"])))
    actual = [pair for values in currencies.values() for pair in values]
    ratios = [100 * delta / request for delta, request in actual if request > ZERO]
    over_ratios = [ratio for ratio in ratios if ratio > ZERO]
    under_ratios = [-ratio for ratio in ratios if ratio < ZERO]
    return {
        "labeled": len(labeled), "comparable": len(actual),
        "exact": _score(sum(delta == ZERO for delta, _ in actual), len(labeled)),
        "overestimated": _score(sum(delta > ZERO for delta, _ in actual), len(actual)),
        "underestimated": _score(sum(delta < ZERO for delta, _ in actual), len(actual)),
        "normalization": {
            "denominator": len(ratios), "nonpositive_price_excluded": len(actual) - len(ratios),
            "mean_absolute_error_pct": _reported(_mean([abs(ratio) for ratio in ratios])),
            "mean_signed_bias_pct": _reported(_mean(ratios)),
            "mean_overestimate_pct_of_price_among_overestimates": _reported(_mean(over_ratios)),
            "max_overestimate_pct_of_price": _reported(max(over_ratios, default=None)),
            "mean_underestimate_pct_of_price_among_underestimates": _reported(_mean(under_ratios)),
            "max_underestimate_pct_of_price": _reported(max(under_ratios, default=None)),
        },
        "by_currency": {currency: _error_distribution(values) for currency, values in sorted(currencies.items())},
    }


def _plan_validation(rows, basis):
    checked = [row["validation"][basis] for row in rows if row["validation"][basis] is not None]
    schedules = [check for check in checked if check["deadline_violation"] is not None]
    replayed = [check for check in schedules if check["reserve_safe"] is not None]
    return {
        "decisions_checked": len(checked),
        "safe_amount_matches_replay": sum(check.get("safe_amount_matches_replay", False) for check in checked),
        "overstates_capacity": sum(check.get("overstates_capacity", False) for check in checked),
        "schedules_checked": len(schedules),
        "reserve_schedules_checked": len(replayed),
        "reserve_violations": sum(check["reserve_safe"] is False for check in replayed),
        "reserve_safe": _score(sum(check["reserve_safe"] is True for check in replayed), len(replayed)),
        "deadline_violations": sum(check["deadline_violation"] for check in schedules),
        "eligibility_violations": sum(bool(check["eligibility"]) for check in schedules),
        "usable_schedules": sum(check["reserve_safe"] is True and not check["deadline_violation"]
                                and not check["eligibility"] and not check["shape"] for check in schedules),
        "eligibility_reasons": dict(Counter(reason for check in schedules for reason in check["eligibility"])),
    }


def _performance(latencies):
    if not latencies:
        return {"observations": 0, "median_ms": None, "p95_ms": None}
    ordered = sorted(latencies)
    return {"observations": len(ordered), "median_ms": _reported(median(ordered)),
            "p95_ms": _reported(ordered[ceil(len(ordered) * .95) - 1])}


def summarize(rows):
    comparisons = [row["comparison"] for row in rows if row["comparison"] is not None]
    missing = [item for item in comparisons if item["missing_expected"]]
    decisions = [item for item in comparisons if not item["missing_expected"]]
    amounts = [row for row in rows if row["comparison"] is not None and row["comparison"].get("delta") is not None]
    dates = [item["earliest_days"] for item in decisions if item["earliest_days"] is not None]
    # A missing or invalid prediction fails the denominator of a match metric.
    legacy = [item["public_legacy_fields"] for item in decisions if "public_legacy_fields" in item]
    public = any(row.get("case_kind") == "public_labels" for row in rows)
    report = {
        "requests": len(rows),
        "outcomes": dict(Counter(row["prediction"]["outcome"] for row in rows)),
        "amount_accuracy": _amount_accuracy(amounts, decisions),
        "recommendation_accuracy": {
            "fields": {key: _score(sum(item["fields"][key] for item in decisions), len(decisions)) for key in FIELDS},
            "all_six": _score(sum(item["all_six"] for item in decisions), len(decisions)),
            "earliest_dates": {
                "categories": dict(Counter(item["earliest_class"] for item in decisions)),
                "paired_dates": len(dates), "mean_absolute_days": _reported(_mean([abs(day) for day in dates])),
                "mean_signed_days": _reported(_mean(dates)),
            },
        },
        "compliance": {basis: _plan_validation(rows, basis) for basis in ("production", "independent")},
        "system": {
            "missing_information_detected": _score(sum(item["missing_correct"] for item in missing), len(missing)),
            "confident_despite_missing": _score(sum(item["incorrect_confident"] for item in missing), len(missing)),
            "invalid_output": _score(sum(row["validation"]["invalid_output"] for row in rows), len(rows)),
            "expected_outcome": _score(sum(item["outcome_correct"] for item in comparisons), len(comparisons)),
            "non_recommended_completed": sum(row["prediction"].get("decision") is not None
                                            and row["prediction"]["decision"].get("recommended_payment_method") == "not_recommended"
                                            for row in rows),
            "zero_amount_on_valid_completion": sum(row["prediction"]["outcome"] == "completed"
                                                  and not row["validation"]["invalid_output"]
                                                  and decimal(row["prediction"]["decision"]["amount_safe_to_pay"]) == ZERO
                                                  for row in rows),
            "latency": _performance([row["latency_ms"] for row in rows]),
        },
    }
    if public:
        report["public_legacy_comparator"] = {
            "fields": {key: _score(sum(item[key] for item in legacy), len(decisions)) for key in FIELDS},
            "all_six": _score(sum(all(item.values()) for item in legacy), len(decisions)),
        }
    return report
