#!/usr/bin/env python3
"""Public GitHub hints for emails linked to a username (no login required).

Uses unauthenticated GitHub REST API (rate-limited ~60/hr). Best-effort:
  - users/<username> → public email if set
  - search/users?q=<username>
  - search/commits?q=author:<username> (extract commit author emails)

Usage: run_github_email_hints.py <username> <out_dir>
Env:
  HEIMDALL_GITHUB_TOKEN  optional PAT for higher rate limits (still free)
  HEIMDALL_GITHUB_SKIP=1 to skip entirely
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
UA = "heimdall-local/1.0 (public-osint)"
NOREPLY = re.compile(r"@users\.noreply\.github\.com$", re.I)


def http_get_json(url: str, token: str = "") -> dict | list | None:
    headers = {
        "User-Agent": UA,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        # Soft-fail all client/server HTTP errors (422 for dotted author: queries, etc.)
        if 400 <= e.code < 600:
            return None
        raise
    except Exception:  # noqa: BLE001
        return None


def add_sighting(
    sightings: list[dict],
    seen: set[tuple[str, str]],
    email: str,
    site: str,
    detail: str,
) -> None:
    email = (email or "").strip().lower()
    if not email or not EMAIL_RE.fullmatch(email):
        return
    if NOREPLY.search(email):
        return
    key = (email, site)
    if key in seen:
        return
    seen.add(key)
    sightings.append(
        {
            "email": email,
            "site": site,
            "kind": "github",
            "detail": detail,
        }
    )


def main() -> int:
    if len(sys.argv) < 3:
        print("Usage: run_github_email_hints.py <username> <out_dir>", file=sys.stderr)
        return 1

    if (os.environ.get("HEIMDALL_GITHUB_SKIP") or "").strip() in ("1", "true", "yes"):
        print("[github] SKIP: HEIMDALL_GITHUB_SKIP set", file=sys.stderr)
        out_dir = Path(sys.argv[2])
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "_skipped").write_text("github_skip\n", encoding="utf-8")
        return 2

    username = sys.argv[1].strip().lstrip("@")
    out_dir = Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    token = (os.environ.get("HEIMDALL_GITHUB_TOKEN") or "").strip()

    # Clear proxies — public HTTPS only
    for var in ("ALL_PROXY", "all_proxy", "HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy"):
        os.environ.pop(var, None)

    sightings: list[dict] = []
    seen: set[tuple[str, str]] = set()
    meta: dict = {"username": username, "ok": False, "errors": []}

    # Exact user profile
    user = http_get_json(f"https://api.github.com/users/{urllib.parse.quote(username)}", token)
    if isinstance(user, dict):
        meta["ok"] = True
        email = user.get("email") or ""
        if email:
            add_sighting(sightings, seen, email, "github:profile", f"users/{username}")
        bio = user.get("bio") or ""
        for m in EMAIL_RE.findall(bio):
            add_sighting(sightings, seen, m, "github:bio", f"users/{username}")
        blog = user.get("blog") or ""
        for m in EMAIL_RE.findall(blog):
            add_sighting(sightings, seen, m, "github:blog", f"users/{username}")

    # User search (may find similar logins with public emails)
    q = urllib.parse.urlencode({"q": username, "per_page": "5"})
    search = http_get_json(f"https://api.github.com/search/users?{q}", token)
    if isinstance(search, dict):
        for item in (search.get("items") or [])[:5]:
            login = item.get("login") or ""
            if not login:
                continue
            u2 = http_get_json(
                f"https://api.github.com/users/{urllib.parse.quote(login)}", token
            )
            if isinstance(u2, dict) and u2.get("email"):
                add_sighting(
                    sightings,
                    seen,
                    u2["email"],
                    "github:search",
                    f"users/{login}",
                )

    # Commit author emails (public)
    cq = urllib.parse.urlencode(
        {"q": f"author:{username}", "per_page": "10", "sort": "author-date"}
    )
    commits = http_get_json(f"https://api.github.com/search/commits?{cq}", token)
    if isinstance(commits, dict):
        for item in (commits.get("items") or [])[:10]:
            commit = item.get("commit") or {}
            author = commit.get("author") or {}
            email = author.get("email") or ""
            if email:
                add_sighting(
                    sightings,
                    seen,
                    email,
                    "github:commit",
                    f"author:{username}",
                )

    payload = {"meta": meta, "sightings": sightings, "count": len(sightings)}
    out_path = out_dir / "github_hints.json"
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "_exit_code").write_text("0", encoding="utf-8")
    print(f"[github] {len(sightings)} email sightings → {out_path}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
