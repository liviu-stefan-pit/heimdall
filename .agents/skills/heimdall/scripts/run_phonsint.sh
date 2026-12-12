#!/usr/bin/env bash
# phonsint (phone → account existence on Amazon/Facebook/Instagram/Microsoft/Zoho) → raw/phonsint/
# Free, no key. Silent modules only (never passes --allow-loud). Clear-web only (never via Tor).
set -u
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
TARGET="${1:-}"
OUT_DIR="${2:-}"
if [[ -z "$TARGET" || -z "$OUT_DIR" ]]; then
  echo "Usage: run_phonsint.sh <phone> <out_dir>" >&2
  exit 1
fi
BIN="$ROOT/phonsint/venv/bin/phonsint"
if [[ ! -x "$BIN" ]]; then
  echo "[phonsint] SKIP: venv missing (run setup_tools.sh)" >&2
  exit 2
fi
mkdir -p "$OUT_DIR"
# Clear-web only — do not route through Tor ALL_PROXY
unset ALL_PROXY HTTP_PROXY HTTPS_PROXY http_proxy https_proxy all_proxy || true

# phonsint wants E.164. For a bare national number, prefix the numeric
# country code from HEIMDALL_PHONE_COUNTRY_CODE (e.g. 40) and drop trunk zeros.
PHONE="$TARGET"
if [[ "$PHONE" != +* ]]; then
  CC="${HEIMDALL_PHONE_COUNTRY_CODE:-}"
  CC="${CC#+}"
  if [[ -n "$CC" ]]; then
    NATIONAL="$(printf '%s' "$PHONE" | tr -cd '0-9' | sed 's/^0*//')"
    PHONE="+${CC}${NATIONAL}"
  else
    PHONE="+$(printf '%s' "$PHONE" | tr -cd '0-9')"
  fi
fi

set +e
"$BIN" -p "$PHONE" --all -t 15 -C 5 -f json -o "$OUT_DIR/results.json" \
  >>"$OUT_DIR/_stdout.log" 2>&1
ec=$?
set -e
echo "$ec" >"$OUT_DIR/_exit_code"
if [[ $ec -eq 0 ]]; then
  exit 0
fi
if [[ -s "$OUT_DIR/results.json" ]]; then
  echo "[phonsint] WARN: exit=$ec but results present — treating as soft ok" >&2
  exit 0
fi
echo "[phonsint] soft-skip after exit=$ec (no results)" >&2
echo "soft_fail:$ec" >"$OUT_DIR/_skipped"
exit 2
