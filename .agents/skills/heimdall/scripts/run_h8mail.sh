#!/usr/bin/env bash
# h8mail (free/local only, -sk) → raw/h8mail/
set -u
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
TARGET="${1:-}"
OUT_DIR="${2:-}"
if [[ -z "$TARGET" || -z "$OUT_DIR" ]]; then
  echo "Usage: run_h8mail.sh <email> <out_dir>" >&2
  exit 1
fi
BIN="$ROOT/h8mail/venv/bin/h8mail"
PY="$ROOT/h8mail/venv/bin/python"
if [[ ! -x "$BIN" ]] && [[ ! -x "$PY" ]]; then
  echo "[h8mail] SKIP: venv missing" >&2
  exit 2
fi
mkdir -p "$OUT_DIR"
# Clear-web / local-only — do not route h8mail through Tor ALL_PROXY
unset ALL_PROXY HTTP_PROXY HTTPS_PROXY http_proxy https_proxy all_proxy || true
CSV="$OUT_DIR/h8mail_results.csv"
ARGS=(-t "$TARGET" -o "$CSV" -sk)
# Optional local breach dump for plaintext
if [[ -n "${HAKARMAN_BREACH_DIR:-}" && -d "${HAKARMAN_BREACH_DIR}" ]]; then
  if [[ -x "${HAKARMAN_BREACH_DIR}/query.sh" ]]; then
    ARGS+=(-bc "$HAKARMAN_BREACH_DIR")
  else
    ARGS+=(-lb "$HAKARMAN_BREACH_DIR")
  fi
fi
set +e
if [[ -x "$BIN" ]]; then
  "$BIN" "${ARGS[@]}" >>"$OUT_DIR/_stdout.log" 2>&1
  ec=$?
else
  "$PY" -m h8mail "${ARGS[@]}" >>"$OUT_DIR/_stdout.log" 2>&1
  ec=$?
fi
set -e
echo "$ec" >"$OUT_DIR/_exit_code"
# Also keep a copy of env note
{
  echo "HAKARMAN_BREACH_DIR=${HAKARMAN_BREACH_DIR:-}"
  echo "args: ${ARGS[*]}"
} >"$OUT_DIR/_meta.txt"
exit 0
