#!/usr/bin/env bash
# OnionSearch over Tor → raw/onionsearch/
set -u
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
TARGET="${1:-}"
OUT_DIR="${2:-}"
TOR_SOCKS="${TOR_SOCKS:-127.0.0.1:9050}"
if [[ -z "$TARGET" || -z "$OUT_DIR" ]]; then
  echo "Usage: run_onionsearch.sh <query> <out_dir>" >&2
  exit 1
fi
BIN="$ROOT/OnionSearch/venv/bin/onionsearch"
PY="$ROOT/OnionSearch/venv/bin/python"
if [[ ! -x "$BIN" ]] && [[ ! -x "$PY" ]]; then
  echo "[onionsearch] SKIP: venv missing" >&2
  exit 2
fi
mkdir -p "$OUT_DIR"
OUT_FILE="$OUT_DIR/onionsearch.csv"
set +e
if [[ -x "$BIN" ]]; then
  "$BIN" "$TARGET" \
    --proxy "$TOR_SOCKS" \
    --output "$OUT_FILE" \
    --limit 2 \
    --mp_units 1 \
    --continuous_write True \
    >>"$OUT_DIR/_stdout.log" 2>&1
  ec=$?
else
  "$PY" -m onionsearch "$TARGET" \
    --proxy "$TOR_SOCKS" \
    --output "$OUT_FILE" \
    --limit 2 \
    --mp_units 1 \
    >>"$OUT_DIR/_stdout.log" 2>&1
  ec=$?
fi
set -e
echo "$ec" >"$OUT_DIR/_exit_code"
# Soft-fail: partial CSV still usable; missing deps already exited 2 above
if [[ $ec -eq 0 ]]; then
  exit 0
fi
if [[ -s "$OUT_FILE" ]]; then
  echo "[onionsearch] WARN: exit=$ec but CSV present — treating as soft ok" >&2
  exit 0
fi
# Network / Tor flake → skip rather than hard-fail the whole collect
echo "[onionsearch] soft-skip after exit=$ec (no output)" >&2
echo "soft_fail:$ec" >"$OUT_DIR/_skipped"
exit 2
