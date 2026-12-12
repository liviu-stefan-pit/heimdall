#!/usr/bin/env bash
# Install Tor + clone/configure free Heimdall collectors (no API keys).
set -eu

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
cd "$ROOT"

log() { echo "[heimdall:setup] $*"; }

# --- Tor (portable bundle if apt/sudo unavailable) ---
bash "$SCRIPT_DIR/ensure_tor.sh" || {
  log "WARN: Tor not fully ready yet — collectors will retry at run time via ensure_tor.sh"
}

clone_if_missing() {
  local dir="$1" url="$2"
  if [[ -d "$ROOT/$dir/.git" ]]; then
    if [[ "${HEIMDALL_UPDATE:-0}" == "1" ]]; then
      # Pull upstream fixes; if the clone moved, drop its venv so the install
      # block below rebuilds it against the new code.
      local before after
      before="$(git -C "$ROOT/$dir" rev-parse HEAD 2>/dev/null || true)"
      if git -C "$ROOT/$dir" pull --ff-only --quiet; then
        after="$(git -C "$ROOT/$dir" rev-parse HEAD 2>/dev/null || true)"
        if [[ "$before" != "$after" ]]; then
          log "$dir updated ${before:0:7} → ${after:0:7} — rebuilding venv"
          rm -rf "$ROOT/$dir/venv"
        else
          log "$dir already up to date"
        fi
      else
        log "WARN: could not update $dir — keeping current version"
      fi
    else
      log "$dir already cloned (HEIMDALL_UPDATE=1 to pull upstream fixes)"
    fi
    return 0
  fi
  if [[ -d "$ROOT/$dir" ]]; then
    log "$dir exists but is not a git clone — leaving as-is"
    return 0
  fi
  log "Cloning $url → $dir"
  git clone --depth 1 "$url" "$ROOT/$dir"
}

# --- h8mail (opt-in; only useful with a local breach dir HAKARMAN_BREACH_DIR) ---
if [[ "${HEIMDALL_INSTALL_H8MAIL:-0}" == "1" ]]; then
  clone_if_missing h8mail https://github.com/khast3x/h8mail.git
  if [[ ! -x "$ROOT/h8mail/venv/bin/h8mail" ]]; then
    log "Installing h8mail venv…"
    (cd "$ROOT/h8mail" && uv venv venv && uv pip install -e . --python venv/bin/python) || \
    (cd "$ROOT/h8mail" && uv venv venv && uv pip install . --python venv/bin/python) || \
    (cd "$ROOT/h8mail" && uv venv venv && uv pip install h8mail --python venv/bin/python)
  fi
else
  log "Skipping h8mail (set HEIMDALL_INSTALL_H8MAIL=1 to enable; needs local breach dir)"
fi

# --- OnionSearch ---
clone_if_missing OnionSearch https://github.com/megadose/OnionSearch.git
if [[ ! -x "$ROOT/OnionSearch/venv/bin/onionsearch" ]] && [[ ! -x "$ROOT/OnionSearch/venv/bin/python" ]]; then
  log "Installing OnionSearch venv…"
  (cd "$ROOT/OnionSearch" && uv venv venv && uv pip install -e . --python venv/bin/python) || \
  (cd "$ROOT/OnionSearch" && uv venv venv && uv pip install . --python venv/bin/python) || \
  (cd "$ROOT/OnionSearch" && uv venv venv && uv pip install onionsearch --python venv/bin/python)
fi

