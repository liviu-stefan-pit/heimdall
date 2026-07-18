#!/usr/bin/env bash
# Maigret → dashboards/dashboard_<slug>/raw/maigret/
set -u
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
TARGET="${1:-}"
OUT_DIR="${2:-}"
if [[ -z "$TARGET" || -z "$OUT_DIR" ]]; then
  echo "Usage: run_maigret.sh <username> <out_dir>" >&2
  exit 1
fi
BIN="$ROOT/maigret/venv/bin/maigret"
if [[ ! -x "$BIN" ]]; then
  echo "[maigret] SKIP: venv missing" >&2
  exit 2
fi
mkdir -p "$OUT_DIR"
cd "$ROOT/maigret" || exit 1
unset ALL_PROXY HTTP_PROXY HTTPS_PROXY http_proxy https_proxy all_proxy || true
set +e
"$BIN" "$TARGET" \
  --folderoutput "$OUT_DIR" \
  --json simple --html --md --csv --txt \
  --no-autoupdate --timeout 30 --retries 1 --no-color --no-progressbar \
  >>"$OUT_DIR/_stdout.log" 2>&1
ec=$?
set -e
echo "$ec" >"$OUT_DIR/_exit_code"
if [[ $ec -eq 0 ]]; then
  exit 0
fi
# Maigret often writes partial JSON even when some sites error
if find "$OUT_DIR" -maxdepth 2 -type f \( -name '*.json' -o -name '*.csv' -o -name '*.html' \) ! -name '_*' 2>/dev/null | grep -q .; then
  echo "[maigret] WARN: exit=$ec but output present — treating as soft ok" >&2
  exit 0
fi
echo "[maigret] soft-skip after exit=$ec (no output)" >&2
echo "soft_fail:$ec" >"$OUT_DIR/_skipped"
exit 2
