#!/usr/bin/env bash
# Install (if needed), start, and verify Tor SOCKS on 127.0.0.1:9050.
# Soft-fail friendly: never hang forever; fall back to /tmp for data dir.
set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
SOCKS_HOST="${TOR_SOCKS_HOST:-127.0.0.1}"
SOCKS_PORT="${TOR_SOCKS_PORT:-9050}"
TIMEOUT_SEC="${TOR_READY_TIMEOUT:-45}"
BUNDLE_DIR="$ROOT/tor-bin/tor"
BUNDLE_TOR="$BUNDLE_DIR/tor"

log() { echo "[heimdall:tor] $*"; }
err() { echo "[heimdall:tor] ERROR: $*" >&2; }

socks_up() {
  if command -v ss >/dev/null 2>&1; then
    ss -ltn 2>/dev/null | grep -qE ":${SOCKS_PORT}\\b"
    return $?
  fi
  (echo >/dev/tcp/"$SOCKS_HOST"/"$SOCKS_PORT") >/dev/null 2>&1
}

resolve_tor_bin() {
  if command -v tor >/dev/null 2>&1; then
    command -v tor
    return 0
  fi
  if [[ -x "$BUNDLE_TOR" ]]; then
    echo "$BUNDLE_TOR"
    return 0
  fi
  return 1
}

install_tor_bundle() {
  if [[ -x "$BUNDLE_TOR" ]]; then
    return 0
  fi
  log "Downloading portable Tor expert bundle (no sudo)…"
  mkdir -p "$ROOT/tor-bin"
  local tmp ver url arch
  tmp="$(mktemp -d)"
  arch="$(uname -m)"
  case "$arch" in
    x86_64|amd64) arch="x86_64" ;;
    aarch64|arm64) arch="aarch64" ;;
    *) arch="x86_64" ;;
  esac
  for ver in 14.5.4 14.5.3 14.5.2 14.0.9; do
    url="https://archive.torproject.org/tor-package-archive/torbrowser/${ver}/tor-expert-bundle-linux-${arch}-${ver}.tar.gz"
    log "Trying $url"
    if curl -fsSL --max-time 60 -o "$tmp/tor.tgz" "$url"; then
      tar -xzf "$tmp/tor.tgz" -C "$ROOT/tor-bin"
      break
    fi
  done
  rm -rf "$tmp"
  if [[ ! -x "$BUNDLE_TOR" ]]; then
    err "Portable Tor download failed"
    return 1
  fi
  log "Portable Tor ready at $BUNDLE_TOR"
}

install_tor() {
  if resolve_tor_bin >/dev/null; then
    return 0
  fi
  if command -v apt-get >/dev/null 2>&1; then
    log "Attempting apt install of tor…"
    if command -v sudo >/dev/null 2>&1 && sudo -n true 2>/dev/null; then
      sudo -n apt-get update -qq && sudo -n DEBIAN_FRONTEND=noninteractive apt-get install -y tor && return 0
    fi
  fi
  install_tor_bundle
}

pick_tor_data_dir() {
  local cand
  for cand in \
    "${TOR_DATA_DIR:-}" \
    "${XDG_RUNTIME_DIR:+${XDG_RUNTIME_DIR}/heimdall-tor}" \
    "/tmp/heimdall-tor-${USER:-user}" \
    "/tmp/heimdall-tor"
  do
    [[ -z "$cand" ]] && continue
    if mkdir -p "$cand" 2>/dev/null; then
      # verify writable
      if touch "$cand/.heimdall_write_test" 2>/dev/null; then
        rm -f "$cand/.heimdall_write_test"
        echo "$cand"
        return 0
      fi
    fi
  done
  return 1
}

start_tor() {
  if socks_up; then
    log "SOCKS already listening on ${SOCKS_HOST}:${SOCKS_PORT}"
    return 0
  fi

  if command -v systemctl >/dev/null 2>&1; then
    log "Trying systemctl start tor…"
    if command -v sudo >/dev/null 2>&1 && sudo -n true 2>/dev/null; then
      timeout 8 sudo -n systemctl start tor 2>/dev/null || \
        timeout 8 sudo -n systemctl start tor@default 2>/dev/null || true
    else
      timeout 8 systemctl --user start tor 2>/dev/null || true
    fi
  fi

  if socks_up; then
    log "SOCKS up after systemctl"
    return 0
  fi

  local tor_bin
  tor_bin="$(resolve_tor_bin)" || {
    err "No tor binary found"
    return 1
  }

  local TOR_DATA
  TOR_DATA="$(pick_tor_data_dir)" || {
    err "Cannot create a writable Tor data directory"
    return 1
  }
  log "Starting Tor daemon: $tor_bin (DataDirectory=$TOR_DATA)…"

  local env_prefix=()
  if [[ "$tor_bin" == "$BUNDLE_TOR" ]]; then
    env_prefix=(env "LD_LIBRARY_PATH=${BUNDLE_DIR}${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}")
  fi

  "${env_prefix[@]}" "$tor_bin" \
    --SocksPort "${SOCKS_HOST}:${SOCKS_PORT}" \
    --DataDirectory "$TOR_DATA" \
    --RunAsDaemon 1 \
    --CookieAuthentication 0 \
    >/tmp/heimdall-tor.log 2>&1 || true
}

wait_ready() {
  local i=0
  while (( i < TIMEOUT_SEC )); do
    if socks_up; then
      return 0
    fi
    sleep 1
    ((i++)) || true
  done
  return 1
}

check_bootstrap() {
  if ! command -v curl >/dev/null 2>&1; then
    log "curl missing — skipping Tor bootstrap check"
    return 0
  fi
  local body
  body="$(curl --socks5-hostname "${SOCKS_HOST}:${SOCKS_PORT}" \
    -sS --max-time 20 \
    "https://check.torproject.org/api/ip" 2>/dev/null || true)"
  if echo "$body" | grep -qi '"IsTor"[[:space:]]*:[[:space:]]*true'; then
    log "Tor bootstrap OK (IsTor=true)"
    return 0
  fi
  log "WARN: could not confirm IsTor=true (SOCKS listening; continuing)"
  return 0
}

main() {
  # Fast path — never touch systemctl / mkdir when SOCKS is already up
  if socks_up; then
    log "SOCKS already listening on ${SOCKS_HOST}:${SOCKS_PORT}"
    check_bootstrap
    export ALL_PROXY="socks5h://${SOCKS_HOST}:${SOCKS_PORT}"
    export TOR_SOCKS="${SOCKS_HOST}:${SOCKS_PORT}"
    log "Ready — TOR_SOCKS=${TOR_SOCKS}"
    echo "TOR_SOCKS=${SOCKS_HOST}:${SOCKS_PORT}"
    return 0
  fi

  install_tor || exit 1
  start_tor
  if ! wait_ready; then
    err "Tor SOCKS not listening on ${SOCKS_HOST}:${SOCKS_PORT} after ${TIMEOUT_SEC}s"
    err "See /tmp/heimdall-tor.log — OnionSearch will skip; clearweb collectors still run"
    exit 1
  fi
  check_bootstrap
  export ALL_PROXY="socks5h://${SOCKS_HOST}:${SOCKS_PORT}"
  export TOR_SOCKS="${SOCKS_HOST}:${SOCKS_PORT}"
  log "Ready — TOR_SOCKS=${TOR_SOCKS}"
  echo "TOR_SOCKS=${SOCKS_HOST}:${SOCKS_PORT}"
}

main "$@"
