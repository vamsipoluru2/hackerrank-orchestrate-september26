"""HTTP contract tests plus real Windows-compatible spawned-worker checks."""
import json
import multiprocessing
import os
import socket
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

CODE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE))
sys.path.insert(0, str(CODE / "tests"))
from engine_service import (ENDPOINT, MAX_BYTES, CapacityExhausted, IsolatedEvaluator,
                            EvaluationTimeout, create_app)
from structured_adapter import evaluate_snapshot
from test_structured_adapter import event, snapshot

# Synthetic test credential only. Never use this value outside the test process.
TEST_SECRET = "synthetic-http-tests-only-credential-0000"
HEADERS = {"Authorization": "Bearer " + TEST_SECRET}


class InlineEvaluator:
    def evaluate(self, value):
        return evaluate_snapshot(value)


def slow_worker(connection, value):
    time.sleep(10)


def failing_worker(connection, value):
    # Simulates a crashed process without transmitting exception text.
    connection.send_bytes(b'{"_service_error":true}')
    connection.close()


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"ENGINE_SERVICE_TOKEN": TEST_SECRET})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.app = create_app(evaluator=InlineEvaluator())
        self.client = self.app.test_client()

    def post(self, value=None, **kwargs):
        return self.client.post(ENDPOINT, json=snapshot() if value is None else value,
                                headers=HEADERS, **kwargs)

    def assert_no_decision(self, response, status, code=None):
        self.assertEqual(response.status_code, status)
        value = response.get_json()
        self.assertIsNone(value["decision"])
        self.assertNotIn("affordability_status", value)
        if code:
            self.assertEqual(value["error"]["code"], code)

    def test_health_is_minimal_and_unauthenticated(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, {"status": "UP"})

    def test_completed_success_matches_adapter_and_preserves_decimal_strings(self):
        value = snapshot(balance="100.03", reserve="50.01", amount="50.02")
        response = self.post(value)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, evaluate_snapshot(value))
        self.assertEqual(response.json["decision"]["amount_safe_to_pay"], "50.02")
        self.assertEqual(response.json["decision"]["payment_plan"][0]["amount"], "50.02")

    def test_valid_unaffordable_is_200(self):
        response = self.post(snapshot(balance="0.00"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["decision"]["affordability_status"], "not_affordable")

    def test_incomplete_is_422(self):
        value = snapshot()
        del value["profile"]["current_available_balance"]
        response = self.post(value)
        self.assert_no_decision(response, 422, "inputs_incomplete")
        self.assertEqual(response.json["outcome"], "inputs_incomplete")

    def test_invalid_money_types_are_400(self):
        for amount in (15, 15.5, True, "NaN", "Infinity", "1e2", "-1.00"):
            with self.subTest(amount=amount):
                value = snapshot()
                value["purchase"]["requested_amount"] = amount
                self.assert_no_decision(self.post(value), 400, "invalid_input")

    def test_invalid_date_and_version_are_400(self):
        for change in ("date", "version"):
            value = snapshot()
            if change == "date":
                value["purchase"]["request_date"] = "19-10-2026"
            else:
                value["schema_version"] = "2.0"
            self.assert_no_decision(self.post(value), 400, "invalid_input")

    def test_unsupported_capability_is_422(self):
        value = snapshot()
        value["capability"] = "installments"
        self.assert_no_decision(self.post(value), 422, "unsupported_capability")

    def test_missing_netting_acknowledgement_is_a_completed_decision(self):
        value = snapshot(balance="100.00", reserve="50.00", amount="100.00",
                         events=[event("salary", "200.00", direction="credit"), event("bill", "150.00")])
        response = self.post(value)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["decision"]["affordability_status"], "not_affordable")
        self.assertIn("same_day_debits_before_credits", response.json["warnings"])

    def test_explicit_netting_is_disclosed(self):
        value = snapshot()
        value["coverage"]["same_day_cash_flow_ordering"] = "daily_netting_confirmed"
        self.assertIn("same_day_flows_netted_as_confirmed", self.post(value).json["warnings"])

    def test_malformed_json_utf8_and_deep_nesting_are_rejected(self):
        for data in (b"", b"{", b'{"x":}', b"{}{}", b"\xff"):
            response = self.client.post(ENDPOINT, data=data, content_type="application/json", headers=HEADERS)
            self.assert_no_decision(response, 400, "invalid_json")

    def test_deeply_nested_wrong_contract_is_rejected_without_internal_error(self):
        response = self.client.post(ENDPOINT, data=b"[" * 1500 + b"]" * 1500,
                                    content_type="application/json", headers=HEADERS)
        self.assert_no_decision(response, 400)

    def test_duplicate_keys_at_any_depth_are_rejected(self):
        for data in ('{"events":[],"events":[]}', '{"profile":{"balance":"1","balance":"2"}}'):
            response = self.client.post(ENDPOINT, data=data, content_type="application/json", headers=HEADERS)
            self.assert_no_decision(response, 400, "invalid_json")

    def test_nonfinite_json_constants_are_rejected(self):
        for constant in ("NaN", "Infinity", "-Infinity"):
            response = self.client.post(ENDPOINT, data='{"value":' + constant + '}',
                                        content_type="application/json", headers=HEADERS)
            self.assert_no_decision(response, 400, "invalid_json")

    def test_wrong_content_type_and_charset_are_415(self):
        for media in ("text/plain", "application/json; charset=latin1"):
            self.assert_no_decision(self.client.post(ENDPOINT, data="{}", content_type=media,
                                                     headers=HEADERS), 415, "unsupported_media_type")

    def test_nonobject_json_is_invalid_input(self):
        for value in ([], "text", False, 42):
            self.assert_no_decision(self.post(value), 400, "invalid_input")
        response = self.client.post(ENDPOINT, data="null", content_type="application/json", headers=HEADERS)
        self.assert_no_decision(response, 400, "invalid_input")

    def test_absent_wrong_and_nonascii_credentials_are_401(self):
        for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": "Basic ignored"},
                        {"Authorization": "Bearer \u00e9"}):
            response = self.client.post(ENDPOINT, json=snapshot(), headers=headers)
            self.assert_no_decision(response, 401, "service_unauthorized")
            self.assertEqual(response.headers["WWW-Authenticate"], "Bearer")

    def test_credentials_in_url_or_body_do_not_authenticate(self):
        self.assert_no_decision(self.client.post(ENDPOINT + "?token=synthetic", json=snapshot()), 401)

    def test_missing_or_weak_server_secret_fails_closed_and_health_is_down(self):
        for token in ("", "short", "\u00e9" * 40, "contains spaces " * 4):
            with patch.dict(os.environ, {"ENGINE_SERVICE_TOKEN": token}):
                client = create_app(evaluator=InlineEvaluator()).test_client()
            self.assertEqual(client.get("/health").status_code, 503)
            self.assert_no_decision(client.post(ENDPOINT, json=snapshot(), headers=HEADERS),
                                    503, "engine_unconfigured")

    def test_body_limit_and_event_limit_are_413(self):
        response = self.client.post(ENDPOINT, data=b" " * (MAX_BYTES + 1),
                                    content_type="application/json", headers=HEADERS)
        self.assert_no_decision(response, 413, "request_too_large")
        self.assert_no_decision(self.post(snapshot(events=[event()] * 1001)), 413, "event_limit_exceeded")

    def test_exact_event_limit_is_accepted(self):
        value = snapshot(events=[event(str(i), "0.01") for i in range(1000)])
        self.assertEqual(self.post(value).status_code, 200)

    def test_capacity_is_503_without_evaluation_queue(self):
        runner = IsolatedEvaluator(capacity=1)
        runner._slots.acquire()
        try:
            client = create_app(evaluator=runner).test_client()
            response = client.post(ENDPOINT, json=snapshot(), headers=HEADERS)
            self.assert_no_decision(response, 503, "engine_busy")
            self.assertEqual(response.headers["Retry-After"], "1")
        finally:
            runner._slots.release()

    def test_timeout_maps_to_504(self):
        runner = InlineEvaluator()
        with patch.object(runner, "evaluate", side_effect=EvaluationTimeout()):
            client = create_app(evaluator=runner).test_client()
            self.assert_no_decision(client.post(ENDPOINT, json=snapshot(), headers=HEADERS),
                                    504, "engine_timeout")

    def test_internal_errors_are_sanitized(self):
        with patch("structured_adapter.calculate_decision", side_effect=RuntimeError("SENSITIVE-SENTINEL")):
            response = self.post()
        self.assert_no_decision(response, 500, "engine_internal_error")
        self.assertNotIn("SENSITIVE-SENTINEL", response.text)
        self.assertNotIn(TEST_SECRET, response.text)
        self.assertNotIn("Traceback", response.text)

    def test_responses_are_not_cacheable_and_expose_no_cors(self):
        response = self.post()
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertNotIn("Access-Control-Allow-Origin", response.headers)

    def test_missing_route_and_wrong_method_are_json_errors(self):
        self.assert_no_decision(self.client.get("/not-a-route"), 404)
        self.assert_no_decision(self.client.get(ENDPOINT), 405)


