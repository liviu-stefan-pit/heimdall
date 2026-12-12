# Heimdall

![Heimdall offline OSINT dashboard preview](docs/dashboard-preview.png)

Local-only OSINT dossier skill for **Cursor**, **Claude Code**, and **VS Code / GitHub Copilot**.

Heimdall takes a **username**, **email**, or **phone number**, runs free collectors on your machine, merges the results into `dossier.json`, and builds an offline HTML dashboard under `dashboards/dashboard_<slug>/`.

It does not sell you “full identity resolution.” It aggregates public signals and free breach indexes. A lot of what you get will be noise, false positives, or dead ends. That is normal.

---

## Intent and responsibility

This project was **completely vibecoded** with an LLM. The goal was to learn whether an agent could wire together existing free OSINT tools into a usable local workflow — not to build stalking software, not to harm anyone, and not to promise investigative magic.

**You are responsible for how you use it.**

- Only investigate targets you are legally allowed to investigate (yourself, systems you own, work you are authorized to do, etc.).
- Do not use this to harass, stalk, dox, or break platform terms of service.
- Do not commit, push, upload, or paste dossiers / passwords / session cookies into public places or chat.
- The authors and the model that wrote the code are not responsible for misuse.

If you are not sure whether a use case is legal where you live, do not run it.

---

## What Heimdall is (and is not)

**Is**

- A repo-local **agent skill** (instructions + scripts) that orchestrates other open-source tools and free HTTP APIs
- A parallel collector with timeouts, soft skips, and a merge step
- An offline HTML report for browsing findings on your own disk

**Is not**

- A SaaS, paid breach broker, or “people search” product
- A guarantee that a hit means ownership (Holehe / presence tools prove *an account may exist*, not that *this person owns it*)
- Magically accurate across common names (`johndoe` will explode with junk)
- Fully supported as native Windows software (use **WSL2** — see below)

---

## How the skill is discovered

Canonical files live here:

```text
.agents/skills/heimdall/
```

Symlinks for editor discovery:

| Editor | Path |
| --- | --- |
| Cursor | `.cursor/skills/heimdall` |
| Claude Code | `.claude/skills/heimdall` |
| VS Code + Copilot | `.github/skills/heimdall` (also reads `.agents` / `.claude`) |

Open **this repository root** as the workspace. Then invoke `/heimdall` or ask the agent to run Heimdall.

`AGENTS.md` at the repo root points agents at the skill and the safety rules.

---

## Security concerns (read this)

1. **Output is sensitive.** Dashboards can contain plaintext password samples from public leak indexes, recovery hints, emails, phones, and profile data. `dashboards/` is gitignored for a reason. Do not commit or share it.
2. **Password checks are k-anonymous.** Heimdall never sends plaintext passwords to HIBP or XposedOrNot. Only a hash prefix leaves the machine. Still: treat any recovered password as compromised and rotate it elsewhere.
3. **Secrets stay local.** Put tokens/cookies in a gitignored `.env`. Never paste session IDs or passwords into the agent chat.
4. **Tor is only for OnionSearch.** Clearweb APIs (breach APIs, Gravatar, user-scanner, etc.) intentionally unset proxy env vars so they do not go through Tor.
5. **Opt-in auth tools.** GHunt (Google cookies) and h8mail (local breach corpora) are **not** installed by default. Enable them only if you understand what you are giving them.
6. **Third-party sites will see your IP** (or Tor exit, for onion search). Rate limits and bans are possible.
7. **False positives.** Presence hits, paste matches, and fuzzy COMB lines are leads — not proof.

---

## Real limitations

