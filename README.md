# Heimdall

![Heimdall offline OSINT dashboard preview](docs/dashboard-preview.png)

Heimdall looks up what the public internet knows about **a username, an email address, or a phone number** and puts everything it finds into one report page you open in your browser.

- It runs **on your own computer**. Nothing is uploaded anywhere.
- It is **free**. No accounts, no API keys, no subscriptions.
- You type **one command**, wait a few minutes, and open the report.

It does not do magic. It collects public signals and free breach indexes. A lot of what you get will be noise, false positives, or dead ends. That is normal.

---

## Before you start: rules

**You are responsible for how you use this.**

- Only look up things you are allowed to look up: yourself, accounts you own, work you are authorized to do.
- Do not use it to harass, stalk, or dox anyone.
- The report can contain leaked passwords and personal data. Keep it on your computer. Do not upload it, email it, or paste it into a chat.
- If you are not sure a use is legal where you live, do not run it.

This project was fully "vibecoded" with an LLM as a learning experiment. The authors and the model that wrote the code are not responsible for misuse.

---

## Install it (do this once)

Pick your computer:

- **Windows** → start at Step 1.
- **Linux** (Ubuntu, Debian, etc.) → skip to Step 2.
- **Mac** → not supported right now.

### Step 1 (Windows only): install Ubuntu inside Windows

Heimdall needs Linux. Windows can run Linux in a window; this is called WSL. You only set it up once.

1. Click the **Start** button, type `powershell`.
2. Right-click **Windows PowerShell** and choose **Run as administrator**. Click **Yes**.
3. A blue window opens. Type this and press **Enter**:

   ```powershell
   wsl --install
   ```

4. Wait until it finishes, then **restart your computer**.
5. After the restart, a window called **Ubuntu** opens by itself. (If it does not, click Start, type `ubuntu`, press Enter.)
6. It asks you to invent a **username** and a **password**. Type them and press Enter each time.
   - When you type the password, **nothing appears on screen**. That is normal. Keep typing and press Enter.
   - Remember this password. You need it in the next step.

From now on, every command in this guide is typed in the **Ubuntu** window, not in PowerShell.

> Tip: to paste into the Ubuntu window, **right-click** inside it.

### Step 2: install the basics

Copy this whole block, paste it into the Ubuntu window (or your Linux terminal), and press **Enter**. It asks for your password once.

