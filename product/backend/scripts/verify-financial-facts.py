"""Run Task 14 PostgreSQL tests in a disposable container, never the development DB.

Run with Python from any directory. Requires Docker Desktop and Java 21/Maven Wrapper.
No testcontainers dependency, development-volume access, database reset or secrets on CLI.
"""
from pathlib import Path
import argparse
import os
import re
import secrets
import subprocess
import sys
import time
import uuid


def main(test_classes="FinancialFactsMigrationTest,FinancialFactsPostgresTest", *, browser_auth=False):
    backend = Path(__file__).resolve().parents[1]
    suffix = uuid.uuid4().hex[:12]
    name = "buyorwait-facts-test-" + suffix
    database = "buyorwait_snapshot_test_" + suffix
    environment = dict(os.environ, POSTGRES_PASSWORD=secrets.token_urlsafe(32))
    created = False
    try:
        launch = subprocess.run(["docker", "run", "--detach", "--rm", "--name", name,
                "--publish", "127.0.0.1::5432", "--tmpfs", "/var/lib/postgresql/data",
                "--env", "POSTGRES_PASSWORD", "--env", "POSTGRES_USER=facts_test",
                "--env", "POSTGRES_DB=" + database, "postgres:16-alpine"],
                env=environment, capture_output=True, text=True, timeout=120)
        if launch.returncode:
            print("Could not start isolated PostgreSQL; check Docker Desktop engine/access.", file=sys.stderr)
            return 1
        created = True
        port = subprocess.check_output(["docker", "port", name, "5432/tcp"], text=True).strip()
        if not re.fullmatch(r"127\.0\.0\.1:[0-9]+", port):
            raise RuntimeError("Unexpected test database binding; refusing to run tests.")
        deadline = time.monotonic() + 60
        while subprocess.run(["docker", "exec", name, "pg_isready", "-h", "127.0.0.1", "-U", "facts_test", "-d", database],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
            if time.monotonic() > deadline:
                raise RuntimeError("Isolated PostgreSQL readiness deadline exceeded.")
            time.sleep(0.25)
        environment.update(RUN_FINANCIAL_POSTGRES_TESTS="true", ENGINE_ENABLED="false",
                FINANCIAL_TEST_DATABASE_URL="jdbc:postgresql://" + port + "/" + database,
                FINANCIAL_TEST_DATABASE_USER="facts_test",
                FINANCIAL_TEST_DATABASE_PASSWORD=environment.pop("POSTGRES_PASSWORD"))
        environment.pop("RUN_POSTGRES_TESTS", None)
        environment.pop("RUN_ENGINE_SMOKE", None)
        if browser_auth:
            environment["RUN_BROWSER_TOKEN_E2E"] = "true"
        print("Isolated PostgreSQL ready on " + port + "; credentials remain environment-only.", flush=True)
        arguments = [str(backend / ("mvnw.cmd" if os.name == "nt" else "mvnw")), "--batch-mode",
                     "-Dtest=" + test_classes, "test"]
        if os.name == "nt":
            arguments = ["cmd.exe", "/d", "/c"] + arguments
        result = subprocess.run(arguments, cwd=backend, env=environment, timeout=240)
        return result.returncode
    finally:
        if created:
            # Exact generated container name only; never Compose, volumes or development resources.
            stopped = subprocess.run(["docker", "stop", "--time", "5", name],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
            print("Isolated test container removed." if stopped.returncode == 0 else
                  "Test-container cleanup failed; stop only " + name + " manually.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser-auth", action="store_true",
                        help="Run the Java browser sign-in and session tests against isolated PostgreSQL.")
    if parser.parse_args().browser_auth:
        raise SystemExit(main("BrowserTokenPostgresTest", browser_auth=True))
    raise SystemExit(main())
