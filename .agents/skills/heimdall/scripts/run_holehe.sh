#!/usr/bin/env bash
# Holehe → dashboards/dashboard_<slug>/raw/holehe/
# Uses Heimdall's throttled deep scanner only (no sibling /holehe skill dependency).
set -u
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
TARGET="${1:-}"
OUT_DIR="${2:-}"
if [[ -z "$TARGET" || -z "$OUT_DIR" ]]; then
  echo "Usage: run_holehe.sh <email> <out_dir>" >&2
  exit 1
fi
PY="$ROOT/holehe/venv/bin/python"
DEEP_SCRIPT="$SCRIPT_DIR/run_holehe_deep.py"
if [[ ! -x "$PY" ]]; then
  echo "[holehe] SKIP: venv missing" >&2
  exit 2
fi
if [[ ! -f "$DEEP_SCRIPT" ]]; then
  echo "[holehe] SKIP: run_holehe_deep.py missing" >&2
  exit 2
fi
mkdir -p "$OUT_DIR"
"$PY" -c "import requests" 2>/dev/null || \
  (cd "$ROOT/holehe" && uv pip install requests --python venv/bin/python) || true

# Clear-web only — do not route Holehe through Tor ALL_PROXY
unset ALL_PROXY HTTP_PROXY HTTPS_PROXY http_proxy https_proxy all_proxy || true

set +e
"$PY" "$DEEP_SCRIPT" "$TARGET" --timeout 15 --out-dir "$OUT_DIR" \
  --concurrency 4 --retries 3 \
  >>"$OUT_DIR/_stdout.log" 2>&1
ec=$?
set -e

echo "$ec" >"$OUT_DIR/_exit_code"
if [[ $ec -eq 0 ]]; then
  exit 0
fi
if [[ -s "$OUT_DIR/results.json" ]]; then
  echo "[holehe] WARN: exit=$ec but results present — treating as soft ok" >&2
  exit 0
fi
echo "[holehe] soft-skip after exit=$ec" >&2
echo "soft_fail:$ec" >"$OUT_DIR/_skipped"
exit 2
