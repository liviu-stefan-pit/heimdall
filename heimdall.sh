#!/usr/bin/env bash
# One command: collect + build the dashboard.
# Usage: bash heimdall.sh <username | email | phone>
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
S="$ROOT/.agents/skills/heimdall/scripts"
TARGET="${1:-}"
if [[ -z "$TARGET" ]]; then
  echo "Usage: bash heimdall.sh <username | email | phone>" >&2
  echo "Example: bash heimdall.sh '+40712345678'" >&2
  exit 1
fi
if [[ ! -d "$ROOT/maigret" || ! -d "$ROOT/user-scanner" ]]; then
  echo "[heimdall] First run: installing the tools (takes a few minutes)…"
  bash "$S/setup_tools.sh" || { echo "[heimdall] Setup failed — see messages above." >&2; exit 1; }
fi
SLUG="$(python3 "$S/detect_target.py" "$TARGET" | python3 -c 'import sys,json; print(json.load(sys.stdin)["slug"])')" || exit 1
bash "$S/collect_all.sh" "$TARGET" || exit 1
python3 "$S/build_report.py" "$SLUG" || exit 1
echo
echo "Finished. Your report is here:"
echo "  $ROOT/dashboards/dashboard_${SLUG}/index.html"
echo "On Windows (WSL), type:  explorer.exe \"\$(wslpath -w '$ROOT/dashboards/dashboard_${SLUG}')\""
echo "then double-click index.html."
