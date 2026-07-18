#!/usr/bin/env bash
# GHunt (opt-in) — requires prior cookie/cred setup. Skip cleanly if missing.
set -u
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
EMAIL="${1:-}"
OUT_DIR="${2:-}"
if [[ -z "$EMAIL" || -z "$OUT_DIR" ]]; then
  echo "Usage: run_ghunt.sh <email> <out_dir>" >&2
  exit 1
fi

# Cred locations: HEIMDALL_GHUNT_CREDS, or repo ghunt/creds, or ~/.config/ghunt
CREDS="${HEIMDALL_GHUNT_CREDS:-}"
if [[ -z "$CREDS" ]]; then
  for c in \
    "$ROOT/ghunt/creds.txt" \
    "$ROOT/GHunt/creds.txt" \
    "$HOME/.config/ghunt/cookies.txt" \
    "$HOME/.config/ghunt/creds.txt"
  do
    if [[ -f "$c" ]]; then
      CREDS="$c"
      break
    fi
  done
fi

BIN=""
PY=""
if [[ -x "$ROOT/ghunt/venv/bin/ghunt" ]]; then
  BIN="$ROOT/ghunt/venv/bin/ghunt"
  PY="$ROOT/ghunt/venv/bin/python"
elif [[ -x "$ROOT/GHunt/venv/bin/ghunt" ]]; then
  BIN="$ROOT/GHunt/venv/bin/ghunt"
  PY="$ROOT/GHunt/venv/bin/python"
elif command -v ghunt >/dev/null 2>&1; then
  BIN="$(command -v ghunt)"
fi

if [[ -z "$BIN" && -z "$PY" ]]; then
  echo "[ghunt] SKIP: not installed" >&2
  exit 2
fi
if [[ -z "$CREDS" || ! -f "$CREDS" ]]; then
  echo "[ghunt] SKIP: no credentials (set HEIMDALL_GHUNT_CREDS or place cookies under ~/.config/ghunt/)" >&2
  exit 2
fi

mkdir -p "$OUT_DIR"
unset ALL_PROXY HTTP_PROXY HTTPS_PROXY http_proxy https_proxy all_proxy || true

set +e
if [[ -n "$BIN" ]]; then
  # GHunt CLI variants: `ghunt email <addr>` or `ghunt gaia …`
  "$BIN" email "$EMAIL" --json "$OUT_DIR/ghunt.json" \
    >>"$OUT_DIR/_stdout.log" 2>&1 \
    || "$BIN" email "$EMAIL" >>"$OUT_DIR/_stdout.log" 2>&1
  ec=$?
else
  ec=2
fi
set -e
echo "$ec" >"$OUT_DIR/_exit_code"
# Copy any json emitted in cwd into out dir
find . -maxdepth 1 -name '*ghunt*.json' -mtime -1 2>/dev/null | head -3 | while read -r f; do
  cp "$f" "$OUT_DIR/" 2>/dev/null || true
done
exit 0
