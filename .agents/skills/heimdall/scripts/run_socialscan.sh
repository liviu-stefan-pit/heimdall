#!/usr/bin/env bash
# socialscan → <out_dir>/results.json
set -u
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
TARGET="${1:-}"
OUT_DIR="${2:-}"
if [[ -z "$TARGET" || -z "$OUT_DIR" ]]; then
  echo "Usage: run_socialscan.sh <email|username> <out_dir>" >&2
  exit 1
fi

PY=""
if [[ -x "$ROOT/socialscan/venv/bin/python" ]]; then
  PY="$ROOT/socialscan/venv/bin/python"
elif [[ -x "$ROOT/user-scanner/venv/bin/python" ]]; then
  PY="$ROOT/user-scanner/venv/bin/python"
else
  PY="$(command -v python3)"
fi

mkdir -p "$OUT_DIR"
unset ALL_PROXY HTTP_PROXY HTTPS_PROXY http_proxy https_proxy all_proxy || true

set +e
"$PY" - <<PY >>"$OUT_DIR/_stdout.log" 2>&1
import json, sys
from pathlib import Path
out = Path(r"""$OUT_DIR""") / "results.json"
query = r"""$TARGET"""
try:
    from socialscan.util import Platforms, sync_execute_queries
except Exception as exc:
    print(f"socialscan import failed: {exc}", file=sys.stderr)
    sys.exit(2)

# Platforms.ALL covers email+username platforms socialscan knows
try:
    results = sync_execute_queries([query], Platforms)
except TypeError:
    # older API variants
    try:
        results = sync_execute_queries([query])
    except Exception as exc:
        print(f"socialscan execute failed: {exc}", file=sys.stderr)
        sys.exit(1)
except Exception as exc:
    print(f"socialscan execute failed: {exc}", file=sys.stderr)
    sys.exit(1)

rows = []
for r in results or []:
    row = {
        "query": getattr(r, "query", query),
        "platform": getattr(getattr(r, "platform", None), "name", None) or str(getattr(r, "platform", "")),
        "available": getattr(r, "available", None),
        "valid": getattr(r, "valid", None),
        "success": getattr(r, "success", None),
        "message": getattr(r, "message", None) or "",
        "url": getattr(r, "link", None) or getattr(r, "url", None) or "",
    }
    rows.append(row)
out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"socialscan: {len(rows)} rows → {out}")
PY
ec=$?
set -e
echo "$ec" >"$OUT_DIR/_exit_code"
if [[ $ec -eq 2 ]]; then
  exit 2
fi
if [[ $ec -eq 0 ]]; then
  exit 0
fi
if [[ -s "$OUT_DIR/results.json" ]]; then
  echo "[socialscan] WARN: exit=$ec but results present — treating as soft ok" >&2
  exit 0
fi
exit "$ec"