class SpawnedWorkerTests(unittest.TestCase):
    def test_same_subject_has_only_one_active_evaluation(self):
        runner = IsolatedEvaluator(timeout=0.8, worker=slow_worker)
        with ThreadPoolExecutor(max_workers=1) as executor:
            work = executor.submit(runner.evaluate, snapshot())
            deadline = time.monotonic() + 0.5
            while time.monotonic() < deadline:
                with runner._subject_lock:
                    admitted = snapshot()["subject_ref"] in runner._subjects
                if admitted:
                    break
                time.sleep(0.01)
            self.assertTrue(admitted)
            with self.assertRaises(CapacityExhausted):
                runner.evaluate(snapshot())
            with self.assertRaises(EvaluationTimeout):
                work.result(timeout=2)
        self.assertFalse(runner._subjects)

    def test_real_spawn_matches_adapter_and_leaves_no_child_process(self):
        before = {p.pid for p in multiprocessing.active_children()}
        value = snapshot()
        self.assertEqual(IsolatedEvaluator().evaluate(value), evaluate_snapshot(value))
        self.assertEqual({p.pid for p in multiprocessing.active_children()}, before)

    def test_real_timeout_terminates_and_reaps_worker_and_recovers_capacity(self):
        runner = IsolatedEvaluator(capacity=1, timeout=0.15, worker=slow_worker)
        before = {p.pid for p in multiprocessing.active_children()}
        started = time.monotonic()
        with self.assertRaises(EvaluationTimeout):
            runner.evaluate(snapshot())
        self.assertLess(time.monotonic() - started, 1.5)
        self.assertEqual({p.pid for p in multiprocessing.active_children()}, before)
        self.assertTrue(runner._slots.acquire(blocking=False))
        runner._slots.release()

    def test_worker_failure_is_a_service_error(self):
        from engine_service import ServiceFailure
        with self.assertRaises(ServiceFailure):
            IsolatedEvaluator(worker=failing_worker).evaluate(snapshot())

    def test_concurrent_http_requests_are_independent(self):
        with patch.dict(os.environ, {"ENGINE_SERVICE_TOKEN": TEST_SECRET}):
            app = create_app()
        def request_one(index):
            value = snapshot(balance="50000.00" if index == 0 else "0.00")
            value["subject_ref"] = f"subject-{index}"
            with app.test_client() as client:
                response = client.post(ENDPOINT, json=value, headers=HEADERS)
                return response.status_code, response.json
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(request_one, [0, 1]))
        self.assertEqual([r[0] for r in results], [200, 200])
        self.assertEqual([r[1]["decision"]["affordability_status"] for r in results],
                         ["affordable_now", "not_affordable"])


