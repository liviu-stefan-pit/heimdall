---
name: heimdall
description: >-
  Runs Heimdall all-seeing free OSINT dossier for a username, email, or phone:
  ensures Tor, collects via user-scanner/Maigret/breach APIs/Gravatar/
  phonsint/GitHub hints/email candidates (+ optional Holehe / GHunt / sn0int /
  Sherlock / local import), ranks emails by occurrence, and builds a light offline
  dashboard under dashboards/dashboard_<slug>/. Use when the user invokes /heimdall
  or asks for a full free OSINT dashboard dossier.
disable-model-invocation: true
---

# Heimdall (local-only, free collectors)

Accept a **username**, **email**, or **phone**. Ensure Tor is up, run free
collectors (in parallel where possible), merge into `dossier.json` with
**ranked emails**, and build a pleasant offline HTML dashboard under
`dashboards/dashboard_<slug>/`.

## Hard security rules

- **Allowed**: public probing; free keyless APIs (XposedOrNot, HudsonRock,
  LeakCheck public, ProxyNova COMB, psbdmp.ws, HIBP Pwned Passwords range,
  Gravatar); Tor for OnionSearch; writing under `dashboards/`; optional
  `HAKARMAN_BREACH_DIR`, `HEIMDALL_ACCOUNTS_FILE`, GitHub token, GHunt cookies.
- **Forbidden**: paid APIs; Osintgram / InstaCrawler; committing dashboards/
  secrets/sessionids; uploading PII; pasting passwords into chat.
- **Password checks are k-anonymous**: only a hash prefix ever leaves the
  machine (XposedOrNot Keccak-512 + HIBP SHA-1 range). Never send plaintext.
- **Removed collectors**: DeHashed, pwndb, Toutatis (auth IG session), ignorant
  (replaced by phonsint), socialscan (covered by user-scanner). Legacy
  parsers may still re-merge old `raw/` folders; do not call or install them.
- **Auth-only tools are opt-in and NOT installed by default**: GHunt (Google
  cookies), h8mail (local breach dir). Enable installs with
  `HEIMDALL_INSTALL_GHUNT=1`, `HEIMDALL_INSTALL_H8MAIL=1`. Everything else is
  free and keyless.
- Collectors **skip cleanly** (exit 2) when deps/auth are missing; network
  source failures are soft (logged, never abort the whole run).
- Summarize with paths + counts + top ranked emails only.

## Prerequisites

```bash
bash .agents/skills/heimdall/scripts/setup_tools.sh
```

Setup clones/installs Maigret, user-scanner, OnionSearch, PhoneInfoga,
phonsint (phone), Tor, and a small Heimdall helper venv. Sherlock is installed
only when already present or `HEIMDALL_USE_SHERLOCK=1`; Holehe (stale upstream)
only with `HEIMDALL_USE_HOLEHE=1`. Re-run setup with `HEIMDALL_UPDATE=1` to pull
upstream fixes into the cloned tools (Maigret and user-scanner change often). GHunt and h8mail are
opt-in installs (see the `HEIMDALL_INSTALL_*` flags below).

Optional `.env` flags:

```bash
export HEIMDALL_PARALLEL=6
export HEIMDALL_TOOL_TIMEOUT=180          # global wall-clock cap per parallel tool
export HEIMDALL_TOOL_TIMEOUT_MAIGRET=300  # per-tool override (Maigret already defaults to 300s)
export HEIMDALL_USE_SHERLOCK=0            # 1 = also run Sherlock (slow)
export HEIMDALL_USE_HOLEHE=0              # 1 = also install/run Holehe (stale upstream)
export HEIMDALL_USE_SN0INT=0              # 1 = sn0int email/username modules
export HEIMDALL_EMAIL_CANDIDATE_LIMIT=2
export HEIMDALL_EMAIL_DOMAINS=gmail.com,yahoo.com
export HEIMDALL_ONION_TIMEOUT=60
export HEIMDALL_PASTE_LIMIT=50            # max psbdmp Pastebin dumps kept
export HEIMDALL_PHONE_COUNTRY_CODE=40     # prefix for a bare national number (phonsint)
export HAKARMAN_BREACH_DIR=/path/to/breaches
export HEIMDALL_ACCOUNTS_FILE=/path/to/export.json

# Opt-in installs for auth-only tools (default off)
export HEIMDALL_INSTALL_GHUNT=1 && export HEIMDALL_GHUNT_CREDS=/path/to/cookies
export HEIMDALL_INSTALL_H8MAIL=1
```

