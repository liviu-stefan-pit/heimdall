#!/usr/bin/env bash
# PhoneInfoga free scanners only → raw/phoneinfoga/
set -u
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
TARGET="${1:-}"
OUT_DIR="${2:-}"
if [[ -z "$TARGET" || -z "$OUT_DIR" ]]; then
  echo "Usage: run_phoneinfoga.sh <phone> <out_dir>" >&2
  exit 1
fi
BIN="$ROOT/phoneinfoga/phoneinfoga"
if [[ ! -x "$BIN" ]]; then
  echo "[phoneinfoga] SKIP: binary missing" >&2
  exit 2
fi
mkdir -p "$OUT_DIR"
unset ALL_PROXY HTTP_PROXY HTTPS_PROXY http_proxy https_proxy all_proxy || true
# Disable scanners that need API keys (numverify, googlecse); keep local/googlesearch/ovh
set +e
"$BIN" scan -n "$TARGET" \
  -D numverify -D googlecse \
  >>"$OUT_DIR/_stdout.log" 2>&1
ec=$?
set -e
echo "$ec" >"$OUT_DIR/_exit_code"
if [[ $ec -eq 0 ]]; then
  exit 0
fi
if [[ -s "$OUT_DIR/_stdout.log" ]]; then
  echo "[phoneinfoga] WARN: exit=$ec but log present — treating as soft ok" >&2
  exit 0
fi
echo "[phoneinfoga] soft-skip after exit=$ec" >&2
echo "soft_fail:$ec" >"$OUT_DIR/_skipped"
exit 2
