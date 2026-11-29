"""Private, loopback-only transport for structured_adapter.evaluate_snapshot.

No financial calculations, datasets, database clients or model providers here.
Each evaluation runs in a fresh, terminable process (including on Windows).
"""
from __future__ import annotations

import hmac
import json
import multiprocessing
import os
import threading
import time
from decimal import Decimal

from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException

from structured_adapter import MAX_BYTES, MAX_EVENTS, SCHEMA_VERSION, evaluate_snapshot

ENDPOINT = "/internal/engine/v1/decisions"
MAX_RESPONSE_BYTES = 512 * 1024
MAX_EVALUATIONS = 2
EVALUATION_SECONDS = 1.5
MAX_EVALUATION_SECONDS = 12


class CapacityExhausted(Exception):
    pass


class EvaluationTimeout(Exception):
    pass


class ServiceFailure(Exception):
    pass


def _evaluate_child(connection, snapshot):
    """Only fixed failure markers cross the worker boundary, never exception text."""
    try:
        result = evaluate_snapshot(snapshot, planner_mode=os.environ.get("PLANNER_MODE", "off"))
        payload = json.dumps(result, allow_nan=False, ensure_ascii=True).encode("utf-8")
        if len(payload) > MAX_RESPONSE_BYTES:
            raise ServiceFailure()
        connection.send_bytes(payload)
    except Exception:
        try:
            connection.send_bytes(b'{"_service_error":true}')
        except OSError:
            pass  # Parent disconnected/timed out; do not emit an exception chain.
    finally:
        connection.close()


class IsolatedEvaluator:
    def __init__(self, *, capacity=MAX_EVALUATIONS, timeout=EVALUATION_SECONDS,
                 worker=_evaluate_child):
        if not 1 <= capacity <= MAX_EVALUATIONS or not 0 < timeout <= MAX_EVALUATION_SECONDS:
            raise ValueError("Execution limits exceed permitted bounds.")
        self._slots = threading.BoundedSemaphore(capacity)
        self._timeout = timeout
        self._worker = worker
        self._context = multiprocessing.get_context("spawn")
        self._subjects = set()
        self._subject_lock = threading.Lock()

    def evaluate(self, snapshot):
        if not self._slots.acquire(blocking=False):
            raise CapacityExhausted()
        subject = snapshot.get("subject_ref") if isinstance(snapshot, dict) else None
        subject = subject if isinstance(subject, str) and 0 < len(subject) <= 128 else None
        if subject:
            with self._subject_lock:
                if subject in self._subjects:
                    self._slots.release()
                    raise CapacityExhausted()
                self._subjects.add(subject)
        receiving, sending = self._context.Pipe(duplex=False)
        process = self._context.Process(target=self._worker, args=(sending, snapshot), daemon=True)
        stopped = False
        try:
            deadline = time.monotonic() + self._timeout
            process.start()
            sending.close()
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not receiving.poll(remaining):
                raise EvaluationTimeout()
            payload = receiving.recv_bytes(MAX_RESPONSE_BYTES)
            if time.monotonic() > deadline:
                raise EvaluationTimeout()
            result = json.loads(payload)
            if not isinstance(result, dict) or result.get("outcome") not in {
                    "completed", "inputs_incomplete", "invalid_input", "unsupported_capability"}:
                raise ServiceFailure()
            return result
        except (CapacityExhausted, EvaluationTimeout, ServiceFailure):
            raise
        except Exception:
            raise ServiceFailure() from None
        finally:
            sending.close()
            receiving.close()
            if process.pid is not None:
                # Reap even successful workers; never release a slot while work remains.
                process.join(0.05)
                if process.is_alive():
                    process.terminate()
                    process.join(0.2)
                if process.is_alive():
                    process.kill()
                    process.join(0.2)
                stopped = not process.is_alive()
                if stopped:
                    process.close()
            else:
                stopped = True
            if stopped:
                if subject:
                    with self._subject_lock:
                        self._subjects.remove(subject)
                self._slots.release()
            # If the OS cannot reap a worker, retain its capacity slot (fail closed).


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(_):
    raise ValueError("Non-finite JSON number")


def _error(status, code, message):
    outcome = "invalid_input" if status in {400, 413, 415} else "service_error"
    return jsonify({"schema_version": SCHEMA_VERSION, "outcome": outcome,
                    "decision": None, "error": {"code": code, "message": message}}), status


