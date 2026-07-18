#!/usr/bin/env python3
"""XposedOrNot k-anonymity password check (Keccak-512 prefix only).

Never sends plaintext. Returns whether the password appears in the known corpus.
"""

from __future__ import annotations

import hashlib
import json
import urllib.request
from typing import Optional

UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
TIMEOUT = 12


def keccak512_hex(password: str) -> Optional[str]:
    try:
        from Crypto.Hash import keccak  # type: ignore

        k = keccak.new(digest_bits=512)
        k.update(password.encode("utf-8", errors="replace"))
        return k.hexdigest()
    except Exception:
        return None


def check_password_exposed(password: str) -> dict:
    """Return {ok, exposed, prefix, error?} without ever transmitting plaintext."""
    if not password:
        return {"ok": False, "exposed": None, "error": "empty"}
    digest = keccak512_hex(password)
    if not digest:
        return {"ok": False, "exposed": None, "error": "keccak_unavailable"}
    prefix = digest[:10]
    url = f"https://passwords.xposedornot.com/v1/pass/anon/{prefix}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        data = json.loads(raw)
        # API shapes vary; treat non-empty match lists / explicit flags as exposed
        exposed = False
        if isinstance(data, dict):
            if data.get("Error") or data.get("error"):
                # "not found" style errors → not exposed
                err = str(data.get("Error") or data.get("error") or "").lower()
                if "not" in err and "found" in err:
                    exposed = False
                else:
                    return {"ok": True, "exposed": False, "prefix": prefix, "raw_keys": list(data.keys())}
            elif data.get("password") or data.get("Passwords") or data.get("anon"):
                exposed = True
            elif data.get("count") or data.get("found"):
                exposed = bool(data.get("count") or data.get("found"))
            else:
                # any structured hit beyond empty
                exposed = bool(data) and "message" not in {k.lower() for k in data.keys()}
        return {"ok": True, "exposed": bool(exposed), "prefix": prefix}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "exposed": None, "prefix": prefix, "error": f"{type(exc).__name__}: {exc}"}


def check_password_hibp(password: str) -> dict:
    """Have I Been Pwned 'Pwned Passwords' range check (SHA-1 k-anonymity).

    Sends only the first 5 hex chars of the SHA-1 digest to the free, keyless
    range API and matches the suffix locally. Returns {ok, exposed, count,
    prefix, error?} and never transmits the plaintext password.
    """
    if not password:
        return {"ok": False, "exposed": None, "count": 0, "error": "empty"}
    digest = hashlib.sha1(password.encode("utf-8", errors="replace")).hexdigest().upper()
    prefix, suffix = digest[:5], digest[5:]
    url = f"https://api.pwnedpasswords.com/range/{prefix}"
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": UA, "Add-Padding": "true"},
        )
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        count = 0
        for line in raw.splitlines():
            if ":" not in line:
                continue
            hash_suffix, _, cnt = line.partition(":")
            if hash_suffix.strip().upper() == suffix:
                try:
                    count = int(cnt.strip())
                except ValueError:
                    count = 0
                break
        return {"ok": True, "exposed": count > 0, "count": count, "prefix": prefix}
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "exposed": None,
            "count": 0,
            "prefix": prefix,
            "error": f"{type(exc).__name__}: {exc}",
        }
