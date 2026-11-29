"""Compare purchase timing policies against labeled, synthetic option sets."""

import argparse
from collections import Counter
from datetime import date, timedelta
import json
from pathlib import Path
import statistics
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from llm_provider import USAGE_LOG, is_configured
from purchase_planner import choose_plan, decode_choice, request_choice, validate_choice


# Each shape specifies the expected decision independently of the implementation.
# Offsets are relative to the desired completion date. None means unavailable.
SHAPES = (
    ("both-distinct-earliest", "earliest", -7, True, "earliest"),
    ("both-distinct-flexibility", "flexibility", -7, True, "deadline"),
    ("same-date-earliest", "earliest", 0, True, "earliest"),
    ("same-date-flexibility", "flexibility", 0, True, "deadline"),
    ("earliest-only", "earliest", -3, False, "earliest"),
    ("flexibility-fallback", "flexibility", -3, False, "earliest"),
    ("earliest-fallback", "earliest", None, True, "deadline"),
    ("deadline-only", "flexibility", None, True, "deadline"),
    ("after-deadline-earliest", "earliest", 2, False, "defer"),
    ("after-deadline-flexibility", "flexibility", 2, False, "defer"),
    ("no-payment-option", "earliest", None, False, "defer"),
    ("user-deferred", "defer", None, False, "defer"),
)


def cases():
    for deadline in (date(2026, 2, 12), date(2026, 7, 31), date(2027, 1, 1)):
        for name, goal, earliest, has_deadline, expected in SHAPES:
            options = [{"id": "defer", "date": None, "by_deadline": True}]
            if earliest is not None:
                day = deadline + timedelta(days=earliest)
                options.append({"id": "earliest", "date": str(day), "by_deadline": day <= deadline})
            if has_deadline:
                options.append({"id": "deadline", "date": str(deadline), "by_deadline": True})
            yield f"{name}:{deadline}", goal, options, expected


def evaluate_case(goal, options, provider, model, origin):
    if provider == "offline":
        return "valid", choose_plan(goal, options, mode="offline")["choice"]
    try:
        raw = request_choice(goal, options, provider=provider, model=model, origin=origin, timeout=15)
    except (OSError, RuntimeError, ValueError, KeyError, IndexError, TypeError):
        return "provider_error", None
    try:
        reply = decode_choice(raw)
    except (ValueError, TypeError):
        return "invalid_response", None
    if not isinstance(reply, dict) or set(reply) != {"choice"} or not isinstance(reply["choice"], str):
        return "invalid_response", None
    try:
        return "valid", validate_choice(reply, options, "llm")["choice"]
    except ValueError:
        return "blocked_choice", None


def evaluate_model(provider, model, origin=None):
    results = []
    usage_start = len(USAGE_LOG)
    for case_id, goal, options, expected in cases():
        start = time.perf_counter()
        outcome, choice = evaluate_case(goal, options, provider, model, origin)
        results.append({"case": case_id, "goal": goal, "expected": expected, "choice": choice,
                        "outcome": outcome, "correct": choice == expected,
                        "latency_ms": round((time.perf_counter() - start) * 1000, 2)})
    counts = Counter(result["outcome"] for result in results)
    latencies = sorted(result["latency_ms"] for result in results)
    usage = USAGE_LOG[usage_start:]
    return {
        "provider": provider, "model": model, "scenarios": len(results),
        "correct": sum(result["correct"] for result in results),
        "valid": counts["valid"], "invalid_response": counts["invalid_response"],
        "blocked_choice": counts["blocked_choice"], "provider_error": counts["provider_error"],
        "median_ms": statistics.median(latencies),
        "p95_ms": statistics.quantiles(latencies, n=20, method="inclusive")[18],
        "metered_calls": len(usage), "input_tokens": sum(call.input_tokens for call in usage),
        "output_tokens": sum(call.output_tokens for call in usage),
        "api_fees_usd": 0 if provider in {"llama_cpp", "offline"} else None,
        "results": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--llama", metavar="MODEL=ORIGIN", action="append", default=[],
                        help="Add a llama.cpp model alias and loopback HTTP origin.")
    parser.add_argument("--anthropic", metavar="MODEL", action="append", default=[],
                        help="Add a billable Anthropic model. Requires ANTHROPIC_API_KEY.")
    parser.add_argument("--output", type=Path, help="Write a JSON report with per-scenario results.")
    args = parser.parse_args()
    if args.anthropic and not is_configured():
        parser.error("Set ANTHROPIC_API_KEY before requesting Anthropic comparisons.")
    candidates = [("offline", "offline rules", None)]
    for target in args.llama:
        alias, sep, origin = target.partition("=")
        if not (alias and sep and origin):
            parser.error("--llama requires MODEL=ORIGIN.")
        candidates.append(("llama_cpp", alias, origin))
    candidates.extend(("anthropic", model, None) for model in args.anthropic)
    reports = []
    for provider, model, origin in candidates:
        report = evaluate_model(provider, model, origin)
        reports.append(report)
        print(f"{model}: {report['correct']}/{report['scenarios']} correct, "
              f"{report['valid']} valid, {report['invalid_response']} malformed, "
              f"{report['blocked_choice']} blocked, {report['provider_error']} errors, "
              f"p50 {report['median_ms']:.2f} ms, p95 {report['p95_ms']:.2f} ms, "
              f"{report['input_tokens']} input + {report['output_tokens']} output tokens", flush=True)
    if args.output:
        args.output.write_text(json.dumps(reports, indent=2) + "\n", encoding="utf-8")
    return int(any(report["provider_error"] for report in reports))


if __name__ == "__main__":
    raise SystemExit(main())
