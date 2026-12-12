#!/usr/bin/env bash
# Heimdall orchestrator: ensure Tor → parallel collect by type → email ranking inputs → merge
set -u

TARGET_RAW="${1:-}"
if [[ -z "$TARGET_RAW" ]]; then
  echo "Usage: collect_all.sh <username|email|phone>" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
if [[ -x "$SCRIPT_DIR/../venv/bin/python" ]]; then
  PY_SYS="$SCRIPT_DIR/../venv/bin/python"
else
  PY_SYS="$(command -v python3)"
fi

# Load gitignored secrets / optional flags from workspace .env
if [[ -f "$ROOT/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT/.env"
  set +a
fi

ONION_TIMEOUT="${HEIMDALL_ONION_TIMEOUT:-60}"
PARALLEL="${HEIMDALL_PARALLEL:-6}"
TOOL_TIMEOUT="${HEIMDALL_TOOL_TIMEOUT:-180}"

# Per-tool wall-clock timeout. Priority:
#   1. HEIMDALL_TOOL_TIMEOUT_<NAME>   (e.g. HEIMDALL_TOOL_TIMEOUT_MAIGRET=360)
#   2. built-in per-tool default (Maigret needs longer than the global default)
#   3. global HEIMDALL_TOOL_TIMEOUT
job_timeout_for() {
  local name="$1"
  local name_uc
  name_uc="$(printf '%s' "$name" | tr 'a-z-' 'A-Z_' | tr -c 'A-Z0-9_' '_')"
  local override_var="HEIMDALL_TOOL_TIMEOUT_${name_uc}"
  if [[ -n "${!override_var:-}" ]]; then
    printf '%s' "${!override_var}"
  elif [[ "$name" == "maigret" ]]; then
    printf '%s' "${HEIMDALL_MAIGRET_TIMEOUT:-300}"
  else
    printf '%s' "$TOOL_TIMEOUT"
  fi
}
ONION_PID=""
ONION_STARTED=0

# Detect target
INFO="$("$PY_SYS" "$SCRIPT_DIR/detect_target.py" "$TARGET_RAW")" || exit 1
TYPE="$(echo "$INFO" | "$PY_SYS" -c 'import sys,json; print(json.load(sys.stdin)["type"])')"
TARGET="$(echo "$INFO" | "$PY_SYS" -c 'import sys,json; print(json.load(sys.stdin)["target"])')"
SLUG="$(echo "$INFO" | "$PY_SYS" -c 'import sys,json; print(json.load(sys.stdin)["slug"])')"
QUERY="$(echo "$INFO" | "$PY_SYS" -c 'import sys,json; print(json.load(sys.stdin)["query"])')"

DASH="$ROOT/dashboards/dashboard_${SLUG}"
RAW="$DASH/raw"
LOG="$DASH/_collect_log.txt"
mkdir -p "$RAW"
echo "$INFO" >"$DASH/target.json"

# Fresh status files for this run
: >"$DASH/_ok.txt"
: >"$DASH/_skipped.txt"
: >"$DASH/_failed.txt"
STATUS_LOCK="$DASH/_status.lock"

status_append() {
  local file="$1"
  local line="$2"
  (
    flock 9
    echo "$line" >>"$file"
  ) 9>"$STATUS_LOCK"
}

{
  echo "=== heimdall collect start $(date -Iseconds) type=$TYPE target=$TARGET slug=$SLUG parallel=$PARALLEL tool_timeout=${TOOL_TIMEOUT}s ==="
} >>"$LOG"

run_tool() {
  local name="$1"
  shift
  local out="$RAW/$name"
  mkdir -p "$out"
  echo "[heimdall] running $name…"
  {
    echo "--- $name start $(date -Iseconds) ---"
  } >>"$LOG"
  set +e
  "$@" "$out"
  local ec=$?
  set -e
  echo "$(date -Iseconds) $name exit=$ec" >>"$LOG"
  if [[ $ec -eq 2 ]]; then
    status_append "$DASH/_skipped.txt" "$name:skipped"
  elif [[ $ec -ne 0 ]]; then
    status_append "$DASH/_failed.txt" "$name:failed:$ec"
  else
    status_append "$DASH/_ok.txt" "$name:ok"
  fi
  return 0
}

# Background job pool — records name → pid; wait_pool drains up to PARALLEL slots
declare -a POOL_PIDS=()
declare -a POOL_NAMES=()
declare -a POOL_START=()

pool_wait_one() {
  if [[ ${#POOL_PIDS[@]} -eq 0 ]]; then
    return 0
  fi
  local pid="${POOL_PIDS[0]}"
  local name="${POOL_NAMES[0]}"
  local started="${POOL_START[0]:-0}"
  POOL_PIDS=("${POOL_PIDS[@]:1}")
  POOL_NAMES=("${POOL_NAMES[@]:1}")
  POOL_START=("${POOL_START[@]:1}")
  set +e
  wait "$pid"
  local ec=$?
  set -e
  local elapsed=0
  if [[ "$started" =~ ^[0-9]+$ ]]; then
    elapsed=$(( $(date +%s) - started ))
  fi
  echo "[heimdall] finished $name (exit=$ec, ${elapsed}s)"
  echo "$(date -Iseconds) $name (bg) exit=$ec elapsed=${elapsed}s" >>"$LOG"
  if [[ $ec -eq 2 ]]; then
    status_append "$DASH/_skipped.txt" "$name:skipped"
  elif [[ $ec -eq 124 ]]; then
    local job_timeout
    job_timeout="$(job_timeout_for "$name")"
    status_append "$DASH/_skipped.txt" "$name:skipped:timeout_${job_timeout}s"
    echo "[heimdall] WARN: $name timed out after ${job_timeout}s — continuing" >&2
  elif [[ $ec -ne 0 ]]; then
    status_append "$DASH/_failed.txt" "$name:failed:$ec"
  else
    status_append "$DASH/_ok.txt" "$name:ok"
  fi
}

pool_wait_all() {
  # Poll with heartbeats so the run never looks frozen while Maigret/etc. work.
  while [[ ${#POOL_PIDS[@]} -gt 0 ]]; do
    local still=()
    local i
    for i in "${!POOL_PIDS[@]}"; do
      if kill -0 "${POOL_PIDS[$i]}" 2>/dev/null; then
        still+=("${POOL_NAMES[$i]}")
      fi
    done
    if [[ ${#still[@]} -eq 0 ]]; then
      while [[ ${#POOL_PIDS[@]} -gt 0 ]]; do
        pool_wait_one
      done
      break
    fi
    echo "[heimdall] waiting on: ${still[*]} (cap ${TOOL_TIMEOUT}s each)…"
    # Sleep briefly, then reap any finished jobs
    sleep 10
    local idx=0
    while [[ $idx -lt ${#POOL_PIDS[@]} ]]; do
      if ! kill -0 "${POOL_PIDS[$idx]}" 2>/dev/null; then
        if [[ $idx -ne 0 ]]; then
          local tp="${POOL_PIDS[$idx]}" tn="${POOL_NAMES[$idx]}" ts="${POOL_START[$idx]}"
          local new_pids=("$tp") new_names=("$tn") new_starts=("$ts")
          local j
          for j in "${!POOL_PIDS[@]}"; do
            if [[ $j -ne $idx ]]; then
              new_pids+=("${POOL_PIDS[$j]}")
              new_names+=("${POOL_NAMES[$j]}")
              new_starts+=("${POOL_START[$j]}")
            fi
          done
          POOL_PIDS=("${new_pids[@]}")
          POOL_NAMES=("${new_names[@]}")
          POOL_START=("${new_starts[@]}")
        fi
        pool_wait_one
        idx=0
      else
        idx=$((idx + 1))
      fi
    done
  done
}

run_tool_bg() {
  local name="$1"
  shift
  local out="$RAW/$name"
  mkdir -p "$out"
  while [[ ${#POOL_PIDS[@]} -ge $PARALLEL ]]; do
    # Drain one finished or wait with heartbeat
    pool_wait_all_once || pool_wait_one
  done
  local job_timeout
  job_timeout="$(job_timeout_for "$name")"
  echo "[heimdall] queue $name (parallel, timeout=${job_timeout}s)…"
  {
    echo "--- $name start $(date -Iseconds) (bg timeout=${job_timeout}s) ---"
  } >>"$LOG"
  (
    set +e
    if command -v timeout >/dev/null 2>&1; then
      timeout --signal=TERM --kill-after=10 "${job_timeout}s" "$@" "$out"
    else
      "$@" "$out"
    fi
    exit $?
  ) &
  POOL_PIDS+=($!)
  POOL_NAMES+=("$name")
  POOL_START+=("$(date +%s)")
}

# When pool is full, wait until at least one job finishes (with heartbeat)
pool_wait_all_once() {
  local still=()
  local i
  for i in "${!POOL_PIDS[@]}"; do
    if kill -0 "${POOL_PIDS[$i]}" 2>/dev/null; then
      still+=("${POOL_NAMES[$i]}")
    else
      # rotate dead to front
      if [[ $i -ne 0 ]]; then
        local tp="${POOL_PIDS[$i]}" tn="${POOL_NAMES[$i]}" ts="${POOL_START[$i]}"
        local new_pids=("$tp") new_names=("$tn") new_starts=("$ts")
        local j
        for j in "${!POOL_PIDS[@]}"; do
          [[ $j -eq $i ]] && continue
          new_pids+=("${POOL_PIDS[$j]}")
          new_names+=("${POOL_NAMES[$j]}")
          new_starts+=("${POOL_START[$j]}")
        done
        POOL_PIDS=("${new_pids[@]}")
        POOL_NAMES=("${new_names[@]}")
        POOL_START=("${new_starts[@]}")
      fi
      pool_wait_one
      return 0
    fi
  done
  if [[ ${#still[@]} -gt 0 ]]; then
    echo "[heimdall] pool full — waiting on: ${still[*]}…"
    sleep 8
  fi
  return 1
}

# Disposable / throwaway domains — skip onion search (low value)
is_throwaway_email() {
  local email="$1"
  local domain localpart
  domain="$(echo "$email" | awk -F@ '{print tolower($2)}')"
  localpart="$(echo "$email" | awk -F@ '{print tolower($1)}')"
  case "$domain" in
    mailinator.com|guerrillamail.com|guerrillamailblock.com|grr.la|sharklasers.com|\
    10minutemail.com|tempmail.com|temp-mail.org|yopmail.com|trashmail.com|\
    getnada.com|maildrop.cc|discard.email|throwaway.email|fakeinbox.com|\
    mailnesia.com|tempr.email|emailondeck.com|guerrillamail.net|guerrillamail.org)
      return 0
      ;;
  esac
  if [[ ${#localpart} -le 2 ]]; then
    return 0
  fi
  return 1
}

should_run_onion() {
  if [[ $TOR_OK -ne 1 ]]; then
    status_append "$DASH/_skipped.txt" "onionsearch:skipped:no_tor"
    return 1
  fi
  if [[ "$TYPE" == "phone" ]]; then
    status_append "$DASH/_skipped.txt" "onionsearch:skipped:phone_target"
    return 1
  fi
  if [[ "$TYPE" == "email" ]] && is_throwaway_email "$TARGET"; then
    status_append "$DASH/_skipped.txt" "onionsearch:skipped:throwaway_email"
    return 1
  fi
  return 0
}

start_onion_bg() {
  local query="$1"
  mkdir -p "$RAW/onionsearch"
  echo "[heimdall] onionsearch (background, timeout=${ONION_TIMEOUT}s)…"
  {
    echo "--- onionsearch start $(date -Iseconds) (bg) ---"
  } >>"$LOG"
  (
    unset ALL_PROXY HTTP_PROXY HTTPS_PROXY http_proxy https_proxy
    bash "$SCRIPT_DIR/run_onionsearch.sh" "$query" "$RAW/onionsearch"
  ) >>"$RAW/onionsearch/_stdout.log" 2>&1 &
  ONION_PID=$!
  ONION_STARTED=1
  echo "onionsearch:bg pid=$ONION_PID" >>"$LOG"
}

finish_onion_bg() {
  if [[ $ONION_STARTED -ne 1 || -z "${ONION_PID:-}" ]]; then
    return 0
  fi
  local waited=0
  local step=2
  while kill -0 "$ONION_PID" 2>/dev/null; do
    if [[ $waited -ge $ONION_TIMEOUT ]]; then
      echo "[heimdall] onionsearch timed out after ${ONION_TIMEOUT}s — killing" >&2
      kill "$ONION_PID" 2>/dev/null || true
      sleep 1
      kill -9 "$ONION_PID" 2>/dev/null || true
      status_append "$DASH/_skipped.txt" "onionsearch:skipped:timeout_${ONION_TIMEOUT}s"
      echo "$(date -Iseconds) onionsearch timeout kill pid=$ONION_PID" >>"$LOG"
      echo "timeout" >"$RAW/onionsearch/_timeout"
      ONION_PID=""
      return 0
    fi
    sleep "$step"
    waited=$((waited + step))
  done
  wait "$ONION_PID" 2>/dev/null
  local ec=$?
  echo "$(date -Iseconds) onionsearch exit=$ec" >>"$LOG"
  if [[ $ec -eq 2 ]]; then
    status_append "$DASH/_skipped.txt" "onionsearch:skipped"
  elif [[ $ec -ne 0 ]]; then
    status_append "$DASH/_failed.txt" "onionsearch:failed:$ec"
  else
    status_append "$DASH/_ok.txt" "onionsearch:ok"
  fi
  ONION_PID=""
}

# Tor first (required for onionsearch)
TOR_OK=0
{
  echo "--- tor ensure start $(date -Iseconds) ---"
} >>"$LOG"
set +e
TOR_OUT="$(bash "$SCRIPT_DIR/ensure_tor.sh" 2>>"$LOG")"
TOR_EC=$?
set -e
echo "$TOR_OUT" >>"$LOG"
if [[ $TOR_EC -eq 0 ]]; then
  TOR_OK=1
  export TOR_SOCKS="$(echo "$TOR_OUT" | grep -E '^TOR_SOCKS=' | tail -1 | cut -d= -f2-)"
  export TOR_SOCKS="${TOR_SOCKS:-127.0.0.1:9050}"
  export ALL_PROXY="socks5h://${TOR_SOCKS}"
  status_append "$DASH/_ok.txt" "tor:ok socks=$TOR_SOCKS"
else
  status_append "$DASH/_skipped.txt" "tor:skipped:not_ready"
  echo "[heimdall] WARN: Tor not ready — OnionSearch will skip; clearweb collectors continue" >&2
fi
echo "TOR_OK=$TOR_OK" >"$DASH/tor_status.txt"
echo "TOR_SOCKS=${TOR_SOCKS:-}" >>"$DASH/tor_status.txt"

# Pivot runners write under RAW/pivots/<user>/… (not via flat run_tool names).
run_pivot_user() {
  local user="$1"
  local safe
  safe="$(echo "$user" | tr -c 'A-Za-z0-9._-' '_')"
  local base="$RAW/pivots/$safe"
  mkdir -p "$base/maigret" "$base/user_scanner"
  local ec

  # Sherlock overlaps Maigret — same opt-in as main username path
  if [[ "${HEIMDALL_USE_SHERLOCK:-0}" == "1" ]]; then
    mkdir -p "$base/sherlock"
    echo "[heimdall] pivot=$user sherlock…"
    set +e
    bash "$SCRIPT_DIR/run_sherlock.sh" "$user" "$base/sherlock"
    ec=$?
    set -e
    echo "$(date -Iseconds) pivot/$safe/sherlock exit=$ec" >>"$LOG"
    if [[ $ec -eq 2 ]]; then status_append "$DASH/_skipped.txt" "pivot/$safe/sherlock:skipped"
    elif [[ $ec -ne 0 ]]; then status_append "$DASH/_failed.txt" "pivot/$safe/sherlock:failed:$ec"
    else status_append "$DASH/_ok.txt" "pivot/$safe/sherlock:ok"
    fi
  else
    status_append "$DASH/_skipped.txt" "pivot/$safe/sherlock:skipped:use_HEIMDALL_USE_SHERLOCK=1"
  fi

  echo "[heimdall] pivot=$user maigret…"
  set +e
  bash "$SCRIPT_DIR/run_maigret.sh" "$user" "$base/maigret"
  ec=$?
  set -e
  echo "$(date -Iseconds) pivot/$safe/maigret exit=$ec" >>"$LOG"
  if [[ $ec -eq 2 ]]; then status_append "$DASH/_skipped.txt" "pivot/$safe/maigret:skipped"
  elif [[ $ec -ne 0 ]]; then status_append "$DASH/_failed.txt" "pivot/$safe/maigret:failed:$ec"
  else status_append "$DASH/_ok.txt" "pivot/$safe/maigret:ok"
  fi

  echo "[heimdall] pivot=$user user-scanner…"
  set +e
  bash "$SCRIPT_DIR/run_user_scanner.sh" username "$user" "$base/user_scanner"
  ec=$?
  set -e
  echo "$(date -Iseconds) pivot/$safe/user_scanner exit=$ec" >>"$LOG"
  if [[ $ec -eq 2 ]]; then status_append "$DASH/_skipped.txt" "pivot/$safe/user_scanner:skipped"
  elif [[ $ec -ne 0 ]]; then status_append "$DASH/_failed.txt" "pivot/$safe/user_scanner:failed:$ec"
  else status_append "$DASH/_ok.txt" "pivot/$safe/user_scanner:ok"
  fi

  status_append "$DASH/_skipped.txt" "pivot/$safe/onionsearch:skipped:main_only"
}

run_all_pivots() {
  echo "[heimdall] extracting username pivots…"
  set +e
  PIVOT_JSON="$("$PY_SYS" "$SCRIPT_DIR/extract_pivots.py" "$DASH" 2>>"$LOG")"
  set -e
  echo "pivots: $PIVOT_JSON" >>"$LOG"
  mapfile -t USERS < <(echo "$PIVOT_JSON" | "$PY_SYS" -c 'import sys,json
try:
  d=json.load(sys.stdin)
  print("\n".join(d.get("usernames") or []))
except Exception:
  pass')
  if [[ ${#USERS[@]} -eq 0 ]]; then
    status_append "$DASH/_skipped.txt" "pivots:none"
    return 0
  fi
  status_append "$DASH/_ok.txt" "pivots:ok count=${#USERS[@]}"
  for user in "${USERS[@]}"; do
    [[ -z "$user" ]] && continue
    run_pivot_user "$user"
  done
}

# Username → email follow-up: candidates + presence batch (after parallel wave).
# user-scanner (maintained) is the default checker; the stale Holehe batch is
# opt-in via HEIMDALL_USE_HOLEHE=1.
run_username_email_followup() {
  echo "[heimdall] email candidates + user-scanner batch…"
  run_tool email_candidates "$PY_SYS" "$SCRIPT_DIR/generate_email_candidates.py" "$TARGET"
  local cand_txt="$RAW/email_candidates/candidates.txt"
  if [[ -f "$cand_txt" && -s "$cand_txt" ]]; then
    run_tool email_candidates_scan bash "$SCRIPT_DIR/run_user_scanner_batch.sh" "$cand_txt"
    if [[ "${HEIMDALL_USE_HOLEHE:-0}" == "1" ]]; then
      run_tool holehe_candidates bash "$SCRIPT_DIR/run_holehe_batch.sh" "$cand_txt"
    else
      status_append "$DASH/_skipped.txt" "holehe_candidates:skipped:use_HEIMDALL_USE_HOLEHE=1"
    fi
  else
    status_append "$DASH/_skipped.txt" "email_candidates_scan:skipped:no_candidates"
  fi
}

# Optional local account import (any target type)
if [[ -n "${HEIMDALL_ACCOUNTS_FILE:-}" && -f "${HEIMDALL_ACCOUNTS_FILE}" ]]; then
  run_tool local_import bash "$SCRIPT_DIR/run_local_accounts_import.sh"
else
  status_append "$DASH/_skipped.txt" "local_import:skipped:no_accounts_file"
fi

case "$TYPE" in
  username)
    if should_run_onion; then
      start_onion_bg "$QUERY"
    fi
    # Sherlock overlaps Maigret and is slow — opt-in via HEIMDALL_USE_SHERLOCK=1
    if [[ "${HEIMDALL_USE_SHERLOCK:-0}" == "1" ]]; then
      run_tool_bg sherlock bash "$SCRIPT_DIR/run_sherlock.sh" "$TARGET"
    else
      status_append "$DASH/_skipped.txt" "sherlock:skipped:use_HEIMDALL_USE_SHERLOCK=1"
    fi
    run_tool_bg maigret bash "$SCRIPT_DIR/run_maigret.sh" "$TARGET"
    run_tool_bg user_scanner_username bash "$SCRIPT_DIR/run_user_scanner.sh" username "$TARGET"
    run_tool_bg breach_apis bash "$SCRIPT_DIR/run_breach_apis.sh" "$QUERY" "$TYPE"
    run_tool_bg github_hints "$PY_SYS" "$SCRIPT_DIR/run_github_email_hints.py" "$TARGET"
    if [[ "${HEIMDALL_USE_SN0INT:-}" == "1" ]]; then
      HEIMDALL_SN0INT_TYPE=username run_tool_bg sn0int bash "$SCRIPT_DIR/collect_sn0int.sh" "$TARGET"
    else
      status_append "$DASH/_skipped.txt" "sn0int:skipped:use_HEIMDALL_USE_SN0INT=1"
    fi
    pool_wait_all
    run_username_email_followup
    finish_onion_bg
    ;;
  email)
    if should_run_onion; then
      start_onion_bg "$QUERY"
    fi
    # Holehe is stale upstream (last commit 2024) — opt-in via HEIMDALL_USE_HOLEHE=1
    if [[ "${HEIMDALL_USE_HOLEHE:-0}" == "1" ]]; then
      run_tool_bg holehe bash "$SCRIPT_DIR/run_holehe.sh" "$TARGET"
    else
      status_append "$DASH/_skipped.txt" "holehe:skipped:use_HEIMDALL_USE_HOLEHE=1"
    fi
    run_tool_bg user_scanner_email bash "$SCRIPT_DIR/run_user_scanner.sh" email "$TARGET"
    run_tool_bg gravatar "$PY_SYS" "$SCRIPT_DIR/run_gravatar.py" "$TARGET"
    run_tool_bg breach_apis bash "$SCRIPT_DIR/run_breach_apis.sh" "$QUERY" "$TYPE"
    if [[ -n "${HAKARMAN_BREACH_DIR:-}" && -d "${HAKARMAN_BREACH_DIR}" ]]; then
      run_tool_bg h8mail bash "$SCRIPT_DIR/run_h8mail.sh" "$TARGET"
    else
      status_append "$DASH/_skipped.txt" "h8mail:skipped:no_breach_dir"
    fi
    run_tool_bg ghunt bash "$SCRIPT_DIR/run_ghunt.sh" "$TARGET"
    if [[ "${HEIMDALL_USE_SN0INT:-}" == "1" ]]; then
      HEIMDALL_SN0INT_TYPE=email run_tool_bg sn0int bash "$SCRIPT_DIR/collect_sn0int.sh" "$TARGET"
    else
      status_append "$DASH/_skipped.txt" "sn0int:skipped:use_HEIMDALL_USE_SN0INT=1"
    fi
    pool_wait_all
    run_all_pivots
    finish_onion_bg
    ;;
  phone)
    status_append "$DASH/_skipped.txt" "onionsearch:skipped:phone_target"
    run_tool_bg phoneinfoga bash "$SCRIPT_DIR/run_phoneinfoga.sh" "$TARGET"
    run_tool_bg phonsint bash "$SCRIPT_DIR/run_phonsint.sh" "$TARGET"
    run_tool_bg breach_apis bash "$SCRIPT_DIR/run_breach_apis.sh" "$QUERY" "$TYPE"
    # sn0int phone modules not wired — skip (email/username only)
    status_append "$DASH/_skipped.txt" "sn0int:skipped:phone_unsupported"
    pool_wait_all
    ;;
  *)
    echo "Unknown type: $TYPE" >&2
    exit 1
    ;;
esac

{
  echo "=== heimdall collect end $(date -Iseconds) ==="
} >>"$LOG"

# Merge
"$PY_SYS" "$SCRIPT_DIR/merge_results.py" "$SLUG" || {
  echo "merge_results.py failed" >&2
  exit 1
}

echo "Done."
echo "Dashboard dir: $DASH"
echo "Slug: $SLUG"
echo "Type: $TYPE"
exit 0
