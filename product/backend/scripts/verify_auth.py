"""Local HTTP/PostgreSQL regression check. Requires the running backend and db.

Run from product/backend: python scripts/verify_auth.py
Creates two synthetic accounts; passwords, CSRF tokens and cookies stay in memory.
Uses Python's standard library and the existing Compose db service.
"""

import copy
from datetime import date
import http.cookiejar
import json
from pathlib import Path
import secrets
import subprocess
import urllib.error
import urllib.request
import uuid


ROOT = Path(__file__).resolve().parents[3]
BASE = "http://127.0.0.1:8080"
RUN = uuid.uuid4().hex[:12]
REPORT = {"run": RUN, "users": {}, "checks": []}


class Client:
    def __init__(self, jar=None):
        self.jar = jar if jar is not None else http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def request(self, method, path, body=None, token=None):
        headers = {}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if token is not None:
            headers["X-XSRF-TOKEN"] = token
        request = urllib.request.Request(
            BASE + path,
            data=None if body is None else json.dumps(body).encode(),
            headers=headers,
            method=method,
        )
        try:
            response = self.opener.open(request, timeout=15)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            raw = response.read()
            try:
                payload = json.loads(raw) if raw else None
            except ValueError:
                payload = None
            return response.code, payload

    def csrf(self, label):
        status, payload = self.request("GET", "/api/auth/csrf")
        check(label, status, 200)
        assert payload and payload.get("token"), "Missing CSRF token"
        return payload["token"]


def check(label, actual, expected):
    REPORT["checks"].append({"check": label, "expected": expected, "actual": actual})
    print(f"{label}: expected {expected}, actual {actual}", flush=True)
    assert actual == expected, label


def sql(query):
    result = subprocess.run(
        ["docker", "compose", "-f", str(ROOT / "product/compose.yaml"),
         "-f", str(ROOT / "product/compose.local.yaml"), "exec", "-T", "db",
         "psql", "-X", "-U", "buyorwait", "-d", "buyorwait", "-A", "-t",
         "-v", "ON_ERROR_STOP=1", "-c", query],
        capture_output=True, text=True, timeout=20,
    )
    if result.returncode:
        raise RuntimeError("Database verification command failed (output withheld)")
    return result.stdout.strip()


def session_count(email):
    # Emails below are generated internally, not supplied by external input.
    return int(sql("SELECT count(*) FROM spring_session s WHERE principal_name='" + email
                   + "' AND EXISTS (SELECT 1 FROM spring_session_attributes a "
                   "WHERE a.session_primary_id=s.primary_id "
                   "AND a.attribute_name='SPRING_SECURITY_CONTEXT');"))


def sign_in(client, name):
    email = f"auth-check-{name.lower()}-{RUN}@example.invalid"
    password = secrets.token_urlsafe(24)
    REPORT["users"][name] = {"email": email}
    token = client.csrf(name + " pre-registration CSRF")
    status, user = client.request("POST", "/api/auth/register", {
        "email": email, "password": password, "displayName": "Synthetic Auth " + name,
    }, token)
    check(name + " registration", status, 200)
    REPORT["users"][name]["id"] = user["id"]
    status, _ = client.request("POST", "/api/auth/login", {
        "email": email, "password": password,
    }, client.csrf(name + " pre-login CSRF"))
    check(name + " login", status, 200)
    status, identity = client.request("GET", "/api/auth/me")
    check(name + " identity", status, 200)
    assert identity["id"] == user["id"], "Unexpected authenticated identity"
    check(name + " persisted security-context session", session_count(email), 1)
    return client.csrf(name + " fresh post-login CSRF")


def main():
    a, b = Client(), Client()
    status, health = a.request("GET", "/actuator/health")
    check("Backend health", status, 200)
    assert health["status"] == "UP"
    token_a = sign_in(a, "A")
    status, _ = a.request("GET", "/api/profile")
    check("A authenticated profile", status, 200)
    profile = {"homeCurrency": "INR", "currentBalance": 1234, "minimumReserve": 100}
    status, _ = a.request("PUT", "/api/profile", profile)
    check("Authenticated profile update without CSRF", status, 403)
    status, _ = a.request("PUT", "/api/profile", profile, token_a)
    check("Authenticated profile update with CSRF", status, 200)
    status, saved = a.request("GET", "/api/profile")
    check("Updated profile read", status, 200)
    assert saved["currentBalance"] == 1234

    record = {"kind": "BILL", "label": "Synthetic isolation check " + RUN,
              "amount": 12.34, "dueDate": date.today().isoformat(),
              "status": "UPCOMING", "flexible": False, "protectedExpense": False}
    status, created = a.request("POST", "/api/records", record, token_a)
    check("A create financial record", status, 200)
    record_id = created["id"]
    REPORT["record_id"] = record_id
    status, records = a.request("GET", "/api/records")
    check("A list records", status, 200)
    assert any(r["id"] == record_id for r in records)

    token_b = sign_in(b, "B")
    status, records = b.request("GET", "/api/records")
    check("B list records", status, 200)
    assert not any(r["id"] == record_id for r in records), "Cross-user record disclosure"
    check("B own list empty", len(records), 0)
    # No GET-by-id or PUT/PATCH route exists. DELETE is the direct-id operation.
    status, _ = b.request("DELETE", f"/api/records/{record_id}", token=token_b)
    check("B cannot delete A record (valid B CSRF)", status, 404)
    status, records = a.request("GET", "/api/records")
    check("A record survives B delete attempt", status, 200)
    assert any(r["id"] == record_id for r in records)
    # Positive owner control distinguishes authorization from a broken DELETE route.
    status, _ = a.request("DELETE", f"/api/records/{record_id}", token=token_a)
    check("A can delete own record", status, 200)
    REPORT["record_deleted"] = True
    status, records = a.request("GET", "/api/records")
    check("A list after own deletion", status, 200)
    assert not any(r["id"] == record_id for r in records)

    former_cookies = http.cookiejar.CookieJar()
    for cookie in a.jar:
        former_cookies.set_cookie(copy.copy(cookie))
    old_session = Client(former_cookies)
    status, _ = a.request("POST", "/api/auth/logout", token=a.csrf("A logout CSRF"))
    check("A logout", status, 200)
    check("A persisted session removed", session_count(REPORT["users"]["A"]["email"]), 0)
    status, _ = old_session.request("GET", "/api/profile")
    check("A former session cookie denied", status, 403)
    status, identity = b.request("GET", "/api/auth/me")
    check("B session remains independent after A logout", status, 200)
    assert identity["id"] == REPORT["users"]["B"]["id"]
    # Remove B's test session too; synthetic accounts are intentionally left documented.
    status, _ = b.request("POST", "/api/auth/logout", token=b.csrf("B cleanup CSRF"))
    check("B cleanup logout", status, 200)
    check("B persisted session removed", session_count(REPORT["users"]["B"]["email"]), 0)


if __name__ == "__main__":
    try:
        main()
        REPORT["passed"] = True
    except Exception as error:
        REPORT["passed"] = False
        REPORT["error_type"] = type(error).__name__
        print("Verification stopped; sensitive response details withheld.", flush=True)
        raise SystemExit(1) from None
    finally:
        output = ROOT / "product/backend/target" / f"auth-verification-{RUN}.json"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(REPORT, indent=2) + "\n", encoding="utf-8")
        print("Sanitized report:", output, flush=True)
