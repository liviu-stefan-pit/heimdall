#!/usr/bin/env bash
# Ignorant (phone → Amazon/Instagram/Snapchat account existence) → raw/ignorant/
# Free, no key, does not alert the target. Clear-web only (never via Tor).
set -u
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
TARGET="${1:-}"
OUT_DIR="${2:-}"
if [[ -z "$TARGET" || -z "$OUT_DIR" ]]; then
  echo "Usage: run_ignorant.sh <phone> <out_dir>" >&2
  exit 1
fi
PY="$ROOT/ignorant/venv/bin/python"
RUN_SCRIPT="$SCRIPT_DIR/run_ignorant.py"
if [[ ! -x "$PY" ]]; then
  echo "[ignorant] SKIP: venv missing" >&2
  exit 2
fi
if [[ ! -f "$RUN_SCRIPT" ]]; then
  echo "[ignorant] SKIP: run_ignorant.py missing" >&2
  exit 2
fi
mkdir -p "$OUT_DIR"
# Clear-web only — do not route through Tor ALL_PROXY
unset ALL_PROXY HTTP_PROXY HTTPS_PROXY http_proxy https_proxy all_proxy || true

CC_ARG=()
if [[ -n "${HEIMDALL_PHONE_COUNTRY_CODE:-}" ]]; then
  CC_ARG=(--country-code "$HEIMDALL_PHONE_COUNTRY_CODE")
fi

set +e
"$PY" "$RUN_SCRIPT" "$TARGET" --timeout 15 --out-dir "$OUT_DIR" \
  --concurrency 3 --retries 2 "${CC_ARG[@]}" \
  >>"$OUT_DIR/_stdout.log" 2>&1
ec=$?
set -e
echo "$ec" >"$OUT_DIR/_exit_code"
exit "$ec"
