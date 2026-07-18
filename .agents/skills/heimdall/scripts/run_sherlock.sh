#!/usr/bin/env bash
# Sherlock → dashboards/dashboard_<slug>/raw/sherlock/
set -u
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
TARGET="${1:-}"
OUT_DIR="${2:-}"
if [[ -z "$TARGET" || -z "$OUT_DIR" ]]; then
  echo "Usage: run_sherlock.sh <username> <out_dir>" >&2
  exit 1
fi
BIN="$ROOT/sherlock/venv/bin/sherlock"
if [[ ! -x "$BIN" ]]; then
  echo "[sherlock] SKIP: venv missing" >&2
  exit 2
fi
mkdir -p "$OUT_DIR"
unset ALL_PROXY HTTP_PROXY HTTPS_PROXY http_proxy https_proxy all_proxy || true
set +e
"$BIN" "$TARGET" \
  --csv --txt --local --print-all \
  --folderoutput "$OUT_DIR" \
  --timeout 30 --no-color \
  >>"$OUT_DIR/_stdout.log" 2>&1
ec=$?
set -e
echo "$ec" >"$OUT_DIR/_exit_code"
if [[ $ec -eq 0 ]]; then
  exit 0
fi
# Sherlock often writes partial CSVs even on non-zero exit
if find "$OUT_DIR" -maxdepth 2 -type f \( -name '*.csv' -o -name '*.txt' -o -name '*.json' \) ! -name '_*' 2>/dev/null | grep -q .; then
  echo "[sherlock] WARN: exit=$ec but output present — treating as soft ok" >&2
  exit 0
fi
echo "[sherlock] soft-skip after exit=$ec (no output)" >&2
echo "soft_fail:$ec" >"$OUT_DIR/_skipped"
exit 2
