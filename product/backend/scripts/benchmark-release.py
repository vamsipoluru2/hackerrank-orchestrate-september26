"""Small synthetic latency checks for an isolated Buy or Wait deployment."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from http.cookiejar import CookieJar
import json
import math
import os
from pathlib import Path
import secrets
from statistics import median
import sys
from time import perf_counter
from urllib.error import HTTPError, URLError
from urllib.request import HTTPCookieProcessor, Request, build_opener

FACTS = "/api/v1/financial-facts"
DECISIONS = "/api/v1/engine-decisions"
PRIVATE = "/internal/engine/v1/decisions"
START = date(2026, 10, 20)
BASIS = "settled_cash_excluding_unsettled_debits"
CASES = (("15000.00", "affordable_now"), ("25000.00", "affordable_later"),
         ("100000.00", "not_affordable"))


def day(offset):
    return (START + timedelta(days=offset)).isoformat()


def purchase(amount):
    return {"itemName": "Synthetic release purchase", "amount": amount,
            "requestDate": day(0), "desiredCompletionDate": day(30)}


def snapshot(index, amount):
    events = [
        {"event_id": "bill", "description": "Synthetic bill", "direction": "debit",
         "amount": "20000.00", "currency": "INR", "settlement_date": day(1),
         "cash_state": "scheduled", "confirmation": "confirmed", "included_in_opening_balance": False},
        {"event_id": "salary", "description": "Synthetic salary", "direction": "credit",
         "amount": "20000.00", "currency": "INR", "settlement_date": day(10),
         "cash_state": "scheduled", "confirmation": "confirmed", "income_kind": "salary",
         "included_in_opening_balance": False},
    ]
    return {"schema_version": "1.0", "capability": "structured_full_payment_v1",
            "request_id": f"purchase-{index}", "snapshot_id": f"snapshot-{index}",
            "subject_ref": f"synthetic-subject-{index}", "assembled_at": day(0) + "T09:00:00Z",
            "profile": {"home_currency": "INR", "current_available_balance": "50000.00",
                        "minimum_balance_to_keep": "10000.00", "balance_as_of_date": day(0), "balance_basis": BASIS},
            "coverage": {"expected_debits_complete_through": day(90), "confirmed_by_user": True,
                         "recurrence_inference": False, "same_day_cash_flow_ordering": "intraday_order_required"},
            "events": events,
            "purchase": {"item_name": "Synthetic release purchase", "requested_amount": amount,
                         "request_date": day(0), "desired_completion_date": day(30), "planning_goal": "earliest"}}


class Client:
    def __init__(self, url):
        self.url = url.rstrip("/")
        self.opener = build_opener(HTTPCookieProcessor(CookieJar()))

    def request(self, method, path, body=None, headers=None):
        headers = dict(headers or {})
        if body is not None:
            body = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        req = Request(self.url + path, data=body, headers=headers, method=method)
        try:
            with self.opener.open(req, timeout=20) as response:
                return response.status, json.loads(response.read())
        except HTTPError as failure:
            with failure:
                return failure.code, None
        except (URLError, TimeoutError, ValueError):
            return "transport_or_response_error", None

    def expect(self, method, path, status, body=None, headers=None):
        actual, data = self.request(method, path, body, headers)
        if actual != status:
            raise RuntimeError(f"{method} {path}: expected {status}, got {actual}")
        return data

    def csrf(self):
        return {"X-XSRF-TOKEN": self.expect("GET", "/api/auth/csrf", 200)["token"]}

    def write(self, method, path, status, body):
        return self.expect(method, path, status, body, self.csrf())


def seed(client):
    credentials = {"email": f"benchmark-{secrets.token_hex(7)}@example.invalid",
                   "password": "Synthetic-" + secrets.token_urlsafe(20)}
    client.write("POST", "/api/auth/register", 201, dict(credentials, displayName="Synthetic benchmark"))
    client.write("POST", "/api/auth/login", 200, credentials)
    client.write("PUT", FACTS + "/profile", 200,
                 {"homeCurrency": "INR", "currentBalance": "50000.00", "minimumReserve": "10000.00",
                  "balanceAsOfDate": day(0), "balanceBasis": BASIS})
    for kind, offset in (("BILL", 1), ("INCOME", 10)):
        row = client.write("POST", "/api/records", 200,
                           {"kind": kind, "label": "Synthetic benchmark obligation or income",
                            "amount": "20000.00", "dueDate": day(offset), "status": "UPCOMING",
                            "flexible": False, "protectedExpense": False})
        facts = {"settlementDate": day(offset), "currency": "INR", "cashState": "scheduled",
                 "confirmation": "confirmed", "includedInOpeningBalance": False}
        if kind == "INCOME":
            facts["incomeKind"] = "salary"
        client.write("PUT", f"{FACTS}/records/{row['id']}", 200, facts)
    client.write("PUT", FACTS + "/coverage", 200, {"expectedDebitsCompleteThrough": day(90),
                 "confirmedByUser": True, "weeklyEssentialAllowance": "0.00"})


def latency(values):
    if not values:
        return None
    ordered = sorted(values)
    return {"median_ms": round(median(ordered), 2), "p95_ms": round(ordered[math.ceil(.95 * len(ordered)) - 1], 2),
            "max_ms": round(ordered[-1], 2)}


def http_benchmark(args):
    clients = [Client(args.url) for _ in range(10)]
    if args.layer == "api":
        for client in clients:
            seed(client)
        headers = [client.csrf() for client in clients]
        expected_status = 201
    else:
        token = os.environ.get("ENGINE_SERVICE_TOKEN")
        if not token:
            raise RuntimeError("Set ENGINE_SERVICE_TOKEN in the private benchmark environment.")
        headers = [{"Authorization": "Bearer " + token}] * len(clients)
        expected_status = 200

    def sample(index, slot):
        amount, expected = CASES[index % len(CASES)]
        if args.layer == "engine":
            path, data = PRIVATE, snapshot(index, amount)
        else:
            path, data = DECISIONS, purchase(amount)
        started = perf_counter()
        status, obj = clients[slot].request("POST", path, data, headers[slot])
        elapsed = (perf_counter() - started) * 1000
        if status == expected_status:
            if args.layer == "api":
                obj = obj["decision"]["summary"]["result"]
            if obj["decision"]["affordability_status"] != expected:
                raise RuntimeError("Synthetic assessment differed from its expected result.")
        return status, elapsed

    warmups = 3
    if any(sample(i, 0)[0] != expected_status for i in range(warmups)):
        raise RuntimeError("A warm-up assessment failed.")
    measurements = []
    for concurrency in (1, 5, 10):
        timings, failures = [], {}
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            for start in range(0, args.requests, concurrency):
                work = [pool.submit(sample, 100 + start + slot, slot)
                        for slot in range(min(concurrency, args.requests - start))]
                for pending in work:
                    status, elapsed = pending.result()
                    if status == expected_status:
                        timings.append(elapsed)
                    else:
                        failures[str(status)] = failures.get(str(status), 0) + 1
        measurements.append({"concurrency": concurrency, "requests": args.requests, "succeeded": len(timings),
                             "failed": args.requests - len(timings), "failures": failures,
                             "success_latency": latency(timings)})
    return {"layer": args.layer, "warmup_requests": warmups, "measurements": measurements}


def planner_benchmark(args):
    # Only this host-side mode imports the existing application code.
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "code"))
    from unittest.mock import patch

    import purchase_planner
    from structured_adapter import evaluate_snapshot

    original = purchase_planner.request_choice
    samples = []

    def provider(*positional, **keywords):
        started = perf_counter()
        try:
            return original(*positional, **keywords)
        finally:
            samples.append((perf_counter() - started) * 1000)

    modes = []
    for mode in ("off", "offline", "live"):
        for i in range(2):
            evaluate_snapshot(snapshot(i, CASES[0][0]), planner_mode=mode)
        elapsed, valid = [], 0
        samples.clear()
        with patch.object(purchase_planner, "request_choice", provider):
            for i in range(args.requests):
                started = perf_counter()
                result = evaluate_snapshot(snapshot(i, CASES[i % 2][0]), planner_mode=mode)
                elapsed.append((perf_counter() - started) * 1000)
                if result.get("planner", {}).get("source") == "llm":
                    valid += 1
        modes.append({"mode": mode, "requests": args.requests, "evaluation_latency": latency(elapsed),
                      "provider_calls": len(samples), "provider_latency": latency(samples),
                      "valid_model_replies": valid, "fallbacks": len(samples) - valid})
    return {"layer": "planner_host", "warmup_requests_per_mode": 2, "measurements": modes}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("layer", choices=("api", "engine", "planner"))
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--requests", type=int, default=20)
    args = parser.parse_args()
    if not 1 <= args.requests <= 100:
        parser.error("Use 1–100 synthetic requests per group.")
    print(json.dumps(planner_benchmark(args) if args.layer == "planner" else http_benchmark(args), indent=2))


if __name__ == "__main__":
    main()
