#!/usr/bin/env bash
# Import local account export (CSV/JSON) → <out_dir>/accounts.json
# Env: HEIMDALL_ACCOUNTS_FILE=/path/to/export.csv|json
set -u
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
OUT_DIR="${1:-}"
FILE="${HEIMDALL_ACCOUNTS_FILE:-}"
if [[ -z "$OUT_DIR" ]]; then
  echo "Usage: HEIMDALL_ACCOUNTS_FILE=… run_local_accounts_import.sh <out_dir>" >&2
  exit 1
fi
if [[ -z "$FILE" || ! -f "$FILE" ]]; then
  echo "[local_import] SKIP: HEIMDALL_ACCOUNTS_FILE not set or missing" >&2
  exit 2
fi

mkdir -p "$OUT_DIR"
python3 "$SCRIPT_DIR/import_local_accounts.py" "$FILE" "$OUT_DIR/accounts.json" \
  >>"$OUT_DIR/_stdout.log" 2>&1
ec=$?
echo "$ec" >"$OUT_DIR/_exit_code"
exit 0