# --- PhoneInfoga (binary) ---
PHONE_DIR="$ROOT/phoneinfoga"
PHONE_BIN="$PHONE_DIR/phoneinfoga"
if [[ ! -x "$PHONE_BIN" ]]; then
  log "Downloading PhoneInfoga binary…"
  mkdir -p "$PHONE_DIR"
  ARCH="$(uname -m)"
  case "$ARCH" in
    x86_64|amd64) PF_ARCH="x86_64" ;;
    aarch64|arm64) PF_ARCH="arm64" ;;
    *) PF_ARCH="x86_64" ;;
  esac
  TMP="$(mktemp -d)"
  # Latest release asset naming: phoneinfoga_Linux_${arch}.tar.gz
  URL="https://github.com/sundowndev/phoneinfoga/releases/latest/download/phoneinfoga_Linux_${PF_ARCH}.tar.gz"
  if curl -fsSL -o "$TMP/phoneinfoga.tgz" "$URL"; then
    tar -xzf "$TMP/phoneinfoga.tgz" -C "$PHONE_DIR"
    chmod +x "$PHONE_BIN" 2>/dev/null || chmod +x "$PHONE_DIR"/phoneinfoga*
    # Normalize binary name
    if [[ ! -x "$PHONE_BIN" ]]; then
      found="$(find "$PHONE_DIR" -maxdepth 1 -type f -name 'phoneinfoga*' | head -1)"
      if [[ -n "$found" ]]; then
        mv "$found" "$PHONE_BIN"
        chmod +x "$PHONE_BIN"
      fi
    fi
  else
    log "WARN: PhoneInfoga download failed — phone scans will skip until fixed"
  fi
  rm -rf "$TMP"
else
  log "PhoneInfoga binary present"
fi

# --- Maigret (required for username path) ---
clone_if_missing maigret https://github.com/soxoj/maigret.git
if [[ ! -x "$ROOT/maigret/venv/bin/maigret" ]]; then
  log "Installing Maigret venv…"
  (cd "$ROOT/maigret" && uv venv venv && uv pip install . --python venv/bin/python) || true
fi

# --- Holehe (opt-in; stale upstream since 2024 — user-scanner covers the email path) ---
if [[ "${HEIMDALL_USE_HOLEHE:-0}" == "1" ]]; then
  clone_if_missing holehe https://github.com/megadose/holehe.git
  if [[ ! -x "$ROOT/holehe/venv/bin/holehe" ]]; then
    log "Installing Holehe venv…"
    (cd "$ROOT/holehe" && uv venv venv && uv pip install -e . --python venv/bin/python) || \
    (cd "$ROOT/holehe" && uv venv venv && uv pip install . --python venv/bin/python) || true
  fi
else
  log "Skipping Holehe (set HEIMDALL_USE_HOLEHE=1 to enable; stale upstream)"
fi

# --- phonsint (phone → account existence; free, no key, silent modules only) ---
clone_if_missing phonsint https://github.com/kaifcodec/phonsint.git
if [[ ! -x "$ROOT/phonsint/venv/bin/phonsint" ]]; then
  log "Installing phonsint venv…"
  (cd "$ROOT/phonsint" && uv venv venv && uv pip install -e . --python venv/bin/python) || \
  (cd "$ROOT/phonsint" && uv venv venv && uv pip install . --python venv/bin/python) || \
  (cd "$ROOT/phonsint" && uv venv venv && uv pip install phonsint --python venv/bin/python) || true
fi

# --- Sherlock (optional; only if already present or HEIMDALL_USE_SHERLOCK=1) ---
if [[ "${HEIMDALL_USE_SHERLOCK:-0}" == "1" ]]; then
  clone_if_missing sherlock https://github.com/sherlock-project/sherlock.git
fi
if [[ -d "$ROOT/sherlock" && ! -x "$ROOT/sherlock/venv/bin/sherlock" ]]; then
  log "Installing Sherlock venv…"
  (cd "$ROOT/sherlock" && uv venv venv && uv pip install -e . --python venv/bin/python) || true
fi

# --- Heimdall helper venv (pycryptodome for k-anon password checks) ---
HEIM_VENV="$(cd "$SCRIPT_DIR/.." && pwd)/venv"
if [[ ! -x "$HEIM_VENV/bin/python" ]]; then
  log "Creating Heimdall helper venv…"
  uv venv "$HEIM_VENV" || python3 -m venv "$HEIM_VENV" || true
