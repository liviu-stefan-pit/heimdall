#!/usr/bin/env python3
"""Classify a Heimdall target as email, phone, or username and emit a slug."""

from __future__ import annotations

import json
import re
import sys

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
# Digits with optional leading +, spaces, dashes, parens — at least 7 digits
PHONE_RE = re.compile(r"^\+?[\d\s().-]{7,}$")


def classify(raw: str) -> dict:
    target = raw.strip()
    if not target or "/" in target or ".." in target:
        raise SystemExit(f"Invalid target: {raw!r}")

    if EMAIL_RE.fullmatch(target.lower()):
        email = target.lower()
        slug = email.replace("@", "_at_")
        return {"type": "email", "target": email, "slug": slug, "query": email}

    digits = re.sub(r"[^\d+]", "", target)
    if PHONE_RE.fullmatch(target) and len(re.sub(r"\D", "", digits)) >= 7:
        # Normalize display; keep + if present
        phone = digits if digits.startswith("+") else digits
        # Prefer E.164-ish with + when user supplied it or long international
        if target.strip().startswith("+") and not phone.startswith("+"):
            phone = "+" + phone
        slug = phone.replace("+", "plus_")
        return {"type": "phone", "target": phone, "slug": slug, "query": phone}

    username = target.lstrip("@").strip()
    if not username or "/" in username or ".." in username:
        raise SystemExit(f"Invalid username: {raw!r}")
    return {
        "type": "username",
        "target": username,
        "slug": username,
        "query": username,
    }


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: detect_target.py <target>", file=sys.stderr)
        return 1
    info = classify(sys.argv[1])
    print(json.dumps(info, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