## Workflow

```
Task Progress:
- [ ] Validate & classify target
- [ ] Setup if needed
- [ ] collect_all.sh <target>
- [ ] build_report.py <slug>
- [ ] Report path + counts + top emails
```

```bash
bash .agents/skills/heimdall/scripts/collect_all.sh <target>
python3 .agents/skills/heimdall/scripts/build_report.py <slug>
```

Collectors run in parallel with **per-tool wall-clock timeout** (default 180s)
and heartbeats (`waiting on: maigret …`) so the run never looks frozen.
**Synchronous mode would be slower** (sum of times vs max) — keep parallel.

Username path: Maigret + user-scanner + breach APIs + GitHub →
then **2** email candidates (Gmail + Yahoo) checked with user-scanner, 90s cap
each (`HEIMDALL_CANDIDATE_TIMEOUT`). Sherlock and Holehe off by default.

## Routing

| Type | Collectors |
| --- | --- |
| Username | Maigret, user-scanner, breach APIs (incl. psbdmp pastes), GitHub hints, OnionSearch (bg); Sherlock if `HEIMDALL_USE_SHERLOCK=1`; sn0int if `HEIMDALL_USE_SN0INT=1`; then Gmail+Yahoo candidate batch (user-scanner; + Holehe if `HEIMDALL_USE_HOLEHE=1`) |
| Email | user-scanner, Gravatar, Holehe if `HEIMDALL_USE_HOLEHE=1`, breach APIs (incl. psbdmp pastes), optional GHunt/h8mail/sn0int, username pivots (Maigret + user-scanner; Sherlock only if opted in) |
| Phone | PhoneInfoga, phonsint (Amazon/Facebook/Instagram/Microsoft/Zoho existence, silent modules only), breach APIs (incl. psbdmp pastes) |
| Any | Local accounts import if `HEIMDALL_ACCOUNTS_FILE` is set |

Breach APIs are free and keyless: XposedOrNot, HudsonRock, LeakCheck public,
ProxyNova COMB, and psbdmp.ws (Pastebin dumps). Plaintext passwords are checked
against two k-anon corpora (XposedOrNot + HIBP Pwned Passwords range).

## Email ranking

Breach +3 · profile/Gravatar +2 · candidate presence (user-scanner/Holehe) +1.5 (capped) · GitHub/web/paste +1

## Dashboard

Dreamy dark hacking theme · sticky sidebar nav with counts + scrollspy · global search (`/` to focus) · Expand/Collapse all · collapsible sections · copy-to-clipboard · All findings · Ranked emails · Profiles (full fields, incl. Gravatar) · Breaches (password exposure: XposedOrNot + HIBP) · Pastes (psbdmp) · Presence (incl. phonsint) · Sources

## Notes

- Tor SOCKS `127.0.0.1:9050` for OnionSearch only; all breach/paste/Gravatar/
  phonsint calls are clearweb (they unset `ALL_PROXY`)
- phonsint wants E.164 (`+40…`); for a bare national number set
  `HEIMDALL_PHONE_COUNTRY_CODE`. `--allow-loud` is never passed, so modules that
  could send an SMS stay off
- Upstream health (checked 2026-12): OnionSearch (2023) and h8mail (2022) are
  unmaintained and kept only because nothing verified replaces them
- Skill-local `venv/` and `scripts/__pycache__/` are machine-local — do not share
- False positives possible — treat as leads
- Exit codes: `0` = ok / soft empty · `2` = intentional skip · other = failed (run continues)
