#!/usr/bin/env bash
# 0ics: cache-al-limite-0ics.sh <spento|acceso> — the persistent cache at a full quota, measured on the real engine (the
# measurement of 7/12 made repeatable), with SPLASH_0ICS_CACHE_BY_USE off (spento) or on (acceso).
# It starts this tree's ./splash with the service settings on port 8197, a new cache of 3G on MacII, sends A (132
# thousand tokens), B (56 thousand, the same system) and C (180 thousand) — ci/conversazioni-0ics.py —, stops the server
# with SIGTERM to the PID listening on the port, starts it again, sends C again and prints
# `C dopo il riavvio: <seconds> s, letti dalla cache <tokens>`. Exit 0 when C came back from the disk with the rule on
# (>= 170,000 tokens read from the cache) or was read again with it off (< 10,000); 1 otherwise; 2 when it cannot start.
# Run from the tree by `server/costruzione/esegui splash-mac cache-al-limite <spento|acceso>` (PROVE is its folder).
set -euo pipefail
case "${1:-}" in
  spento) rule=0 ;;
  acceso) rule=1 ;;
  *) echo "usage: cache-al-limite-0ics.sh <spento|acceso>" >&2; exit 2 ;;
esac
port=8197
model=local/qwen4-35b-a3b-oq8
weights=$HOME/local-ai/models.noindex/mlx   # i pesi in servizio (collegamenti a MacII/modelli/qwen4, dall'8/12)
external=/Volumes/MacII/local-ai.noindex/prove-splash
cache=$external/cache-al-limite-$1
key=$HOME/local-ai/config/omlx-api-key
work=${PROVE:?"PROVE is the component's folder: run through server/costruzione/esegui"}

fail() { echo "cache-al-limite-0ics: $1" >&2; exit 2; }
[ -x ./splash ] && [ -d .venv ] || fail "no ./splash or .venv in $(pwd): run the cancello first"
[ -d "$external" ] || fail "$external is missing: MacII is not mounted"
[ -r "$key" ] || fail "no key in $key"
# The PID listening on the port, or nothing (lsof exits 1 when nobody listens).
listening() { { lsof -nP -iTCP:"$port" -sTCP:LISTEN -t 2>/dev/null || true; } | head -1; }
[ -z "$(listening)" ] || fail "port $port is taken"
# llama-swap's key goes to curl through its configuration on stdin, never on a command line.
running=$(printf 'header = "Authorization: Bearer %s"\n' "$(cat "$key")" |
  curl -s -m 5 -K - http://127.0.0.1:8000/running) || fail "llama-swap on 8000 did not answer"
[ "$(tr -d ' \n' <<<"$running")" = '{"running":[]}' ] || fail "llama-swap on 8000 has a model loaded: $running"
if [ -d "$cache" ] && [ -n "$(ls -A "$cache")" ]; then fail "$cache is not empty"; fi
mkdir -p "$cache" "$external/tmp" "$work/data" "$work/hf" "$work/logs"

# Stops the server: SIGTERM to the PID listening on the port, and to the one this script started if it is still there
# (a server that has not opened the port yet); never by name.
server=
stop() {
  local pid
  for pid in $(listening) $server; do
    kill -0 "$pid" 2>/dev/null || continue
    kill -TERM "$pid"
    while kill -0 "$pid" 2>/dev/null; do sleep 0.2; done
  done
  server=
}
trap stop EXIT

start() {
  local log=$work/logs/cache-al-limite-$1-$2.log
  # Emptied here, before the server starts: the wait below must not read an earlier run's Ready.
  : > "$log"
  SPLASH_API_KEY=$(cat "$key") SPLASH_0ICS_CACHE_BY_USE=$rule SPLASH_DATA_DIR=$work/data HF_HOME=$work/hf \
    HF_HUB_OFFLINE=1 TMPDIR=$external/tmp/ \
    ./splash serve --offline --model "$model" --model-dir "$weights/Qwen4-35B-A3B-oQ8-mtp" \
      --draft-model "$weights/Qwen4-35B-A3B-Dflash2" --host 127.0.0.1 --port "$port" --no-webui \
      --max-concurrent-requests 4 --max-context 1M --max-memory 180G --ple-memory off --idle-release off \
      --activations auto --verify-rows all --sampling-default presence_penalty=0 \
      --persistent-cache --cache-dir "$cache" --max-cache-disk 3G >> "$log" 2>&1 &
  server=$!
  until grep -q "Ready ·" "$log"; do
    kill -0 "$server" 2>/dev/null || { tail -20 "$log" >&2; fail "the server stopped before Ready ($log)"; }
    sleep 0.5
  done
  grep "Persistent cache" "$log" || true
}

start "$1" 1
.venv/bin/python ci/conversazioni-0ics.py "$port" "$model" "$cache" A B C
stop
start "$1" 2
again=$(.venv/bin/python ci/conversazioni-0ics.py "$port" "$model" "$cache" C)
stop
echo "$again"
seconds=$(sed -n 's/^C: \([0-9.]*\) s,.*/\1/p' <<<"$again")
read=$(sed -n 's/.*read from the cache \([0-9]*\),.*/\1/p' <<<"$again")
echo "C dopo il riavvio: $seconds s, letti dalla cache $read"
if [ "$rule" = 1 ]; then [ "$read" -ge 170000 ]; else [ "$read" -lt 10000 ]; fi