- Common usernames produce huge, mostly useless result sets.
- Free APIs change, rate-limit, or break without notice (`psbdmp`, LeakCheck, HudsonRock, etc.).
- Maigret / user-scanner / Sherlock can take **many minutes**. A username run often lands in the **5–15+ minute** range depending on network and timeouts.
- Sherlock is slow and overlaps Maigret — off by default.
- Holehe has had no upstream commits since 2024 — off by default (`HEIMDALL_USE_HOLEHE=1`). OnionSearch (2023) and h8mail (2022) are also unmaintained upstream; expect decay.
- Cloned tools only update when you re-run setup with `HEIMDALL_UPDATE=1`.
- OnionSearch needs a working Tor SOCKS port (`127.0.0.1:9050`). If Tor is down, onion search is skipped; the rest continues.
- Phone path needs a parseable number (or `HEIMDALL_PHONE_COUNTRY_CODE`).
- Windows: scripts are Bash; PhoneInfoga download in setup targets Linux. Use **WSL2**.
- This is vibecoded glue. Expect rough edges. Soft-fail is preferred over crashing the whole run, but bugs exist.

---

## Runtime expectations

| Phase | What happens | Typical time |
| --- | --- | --- |
| `setup_tools.sh` | Clones tools, creates venvs, tries to start Tor | several minutes first run |
| Username collect | Maigret (often longest) + scanners + breach APIs + email candidate checks | often 5–15+ minutes |
| Email collect | user-scanner + Gravatar + breach APIs + optional pivots | several minutes |
| Phone collect | PhoneInfoga + phonsint + breach APIs | usually shorter |
| Merge / dashboard | JSON merge + optional k-anon password corpus checks | seconds to a few minutes if many passwords |

Heartbeats like `waiting on: maigret …` mean it is still working, not frozen.

Default per-tool wall clock is ~180s (Maigret defaults higher, ~300s). Adjust with env vars if needed.

---

## Repository layout

```text
.agents/skills/heimdall/     # skill (SKILL.md, scripts/, templates/)
.cursor|claude|github/skills/heimdall  # symlinks → .agents/...
.env.example                 # optional flags (copy to .env)
.gitignore                   # blocks dashboards, secrets, tool clones, venvs
AGENTS.md                    # short agent pointer + safety notes
CREDITS.md                   # full attribution links
LICENSE                      # MIT
dashboards/                  # created at runtime — local only, gitignored
maigret/, user-scanner/, …   # created by setup — gitignored
```

---

## Prerequisites

### Linux (native — recommended)

Install these system packages (names vary slightly by distro):

