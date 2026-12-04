"""Cross-platform enterprise Compose smoke check with no model or search calls."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request

COMPOSE = ["docker", "compose"]
WEB_BASE_URL = os.environ.get("SMOKE_BASE_URL", "http://127.0.0.1:8080").rstrip("/")
KEYCLOAK_BASE_URL = os.environ.get("SMOKE_KEYCLOAK_BASE_URL", "http://127.0.0.1:8180").rstrip("/")
GRAFANA_BASE_URL = os.environ.get("SMOKE_GRAFANA_BASE_URL", "http://127.0.0.1:3000").rstrip("/")


def run(*arguments: str, capture: bool = False) -> str:
    process = subprocess.run([*COMPOSE, *arguments], check=False, text=True, capture_output=capture)
    if process.returncode:
        raise RuntimeError((process.stderr or "").strip() or (process.stdout or "").strip() or "Docker Compose command failed")
    return process.stdout


def read_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=5) as response:
        return json.loads(response.read().decode("utf-8"))


def wait_for(label: str, action, attempts: int = 30) -> None:
    error = None
    for _ in range(attempts):
        try:
            action()
            return
        except Exception as exc:
            error = exc
            time.sleep(2)
    raise RuntimeError(f"Timed out waiting for {label}: {error}")


def container_get(url: str) -> None:
    run("exec", "-T", "agent", "python", "-c", (
        "import urllib.request; "
        f"assert urllib.request.urlopen('{url}', timeout=5).status == 200"
    ), capture=True)


def telemetry_backends_ready() -> None:
    container_get("http://tempo:3200/ready")
    container_get("http://loki:3100/ready")


def emit_telemetry_probe() -> None:
    """Emit one sanitized record so the smoke test exercises the live log pipeline."""
    command = (
        "from backend.core.config import Settings; "
        "from backend.core.observability import configure_task_logger,configure_telemetry,tracer; "
        "from opentelemetry import _logs,trace; "
        "settings=Settings(); "
        "configure_telemetry(None,settings.otel_exporter_otlp_endpoint); "
        "span=tracer().start_span('observability-smoke'); "
        "span.end(); "
        "configure_task_logger(settings.task_log_level).info('observability smoke probe'); "
        "assert trace.get_tracer_provider().force_flush(5000); "
        "assert _logs.get_logger_provider().force_flush(5000)"
    )
    run("exec", "-T", "agent", "python", "-c", command, capture=True)

def telemetry_records_ready() -> None:
    command = (
        "import json,urllib.parse,urllib.request; "
        "logs=json.load(urllib.request.urlopen('http://loki:3100/loki/api/v1/query_range?'+urllib.parse.urlencode({'query':'{service_name=\"deepresearch-api\"}','limit':'1'}),timeout=5)); "
        "assert logs['data']['result']; "
        "traces=json.load(urllib.request.urlopen('http://tempo:3200/api/search?'+urllib.parse.urlencode({'tags':'service.name=deepresearch-api','limit':'1'}),timeout=5)); "
        "assert traces.get('traces')"
    )
    run("exec", "-T", "agent", "python", "-c", command, capture=True)

def targets_ready() -> None:
    payload = read_json(f"{GRAFANA_BASE_URL}/api/health")
    if payload.get("database") != "ok":
        raise RuntimeError("Grafana database is not ready")
    command = (
        "import json,urllib.request; "
        "data=json.load(urllib.request.urlopen('http://prometheus:9090/api/v1/targets',timeout=5)); "
        "targets=data['data']['activeTargets']; "
        "assert {x['labels'].get('job') for x in targets if x['health']=='up'} "
        ">= {'deepresearch-business','deepresearch-api','deepresearch-worker','deepresearch-document-worker'}"
    )
    run("exec", "-T", "agent", "python", "-c", command, capture=True)


def verify_migration() -> None:
    expected = run("exec", "-T", "agent", "python", "-c", (
        "from alembic.config import Config; from alembic.script import ScriptDirectory; "
        "print('\\n'.join(ScriptDirectory.from_config(Config('alembic.ini')).get_heads()))"
    ), capture=True).split()
    actual = run("exec", "-T", "postgres", "psql", "-U", "deepresearch", "-d", "deepresearch", "-tAc",
                 "SELECT version_num FROM alembic_version", capture=True).split()
    if not expected or set(actual) != set(expected):
        raise RuntimeError(f"Unexpected Alembic version: {actual}; expected migration heads: {expected}")


def alert_relay_ready() -> None:
    # Authenticate the boundary without sending a real webhook notification.
    command = """import json,urllib.request,urllib.error
payload=json.load(urllib.request.urlopen('http://alert-relay:8002/livez',timeout=5))
assert payload.get('status')=='alive' and isinstance(payload.get('notifications_enabled'),bool)
request=urllib.request.Request('http://alert-relay:8002/internal/alerts',data=b'{}',headers={'Content-Type':'application/json'})
try:
    urllib.request.urlopen(request,timeout=5)
except urllib.error.HTTPError as error:
    assert error.code==401
else:
    raise AssertionError('Unauthenticated alert relay accepted a notification')
"""
    run("exec", "-T", "agent", "python", "-c", command, capture=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", action="store_true", help="Build and start the default enterprise Compose environment first")
    args = parser.parse_args()
    if args.start:
        run("up", "-d", "--build", "--force-recreate", "--wait", "--wait-timeout", "300")
    wait_for("web", lambda: read_json(f"{WEB_BASE_URL}/healthz"))
    wait_for("Keycloak OIDC", lambda: read_json(
        f"{KEYCLOAK_BASE_URL}/realms/deepresearch/.well-known/openid-configuration"))
    wait_for("Grafana and Prometheus targets", targets_ready)
    wait_for("Tempo and Loki", telemetry_backends_ready)
    read_json(f"{WEB_BASE_URL}/api/auth/config")
    emit_telemetry_probe()
    wait_for("stored application telemetry", telemetry_records_ready)
    verify_migration()
    output = run("exec", "-T", "redis", "redis-cli", "ping", capture=True).strip()
    if output != "PONG":
        raise RuntimeError("Redis did not return PONG")
    wait_for("Java business readiness", lambda: container_get("http://backend:8080/readyz"))
    wait_for("Python agent readiness", lambda: container_get("http://agent:8000/readyz"))
    wait_for("worker metrics", lambda: container_get("http://worker:8001/metrics"))
    wait_for("document worker metrics", lambda: container_get("http://document-worker:8001/metrics"))
    wait_for("independent alert relay health and authentication", alert_relay_ready)
    run("exec", "-T", "agent", "python", "-c", "import socket; socket.create_connection(('otel-collector',4317),timeout=5).close()")
    print("Enterprise smoke passed: web, Java business API, Python Agent, OIDC, migration heads, Redis, both workers, independent alert relay health/authentication, Prometheus, Grafana, Tempo, Loki, and OTel.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"Enterprise smoke failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
