"""Freeze new offline results, leaving historical artifacts untouched."""

import argparse
import csv
import difflib
import hashlib
import json
import platform
import subprocess
from collections import Counter
from pathlib import Path
from time import perf_counter

from .build_fixtures import DATA, load_split
from .metrics import audit_prediction, compare, summarize
from .production import Forecast, csv_prediction, predict_public_csv, predict_visible
from .reference import case_terms, reference_flows


ROOT = Path(__file__).resolve().parents[3]
OUTPUT_HEADER = (
    "request_id", "amount_safe_to_pay", "affordability_status", "recommended_payment_method", "payment_plan",
    "earliest_date_for_full_payment", "spending_changes_needed", "decision_explanation",
)


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return tuple(reader.fieldnames or ()), list(reader)


def _json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def _jsonl(path, rows):
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")


def _assessment(case_id, kind, currency, price, prediction, latency, *, forecast=None,
                reference=None, expected=None, public_strings=None):
    validated = audit_prediction(prediction, forecast=forecast, reference=reference, expected=expected)
    comparison = compare(prediction, expected, public_strings=public_strings, valid=not validated["invalid_output"])
    return {
        "id": case_id, "case_kind": kind, "currency": currency, "requested_amount": str(price),
        "prediction": prediction, "comparison": comparison, "validation": validated, "latency_ms": round(latency, 6),
    }


def _public_label(row):
    decision = csv_prediction(row)["decision"]
    if decision is None:
        raise ValueError(f"Malformed public label: {row['request_id']}")
    return {
        "outcome": "completed",
        "amount_safe_to_pay": decision["amount_safe_to_pay"],
        "earliest_date_for_full_payment": decision["earliest_date_for_full_payment"],
        "acceptable_recommendations": [decision],
    }


def reproduce_csv(destination, *, public):
    stem = "public" if public else "bulk"
    filename = "sample_requests.csv" if public else "requests.csv"
    artifact = destination / f"{stem}_predictions.csv"
    source = ROOT / "dataset"

    predictions, forecasts, latency, wall, missing_fx = predict_public_csv(source, filename, artifact)
    header, exported = read_csv(artifact)
    if header != OUTPUT_HEADER or predictions != exported:
        raise ValueError("Generated CSV violates the output header or differs from returned rows.")

    _, input_rows = read_csv(source / filename)
    by_id = {row["request_id"]: row for row in input_rows}
    _, profiles = read_csv(source / "financial_profiles.csv")
    currencies = {profile["user_id"]: profile["home_currency"] for profile in profiles}
    if [row["request_id"] for row in predictions] != list(by_id) or len(by_id) != len(input_rows):
        raise ValueError("Generated CSV does not have one row per input request in input order.")
    artifacts = []
    for raw in exported:
        identifier = raw["request_id"]
        original = by_id[identifier]
        forecast = forecasts.get(identifier)
        expected = _public_label(original) if public else None
        artifacts.append(_assessment(
            identifier, "public_labels" if public else "bulk_invariants_only",
            currencies[original["user_id"]], original["requested_amount"],
            csv_prediction(raw, missing_fx.get(identifier)), latency[identifier],
            forecast=forecast, expected=expected, public_strings=(raw, original) if public else None,
        ))

    _jsonl(destination / f"{stem}_assessment.jsonl", artifacts)
    saved = ROOT / ("code/evaluation/fixtures/sample_output.csv" if public else "output.csv")
    result = summarize(artifacts)
    result["reproduction"] = {
        "output_header": list(header), "distinct_ids": len(by_id),
        "same_as_saved_csv": artifact.read_bytes().replace(b"\r\n", b"\n")
        == saved.read_bytes().replace(b"\r\n", b"\n"),
        "generation_wall_ms": round(wall, 6), "independent_cash_flows_available": False,
    }
    return result


def assess_case(case):
    visible = case["visible"]
    # This boundary is intentional. The predictor receives no reference,
    # realized future flows, or expected labels.
    prediction, forecast, latency = predict_visible(visible)
    expected = case["expected"]
    independent = None
    if expected["outcome"] == "completed":
        terms = case_terms(visible)
        reference = case["reference"]
        independent = Forecast(terms, reference_flows(terms, reference), reference.get("change_rules", {}),
                               tuple(visible.get("payment_options", ())))
    if visible["entry_point"] == "csv":
        currency = visible["profile"]["home_currency"]
        price = visible["purchase"]["requested_amount"]
    else:
        currency = visible["snapshot"]["profile"]["home_currency"]
        price = visible["snapshot"]["purchase"]["requested_amount"]
    row = _assessment(case["id"], case["kind"], currency, price, prediction, latency, forecast=forecast,
                      reference=independent, expected=expected)
    row.update(family=case["family"], entry_point=visible["entry_point"])
    return row


