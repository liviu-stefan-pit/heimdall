#!/usr/bin/env python3
"""Generate candidate emails from a username for presence confirmation (user-scanner; Holehe opt-in).

Usage: generate_email_candidates.py <username> <out_dir>
Env:
  HEIMDALL_EMAIL_DOMAINS   comma-separated domains (default: gmail.com,yahoo.com)
  HEIMDALL_EMAIL_CANDIDATE_LIMIT  max candidates (default 2)
  HEIMDALL_EMAIL_STRIP_VARIANTS=1  also try local-part without trailing digits
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

DEFAULT_DOMAINS = "gmail.com,yahoo.com"

LOCAL_RE = re.compile(r"^[A-Za-z0-9._+-]+$")


def sanitize_local(username: str) -> str:
    u = username.strip().lower()
    if u.startswith("@"):
        u = u[1:]
    u = re.sub(r"[^a-z0-9._+-]+", ".", u)
    u = re.sub(r"\.{2,}", ".", u).strip(".")
    return u


def domains_from_env() -> list[str]:
    raw = (os.environ.get("HEIMDALL_EMAIL_DOMAINS") or DEFAULT_DOMAINS).strip()
    out: list[str] = []
    seen: set[str] = set()
    for part in raw.split(","):
        d = part.strip().lower()
        if not d or d in seen:
            continue
        seen.add(d)
        out.append(d)
    return out


def main() -> int:
    if len(sys.argv) < 3:
        print("Usage: generate_email_candidates.py <username> <out_dir>", file=sys.stderr)
        return 1

    username = sys.argv[1].strip()
    out_dir = Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)

    limit = int(os.environ.get("HEIMDALL_EMAIL_CANDIDATE_LIMIT", "2") or "2")
    local = sanitize_local(username)
    if not local or not LOCAL_RE.match(local) or "@" in username:
        payload = {
            "username": username,
            "local_part": local,
            "candidates": [],
            "skipped": "invalid_or_email_input",
        }
        (out_dir / "candidates.json").write_text(
            json.dumps(payload, indent=2), encoding="utf-8"
        )
        (out_dir / "candidates.txt").write_text("", encoding="utf-8")
        print(f"[candidates] skip: invalid local-part from {username!r}", file=sys.stderr)
        return 2

    domains = domains_from_env()
    candidates: list[str] = []
    for d in domains:
        if len(candidates) >= limit:
            break
        candidates.append(f"{local}@{d}")

    # Opt-in only: stripped trailing-digit variants
    strip_on = (os.environ.get("HEIMDALL_EMAIL_STRIP_VARIANTS") or "").strip().lower() in (
        "1",
        "true",
        "yes",
    )
    if strip_on:
        stripped = re.sub(r"\d+$", "", local).rstrip("._+-")
        if stripped and stripped != local and len(stripped) >= 3:
            for d in domains:
                if len(candidates) >= limit:
                    break
                email = f"{stripped}@{d}"
                if email not in candidates:
                    candidates.append(email)

    candidates = candidates[:limit]
    payload = {
        "username": username,
        "local_part": local,
        "domains": domains,
        "limit": limit,
        "candidates": candidates,
    }
    (out_dir / "candidates.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "candidates.txt").write_text(
        "\n".join(candidates) + ("\n" if candidates else ""), encoding="utf-8"
    )
    print(f"[candidates] {len(candidates)} → {out_dir / 'candidates.json'}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