def create_app(*, evaluator=None):
    app = Flask(__name__)
    app.config.update(MAX_CONTENT_LENGTH=MAX_BYTES, DEBUG=False, TESTING=False)
    # Read once at startup. Never accept service credentials from JSON or the URL.
    secret = os.environ.get("ENGINE_SERVICE_TOKEN", "")
    configured = len(secret) >= 32 and secret.isascii() and not any(c.isspace() for c in secret)
    runner = evaluator if evaluator is not None else IsolatedEvaluator()

    @app.after_request
    def private_response(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.errorhandler(HTTPException)
    def http_error(exc):
        messages = {400: ("invalid_json", "A valid JSON request is required."),
                    404: ("not_found", "Endpoint not found."),
                    405: ("method_not_allowed", "Method not allowed."),
                    413: ("request_too_large", "Request exceeds the service limit.")}
        code, message = messages.get(exc.code, ("http_error", "Request rejected."))
        return _error(exc.code or 500, code, message)

    @app.errorhandler(Exception)
    def unexpected_error(_):
        # Deliberately no exception/body/header logging: they may contain secrets.
        return _error(500, "engine_internal_error", "The engine could not evaluate this request.")

    @app.get("/health")
    def health():
        return jsonify({"status": "UP" if configured else "DOWN"}), 200 if configured else 503

    @app.post(ENDPOINT)
    def evaluate():
        if not configured:
            return _error(503, "engine_unconfigured", "Engine service authentication is not configured.")
        authorization = request.headers.get("Authorization", "")
        expected = "Bearer " + secret
        if not authorization.isascii() or not hmac.compare_digest(authorization, expected):
            response, status = _error(401, "service_unauthorized", "Service authentication is required.")
            response.headers["WWW-Authenticate"] = "Bearer"
            return response, status
        if request.mimetype != "application/json" or request.mimetype_params.get("charset", "utf-8").lower() != "utf-8":
            return _error(415, "unsupported_media_type", "Use application/json encoded as UTF-8.")
        try:
            # Werkzeug bounds both declared-length and terminated/chunked streams.
            raw = request.get_data(cache=False)
            value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object,
                               parse_constant=_reject_constant, parse_float=Decimal)
        except (UnicodeError, ValueError, RecursionError):
            return _error(400, "invalid_json", "JSON must be well formed with unique keys and finite numbers.")
        if not isinstance(value, dict):
            return _error(400, "invalid_input", "The snapshot must be a JSON object.")
        if isinstance(value, dict) and isinstance(value.get("events"), list) and len(value["events"]) > MAX_EVENTS:
            return _error(413, "event_limit_exceeded", "At most 1000 events are supported.")
        try:
            result = runner.evaluate(value)
        except CapacityExhausted:
            response, status = _error(503, "engine_busy", "Engine capacity is busy; try again later.")
            response.headers["Retry-After"] = "1"
            return response, status
        except EvaluationTimeout:
            return _error(504, "engine_timeout", "The engine evaluation deadline was exceeded.")
        except Exception:
            return _error(500, "engine_internal_error", "The engine could not evaluate this request.")
        status = {"completed": 200, "inputs_incomplete": 422, "invalid_input": 400,
                  "unsupported_capability": 422}[result["outcome"]]
        return jsonify(result), status

    return app


def main():
    from waitress import serve
    secret = os.environ.get("ENGINE_SERVICE_TOKEN", "")
    if len(secret) < 32 or not secret.isascii() or any(c.isspace() for c in secret):
        raise SystemExit("Set ENGINE_SERVICE_TOKEN to at least 32 non-whitespace ASCII characters.")
    try:
        port = int(os.environ.get("ENGINE_PORT", "8091"))
        if not 1024 <= port <= 65535:
            raise ValueError()
    except ValueError:
        raise SystemExit("ENGINE_PORT must be an integer between 1024 and 65535.") from None
    # The host is intentionally not configurable. No debug server, reloader or CORS.
    mode = os.environ.get("PLANNER_MODE", "off")
    if mode not in {"off", "offline", "live"}:
        raise SystemExit("PLANNER_MODE must be off, offline or live.")
    timeout = MAX_EVALUATION_SECONDS if mode == "live" else EVALUATION_SECONDS
    serve(create_app(evaluator=IsolatedEvaluator(timeout=timeout)), host="127.0.0.1", port=port,
          threads=4, connection_limit=16, backlog=16, channel_timeout=15, cleanup_interval=1,
          max_request_body_size=MAX_BYTES, max_request_header_size=16 * 1024,
          expose_tracebacks=False, clear_untrusted_proxy_headers=True,
          ident="BuyOrWaitEngine")


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