```bash
sudo apt update
sudo apt install -y git curl python3 python3-venv python3-pip tor
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Now **close the window and open Ubuntu again**. (This makes the newly installed programs available.)

### Step 3: download Heimdall

```bash
git clone https://github.com/liviu-stefan-pit/heimdall.git
cd heimdall
```

### Step 4: install the search tools

```bash
bash .agents/skills/heimdall/scripts/setup_tools.sh
```

This takes a few minutes and prints a lot of text. When the last line says `OK`, you are done installing.

---

## Use it

Every time you want to use Heimdall:

1. Open **Ubuntu** (Windows) or your terminal (Linux).
2. Go into the Heimdall folder:

   ```bash
   cd heimdall
   ```

3. Run it with what you want to look up. Keep the `'quotes'` around it.

   ```bash
   bash heimdall.sh 'your_username'
   ```

   ```bash
   bash heimdall.sh 'you@example.com'
   ```

   ```bash
   bash heimdall.sh '+40712345678'
   ```

   Phone numbers must start with `+` and your country code (`+40` Romania, `+1` USA, `+44` UK, …).

4. **Wait.** Lines like `waiting on: maigret …` mean it is working, not stuck.

   | You searched for | Usual wait |
   | --- | --- |
   | Phone | under a minute |
   | Email | a few minutes |
   | Username | 5 to 15 minutes |

5. When it says `Finished`, it prints where the report is.

### Open the report

- **Windows:** the last lines Heimdall prints include a command starting with `explorer.exe`. Copy that line, paste it, press Enter. A normal Windows folder opens. Double-click **index.html**.
- **Linux:** open the file `dashboards/dashboard_<name>/index.html` in your browser.

The report is a normal web page that works offline.

---

## How to read the report

| Section | What it means |
| --- | --- |
| **Ranked emails** | Email addresses that seem linked to your target, most likely first |
| **Profiles** | Public profile details found (name, bio, links) |
| **Presence** | Websites where an account appears to exist |
| **Breaches** | Known data leaks that include the target. May show leaked passwords |
| **Pastes** | Public text dumps mentioning the target |
| **Sources** | Which tools ran, which were skipped, which failed |

Keep in mind:

- "An account exists" does **not** prove the person owns it. Treat every hit as a lead, not a fact.
- Common usernames (`alex`, `johndoe`) give huge piles of junk.
- If you see one of your own passwords in a breach, change it everywhere you used it.

---

## Using it through an AI editor (optional)

Heimdall is also an "agent skill". If you open the `heimdall` folder in **Cursor**, **Claude Code**, or **VS Code with Copilot**, you can type `/heimdall` or just ask the assistant to "run Heimdall on …". It runs the same commands for you.

Never paste passwords or the report contents into the chat.

---

## Keep it working

The websites Heimdall checks change all the time, and the tools it uses get fixed almost daily. If results look empty or broken, update the tools:

```bash
cd heimdall
git pull
HEIMDALL_UPDATE=1 bash .agents/skills/heimdall/scripts/setup_tools.sh
```

---

## Something went wrong?

| What you see | What to do |
| --- | --- |
| `command not found: uv` | You skipped "close the window and open Ubuntu again" in Step 2. Do that, then repeat Step 4 |
| `No such file or directory` | You are not in the Heimdall folder. Type `cd ~/heimdall` and try again |
| It looks frozen | If it still prints `waiting on: …` it is working. Usernames can take 15 minutes |
| Report is almost empty | Normal for a target with little public footprint. Also try the update command above |
| Phone search is skipped | Write the number with `+` and country code, like `+40712345678` |
| `Tor not ready` warning | Harmless. Only the dark-web search is skipped; everything else runs |
| Windows: `wsl --install` does nothing | Update Windows, then try again. Details: https://learn.microsoft.com/en-us/windows/wsl/install |

If you open an issue, include your system (Windows + WSL or Linux) and the file `dashboards/dashboard_<name>/_collect_log.txt` **with personal data removed**.

---

## Safety, in plain words

1. **The report is sensitive.** It can contain leaked passwords, emails and phone numbers. It stays in the `dashboards/` folder on your computer and is never uploaded or added to git.
2. **Your passwords are not sent anywhere.** When Heimdall checks whether a leaked password is known, only a small scrambled fragment leaves your machine (k-anonymity).
3. **Websites see your IP address** when Heimdall queries them, like when you browse. Only the dark-web search goes through Tor.
4. **Phone checks are silent.** Heimdall never uses checks that could send an SMS to the number.
5. **Extra tools that need your own logins are off** unless you turn them on (see below).

More detail: [SECURITY.md](SECURITY.md).

---

# For advanced users

Everything below is optional.

## What runs for each search

| Type | Default collectors |
| --- | --- |
| Username | Maigret, user-scanner, free breach APIs (+ pastes), GitHub email hints, OnionSearch (background), then Gmail/Yahoo email guesses checked with user-scanner |
| Email | user-scanner, Gravatar, breach APIs (+ pastes), username pivots |
| Phone | PhoneInfoga, phonsint, breach APIs (+ pastes) |

**Free breach / paste APIs (no key):** XposedOrNot, Hudson Rock, LeakCheck public, ProxyNova COMB, psbdmp.ws.

**Password corpus checks (k-anon):** XposedOrNot + Have I Been Pwned Pwned Passwords.

**Opt-in:** Holehe, Sherlock, sn0int, GHunt, h8mail, local accounts import.

`heimdall.sh` is a shortcut for these two commands:

```bash
bash .agents/skills/heimdall/scripts/collect_all.sh '<target>'
python3 .agents/skills/heimdall/scripts/build_report.py '<slug>'
```

Collector exit codes: `0` ok or empty · `2` intentional skip · anything else failed (the run continues).

## Settings

Copy `.env.example` to `.env` and edit it. Heimdall loads `.env` automatically. Common settings:

| Variable | Meaning |
| --- | --- |
| `HEIMDALL_PARALLEL` | Max tools running at once (default 6) |
| `HEIMDALL_TOOL_TIMEOUT` | Seconds allowed per tool (default 180) |
| `HEIMDALL_TOOL_TIMEOUT_MAIGRET` | Maigret's own limit (default 300) |
| `HEIMDALL_USE_HOLEHE` | `1` to also install and run Holehe (unmaintained upstream) |
| `HEIMDALL_USE_SHERLOCK` | `1` to also run Sherlock (slow, overlaps Maigret) |
| `HEIMDALL_USE_SN0INT` | `1` if you installed `sn0int` yourself |
| `HEIMDALL_UPDATE` | `1` when running setup: update the downloaded tools |
| `HEIMDALL_PHONE_COUNTRY_CODE` | Country code for numbers typed without `+` (e.g. `40`) |
| `HEIMDALL_ONION_TIMEOUT` | Seconds allowed for the dark-web search |
| `HEIMDALL_PASTE_LIMIT` | Max paste hits kept |
| `HEIMDALL_GITHUB_TOKEN` | Optional GitHub token (higher rate limit) |
| `HEIMDALL_ACCOUNTS_FILE` | Your own password-manager / browser export to include |
| `HAKARMAN_BREACH_DIR` | Local breach files for h8mail |
| `HEIMDALL_INSTALL_GHUNT` / `HEIMDALL_INSTALL_H8MAIL` | Install these login-based tools |

## Known limits

- Free APIs change, rate-limit, or break without notice.
- Holehe (2024), OnionSearch (2023) and h8mail (2022) are no longer maintained upstream; expect them to decay. Holehe is off by default.
- OnionSearch needs Tor on `127.0.0.1:9050`; without it the dark-web search is skipped.
- Native Windows (PowerShell/CMD) is not supported; use WSL as described above. Clone into the WSL home folder, not under `/mnt/c/...`.
- This is vibecoded glue. Expect rough edges.

## Repository layout

```text
heimdall.sh                  # one-command launcher
.agents/skills/heimdall/     # the skill (SKILL.md, scripts/, templates/)
.cursor|claude|github/skills/heimdall  # links so each editor finds the skill
.env.example                 # optional settings (copy to .env)
AGENTS.md                    # pointer + safety notes for AI agents
CREDITS.md                   # full attribution
dashboards/                  # your reports — local only, never committed
maigret/, user-scanner/, …   # tools downloaded by setup — never committed
```

## Credits

Heimdall is glue. The useful work belongs to the upstream projects and free APIs. Full list: **[CREDITS.md](CREDITS.md)**.

- [Maigret](https://github.com/soxoj/maigret) — username search and profile extraction
- [user-scanner](https://github.com/kaifcodec/user-scanner) — username and email scanning
- [phonsint](https://github.com/kaifcodec/phonsint) — phone account-existence checks
- [PhoneInfoga](https://github.com/sundowndev/phoneinfoga) — phone number information
- [OnionSearch](https://github.com/megadose/OnionSearch) — dark-web search through Tor
- [Sherlock](https://github.com/sherlock-project/sherlock), [Holehe](https://github.com/megadose/holehe), [GHunt](https://github.com/mxrch/GHunt), [h8mail](https://github.com/khast3x/h8mail), [sn0int](https://github.com/kpcyrd/sn0int) — optional
- [Tor](https://www.torproject.org/)
- Free APIs: [XposedOrNot](https://xposedornot.com/), [Hudson Rock](https://www.hudsonrock.com/), [LeakCheck](https://leakcheck.io/), [ProxyNova COMB](https://www.proxynova.com/tools/comb/), [psbdmp](https://psbdmp.ws/), [Have I Been Pwned Passwords](https://haveibeenpwned.com/Passwords), [Gravatar](https://en.gravatar.com/site/implement/profiles/)

## Contributing

- Keep the default install free, keyless, and soft-failing.
- Do not add paid APIs or tools that need accounts by default.
- Never commit sample reports with real personal data.

## License

MIT — [LICENSE](LICENSE). Upstream tools keep their own licenses.
