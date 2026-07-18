#!/usr/bin/env python3
"""Parse Bitwarden / Chrome / generic account exports into accounts.json.

Supported:
  - Bitwarden JSON ({"items":[{"login":{"username","uris":[{"uri"}]}}]})
  - Chrome/CSV with columns: name,url,username (password ignored for presence)
  - Generic CSV: domain|site,username|email
  - Generic JSON list: [{site|domain, username|email, url?}]

Usage: import_local_accounts.py <input> <output.json>
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from urllib.parse import urlparse


def domain_from_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return ""
    if "://" not in url:
        url = "https://" + url
    try:
        host = urlparse(url).hostname or ""
    except Exception:
        return ""
    return host.lower().lstrip(".")


def from_bitwarden(data: dict) -> list[dict]:
    out = []
    for item in data.get("items") or []:
        if not isinstance(item, dict):
            continue
        login = item.get("login") or {}
        if not isinstance(login, dict):
            continue
        username = login.get("username") or ""
        uris = login.get("uris") or []
        site = item.get("name") or ""
        url = ""
        if uris and isinstance(uris[0], dict):
            url = uris[0].get("uri") or ""
            site = site or domain_from_url(url)
        if not site and not username:
            continue
        out.append({"site": site or domain_from_url(url), "url": url, "username": username})
    return out


def from_list(rows: list) -> list[dict]:
    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        site = row.get("site") or row.get("domain") or row.get("name") or domain_from_url(row.get("url") or "")
        username = row.get("username") or row.get("email") or row.get("login") or ""
        url = row.get("url") or ""
        if site or username:
            out.append({"site": site, "url": url, "username": username})
    return out


def from_csv(path: Path) -> list[dict]:
    out = []
    with path.open(newline="", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f)
        for row in reader:
            # Chrome: name, url, username, password
            url = row.get("url") or row.get("URI") or row.get("uri") or ""
            site = (
                row.get("name")
                or row.get("site")
                or row.get("domain")
                or row.get("Name")
                or domain_from_url(url)
            )
            username = (
                row.get("username")
                or row.get("Username")
                or row.get("email")
                or row.get("login")
                or ""
            )
            if site or username:
                out.append({"site": site, "url": url, "username": username})
    return out


def main() -> int:
    if len(sys.argv) != 3:
        print("Usage: import_local_accounts.py <input> <output.json>", file=sys.stderr)
        return 1
    src = Path(sys.argv[1])
    dest = Path(sys.argv[2])
    if not src.is_file():
        print(f"Missing file: {src}", file=sys.stderr)
        return 1

    accounts: list[dict] = []
    if src.suffix.lower() == ".json":
        data = json.loads(src.read_text(encoding="utf-8", errors="replace"))
        if isinstance(data, dict) and "items" in data:
            accounts = from_bitwarden(data)
        elif isinstance(data, list):
            accounts = from_list(data)
        elif isinstance(data, dict) and "accounts" in data:
            accounts = from_list(data["accounts"])
        else:
            print("Unrecognized JSON shape", file=sys.stderr)
            return 1
    else:
        accounts = from_csv(src)

    # Drop password fields if any slipped in
    clean = []
    for a in accounts:
        clean.append(
            {
                "site": a.get("site") or "",
                "url": a.get("url") or "",
                "username": a.get("username") or "",
            }
        )

    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps({"accounts": clean, "count": len(clean)}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"local_import: {len(clean)} accounts → {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
