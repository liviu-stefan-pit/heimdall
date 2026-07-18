#!/usr/bin/env python3
"""Gravatar public profile lookup for an email (free, no key, no login).

Gravatar exposes a public JSON profile for any email whose owner created a
Gravatar account: https://gravatar.com/<md5>.json where <md5> is the MD5 of the
lowercased, trimmed email. It can reveal a display name, location, linked
social accounts, alternate emails/phones and an avatar — a cheap, high-signal
lead for the email path. Missing profiles (404) are a clean skip.

Usage: run_gravatar.py <email> <out_dir>
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
UA = "heimdall-local/1.0 (public-osint)"
TIMEOUT = 15


def gravatar_hash(email: str) -> str:
    return hashlib.md5(email.strip().lower().encode("utf-8")).hexdigest()


def http_get_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    return json.loads(raw) if raw else None


def main() -> int:
    if len(sys.argv) != 3:
        print("Usage: run_gravatar.py <email> <out_dir>", file=sys.stderr)
        return 1

    email = sys.argv[1].strip().lower()
    out_dir = Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)

    if not EMAIL_RE.fullmatch(email):
        print(f"[gravatar] SKIP: not an email: {email!r}", file=sys.stderr)
        (out_dir / "_skipped").write_text("not_email\n", encoding="utf-8")
        return 2

    # Public HTTPS only — never via Tor
    for var in ("ALL_PROXY", "all_proxy", "HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy"):
        os.environ.pop(var, None)

    h = gravatar_hash(email)
    entry = None
    for url in (f"https://gravatar.com/{h}.json", f"https://en.gravatar.com/{h}.json"):
        try:
            data = http_get_json(url)
        except Exception:  # noqa: BLE001 - 404 / network → no profile
            data = None
        if isinstance(data, dict) and data.get("entry"):
            entries = data["entry"]
            entry = entries[0] if isinstance(entries, list) and entries else None
            if entry:
                break

    if not isinstance(entry, dict):
        print(f"[gravatar] no public profile for {email}", file=sys.stderr)
        (out_dir / "gravatar.json").write_text(
            json.dumps({"email": email, "hash": h, "found": False}, indent=2),
            encoding="utf-8",
        )
        (out_dir / "_skipped").write_text("no_profile\n", encoding="utf-8")
        return 2

    payload = {"email": email, "hash": h, "found": True, "entry": entry}
    (out_dir / "gravatar.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    accounts = entry.get("accounts") or []
    print(
        f"[gravatar] profile found for {email}: "
        f"{entry.get('displayName') or entry.get('preferredUsername') or '?'} "
        f"({len(accounts)} linked account(s))",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
