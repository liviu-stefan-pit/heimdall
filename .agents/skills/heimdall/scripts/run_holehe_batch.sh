#!/usr/bin/env bash
# Batch Holehe over candidate emails → raw/holehe_candidates/<slug>/
# Usage: run_holehe_batch.sh <candidates.txt|candidates.json> <out_dir>
set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
INPUT="${1:-}"
OUT_DIR="${2:-}"

if [[ -z "$INPUT" || -z "$OUT_DIR" ]]; then
  echo "Usage: run_holehe_batch.sh <candidates.txt|json> <out_dir>" >&2
  exit 1
fi

if [[ ! -f "$INPUT" ]]; then
  echo "[holehe-batch] SKIP: no candidates file" >&2
  exit 2
fi

PY="$ROOT/holehe/venv/bin/python"
DEEP_SCRIPT="$SCRIPT_DIR/run_holehe_deep.py"
if [[ ! -x "$PY" ]]; then
  echo "[holehe-batch] SKIP: holehe venv missing" >&2
  exit 2
fi

# Resolve email list
if [[ -x "$SCRIPT_DIR/../venv/bin/python" ]]; then
  PY_SYS="$SCRIPT_DIR/../venv/bin/python"
else
  PY_SYS="$(command -v python3)"
fi

mapfile -t EMAILS < <("$PY_SYS" - "$INPUT" <<'PY'
import json, sys
from pathlib import Path
p = Path(sys.argv[1])
text = p.read_text(encoding="utf-8", errors="replace")
emails = []
if p.suffix == ".json":
    data = json.loads(text)
    emails = data.get("candidates") or []
else:
    emails = [ln.strip() for ln in text.splitlines() if ln.strip() and "@" in ln]
for e in emails:
    print(e)
PY
)

if [[ ${#EMAILS[@]} -eq 0 ]]; then
  echo "[holehe-batch] SKIP: empty candidate list" >&2
  mkdir -p "$OUT_DIR"
  echo '{"candidates":[],"results":{}}' >"$OUT_DIR/batch_summary.json"
  echo "empty" >"$OUT_DIR/_skipped"
  exit 2
fi

mkdir -p "$OUT_DIR"
unset ALL_PROXY HTTP_PROXY HTTPS_PROXY http_proxy https_proxy all_proxy || true

LIMIT="${HEIMDALL_EMAIL_CANDIDATE_LIMIT:-2}"
count=0
ok=0
for email in "${EMAILS[@]}"; do
  [[ -z "$email" ]] && continue
  count=$((count + 1))
  if [[ $count -gt $LIMIT ]]; then
    break
  fi
  slug="$("$PY_SYS" -c "import re,sys; e=sys.argv[1].lower().replace('@','_at_'); print(re.sub(r'[^a-z0-9._-]+','_',e))" "$email")"
  sub="$OUT_DIR/$slug"
  mkdir -p "$sub"
  echo "[holehe-batch] ($count) $email…"
  set +e
  # Cap each candidate scan so one slow Holehe cannot hang the whole run
  if command -v timeout >/dev/null 2>&1; then
    timeout --signal=TERM --kill-after=8 90s \
      "$PY" "$DEEP_SCRIPT" "$email" --timeout 8 --out-dir "$sub" \
      --concurrency 4 --retries 1 \
      >>"$OUT_DIR/_stdout.log" 2>&1
  else
    "$PY" "$DEEP_SCRIPT" "$email" --timeout 8 --out-dir "$sub" \
      --concurrency 4 --retries 1 \
      >>"$OUT_DIR/_stdout.log" 2>&1
  fi
  ec=$?
  set -e
  echo "$ec" >"$sub/_exit_code"
  echo "$email" >"$sub/_email.txt"
  if [[ $ec -eq 0 && -f "$sub/results.json" ]]; then
    ok=$((ok + 1))
  fi
done

"$PY_SYS" - "$OUT_DIR" <<'PY'
import json, sys
from pathlib import Path
out = Path(sys.argv[1])
results = {}
for sub in sorted(out.iterdir()):
    if not sub.is_dir():
        continue
    email_f = sub / "_email.txt"
    res_f = sub / "results.json"
    if not email_f.is_file():
        continue
    email = email_f.read_text(encoding="utf-8").strip()
    sites = []
    if res_f.is_file():
        try:
            data = json.loads(res_f.read_text(encoding="utf-8"))
            if isinstance(data, list):
                sites = data
            elif isinstance(data, dict):
                sites = data.get("sites") or data.get("results") or []
        except Exception:
            sites = []
    found = [
        s.get("name") or s.get("domain") or ""
        for s in sites
        if isinstance(s, dict) and s.get("exists") and not s.get("rateLimit") and not s.get("error")
    ]
    results[email] = {
        "dir": sub.name,
        "found_sites": [x for x in found if x],
        "found_count": len([x for x in found if x]),
    }
summary = {"results": results, "emails_scanned": len(results)}
(out / "batch_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
print(f"[holehe-batch] scanned {len(results)} emails", file=sys.stderr)
PY

echo "0" >"$OUT_DIR/_exit_code"
exit 0
