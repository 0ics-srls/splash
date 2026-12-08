#!/usr/bin/env bash
# 0ics: tante-immagini-0ics.sh <n>... — many images in one request on the real engine, with SPLASH_0ICS_NO_IMAGE_LIMITS=1.
# It starts this tree's ./splash with the service settings on port 8197 (the official Qwen4-35B-A3B oQ8, a new cache
# and TMPDIR on MacII), sends for each n a request of n images — ci/tante-immagini-0ics.py, which prints
# `<n> immagini: <seconds> s, ingresso <tokens>, memoria del motore <GB>` — and stops the server with SIGTERM to the PID
# listening on the port. Exit 0 when every answer names the last image's number; 1 otherwise; 2 when it cannot start.
# Run from the tree by `server/costruzione/esegui splash-mac tante-immagini <n>...` (PROVE is its folder).
set -euo pipefail
[ $# -gt 0 ] || { echo "usage: tante-immagini-0ics.sh <n>..." >&2; exit 2; }
for count in "$@"; do
  [[ $count =~ ^[1-9][0-9]*$ ]] || { echo "tante-immagini-0ics: $count is not a number of images" >&2; exit 2; }
done
port=8197
model=local/qwen4-35b-a3b-oq8
weights=$HOME/local-ai/models.noindex/mlx   # i pesi in servizio (collegamenti a MacII/modelli/qwen4, dall'8/12)
external=/Volumes/MacII/local-ai.noindex/prove-splash
# A new cache folder per run: a run again needs no folder removed by hand.
cache=$external/tante-immagini/$(date +%Y%m%d-%H%M%S)
key=$HOME/local-ai/config/omlx-api-key
work=${PROVE:?"PROVE is the component's folder: run through server/costruzione/esegui"}

fail() { echo "tante-immagini-0ics: $1" >&2; exit 2; }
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
# A cache from an earlier run would answer its images from the disk: the run starts from an empty one.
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

log=$work/logs/tante-immagini.log
# Emptied here, before the server starts: the wait below must not read an earlier run's Ready.
: > "$log"
SPLASH_API_KEY=$(cat "$key") SPLASH_0ICS_NO_IMAGE_LIMITS=1 SPLASH_DATA_DIR=$work/data HF_HOME=$work/hf \
  HF_HUB_OFFLINE=1 TMPDIR=$external/tmp/ \
  ./splash serve --offline --model "$model" --model-dir "$weights/Qwen4-35B-A3B-oQ8-mtp" \
    --draft-model "$weights/Qwen4-35B-A3B-Dflash2" --host 127.0.0.1 --port "$port" --no-webui \
    --max-concurrent-requests 4 --max-context 1M --max-memory 180G --ple-memory off --idle-release off \
    --activations auto --verify-rows all --sampling-default presence_penalty=0 --max-request-size 4G \
    --persistent-cache --cache-dir "$cache" >> "$log" 2>&1 &
server=$!
until grep -q "Ready ·" "$log"; do
  kill -0 "$server" 2>/dev/null || { tail -20 "$log" >&2; fail "the server stopped before Ready ($log)"; }
  sleep 0.5
done
# The engine is the serving process's child; its memory is what the measurement reads.
listener=$(listening)
engine=$(pgrep -P "$listener" | head -1) || fail "no engine under the server $listener"
status=0
.venv/bin/python ci/tante-immagini-0ics.py "$port" "$model" "$engine" "$@" || status=$?
stop
exit "$status"