- `git`
- `curl`
- `python3` (3.10+ recommended) and `python3-venv`
- `bash`
- Optional but useful: `tor` (system package) **or** let Heimdall download a portable Tor bundle
- Optional: [`uv`](https://github.com/astral-sh/uv) (fast Python package installs — setup prefers it)

**Debian / Ubuntu example:**

```bash
sudo apt update
sudo apt install -y git curl python3 python3-venv python3-pip tor
# optional: install uv
curl -LsSf https://astral.sh/uv/install.sh | sh
```

**Fedora example:**

```bash
sudo dnf install -y git curl python3 python3-pip tor
# install uv as above if desired
```

**Arch example:**

```bash
sudo pacman -S --needed git curl python python-pip tor
```

Verify:

```bash
git --version
python3 --version
curl --version
command -v uv || echo "uv missing (setup can still try python -m venv)"
```

### Windows (via WSL2 — required path)

Native PowerShell/CMD is **not** a supported primary path. The collectors are Bash scripts; setup downloads a **Linux** PhoneInfoga binary; Tor handling assumes a Unix environment.

1. Install **WSL2** and a Linux distro (Ubuntu is fine):  
   https://learn.microsoft.com/en-us/windows/wsl/install
2. Open the Ubuntu (or other) WSL terminal.
3. Follow the **Linux** install steps below *inside WSL*.
4. Clone the repo into the WSL filesystem (e.g. `~/prod/heimdall`), not only under `/mnt/c/...`, for fewer permission/performance issues.
5. Open that WSL folder in Cursor / VS Code / Claude (`code .` / Remote-WSL if you use VS Code).

If you refuse WSL: you are on your own. Expect broken `setup_tools.sh`, wrong binaries, and path pain.

---

## Step-by-step installation

### 1. Clone this repository

```bash
git clone https://github.com/liviu-stefan-pit/heimdall.git
cd heimdall
```

Confirm the skill exists:

```bash
ls .agents/skills/heimdall/SKILL.md
ls -l .cursor/skills/heimdall .claude/skills/heimdall .github/skills/heimdall
```

### 2. Optional config

```bash
cp .env.example .env
# edit .env if you need tokens, timeouts, opt-in installs, etc.
```

Load it in your shell when running manually:

```bash
set -a; source .env; set +a
```

Agents that respect dotenv may load `.env` themselves — still keep secrets out of chat.

### 3. Install collectors (first run)

From the **repo root**:

```bash
bash .agents/skills/heimdall/scripts/setup_tools.sh
```

What this does (high level):

- Tries to ensure Tor SOCKS on `127.0.0.1:9050` (system Tor or portable bundle under `tor-bin/`)
- Clones and venv-installs: Maigret, OnionSearch, user-scanner, phonsint
- Downloads PhoneInfoga Linux binary into `phoneinfoga/`
- Creates a small Heimdall helper venv (e.g. `pycryptodome` for k-anon checks)
- Skips GHunt / h8mail / Holehe unless you set their flags
- Optionally clones Sherlock if `HEIMDALL_USE_SHERLOCK=1`

First setup needs network and can take several minutes. Re-running is mostly idempotent.

To pull upstream fixes into the already-cloned tools (their site modules break and get fixed constantly):

```bash
HEIMDALL_UPDATE=1 bash .agents/skills/heimdall/scripts/setup_tools.sh
```

### 4. Open the repo in your editor

- **Cursor:** File → Open Folder → this repo → use `/heimdall` or ask the agent
- **Claude Code:** open the repo; skill should appear under `.claude/skills/heimdall`
- **VS Code + Copilot:** open the repo; skill under `.github/skills/heimdall` / `.agents/skills/heimdall`

### 5. Run a collect

Via agent: ask Heimdall to investigate a target you are allowed to check.

Or manually from repo root:

```bash
bash .agents/skills/heimdall/scripts/collect_all.sh 'your_target'
python3 .agents/skills/heimdall/scripts/build_report.py '<slug>'
```

`<slug>` is usually a filesystem-safe form of the target (printed at the end of collect).

Open locally:

```text
dashboards/dashboard_<slug>/index.html
```

Use a local browser or a tiny local HTTP server. Do not host that folder publicly.

---

## What runs for each target type

| Type | Default collectors |
| --- | --- |
| Username | Maigret, user-scanner, free breach APIs (+ pastes), GitHub email hints, OnionSearch (bg), then Gmail/Yahoo email candidates checked with user-scanner |
| Email | user-scanner, Gravatar, breach APIs (+ pastes), optional username pivots |
| Phone | PhoneInfoga, phonsint, breach APIs (+ pastes) |

**Free breach / paste / stealer APIs (no key):** XposedOrNot (email), HudsonRock, LeakCheck public, ProxyNova COMB, psbdmp.ws.

**Password corpus checks (k-anon):** XposedOrNot + Have I Been Pwned Pwned Passwords range API.

**Opt-in / optional:** Holehe, Sherlock, sn0int, GHunt, h8mail, local accounts import file.

Exit convention for collectors: `0` = ok / soft empty · `2` = intentional skip · other = failed (run continues when possible).

---

## Useful environment variables

See `.env.example` for the full commented list. Common ones:

| Variable | Meaning |
| --- | --- |
| `HEIMDALL_PARALLEL` | Max parallel tools (default 6) |
| `HEIMDALL_TOOL_TIMEOUT` | Global per-tool timeout seconds |
| `HEIMDALL_TOOL_TIMEOUT_MAIGRET` | Maigret timeout (default 300) |
| `HEIMDALL_USE_SHERLOCK` | `1` to also run Sherlock |
| `HEIMDALL_USE_HOLEHE` | `1` to also install/run Holehe (stale upstream) |
| `HEIMDALL_UPDATE` | `1` when running setup: pull upstream fixes for cloned tools |
| `HEIMDALL_USE_SN0INT` | `1` if `sn0int` is installed on PATH |
| `HEIMDALL_ONION_TIMEOUT` | OnionSearch wall clock |
| `HEIMDALL_PASTE_LIMIT` | Max paste hits kept |
| `HEIMDALL_PHONE_COUNTRY_CODE` | Help parse bare national numbers |
| `HEIMDALL_GITHUB_TOKEN` | Optional GitHub API token (higher rate limit) |
| `HAKARMAN_BREACH_DIR` | Local breach files for h8mail |
| `HEIMDALL_ACCOUNTS_FILE` | Local password-manager / browser export |
| `HEIMDALL_INSTALL_GHUNT` / `HEIMDALL_INSTALL_H8MAIL` | Opt-in installs |

---

## Troubleshooting

| Symptom | What to try |
| --- | --- |
| Tor / OnionSearch skipped | Install `tor`, or re-run setup; check `ss -ltn \| grep 9050` |
| Maigret “hangs” | Wait for heartbeats; raise `HEIMDALL_TOOL_TIMEOUT_MAIGRET`; check network |
| `psbdmp` empty / DNS errors | Soft-fail is expected when the host is unreachable |
| Phone tools skip | Install PhoneInfoga via setup; set `HEIMDALL_PHONE_COUNTRY_CODE` |
| Windows path nonsense | Use WSL2 and a Linux clone path |
| Editor does not see the skill | Confirm you opened the **repo root**, not a subfolder; check the symlink paths |
| Accidentally almost committed a dossier | `dashboards/` should be ignored — verify `git status` before commit |

---

## Credits and third-party tools

Heimdall is glue. The useful work belongs to the upstream projects and free APIs. Full list with links: **[CREDITS.md](CREDITS.md)**.

Major building blocks:

- [Maigret](https://github.com/soxoj/maigret) — username presence / profile extraction  
- [phonsint](https://github.com/kaifcodec/phonsint) — phone existence checks  
- [OnionSearch](https://github.com/megadose/OnionSearch) — dark-web search via Tor  
- [user-scanner](https://github.com/kaifcodec/user-scanner) — username/email scanning  
- [PhoneInfoga](https://github.com/sundowndev/phoneinfoga) — phone OSINT  
- [Sherlock](https://github.com/sherlock-project/sherlock) — optional username hunt  
- [Holehe](https://github.com/megadose/holehe) — optional email → site registration checks (stale upstream)  
- [GHunt](https://github.com/mxrch/GHunt) — optional Google account OSINT (cookies)  
- [h8mail](https://github.com/khast3x/h8mail) — optional local breach hunting  
- [sn0int](https://github.com/kpcyrd/sn0int) — optional (must install yourself)  
- [Tor](https://www.torproject.org/) — SOCKS for OnionSearch  
- Free APIs: [XposedOrNot](https://xposedornot.com/), [Hudson Rock](https://www.hudsonrock.com/), [LeakCheck](https://leakcheck.io/), [ProxyNova COMB](https://www.proxynova.com/tools/comb/), [psbdmp](https://psbdmp.ws/), [Have I Been Pwned Passwords](https://haveibeenpwned.com/Passwords), [Gravatar](https://en.gravatar.com/site/implement/profiles/)

Respect each project’s license and terms. Heimdall’s own code in this repo is MIT (see [LICENSE](LICENSE)).

---

## Contributing / expectations

- Prefer fixes that keep default installs **keyless** and soft-failing.
- Do not add paid APIs or tools that require accounts by default.
- Do not commit sample dossiers with real PII.
- If you open an issue, include OS, whether you used WSL, and the collector log snippet from `dashboards/dashboard_<slug>/_collect_log.txt` **with secrets redacted**.

---

## License

MIT — [LICENSE](LICENSE). Upstream tools remain under their own licenses.