class LauncherTests(unittest.TestCase):
    def test_launcher_fails_closed_without_credentials(self):
        environment = dict(os.environ)
        environment.pop("ENGINE_SERVICE_TOKEN", None)
        result = subprocess.run([sys.executable, str(CODE / "engine_service.py")],
                                env=environment, capture_output=True, timeout=5)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"Set ENGINE_SERVICE_TOKEN", result.stderr)

    def test_real_loopback_http_health_authentication_and_evaluation(self):
        # Reserve an unused loopback port briefly; never stop an existing listener.
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        environment = dict(os.environ, ENGINE_SERVICE_TOKEN=TEST_SECRET, ENGINE_PORT=str(port))
        process = subprocess.Popen([sys.executable, str(CODE / "engine_service.py")], env=environment,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        base = f"http://127.0.0.1:{port}"
        try:
            deadline = time.monotonic() + 5
            while True:
                if process.poll() is not None:
                    self.fail("The local service exited before readiness.")
                try:
                    with urlopen(base + "/health", timeout=0.2) as response:
                        self.assertEqual(response.status, 200)
                        self.assertEqual(json.load(response), {"status": "UP"})
                    break
                except (URLError, TimeoutError):
                    if time.monotonic() > deadline:
                        self.fail("The local service did not become ready within five seconds.")
                    time.sleep(0.05)
            body = json.dumps(snapshot()).encode("utf-8")
            request = Request(base + ENDPOINT, data=body, headers={"Content-Type": "application/json"})
            with self.assertRaises(HTTPError) as error:
                urlopen(request, timeout=3)
            self.assertEqual(error.exception.code, 401)
            error.exception.close()
            request.add_header("Authorization", HEADERS["Authorization"])
            with urlopen(request, timeout=3) as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(json.load(response), evaluate_snapshot(snapshot()))
            malformed = Request(base + ENDPOINT, data=b'{"x":1,"x":2}',
                                headers={**HEADERS, "Content-Type": "application/json"})
            with self.assertRaises(HTTPError) as error:
                urlopen(malformed, timeout=3)
            self.assertEqual(error.exception.code, 400)
            error.exception.close()
        finally:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)


if __name__ == "__main__":
    unittest.main()
