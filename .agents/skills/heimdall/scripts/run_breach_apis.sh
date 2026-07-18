#!/usr/bin/env bash
# Free no-account breach APIs → raw/breach_apis/
set -u
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
QUERY="${1:-}"
TTYPE="${2:-}"
OUT_DIR="${3:-}"
if [[ -z "$QUERY" || -z "$TTYPE" || -z "$OUT_DIR" ]]; then
  echo "Usage: run_breach_apis.sh <query> <type> <out_dir>" >&2
  exit 1
fi
# Clearweb only — never via Tor
unset ALL_PROXY HTTP_PROXY HTTPS_PROXY http_proxy https_proxy all_proxy || true
mkdir -p "$OUT_DIR"
PY="$(command -v python3)"
set +e
"$PY" "$SCRIPT_DIR/run_breach_apis.py" "$QUERY" "$TTYPE" "$OUT_DIR" \
  >>"$OUT_DIR/_stdout.log" 2>&1
ec=$?
set -e
echo "$ec" >"$OUT_DIR/_exit_code"
# breach_apis.py already soft-fails per-source; only hard-fail on crash / bad args
if [[ $ec -eq 0 ]]; then
  exit 0
fi
if [[ -s "$OUT_DIR/breach_apis.json" ]]; then
  echo "[breach_apis] WARN: exit=$ec but JSON present — treating as soft ok" >&2
  exit 0
fi
exit "$ec"
