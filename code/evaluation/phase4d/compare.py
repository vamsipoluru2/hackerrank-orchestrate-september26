"""Break down Phase 4D runs without loading held-out case records."""

import argparse
import csv
import json
from decimal import Decimal
from pathlib import Path

from evaluation.phase4a.build_fixtures import load_split
from evaluation.phase4a.metrics import FIELDS, summarize
from evaluation.phase4a.reference import case_terms


STAGES = ("before", "observed_median", "observed_mean", "receipt_cadence", "by_coverage", "sparse_cadence", "after")
FILES = {"public": "public_assessment.jsonl", "development": "development_predictions.jsonl",
         "bulk": "bulk_assessment.jsonl"}


def rows(path):
    return {row["id"]: row for row in (json.loads(line) for line in path.read_bytes().splitlines())}


def has_plan(row):
    return bool((row["prediction"].get("decision") or {}).get("payment_plan"))


def fields(row):
    decision = row["prediction"].get("decision")
    return tuple(decision[key] for key in FIELDS) if decision else None


def reference_safe(row):
    return (row["validation"]["independent"] or {}).get("reserve_safe")


def compare(before, after, labels):
    changes, lost_safe, resolved, formerly_correct = [], [], [], []
    for identifier, old in before.items():
        new = after[identifier]
        old_match, new_match = ((row["comparison"] or {}).get("all_six", False) for row in (old, new))
        if reference_safe(old) is True and reference_safe(new) is not True:
            lost_safe.append(identifier)
        if reference_safe(old) is False and reference_safe(new) is not False:
            resolved.append(identifier)
        if old_match and not new_match:
            formerly_correct.append(identifier)
        if fields(old) != fields(new):
            changes.append({
                "id": identifier, "before": old["prediction"]["decision"], "after": new["prediction"]["decision"],
                "label_supports_a_plan": identifier in labels,
                "label_supported_plan_lost": identifier in labels and has_plan(old) and not has_plan(new),
                "independently_safe_plan_lost": identifier in lost_safe,
            })
    return {
        "scored_field_changes": changes,
        "explanation_only_changes": sum(before[key]["prediction"] != after[key]["prediction"]
                                        and fields(before[key]) == fields(after[key]) for key in before),
        "previously_independently_safe_schedules": sum(reference_safe(row) is True for row in before.values()),
        "lost_independently_safe_schedules": lost_safe, "resolved_independent_breaches": resolved,
        "formerly_exact_rows_now_wrong": formerly_correct,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    cases = {case["id"]: case for case in load_split("development")}
    grocery_ids = {key for key in cases if key.startswith("D02-")}
    protected_ids = {
        key for key, case in cases.items() if case["visible"]["entry_point"] == "csv"
        and case["visible"]["profile"]["expense_categories_to_protect"]
    } - grocery_ids
    groups = {"grocery_D02": grocery_ids, "other_protected_csv_profiles": protected_ids,
              "other_development": set(cases) - grocery_ids - protected_ids}
    repo = Path(__file__).resolve().parents[3]
    with (repo / "dataset/sample_requests.csv").open(encoding="utf-8-sig", newline="") as handle:
        public_plans = {row["request_id"] for row in csv.DictReader(handle) if row["payment_plan"] != "none"}
    development_plans = {key for key, case in cases.items() if any(
        decision["payment_plan"] for decision in case["expected"].get("acceptable_recommendations", ())
    )}
    labeled_plans = {"public": public_plans, "development": development_plans, "bulk": set()}
    baseline = {suite: rows(args.directory / "before" / path) for suite, path in FILES.items()}
    details = {}
    for stage in STAGES:
        current = {suite: rows(args.directory / stage / path) for suite, path in FILES.items()}
        assert all(baseline[suite].keys() == current[suite].keys() for suite in FILES)
        result = {suite: compare(baseline[suite], current[suite], labeled_plans[suite]) for suite in FILES}
        dev = list(current["development"].values())
        result["development_subsets"] = {
            group: summarize([row for row in dev if row["id"] in keys]) for group, keys in groups.items()
        }
        result["independent_reserve_shortfalls"] = {
            row["id"]: str(case_terms(cases[row["id"]]["visible"]).reserve
                           - Decimal(row["validation"]["independent"]["minimum_balance_seen"]))
            for row in dev if reference_safe(row) is False
        }
        details[stage] = result
    target = args.directory / "comparison.json"
    with target.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(details, handle, indent=2)
        handle.write("\n")


if __name__ == "__main__":
    main()
