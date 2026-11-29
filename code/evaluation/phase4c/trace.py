"""Capture D08/D09 inputs, production flows and independent balance traces."""

import argparse
import json
from pathlib import Path
from unittest.mock import patch

from evaluation.phase4a import production
from evaluation.phase4a.build_fixtures import load_split
from evaluation.phase4a.reference import case_terms, reference_flows, replay
from evaluation.phase4a.run import assess_case


def timeline(terms, flows, schedule=()):
    low, rows = replay(terms, flows, schedule)
    return {"minimum_balance": str(low),
            "checkpoints": [[day.isoformat(), str(before_credit), str(close)] for day, before_credit, close in rows]}


def trace(case):
    captured = []
    original = production._capture_forecast

    def capture(*args):
        forecast = original(*args)
        captured.append((forecast, args[2]))
        return forecast

    with patch.object(production, "_capture_forecast", side_effect=capture):
        result = assess_case(case)
    (forecast, cash_flows), = captured
    terms = case_terms(case["visible"])
    independent = reference_flows(terms, case["reference"])
    return {
        "id": case["id"],
        "visible": case["visible"],
        "reference_evidence": case["reference"],
        "expected": case["expected"],
        "projected_flows": [vars(flow) for flow in sorted(cash_flows, key=lambda flow: flow.flow_date)],
        "forecast_timeline": timeline(forecast.terms, forecast.flows),
        "reference_timeline": timeline(terms, independent),
        "prediction": result["prediction"],
        "validation": result["validation"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    path = parser.parse_args().output
    cases = [case for case in load_split("development") if case["id"].startswith(("D08-", "D09-"))]
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump([trace(case) for case in cases], handle, indent=2, default=str)
        handle.write("\n")


if __name__ == "__main__":
    main()