def independent_evaluation(destination, split):
    cases = load_split(split)
    started = perf_counter()
    rows = [assess_case(case) for case in cases]
    _jsonl(destination / f"{split}_predictions.jsonl", rows)
    result = summarize(rows)
    result["subsets"] = {kind: summarize([row for row in rows if row["case_kind"] == kind])
                         for kind in ("contractual", "realized_forecast")}
    result["composition"] = {
        "families": len({case["family"] for case in cases}), "entry_points": dict(Counter(row["entry_point"] for row in rows)),
        "case_kinds": dict(Counter(row["case_kind"] for row in rows)), "suite_wall_ms": round((perf_counter() - started) * 1000, 6),
    }
    return result


def _git(*args):
    result = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True)
    return result.stdout


def _digest(path):
    payload = path.read_bytes()
    if path.suffix != ".png":
        payload = payload.replace(b"\r\n", b"\n")
    return hashlib.sha256(payload).hexdigest()


def _engine_paths():
    return set((ROOT / "code").glob("*.py")) | {ROOT / "code/requirements-service.txt"}


def engine_patch():
    """Capture worktree engine differences against HEAD, including new files."""
    tracked = set(_git("ls-tree", "-r", "--name-only", "HEAD", "--", "code").splitlines())
    patches = []
    for path in sorted(_engine_paths()):
        relative = path.relative_to(ROOT).as_posix()
        exists_in_head = relative in tracked
        if exists_in_head:
            old = _git("show", f"HEAD:{relative}")
        else:
            old = ""
        new = path.read_text(encoding="utf-8")
        delta = "".join(difflib.unified_diff(
            old.splitlines(keepends=True), new.splitlines(keepends=True),
            fromfile="a/" + relative if exists_in_head else "/dev/null", tofile="b/" + relative,
        ))
        if delta:
            mode = "" if exists_in_head else "new file mode 100644\n"
            patches.append(f"diff --git a/{relative} b/{relative}\n" + mode + delta)
    return "".join(patches)


def manifest(suite):
    paths = sorted(_engine_paths()
                   | set((ROOT / "code/cache").glob("*.json"))
                   | set((ROOT / "dataset").glob("*.csv"))
                   | set((ROOT / "dataset/media/images").glob("*.png"))
                   | {ROOT / "code/requirements-service.txt", DATA / "manifest.json"})
    return {
        "suite": suite, "git_branch": _git("branch", "--show-current").strip(),
        "git_head": _git("rev-parse", "HEAD").strip(),
        "working_tree_at_run": _git("status", "--porcelain=v1", "--untracked-files=all").splitlines(),
        "python": platform.python_version(), "operating_system": platform.system(),
        "runtime": {"private_http": False, "planner": "off", "provider_calls_allowed": False,
                    "csv_evidence": "repository caches for public/bulk; fresh rule-only caches per independent case",
                    "cash_horizon_days": 90, "capacity_base": "supplied opening balance and captured forecast inputs",
                    "deadline_validation_policy": "strict reference eligibility; production behavior observed unchanged"},
        "sha256_lf_normalized": {path.relative_to(ROOT).as_posix(): _digest(path) for path in paths},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True, help="A new directory for this run.")
    parser.add_argument("--suite", choices=("baseline", "public", "bulk", "development", "holdout"), default="baseline")
    parser.add_argument("--final-holdout", action="store_true", help="Authorize the final frozen holdout verification.")
    args = parser.parse_args()
    if args.suite == "holdout" and not args.final_holdout:
        parser.error("Holdout is reserved for final verification. Use the development suite for iteration.")

    provenance = manifest(args.suite)
    args.output_dir.mkdir(parents=True, exist_ok=False)
    if args.suite == "baseline":
        patch_file = args.output_dir / "production_engine.patch"
        patch_file.write_text(engine_patch(), encoding="utf-8", newline="\n")
        provenance["engine_patch_sha256"] = _digest(patch_file)
    _json(args.output_dir / "metadata.json", provenance)
    results = {}
    if args.suite in {"baseline", "public"}:
        results["public"] = reproduce_csv(args.output_dir, public=True)
    if args.suite in {"baseline", "bulk"}:
        results["bulk"] = reproduce_csv(args.output_dir, public=False)
    if args.suite in {"baseline", "development"}:
        results["development"] = independent_evaluation(args.output_dir, "development")
    if args.suite == "holdout":
        results["holdout"] = independent_evaluation(args.output_dir, "holdout")
    _json(args.output_dir / "results.json", results)
    for suite, result in results.items():
        print(f"{suite}: {result['requests']} predictions assessed")


if __name__ == "__main__":
    main()
