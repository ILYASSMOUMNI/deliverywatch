#!/bin/sh
set -eu
prefect server start --host 0.0.0.0 &
server_pid=$!
runner_pid=""
stop() {
    kill "$server_pid" 2>/dev/null || true
    if [ -n "$runner_pid" ]; then kill "$runner_pid" 2>/dev/null || true; fi
}
trap stop EXIT
trap 'exit 143' TERM INT
for attempt in $(seq 1 90); do
    if python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:4200/api/health', timeout=2)" 2>/dev/null; then
        python -m deliverywatch.flows &
        runner_pid=$!
        wait "$runner_pid"
        exit $?
    fi
    kill -0 "$server_pid"
    sleep 2
done
exit 1
