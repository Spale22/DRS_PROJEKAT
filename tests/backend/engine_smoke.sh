#!/usr/bin/env bash
set -euo pipefail

# Run against a disposable Compose project and an already built Engine image.
compose_options=()
if (( $# )); then
    compose_options+=(--env-file "$1")
fi

compose() {
    docker compose "${compose_options[@]}" "$@"
}

start_engine() {
    compose up -d --wait --wait-timeout 120 "$@" engine
    engine_id=$(compose ps -q engine)
}

health_routes() {
    compose exec -T engine python - "$1" <<'PY'
import os
import sys
from http.client import HTTPConnection

connection = HTTPConnection("127.0.0.1", int(os.environ["ENGINE_PORT"]), timeout=8)
try:
    for route, expected in (("live", 200), ("ready", int(sys.argv[1]))):
        connection.request("GET", f"/health/{route}")
        response = connection.getresponse()
        response.read()
        if response.status != expected:
            raise SystemExit(f"/health/{route}: expected {expected}, got {response.status}")
finally:
    connection.close()
PY
}

expect_exit() {
    local actual logs
    actual=$(timeout 25s docker wait "$engine_id")
    if [[ "$actual" != "$1" ]]; then
        echo "Expected Engine exit code $1, got $actual." >&2
        return 1
    fi
    logs=$(docker logs "$engine_id" 2>&1)
    if [[ "$logs" == *"exceeded shutdown deadline"* ]]; then
        echo "Engine required SIGKILL to clean up a process group." >&2
        return 1
    fi
}

fail_process() {
    local name=$1 pid
    pid=$(docker logs "$engine_id" 2>&1 |
        sed -n "s/^Started $name (PID \([0-9][0-9]*\))\.$/\1/p" | tail -n 1)
    test -n "$pid"
    compose exec -T engine sh -c 'kill -KILL "$1"' sh "$pid" </dev/null
    expect_exit 1
    docker logs "$engine_id" 2>&1 | grep -F "$name exited unexpectedly"
}

start_engine
for _ in 1 2 3 4; do
    health_routes 200
    compose exec -T engine python -m backend.bootstrap.engine_health
    sleep 2
done

compose stop db
health_routes 503
if compose exec -T engine python -m backend.bootstrap.engine_health; then
    echo "Engine probe passed with MySQL stopped." >&2
    exit 1
fi
compose up -d --wait --wait-timeout 120 db
start_engine

compose stop engine
expect_exit 0

start_engine --no-deps --force-recreate
docker kill --signal=INT "$engine_id"
expect_exit 0

start_engine --no-deps --force-recreate
fail_process "RQ dispatcher"

start_engine --no-deps --force-recreate
fail_process "Gunicorn"
