#!/usr/bin/env bash
# Batch user-scanner (email mode) over candidate emails → raw/email_candidates_scan/<n>/
# Usage: run_user_scanner_batch.sh <candidates.txt> <out_dir>
set -u
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INPUT="${1:-}"
OUT_DIR="${2:-}"
if [[ -z "$INPUT" || -z "$OUT_DIR" ]]; then
  echo "Usage: run_user_scanner_batch.sh <candidates.txt> <out_dir>" >&2
  exit 1
fi
if [[ ! -s "$INPUT" ]]; then
  echo "[user-scanner-batch] SKIP: no candidates" >&2
  exit 2
fi
CAP="${HEIMDALL_CANDIDATE_TIMEOUT:-90}"
mkdir -p "$OUT_DIR"
n=0
ok=0
while IFS= read -r email; do
  email="$(printf '%s' "$email" | tr -d '[:space:]')"
  [[ "$email" == *@* ]] || continue
  n=$((n + 1))
  sub="$OUT_DIR/$n"
  mkdir -p "$sub"
  printf '%s\n' "$email" >"$sub/_email.txt"
  echo "[user-scanner-batch] $email (cap ${CAP}s)…"
  if command -v timeout >/dev/null 2>&1; then
    timeout --signal=TERM --kill-after=5 "${CAP}s" \
      bash "$SCRIPT_DIR/run_user_scanner.sh" email "$email" "$sub" && ok=$((ok + 1))
  else
    bash "$SCRIPT_DIR/run_user_scanner.sh" email "$email" "$sub" && ok=$((ok + 1))
  fi
done <"$INPUT"
if [[ $n -eq 0 ]]; then
  echo "[user-scanner-batch] SKIP: empty candidate list" >&2
  exit 2
fi
if [[ $ok -eq 0 ]]; then
  echo "[user-scanner-batch] SKIP: no candidate scan produced results" >&2
  exit 2
fi
exit 0