fi
if [[ -x "$HEIM_VENV/bin/python" ]]; then
  uv pip install pycryptodome --python "$HEIM_VENV/bin/python" >/dev/null 2>&1 || \
    "$HEIM_VENV/bin/pip" install pycryptodome >/dev/null 2>&1 || true
fi

# --- user-scanner (email + username presence) ---
clone_if_missing user-scanner https://github.com/kaifcodec/user-scanner.git
if [[ ! -x "$ROOT/user-scanner/venv/bin/user-scanner" ]]; then
  log "Installing user-scanner venv…"
  (cd "$ROOT/user-scanner" && uv venv venv && uv pip install -e . --python venv/bin/python) || \
  (cd "$ROOT/user-scanner" && uv venv venv && uv pip install . --python venv/bin/python) || \
  (cd "$ROOT/user-scanner" && uv venv venv && uv pip install user-scanner --python venv/bin/python) || true
fi
# pycryptodome for XposedOrNot k-anon password checks in merge
if [[ -x "$ROOT/user-scanner/venv/bin/python" ]]; then
  uv pip install pycryptodome --python "$ROOT/user-scanner/venv/bin/python" >/dev/null 2>&1 || true
fi

# --- GHunt (opt-in; needs Google cookies at runtime) ---
if [[ "${HEIMDALL_INSTALL_GHUNT:-0}" == "1" ]]; then
  clone_if_missing ghunt https://github.com/mxrch/GHunt.git
  if [[ ! -x "$ROOT/ghunt/venv/bin/ghunt" ]] && [[ ! -x "$ROOT/ghunt/venv/bin/python" ]]; then
    log "Installing GHunt venv (needs cookies to run)…"
    (cd "$ROOT/ghunt" && uv venv venv && uv pip install -e . --python venv/bin/python) || \
    (cd "$ROOT/ghunt" && uv venv venv && uv pip install ghunt --python venv/bin/python) || true
  fi
else
  log "Skipping GHunt (set HEIMDALL_INSTALL_GHUNT=1 to enable; needs Google cookies)"
fi

log "Setup complete."
log "Optional: copy .env.example → .env"
log "Optional: export HAKARMAN_BREACH_DIR=/path/to/local/breaches for h8mail plaintext"
log "Optional: export HEIMDALL_ACCOUNTS_FILE=/path/to/bitwarden-or-chrome-export.json|csv"
log "Optional: export HEIMDALL_GHUNT_CREDS=/path/to/ghunt/cookies for Gmail deep intel"
log "Optional: export HEIMDALL_PIVOT_LIMIT=3  (username pivots from email local-part)"
log "Optional: export HEIMDALL_USE_SN0INT=1 and install sn0int for extra breach/username modules"
log "Optional: export HEIMDALL_ONION_TIMEOUT=60  (OnionSearch background wall-clock seconds)"
log "Optional: export HEIMDALL_PARALLEL=6 HEIMDALL_TOOL_TIMEOUT=180 HEIMDALL_EMAIL_CANDIDATE_LIMIT=2"
log "Optional: export HEIMDALL_TOOL_TIMEOUT_MAIGRET=300  (per-tool timeout override; Maigret defaults to 300s)"
log "Optional: export HEIMDALL_PASTE_LIMIT=50  (max psbdmp Pastebin dumps kept)"
log "Optional: export HEIMDALL_PHONE_COUNTRY_CODE=40  (prefix for a bare national number in phonsint)"
log "Optional: export HEIMDALL_USE_HOLEHE=1 to also install/run Holehe (stale upstream)"
log "Optional: HEIMDALL_UPDATE=1 bash setup_tools.sh  (pull upstream fixes for all cloned tools)"
log "Optional: export HEIMDALL_USE_SHERLOCK=1 to also run Sherlock (slow)"
log "Opt-in installs (need auth/local data): HEIMDALL_INSTALL_GHUNT=1, HEIMDALL_INSTALL_H8MAIL=1"
echo "OK"
