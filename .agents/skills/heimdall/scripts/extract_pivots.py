#!/usr/bin/env python3
"""Derive username pivot candidates from email + early collector outputs.

Writes raw/pivots.json used by collect_all.sh for Sherlock/Maigret/user-scanner.

Usage: extract_pivots.py <dash_dir> [--limit 3]
Env: HEIMDALL_PIVOT_LIMIT (default 3)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

USER_RE = re.compile(r"^[A-Za-z0-9._-]{3,32}$")


def load_json(path: Path):
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except json.JSONDecodeError:
        return None


def clean_username(s: str) -> str:
    s = (s or "").strip().lstrip("@")
    if "@" in s:
        s = s.split("@", 1)[0]
    s = s.strip().lower()
    if not USER_RE.match(s):
        return ""
    # skip ultra-generic
    if s in {"admin", "user", "test", "info", "mail", "contact", "noreply"}:
        return ""
    return s


def from_holehe(raw: Path) -> list[str]:
    data = load_json(raw / "holehe" / "results.json")
    sites = []
    if isinstance(data, dict):
        sites = data.get("sites") or []
    elif isinstance(data, list):
        sites = data
    out = []
    for s in sites:
        if not isinstance(s, dict):
            continue
        if not (s.get("exists") and not s.get("rateLimit") and not s.get("error")):
            continue
        # others may hold usernames
        others = s.get("others")
        if isinstance(others, dict):
            for k in ("username", "user", "handle", "name"):
                u = clean_username(str(others.get(k) or ""))
                if u:
                    out.append(u)
        elif isinstance(others, str) and len(others) < 40:
            u = clean_username(others)
            if u:
                out.append(u)
    return out


def from_user_scanner(raw: Path) -> list[str]:
    out = []
    for dirname in ("user_scanner", "user_scanner_email", "user_scanner_username"):
        d = raw / dirname
        if not d.is_dir():
            continue
        data = load_json(d / "results.json")
        rows = []
        if isinstance(data, list):
            rows = data
        elif isinstance(data, dict):
            rows = data.get("results") or data.get("sites") or []
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            extra = row.get("extra") if isinstance(row.get("extra"), dict) else {}
            for cand in (
                extra.get("username"),
                extra.get("name"),
                row.get("username"),
            ):
                u = clean_username(str(cand or ""))
                if u:
                    out.append(u)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dash_dir", type=Path)
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args()

    dash = args.dash_dir
    raw = dash / "raw"
    target_info = load_json(dash / "target.json") or {}
    target = (target_info.get("target") or "").strip()
    ttype = (target_info.get("type") or "").strip()

    limit = args.limit
    if limit is None:
        limit = int(os.environ.get("HEIMDALL_PIVOT_LIMIT", "3") or "3")
    limit = max(1, min(limit, 8))

    candidates: list[str] = []
    reasons: dict[str, list[str]] = {}

    def add(u: str, reason: str) -> None:
        if not u or u in reasons:
            if u and reason not in reasons.get(u, []):
                reasons[u].append(reason)
            return
        reasons[u] = [reason]
        candidates.append(u)

    if ttype == "email" and "@" in target:
        local = clean_username(target.split("@", 1)[0])
        if local:
            add(local, "email_local_part")
        # dotted / underscored variants of local part
        if local and "." in local:
            add(local.replace(".", ""), "local_no_dots")
            add(local.replace(".", "_"), "local_dots_to_underscore")
    elif ttype == "username":
        u = clean_username(target)
        if u:
            add(u, "target_username")

    for u in from_holehe(raw):
        add(u, "holehe")
    for u in from_user_scanner(raw):
        add(u, "user_scanner")

    # Cap: always keep email local-part first if present
    selected = candidates[:limit]

    payload = {
        "target": target,
        "type": ttype,
        "limit": limit,
        "usernames": selected,
        "reasons": {u: reasons.get(u, []) for u in selected},
        "all_candidates": candidates,
    }
    out = raw / "pivots.json"
    raw.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"usernames": selected, "count": len(selected)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
