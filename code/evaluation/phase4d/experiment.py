"""Evaluate an observed-week essential expense estimator on the Phase 4C engine."""

import argparse
import json
import sys
from collections import defaultdict
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from statistics import median
from unittest.mock import patch

import main as csv_engine
from events import VARIABLE_HISTORY_WEEKS
from evaluation.phase4a.run import main as evaluate


ESSENTIALS = {"groceries", "transport"}
MIN_OBSERVED_WEEKS = 3


def observed_totals(dataset, user_id, financials, as_of):
    regular = {(item.category, item.description) for item in financials.regular_series if item.direction == "debit"}
    totals = defaultdict(lambda: defaultdict(Decimal))
    for event in dataset.events_by_user.get(user_id, ()):
        flow = financials.ledger_cashflows_by_event_id.get(event.event_id)
        if (event.status != "settled" or flow is None or flow.amount >= 0 or event.event_date > as_of
                or flow.category not in financials.profile.expense_categories_to_protect & ESSENTIALS
                or (flow.category, flow.description) in regular):
            continue
        days_ago = (as_of - flow.flow_date).days
        if 0 <= days_ago < 7 * VARIABLE_HISTORY_WEEKS:
            totals[flow.category][days_ago] -= flow.amount
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("estimator", choices=("median", "mean", "cadence", "cadence_or_calendar", "cadence_fallback"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    build = csv_engine.build_user_financials

    def candidate(dataset, user_id, fx, as_of):
        financials = build(dataset, user_id, fx, as_of)
        rates = {
            cat: rate for cat, rate in financials.variable_category_rate.items()
            if cat not in ESSENTIALS or args.estimator == "cadence_fallback"
        }
        for category, daily in observed_totals(dataset, user_id, financials, as_of).items():
            if args.estimator == "cadence_fallback" and category in rates:
                continue
            weekly = defaultdict(Decimal)
            for days_ago, amount in daily.items():
                weekly[days_ago // 7] += amount
            if len(weekly) < MIN_OBSERVED_WEEKS:
                continue
            if args.estimator == "cadence_or_calendar" and len(weekly) == VARIABLE_HISTORY_WEEKS:
                rates[category] = sum(weekly.values()) / (7 * VARIABLE_HISTORY_WEEKS)
            elif args.estimator.startswith("cadence"):
                if len(daily) < 4:
                    continue
                days = sorted(daily)
                gaps = [Decimal(right - left) for left, right in zip(days, days[1:])]
                rates[category] = median(daily.values()) / median(gaps)
            else:
                estimate = median(weekly.values()) if args.estimator == "median" else sum(weekly.values()) / len(weekly)
                rates[category] = estimate / 7
        return replace(financials, variable_category_rate=rates)

    with patch.object(csv_engine, "build_user_financials", side_effect=candidate), patch.object(
        sys, "argv", ["evaluate", "--output-dir", str(args.output)]
    ):
        evaluate()
    (args.output / "policy.json").write_text(json.dumps({
        "estimator": args.estimator, "category_scope": sorted(ESSENTIALS),
        "minimum_observed_weeks": MIN_OBSERVED_WEEKS, "lookback_weeks": VARIABLE_HISTORY_WEEKS,
        "cadence_minimum_distinct_receipt_days": 4 if args.estimator.startswith("cadence") else None,
        "empty_buckets": "unknown", "production_engine": "Phase 4C plus evaluation-time rate override",
    }, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
