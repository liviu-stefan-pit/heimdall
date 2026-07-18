#!/usr/bin/env bash
# Optional sn0int collector (HEIMDALL_USE_SN0INT=1). Writes under raw/sn0int/.
# Usage via run_tool: collect_sn0int.sh <target> <out_dir>
# Type from HEIMDALL_SN0INT_TYPE or inferred from target.
set -u
TARGET="${1:-}"
OUT_DIR="${2:-}"
TYPE="${HEIMDALL_SN0INT_TYPE:-}"

if [[ -z "$TARGET" || -z "$OUT_DIR" ]]; then
  echo "Usage: collect_sn0int.sh <target> <out_dir>" >&2
  exit 1
fi

if [[ "${HEIMDALL_USE_SN0INT:-}" != "1" ]]; then
  echo "[sn0int] SKIP: set HEIMDALL_USE_SN0INT=1 to enable" >&2
  exit 2
fi

if ! command -v sn0int >/dev/null 2>&1; then
  echo "[sn0int] SKIP: sn0int binary not found on PATH" >&2
  exit 2
fi

if [[ -z "$TYPE" ]]; then
  if [[ "$TARGET" == *"@"* ]]; then
    TYPE=email
  elif [[ "$TARGET" =~ ^[+0-9][0-9[:space:]-]*$ ]]; then
    TYPE=phone
  else
    TYPE=username
  fi
fi

mkdir -p "$OUT_DIR"
set +e

if [[ "$TYPE" == "email" ]]; then
  echo "$TARGET" | sn0int run -f /dev/stdin email2breach \
    >"$OUT_DIR/sn0int_breaches.json" 2>"$OUT_DIR/_breaches.stderr"
  echo "$?" >"$OUT_DIR/_breaches.exit"
fi

if [[ "$TYPE" == "username" ]]; then
  echo "$TARGET" | sn0int run -f /dev/stdin username_registry \
    >"$OUT_DIR/sn0int_usernames.json" 2>"$OUT_DIR/_usernames.stderr"
  echo "$?" >"$OUT_DIR/_usernames.exit"
fi

# Safe JSON meta (avoid shell injection in target)
TARGET="$TARGET" TYPE="$TYPE" OUT_DIR="$OUT_DIR" python3 - <<'PY'
import json, os
from pathlib import Path
Path(os.environ["OUT_DIR"]).joinpath("meta.json").write_text(
    json.dumps(
        {"target": os.environ["TARGET"], "type": os.environ["TYPE"]},
        indent=2,
    ),
    encoding="utf-8",
)
PY

echo 0 >"$OUT_DIR/_exit_code"
exit 0
