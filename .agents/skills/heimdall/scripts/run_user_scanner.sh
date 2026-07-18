#!/usr/bin/env bash
# user-scanner (email or username) → <out_dir>/results.json
set -u
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
MODE="${1:-}"   # email | username
TARGET="${2:-}"
OUT_DIR="${3:-}"
if [[ -z "$MODE" || -z "$TARGET" || -z "$OUT_DIR" ]]; then
  echo "Usage: run_user_scanner.sh <email|username> <target> <out_dir>" >&2
  exit 1
fi

BIN=""
if [[ -x "$ROOT/user-scanner/venv/bin/user-scanner" ]]; then
  BIN="$ROOT/user-scanner/venv/bin/user-scanner"
elif command -v user-scanner >/dev/null 2>&1; then
  BIN="$(command -v user-scanner)"
fi
if [[ -z "$BIN" ]]; then
  echo "[user-scanner] SKIP: not installed" >&2
  exit 2
fi

mkdir -p "$OUT_DIR"
unset ALL_PROXY HTTP_PROXY HTTPS_PROXY http_proxy https_proxy all_proxy || true

FLAG="-e"
if [[ "$MODE" == "username" ]]; then
  FLAG="-u"
elif [[ "$MODE" != "email" ]]; then
  echo "Mode must be email or username" >&2
  exit 1
fi

set +e
"$BIN" "$FLAG" "$TARGET" \
  --no-nsfw \
  -f json \
  -o "$OUT_DIR/results.json" \
  >>"$OUT_DIR/_stdout.log" 2>&1
ec=$?
set -e
echo "$ec" >"$OUT_DIR/_exit_code"
# Treat missing output as soft skip rather than hard fail for orchestrator
if [[ ! -f "$OUT_DIR/results.json" ]]; then
  # some versions write elsewhere — copy newest json if any
  found="$(find "$OUT_DIR" -maxdepth 2 -name '*.json' ! -name '_*' 2>/dev/null | head -1)"
  if [[ -n "$found" && "$found" != "$OUT_DIR/results.json" ]]; then
    cp "$found" "$OUT_DIR/results.json" || true
  fi
fi
if [[ $ec -eq 0 ]]; then
  exit 0
fi
if [[ -s "$OUT_DIR/results.json" ]]; then
  echo "[user-scanner] WARN: exit=$ec but results present — treating as soft ok" >&2
  exit 0
fi
echo "[user-scanner] soft-skip after exit=$ec (no results)" >&2
echo "soft_fail:$ec" >"$OUT_DIR/_skipped"
exit 2
