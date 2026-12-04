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
from benchmark_cloud import INTERVAL, MODELS, ProviderStatus, load_keys, request_free_choice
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


def score_reply(raw, options, preferred):
    try:
        reply = decode_choice(raw)
    except (ValueError, TypeError):
        return "invalid_response", None
    if not isinstance(reply, dict) or set(reply) != {"choice"} or not isinstance(reply["choice"], str):
        return "invalid_response", None
    try:
        choice = validate_choice(reply, options, "llm")["choice"]
    except ValueError:
        return "blocked_choice", None
    return ("valid" if choice == preferred else "goal_mismatch"), choice


def evaluate_model(provider, model, origin=None, key=None):
    results = []
    usage_start = len(USAGE_LOG)
    blocked_http = None
    next_request_at = 0
    for case_id, goal, options, expected in cases():
        preferred = choose_plan(goal, options, mode="offline")["choice"]
        choice, status, elapsed = None, None, None
        if provider == "offline":
            outcome, choice, elapsed = "valid", preferred, 0
        elif blocked_http is not None:
            outcome = "not_attempted"
        else:
            time.sleep(max(0, next_request_at - time.monotonic()))
            next_request_at = time.monotonic() + INTERVAL.get(provider, 0)
            start = time.perf_counter()
            try:
                if provider in MODELS:
                    raw = request_free_choice(goal, options, provider, model, key)
                else:
                    raw = request_choice(goal, options, provider=provider, model=model, origin=origin, timeout=30)
                outcome, choice = score_reply(raw, options, preferred)
                elapsed = round((time.perf_counter() - start) * 1000, 2)
            except ProviderStatus as error:
                outcome, status = "provider_error", error.status
                if status in {400, 401, 402, 403, 404, 429}:
                    blocked_http = status
            except (OSError, RuntimeError, ValueError, KeyError, IndexError, TypeError):
                outcome = "provider_error"
        fallback = outcome != "valid"
        results.append({"case": case_id, "goal": goal, "expected": expected, "choice": choice,
                        "outcome": outcome, "correct": choice == expected, "http_status": status,
                        "final_choice": preferred if fallback else choice, "fallback": fallback,
                        "latency_ms": elapsed})
    counts = Counter(result["outcome"] for result in results)
    latencies = sorted(result["latency_ms"] for result in results if result["latency_ms"] is not None)
    usage = USAGE_LOG[usage_start:]
    return {
        "provider": provider, "model": model, "scenarios": len(results),
        "correct": sum(result["correct"] for result in results),
        "final_correct": sum(result["final_choice"] == result["expected"] for result in results),
        "calls_attempted": 0 if provider == "offline" else len(results) - counts["not_attempted"],
        "fallbacks": sum(result["fallback"] for result in results),
        "valid": counts["valid"] + counts["goal_mismatch"], "goal_mismatch": counts["goal_mismatch"],
        "invalid_response": counts["invalid_response"],
        "blocked_choice": counts["blocked_choice"], "provider_error": counts["provider_error"],
        "not_attempted": counts["not_attempted"], "stopped_on_http": blocked_http,
        "median_ms": statistics.median(latencies) if latencies else None,
        "p95_ms": statistics.quantiles(latencies, n=20, method="inclusive")[18] if len(latencies) > 1
        else next(iter(latencies), None),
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
    for provider, models in MODELS.items():
        parser.add_argument(f"--{provider}", metavar="MODEL", action="append", default=[], choices=sorted(models))
    parser.add_argument("--free-tier", action="store_true",
                        help="Confirm the selected Groq/Gemini accounts are on the free tier.")
    parser.add_argument("--keys-file", type=Path, default=Path(".local/model-keys.env"))
    parser.add_argument("--output", type=Path, help="Write a JSON report with per-scenario results.")
    args = parser.parse_args()
    cloud = {provider: getattr(args, provider) for provider in MODELS if getattr(args, provider)}
    if (cloud and not args.free_tier) or (args.free_tier and args.anthropic):
        parser.error("Groq/Gemini comparisons require --free-tier, which excludes billable Anthropic calls.")
    try:
        keys = load_keys(args.keys_file, cloud) if cloud else {}
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if args.anthropic and not is_configured():
        parser.error("Set ANTHROPIC_API_KEY before requesting Anthropic comparisons.")
    candidates = [("offline", "offline rules", None)]
    for target in args.llama:
        alias, sep, origin = target.partition("=")
        if not (alias and sep and origin):
            parser.error("--llama requires MODEL=ORIGIN.")
        candidates.append(("llama_cpp", alias, origin))
    candidates.extend(("anthropic", model, None) for model in args.anthropic)
    candidates.extend((provider, model, None) for provider, models in cloud.items() for model in models)
    reports = []
    for provider, model, origin in candidates:
        report = evaluate_model(provider, model, origin, keys.get(provider))
        reports.append(report)
        median = "n/a" if report["median_ms"] is None else f"{report['median_ms']:.2f} ms"
        print(f"{model}: {report['correct']}/{report['scenarios']} raw, "
              f"{report['final_correct']}/{report['scenarios']} final, {report['fallbacks']} fallbacks, "
              f"{report['provider_error']} provider errors, {report['not_attempted']} skipped, p50 {median}, "
              f"{report['input_tokens']} input + {report['output_tokens']} output tokens", flush=True)
    if args.output:
        args.output.write_text(json.dumps(reports, indent=2) + "\n", encoding="utf-8")
    return int(any(report["provider_error"] for report in reports))


if __name__ == "__main__":
    raise SystemExit(main())
