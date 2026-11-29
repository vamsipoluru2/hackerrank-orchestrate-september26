"""Real HTTP integration, isolated PostgreSQL, environment-only random service secret.

Reuses the existing financial-facts database guard/runner. Never connects test
accounts to the development database. All services created here are cleaned up.
"""
from pathlib import Path
import importlib.util
import os
import secrets
import socket
import subprocess
import time
import urllib.request


def main():
    script = Path(__file__).resolve()
    root = script.parents[3]
    python = root / ".venv-engine" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.is_file():
        raise RuntimeError("Install the pinned private service environment as described in code/docs/ENGINE_SERVICE.md.")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    env = dict(os.environ, ENGINE_SERVICE_TOKEN=secrets.token_urlsafe(32), ENGINE_PORT=str(port))
    service = subprocess.Popen([str(python), str(root / "code/engine_service.py")], cwd=root,
                               env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        origin = "http://127.0.0.1:" + str(port)
        deadline = time.monotonic() + 20
        while True:
            if service.poll() is not None:
                raise RuntimeError("Private Python service exited during startup.")
            try:
                with urllib.request.urlopen(origin + "/health", timeout=1) as response:
                    if response.status == 200:
                        break
            except OSError:
                if time.monotonic() > deadline:
                    raise RuntimeError("Private Python service did not become ready.")
                time.sleep(0.2)
        print("Private Python health: HTTP 200 on loopback; service secret remains environment-only.", flush=True)
        spec = importlib.util.spec_from_file_location("isolated_facts", script.with_name("verify-financial-facts.py"))
        runner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(runner)
        # The reused runner passes only a generated isolated test datasource to Maven.
        os.environ.update(ENGINE_SERVICE_TOKEN=env["ENGINE_SERVICE_TOKEN"], ENGINE_E2E_BASE_URL=origin, RUN_ENGINE_E2E="true")
        return runner.main("FinancialFactsMigrationTest,FinancialFactsPostgresTest,EngineDecisionPostgresTest,EngineDecisionHttpTest")
    finally:
        if os.name == "nt" and service.poll() is None:
            subprocess.run(["taskkill.exe", "/PID", str(service.pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
        elif service.poll() is None:
            service.terminate()
        try:
            service.wait(timeout=5)
        except subprocess.TimeoutExpired:
            service.kill()
            service.wait(timeout=5)
        print("Temporary private Python service stopped.", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
