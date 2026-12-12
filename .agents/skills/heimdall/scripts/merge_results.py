#!/usr/bin/env python3
"""Merge Heimdall raw collector outputs into dossier.json + print summary counts."""

from __future__ import annotations

import csv
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

# sibling import for k-anon password check
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from password_kanon import check_password_exposed, check_password_hibp
except ImportError:  # pragma: no cover
    def check_password_exposed(password: str) -> dict:  # type: ignore
        return {"ok": False, "exposed": None, "error": "import_failed"}

    def check_password_hibp(password: str) -> dict:  # type: ignore
        return {"ok": False, "exposed": None, "count": 0, "error": "import_failed"}


def workspace_root() -> Path:
    return Path(__file__).resolve().parents[4]


def read_text(path: Path) -> str:
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def load_json(path: Path):
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except json.JSONDecodeError:
        return None


def safe_parse(label: str, fn, default=None):
    """Run a parser; on any exception log a warning and return default (never crash merge)."""
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001
        print(f"[merge] WARN: {label} failed ({type(exc).__name__}: {exc})", file=sys.stderr)
        return default


def lines_status(dash: Path, name: str) -> list[str]:
    path = dash / name
    if not path.is_file():
        return []
    return [ln.strip() for ln in path.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]


def _presence_key(item: dict) -> str:
    site = (item.get("site") or "").strip().lower()
    url = (item.get("url") or "").strip().lower()
    return f"{site}|{url}"


def _merge_presence(into: list[dict], items: list[dict]) -> None:
    """Union-merge presence rows; prefer found over inconclusive."""
    rank = {"found": 3, "rate_limited": 1, "error": 0, "not_found": 2, "": 2}
    by_key: dict[str, dict] = {_presence_key(p): p for p in into}
    for a in items:
        key = _presence_key(a)
        if not key or key == "|":
            continue
        cur = by_key.get(key)
        if cur is None:
            into.append(a)
            by_key[key] = a
            continue
        # upgrade status / fill blanks
        if rank.get(a.get("status") or "", 0) > rank.get(cur.get("status") or "", 0):
            cur["status"] = a.get("status")
        if a.get("url") and not cur.get("url"):
            cur["url"] = a["url"]
        if a.get("source") and a.get("source") not in (cur.get("sources") or [cur.get("source")]):
            srcs = list(cur.get("sources") or ([cur.get("source")] if cur.get("source") else []))
            if a["source"] not in srcs:
                srcs.append(a["source"])
            cur["sources"] = srcs
        for field in ("emailrecovery", "phoneNumber", "username", "confidence"):
            if a.get(field) and not cur.get(field):
                cur[field] = a[field]


def parse_sherlock(raw_dir: Path, username: str) -> dict:
    csv_path = raw_dir / f"{username}.csv"
    if not csv_path.is_file():
        # any csv in dir
        csvs = list(raw_dir.glob("*.csv"))
        csv_path = csvs[0] if csvs else csv_path
    found = []
    if csv_path.is_file():
        with csv_path.open(newline="", encoding="utf-8", errors="replace") as f:
            for row in csv.DictReader(f):
                exists = (row.get("exists") or row.get("Exists") or "").strip()
                if exists.lower() in ("claimed", "true", "yes", "found"):
                    found.append(
                        {
                            "site": row.get("name") or row.get("site") or "",
                            "url": row.get("url_user") or row.get("url") or "",
                            "username": username,
                            "source": "sherlock",
                            "status": "found",
                            "confidence": 0.8,
                        }
                    )
    return {"accounts": found, "count": len(found)}


IMAGE_KEYS = ("image", "image_url", "avatar", "profile_pic", "photo", "image_bg")


def _id_field(ids: dict, *keys: str) -> str:
    for k in keys:
        v = ids.get(k)
        if v in (None, "", [], {}):
            continue
        if isinstance(v, (dict, list)):
            continue
        return str(v)
    return ""


def parse_maigret(raw_dir: Path, username: str) -> dict:
    jpath = raw_dir / f"report_{username}_simple.json"
    if not jpath.is_file():
        alts = list(raw_dir.glob("report_*_simple.json"))
        jpath = alts[0] if alts else jpath
    data = load_json(jpath) or {}
    accounts = []
    profile_cards = []
    related: dict[str, str] = {}
    for site, info in data.items():
        if not isinstance(info, dict):
            continue
        status = info.get("status") or {}
        ids = status.get("ids") or info.get("ids_data") or {}
        if not isinstance(ids, dict):
            ids = {}
        tags = status.get("tags") or (info.get("site") or {}).get("tags") or []
        if isinstance(tags, str):
            tags = [tags]

        bio = _id_field(ids, "bio", "description", "about", "summary")
        location = _id_field(ids, "location", "geo", "city", "country")
        website = _id_field(ids, "website", "blog_url", "url", "link")
        fullname = _id_field(ids, "fullname", "name", "display_name", "displayName")
        followers = _id_field(
            ids, "followers_count", "follower_count", "followers", "followersCount"
        )
        image_url = ""
        for k in IMAGE_KEYS:
            if ids.get(k):
                image_url = str(ids[k])
                break

        linked = []
        ids_usernames = info.get("ids_usernames") or {}
        if isinstance(ids_usernames, dict):
            for u, t in ids_usernames.items():
                if not u:
                    continue
                linked.append({"id": str(u), "type": t or "username"})
                related.setdefault(str(u), t or "username")

        fields = []
        for k, v in ids.items():
            if k.startswith("_"):
                continue
            if isinstance(v, (dict, list)):
                v = json.dumps(v, ensure_ascii=False)
            fields.append({"key": k, "value": str(v)})

        http_status = info.get("http_status") or status.get("http_status")
        acct = {
            "site": site,
            "url": status.get("url") or info.get("url_user") or "",
            "username": info.get("username") or username,
            "source": "maigret",
            "status": "found",
            "confidence": 0.85,
            "tags": list(tags),
            "http_status": http_status,
            "bio": bio,
            "location": location,
            "website": website,
            "fullname": fullname,
            "followers_count": followers,
            "image_url": image_url,
            "linked_ids": linked,
            "fields": fields,
            "field_count": len(fields),
        }
        accounts.append(acct)
        if fields or bio or location or fullname or website or followers or image_url:
            profile_cards.append(
                {
                    "site": site,
                    "site_label": status.get("site_name") or site,
                    "url": acct["url"],
                    "username": acct["username"],
                    "bio": bio,
                    "location": location,
                    "website": website,
                    "fullname": fullname,
                    "followers": followers,
                    "image_url": image_url,
                    "linked_ids": linked,
                    "tags": list(tags),
                    "http_status": http_status,
                    "fields": fields,
                    "ids": {k: v for k, v in ids.items() if not str(k).startswith("_")},
                    "field_count": len(fields),
                }
            )
    return {
        "accounts": accounts,
        "profile_cards": profile_cards,
        "related_identities": [
            {"id": i, "type": t} for i, t in sorted(related.items(), key=lambda x: (x[1], x[0]))
        ],
        "count": len(accounts),
    }


def parse_holehe(raw: Path) -> dict:
    jpath = raw / "holehe" / "results.json"
    data = load_json(jpath)
    sites = []
    if isinstance(data, list):
        sites = data
    elif isinstance(data, dict):
        sites = data.get("sites") or data.get("results") or []
    found = []
    inconclusive = []
    recovery = []
    for s in sites:
        if not isinstance(s, dict):
            continue
        site = s.get("name") or s.get("domain") or ""
        email_rec = (s.get("emailrecovery") or s.get("recovery") or "").strip()
        phone_rec = (s.get("phoneNumber") or "").strip()
        base = {
            "site": site,
            "domain": s.get("domain") or "",
            "url": "",
            "source": "holehe",
            "emailrecovery": email_rec,
            "phoneNumber": phone_rec,
            "method": s.get("method") or "",
        }
        if email_rec or phone_rec:
            recovery.append(
                {
                    "site": site,
                    "recovery_email": email_rec,
                    "recovery_phone": phone_rec,
                    "source": "holehe",
                }
            )
        if s.get("exists") and not s.get("rateLimit") and not s.get("error"):
            found.append({**base, "status": "found", "confidence": 0.9})
        elif s.get("rateLimit"):
            inconclusive.append({**base, "status": "rate_limited", "confidence": 0.2})
        elif s.get("error"):
            inconclusive.append({**base, "status": "error", "confidence": 0.1})
    return {
        "accounts": found,
        "inconclusive": inconclusive,
        "recovery_contacts": recovery,
        "count": len(found),
    }


_PHONSINT_EMAIL_KEYS = ("masked_email", "email", "recovery_email")
_PHONSINT_PHONE_KEYS = ("masked_phone", "recovery_phone")


def parse_phonsint(raw: Path) -> dict:
    """Parse raw/phonsint/results.json (phone → account existence + recovery hints)."""
    data = load_json(raw / "phonsint" / "results.json")
    found = []
    inconclusive = []
    recovery = []
    rows = data if isinstance(data, list) else []
    for r in rows:
        if not isinstance(r, dict):
            continue
        site = r.get("site_name") or ""
        extra = r.get("extra") if isinstance(r.get("extra"), dict) else {}
        email_rec = next((str(extra[k]).strip() for k in _PHONSINT_EMAIL_KEYS if extra.get(k)), "")
        phone_rec = next((str(extra[k]).strip() for k in _PHONSINT_PHONE_KEYS if extra.get(k)), "")
        base = {
            "site": site,
            "domain": "",
            "url": r.get("url") or "",
            "username": str(extra.get("name") or ""),
            "source": "phonsint",
            "emailrecovery": email_rec,
            "phoneNumber": phone_rec,
        }
        status = str(r.get("status") or "").strip().lower()
        if status == "registered":
            found.append({**base, "status": "found", "confidence": 0.85})
            if email_rec or phone_rec:
                recovery.append(
                    {
                        "site": site,
                        "recovery_email": email_rec,
                        "recovery_phone": phone_rec,
                        "source": "phonsint",
                    }
                )
        elif status == "error":
            reason = str(r.get("reason") or "").lower()
            st = "rate_limited" if "rate" in reason or "429" in reason else "error"
            inconclusive.append({**base, "status": st, "confidence": 0.15})
        # "not registered" / "skipped" → no signal
    return {
        "accounts": found,
        "inconclusive": inconclusive,
        "recovery_contacts": recovery,
        "count": len(found),
    }


def parse_ignorant(raw: Path) -> dict:
    """Legacy: re-merge old dashboards that still have raw/ignorant/ (replaced by phonsint)."""
    data = load_json(raw / "ignorant" / "results.json")
    found = []
    inconclusive = []
    recovery = []
    sites = []
    if isinstance(data, dict):
        sites = data.get("sites") or []
    elif isinstance(data, list):
        sites = data
    for s in sites:
        if not isinstance(s, dict):
            continue
        site = s.get("name") or s.get("domain") or ""
        email_rec = (s.get("emailrecovery") or "").strip() if s.get("emailrecovery") else ""
        phone_rec = (s.get("phoneNumber") or "").strip() if s.get("phoneNumber") else ""
        base = {
            "site": site,
            "domain": s.get("domain") or "",
            "url": "",
            "username": "",
            "source": "ignorant",
            "emailrecovery": email_rec,
            "phoneNumber": phone_rec,
        }
        if email_rec or phone_rec:
            recovery.append(
                {
                    "site": site,
                    "recovery_email": email_rec,
                    "recovery_phone": phone_rec,
                    "source": "ignorant",
                }
            )
        if s.get("exists") and not s.get("rateLimit") and not s.get("error"):
            found.append({**base, "status": "found", "confidence": 0.85})
        elif s.get("rateLimit"):
            inconclusive.append({**base, "status": "rate_limited", "confidence": 0.2})
        elif s.get("error"):
            inconclusive.append({**base, "status": "error", "confidence": 0.1})
    return {
        "accounts": found,
        "inconclusive": inconclusive,
        "recovery_contacts": recovery,
        "count": len(found),
    }


def parse_dehashed(raw: Path) -> dict:
    """Legacy: re-merge old dashboards that still have raw/dehashed/ (collector retired)."""
    data = load_json(raw / "dehashed" / "dehashed.json")
    result = {"credentials": [], "breaches": [], "count": 0, "meta": {}}
    if not isinstance(data, dict):
        return result
    result["meta"] = data.get("meta") or {}
    entries = data.get("entries") or []
    if not isinstance(entries, list):
        return result
    breach_names: dict[str, dict] = {}
    seen = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        email = (entry.get("email") or "").strip()
        password = (entry.get("password") or "").strip()
        db = (entry.get("database_name") or "").strip()
        username = (entry.get("username") or "").strip()
        key = (email.lower(), password, db.lower())
        if key in seen:
            continue
        seen.add(key)
        raw_line = ""
        if email and password:
            raw_line = f"{email}:{password}"
        result["credentials"].append(
            {
                "email": email or username,
                "password": password,
                "username": username,
                "source": "dehashed",
                "proof": db or "DeHashed",
                "database_name": db,
                "id": entry.get("id"),
                "raw_line": raw_line,
                "hashed_password": entry.get("hashed_password") or "",
            }
        )
        if db:
            k = db.lower()
            if k not in breach_names:
                breach_names[k] = {
                    "name": db,
                    "date": "",
                    "domain": "",
                    "source": "dehashed",
                }
    result["breaches"] = list(breach_names.values())
    result["count"] = len(result["credentials"])
    return result


def parse_sn0int(raw: Path) -> dict:
    """Best-effort parse of optional sn0int JSON dumps."""
    base = raw / "sn0int"
    result = {"breaches": [], "usernames": [], "raw_present": False}
    if not base.is_dir():
        return result
    result["raw_present"] = True
    for name in ("sn0int_breaches.json", "sn0int_usernames.json"):
        path = base / name
        data = load_json(path)
        if data is None:
            # try NDJSON
            if path.is_file():
                lines = []
                for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
                    ln = ln.strip()
                    if not ln:
                        continue
                    try:
                        lines.append(json.loads(ln))
                    except json.JSONDecodeError:
                        continue
                data = lines
        if isinstance(data, list):
            rows = data
        elif isinstance(data, dict):
            rows = data.get("results") or data.get("entries") or data.get("data") or [data]
        else:
            rows = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            if name.endswith("breaches.json"):
                bname = (
                    row.get("breach")
                    or row.get("name")
                    or row.get("database")
                    or row.get("source")
                    or ""
                )
                if bname:
                    result["breaches"].append(
                        {
                            "name": str(bname),
                            "date": row.get("date") or row.get("year") or "",
                            "domain": "",
                            "source": "sn0int",
                        }
                    )
            else:
                uname = row.get("username") or row.get("name") or row.get("id") or ""
                if uname:
                    result["usernames"].append(
                        {"id": str(uname), "type": row.get("type") or "username"}
                    )
    return result


def _mask_ends(pw: str) -> tuple[str, str]:
    """Return (first_char, last_char) for stub correlation; empty if too short."""
    if not pw or len(pw) < 2:
        return ("", "")
    return (pw[0], pw[-1])


def correlate_stealer_dehashed(credentials: list[dict], infostealer: list[dict]) -> list[dict]:
    """Legacy: DeHashed↔HudsonRock stub correlation for old dossiers only."""
    dehashed_stubs = []
    for c in credentials:
        if c.get("source") != "dehashed":
            continue
        pw = c.get("password") or ""
        first, last = _mask_ends(pw)
        if first and last:
            dehashed_stubs.append(
                {
                    "password": pw,
                    "database_name": c.get("database_name") or c.get("proof") or "",
                    "first": first,
                    "last": last,
                }
            )
    hints = []
    for st in infostealer:
        for stub in st.get("top_passwords") or []:
            if not isinstance(stub, str) or len(stub) < 2:
                continue
            sf, sl = stub[0], stub[-1]
            matches = [
                d
                for d in dehashed_stubs
                if d["first"] == sf and d["last"] == sl
            ]
            if matches:
                hints.append(
                    {
                        "stealer_stub": stub,
                        "computer": st.get("computer") or "",
                        "matches": [
                            {
                                "password": m["password"],
                                "database_name": m["database_name"],
                            }
                            for m in matches[:5]
                        ],
                    }
                )
    return hints


def _normalize_user_scanner_rows(data) -> list[dict]:
    rows: list[dict] = []
    if isinstance(data, list):
        rows = [x for x in data if isinstance(x, dict)]
    elif isinstance(data, dict):
        for key in ("results", "sites", "data", "items"):
            if isinstance(data.get(key), list):
                rows = [x for x in data[key] if isinstance(x, dict)]
                break
        if not rows and data.get("site_name"):
            rows = [data]
    return rows


def parse_user_scanner(raw_dir: Path, source_label: str = "user_scanner") -> dict:
    """Parse user-scanner JSON (-f json -o …)."""
    found = []
    inconclusive = []
    jpath = raw_dir / "results.json"
    data = load_json(jpath)
    if data is None:
        # try any json
        for p in sorted(raw_dir.glob("*.json")):
            if p.name.startswith("_"):
                continue
            data = load_json(p)
            if data is not None:
                break
    for row in _normalize_user_scanner_rows(data):
        status_raw = str(row.get("status") or "").strip().lower()
        site = row.get("site_name") or row.get("site") or row.get("name") or ""
        url = row.get("url") or ""
        extra = row.get("extra") if isinstance(row.get("extra"), dict) else {}
        username = (extra or {}).get("username") or row.get("username") or ""
        item = {
            "site": site,
            "url": url,
            "username": username,
            "source": source_label,
            "emailrecovery": "",
            "phoneNumber": "",
        }
        if status_raw in ("registered", "found", "taken", "exists", "yes"):
            found.append({**item, "status": "found", "confidence": 0.85})
        elif status_raw in ("available", "not found", "not_found", "no"):
            pass  # true negative — omit
        elif status_raw in ("error", "rate limit", "rate_limited", "timeout"):
            st = "rate_limited" if "rate" in status_raw else "error"
            inconclusive.append({**item, "status": st, "confidence": 0.15})
        elif status_raw:
            # unknown — treat as inconclusive if not clearly available
            if "avail" not in status_raw:
                inconclusive.append({**item, "status": "error", "confidence": 0.1})
    return {"accounts": found, "inconclusive": inconclusive, "count": len(found)}


def parse_socialscan(raw_dir: Path) -> dict:
    found = []
    jpath = raw_dir / "results.json"
    data = load_json(jpath)
    rows = []
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        rows = data.get("results") or data.get("platforms") or []
        if not rows and data:
            # map of platform -> info
            for plat, info in data.items():
                if isinstance(info, dict):
                    rows.append({"platform": plat, **info})
    for row in rows:
        if not isinstance(row, dict):
            continue
        # socialscan: available=False means account exists for email queries
        available = row.get("available")
        platform = row.get("platform") or row.get("site") or row.get("name") or ""
        query = row.get("query") or row.get("value") or ""
        if available is False:
            found.append(
                {
                    "site": platform,
                    "url": row.get("url") or "",
                    "source": "socialscan",
                    "status": "found",
                    "confidence": 0.75,
                    "username": query if "@" not in str(query) else "",
                }
            )
    return {"accounts": found, "count": len(found)}


def parse_ghunt(raw_dir: Path) -> dict:
    """Best-effort GHunt JSON parse → presence-ish + notes."""
    notes = []
    accounts = []
    for p in sorted(raw_dir.glob("*.json")):
        if p.name.startswith("_"):
            continue
        data = load_json(p)
        if not isinstance(data, dict):
            continue
        notes.append({"file": p.name, "keys": list(data.keys())[:20]})
        # Common GHunt shapes
        gaia = data.get("gaia_id") or data.get("gaiaId") or ""
        name = ""
        if isinstance(data.get("profile"), dict):
            name = data["profile"].get("name") or data["profile"].get("displayName") or ""
        if gaia or name:
            accounts.append(
                {
                    "site": "google",
                    "url": "",
                    "source": "ghunt",
                    "status": "found",
                    "confidence": 0.95,
                    "emailrecovery": name,
                    "gaia_id": gaia,
                }
            )
        maps = data.get("maps") or data.get("Maps") or {}
        if isinstance(maps, dict) and (maps.get("reviews") or maps.get("photos")):
            accounts.append(
                {
                    "site": "google_maps",
                    "url": "",
                    "source": "ghunt",
                    "status": "found",
                    "confidence": 0.9,
                }
            )
    return {"accounts": accounts, "notes": notes, "count": len(accounts)}


def parse_gravatar(raw_dir: Path) -> dict:
    """Parse raw/gravatar/gravatar.json → profile card + linked accounts + contacts."""
    result = {
        "accounts": [],
        "profile_cards": [],
        "related_identities": [],
        "recovery_contacts": [],
        "count": 0,
    }
    data = load_json(raw_dir / "gravatar.json")
    if not isinstance(data, dict) or not data.get("found"):
        return result
    entry = data.get("entry")
    if not isinstance(entry, dict):
        return result

    email = data.get("email") or ""
    profile_url = entry.get("profileUrl") or ""
    username = (entry.get("preferredUsername") or "").strip()
    display = entry.get("displayName") or ""
    name = entry.get("name") or {}
    fullname = display or (name.get("formatted") if isinstance(name, dict) else "") or ""
    about = entry.get("aboutMe") or ""
    location = entry.get("currentLocation") or ""
    image = entry.get("thumbnailUrl") or entry.get("avatarUrl") or ""

    accounts = entry.get("accounts") or []
    linked: list[dict] = []
    fields: list[dict] = []
    for acc in accounts:
        if not isinstance(acc, dict):
            continue
        acc_site = acc.get("display") or acc.get("domain") or acc.get("shortname") or ""
        acc_url = acc.get("url") or ""
        acc_user = (acc.get("username") or "").strip()
        if acc_site or acc_url:
            result["accounts"].append(
                {
                    "site": acc_site or acc_url,
                    "url": acc_url,
                    "username": acc_user,
                    "source": "gravatar",
                    "status": "found",
                    "confidence": 0.8,
                }
            )
        if acc_user:
            linked.append({"id": acc_user, "type": "username"})
        if acc_site:
            fields.append({"key": acc_site, "value": acc_url or acc_user})

    if username:
        linked.append({"id": username, "type": "username"})
        result["related_identities"].append({"id": username, "type": "username"})
    for row in linked:
        if row not in result["related_identities"]:
            result["related_identities"].append(row)

    # Alternate emails / phones on the Gravatar profile
    for em in entry.get("emails") or []:
        if isinstance(em, dict) and em.get("value"):
            fields.append({"key": "email", "value": em["value"]})
            result["recovery_contacts"].append(
                {
                    "site": "Gravatar",
                    "recovery_email": str(em["value"]).strip(),
                    "recovery_phone": "",
                    "source": "gravatar",
                }
            )
    for ph in entry.get("phoneNumbers") or []:
        if isinstance(ph, dict) and ph.get("value"):
            result["recovery_contacts"].append(
                {
                    "site": "Gravatar",
                    "recovery_email": "",
                    "recovery_phone": str(ph["value"]).strip(),
                    "source": "gravatar",
                }
            )
    for u in entry.get("urls") or []:
        if isinstance(u, dict) and u.get("value"):
            fields.append({"key": u.get("title") or "url", "value": u["value"]})

    if email and about:
        fields.append({"key": "aboutMe", "value": about})

    card = {
        "site": "gravatar",
        "site_label": "Gravatar",
        "url": profile_url,
        "username": username or email,
        "bio": about,
        "location": location,
        "website": "",
        "fullname": fullname,
        "followers": "",
        "image_url": image,
        "linked_ids": linked,
        "tags": ["gravatar"],
        "http_status": None,
        "fields": fields,
        "field_count": len(fields),
    }
    result["profile_cards"].append(card)
    if profile_url:
        result["accounts"].append(
            {
                "site": "gravatar",
                "url": profile_url,
                "username": username or email,
                "source": "gravatar",
                "status": "found",
                "confidence": 0.9,
            }
        )
    result["count"] = len(result["accounts"])
    return result


def parse_local_import(raw_dir: Path) -> dict:
    found = []
    jpath = raw_dir / "accounts.json"
    data = load_json(jpath)
    rows = data if isinstance(data, list) else (data.get("accounts") if isinstance(data, dict) else [])
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        site = row.get("site") or row.get("domain") or row.get("name") or ""
        if not site:
            continue
        found.append(
            {
                "site": site,
                "url": row.get("url") or "",
                "username": row.get("username") or row.get("email") or "",
                "source": "local_import",
                "status": "found",
                "confidence": 1.0,
            }
        )
    return {"accounts": found, "count": len(found)}


def parse_h8mail(raw: Path) -> dict:
    csv_path = raw / "h8mail" / "h8mail_results.csv"
    creds = []
    if csv_path.is_file():
        with csv_path.open(newline="", encoding="utf-8", errors="replace") as f:
            reader = csv.DictReader(f)
            for row in reader:
                target = row.get("Target") or row.get("target") or ""
                dtype = row.get("Type") or row.get("type") or ""
                data = row.get("Data") or row.get("data") or row.get("Password") or ""
                if data or dtype:
                    entry = {
                        "target": target,
                        "type": dtype,
                        "data": data,
                        "source": "h8mail",
                        "proof": str(row),
                    }
                    if "pass" in dtype.lower() or (data and ":" not in str(dtype)):
                        entry["password"] = data
                        entry["email"] = target
                    creds.append(entry)
    stdout = read_text(raw / "h8mail" / "_stdout.log")
    for m in re.finditer(r"(?i)(?:password|pwned)[^\n]{0,80}", stdout):
        line = m.group(0).strip()
        if line and not any(c.get("proof") == line for c in creds):
            creds.append(
                {
                    "target": "",
                    "type": "log_hit",
                    "data": line,
                    "source": "h8mail",
                    "proof": line,
                }
            )
    return {"credentials": creds, "count": len(creds)}


def parse_pwndb(raw: Path) -> dict:
    """Legacy: re-merge old dashboards that still have raw/pwndb/ (collector retired)."""
    jpath = raw / "pwndb" / "pwndb.json"
    data = load_json(jpath)
    creds = []
    if isinstance(data, list):
        for item in data:
            if not isinstance(item, dict):
                continue
            user = item.get("username") or ""
            domain = item.get("domain") or ""
            password = item.get("password") or ""
            email = f"{user}@{domain}" if domain else user
            creds.append(
                {
                    "email": email,
                    "password": password,
                    "source": "pwndb",
                    "proof": f"pwndb:{email}",
                }
            )
    else:
        txt = read_text(raw / "pwndb" / "pwndb.txt")
        for line in txt.splitlines():
            line = line.strip()
            if ":" in line and "@" in line:
                email, _, password = line.partition(":")
                creds.append(
                    {
                        "email": email.strip(),
                        "password": password.strip(),
                        "source": "pwndb",
                        "proof": f"pwndb:{email.strip()}",
                    }
                )
    return {"credentials": creds, "count": len(creds)}


def parse_onionsearch(raw_dir: Path) -> dict:
    hits = []
    paths = sorted(list(raw_dir.glob("*.csv")) + list(raw_dir.glob("*.txt")))
    for path in paths:
        if path.name.startswith("_"):
            continue
        text = read_text(path)
        if path.suffix == ".csv":
            try:
                import io

                reader = csv.reader(io.StringIO(text))
                rows = list(reader)
                for row in rows:
                    if len(row) >= 3 and row[0].lower() != "engine":
                        hits.append(
                            {
                                "engine": row[0],
                                "title": row[1],
                                "url": row[2],
                                "source": "onionsearch",
                                "kind": "onion_mention",
                            }
                        )
                    elif len(row) == 1 and ".onion" in row[0]:
                        hits.append(
                            {
                                "engine": "",
                                "title": "",
                                "url": row[0],
                                "source": "onionsearch",
                                "kind": "onion_mention",
                            }
                        )
            except Exception:
                for line in text.splitlines():
                    if ".onion" in line:
                        hits.append(
                            {
                                "engine": "",
                                "title": "",
                                "url": line.strip(),
                                "source": "onionsearch",
                                "kind": "onion_mention",
                            }
                        )
        else:
            for line in text.splitlines():
                if ".onion" in line:
                    hits.append(
                        {
                            "engine": "",
                            "title": "",
                            "url": line.strip(),
                            "source": "onionsearch",
                            "kind": "onion_mention",
                        }
                    )
    seen = set()
    uniq = []
    for h in hits:
        u = h.get("url") or ""
        if u and u not in seen:
            seen.add(u)
            uniq.append(h)
    return {"hits": uniq, "count": len(uniq)}


def parse_phoneinfoga(raw: Path) -> dict:
    out = {
        "formats": {},
        "country": "",
        "carrier": "",
        "line_type": "",
        "dorks": [],
        "raw_log": "",
    }
    j = load_json(raw / "phoneinfoga" / "scan.json")
    if isinstance(j, dict):
        out["formats"] = j.get("number") or j.get("formats") or {}
        out["country"] = str(j.get("country") or j.get("country_code") or "")
        out["carrier"] = str(j.get("carrier") or "")
        out["line_type"] = str(j.get("line_type") or "")
    log = read_text(raw / "phoneinfoga" / "_stdout.log")
    if not log:
        log = read_text(raw / "phoneinfoga" / "_stdout_full.log")
    out["raw_log"] = log[-8000:] if log else ""
    for m in re.finditer(r"https?://[^\s]+", log):
        out["dorks"].append(m.group(0))
    for key in ("Country", "Carrier", "Local", "International", "E164", "Line type"):
        m = re.search(rf"{key}\s*[:=]\s*(.+)", log, re.I)
        if m:
            val = m.group(1).strip()
            lk = key.lower().replace(" ", "_")
            if lk == "country":
                out["country"] = out["country"] or val
            elif lk == "carrier":
                out["carrier"] = out["carrier"] or val
            elif lk == "line_type":
                out["line_type"] = out["line_type"] or val
            else:
                out["formats"][lk] = val
    return out


def _src(data: dict, key: str):
    node = (data.get("sources") or {}).get(key) or {}
    if node.get("ok"):
        return node.get("data")
    return None


def _comb_identity_matches(identity: str, query: str, ttype: str) -> bool:
    """COMB does fuzzy/substring search, so filter to lines that truly match."""
    ident = (identity or "").strip().lower()
    q = (query or "").strip().lower()
    if not ident or not q:
        return False
    if ttype == "email":
        return ident == q
    if ttype == "username":
        return ident == q or ident.split("@", 1)[0] == q
    if ttype == "phone":
        digits = "".join(ch for ch in q if ch.isdigit())
        ident_digits = "".join(ch for ch in ident if ch.isdigit())
        return bool(digits) and digits in ident_digits
    return ident == q


def parse_breach_apis(raw: Path) -> dict:
    """Normalize breach_apis.json into breaches / credentials / infostealer / analytics."""
    data = load_json(raw / "breach_apis" / "breach_apis.json")
    result = {
        "breaches": [],
        "credentials": [],
        "infostealer": [],
        "analytics": {},
        "leakcheck_found": 0,
        "services_exposed": 0,
        "comb_raw_lines": 0,
        "pastes": [],
    }
    if not isinstance(data, dict):
        return result

    query = data.get("query") or ""
    ttype = (data.get("type") or "").lower()

    breaches: dict[str, dict] = {}

    an = _src(data, "xposedornot_analytics")
    if isinstance(an, dict):
        exposed = (an.get("ExposedBreaches") or {}).get("breaches_details") or []
        for b in exposed:
            if not isinstance(b, dict):
                continue
            name = b.get("breach") or ""
            if not name:
                continue
            breaches[name.lower()] = {
                "name": name,
                "date": b.get("xposed_date") or "",
                "domain": b.get("domain") or "",
                "industry": b.get("industry") or "",
                "records": b.get("xposed_records") or "",
                "data": b.get("xposed_data") or "",
                "password_risk": b.get("password_risk") or "",
                "source": "xposedornot",
            }
        bm = an.get("BreachMetrics") or {}
        risk = bm.get("risk") or []
        pw = bm.get("passwords_strength") or []
        result["analytics"] = {
            "risk_label": (risk[0].get("risk_label") if risk else ""),
            "risk_score": (risk[0].get("risk_score") if risk else None),
            "passwords_strength": (pw[0] if pw else {}),
        }

    ce = _src(data, "xposedornot_check")
    if isinstance(ce, dict):
        raw_b = ce.get("breaches")
        names = []
        if isinstance(raw_b, list):
            names = raw_b[0] if raw_b and isinstance(raw_b[0], list) else raw_b
        for name in names or []:
            if isinstance(name, str) and name.lower() not in breaches:
                breaches[name.lower()] = {
                    "name": name,
                    "date": "",
                    "domain": "",
                    "source": "xposedornot",
                }

    lc = _src(data, "leakcheck")
    if isinstance(lc, dict):
        result["leakcheck_found"] = lc.get("found") or 0
        for s in lc.get("sources") or []:
            if not isinstance(s, dict):
                continue
            name = s.get("name") or ""
            if not name:
                continue
            key = name.lower()
            if key in breaches:
                breaches[key].setdefault("date", s.get("date") or "")
            else:
                breaches[key] = {
                    "name": name,
                    "date": s.get("date") or "",
                    "domain": "",
                    "source": "leakcheck",
                }

    result["breaches"] = sorted(breaches.values(), key=lambda b: b["name"].lower())

    comb = _src(data, "proxynova_comb")
    if isinstance(comb, dict):
        lines = comb.get("lines") or []
        result["comb_raw_lines"] = len(lines)
        seen = set()
        for line in lines:
            if not isinstance(line, str) or ":" not in line:
                continue
            ident, _, password = line.partition(":")
            ident = ident.strip()
            password = password.strip()
            if not _comb_identity_matches(ident, query, ttype):
                continue
            key = (ident.lower(), password)
            if key in seen:
                continue
            seen.add(key)
            result["credentials"].append(
                {
                    "email": ident,
                    "password": password,
                    "source": "comb",
                    "proof": "ProxyNova COMB",
                    "raw_line": f"{ident}:{password}",
                }
            )
        result["comb_reported_total"] = comb.get("reported_total")

    for hkey in ("hudsonrock_email", "hudsonrock_username"):
        hr = _src(data, hkey)
        if not isinstance(hr, dict):
            continue
        result["services_exposed"] = max(
            result["services_exposed"], hr.get("total_user_services") or 0
        )
        for st in hr.get("stealers") or []:
            if not isinstance(st, dict):
                continue
            result["infostealer"].append(
                {
                    "computer": st.get("computer_name") or "",
                    "os": st.get("operating_system") or "",
                    "date": st.get("date_compromised") or "",
                    "ip": st.get("ip") or "",
                    "corporate_services": st.get("total_corporate_services") or 0,
                    "user_services": st.get("total_user_services") or 0,
                    "top_passwords": st.get("top_passwords") or [],
                    "top_logins": st.get("top_logins") or [],
                    "antiviruses": st.get("antiviruses") or [],
                    "source": hkey.replace("hudsonrock_", "hudsonrock:"),
                }
            )

    ps = _src(data, "psbdmp")
    if isinstance(ps, dict):
        seen_ids = set()
        for paste in ps.get("pastes") or []:
            if not isinstance(paste, dict):
                continue
            pid = str(paste.get("id") or "").strip()
            if not pid or pid in seen_ids:
                continue
            seen_ids.add(pid)
            result["pastes"].append(
                {
                    "id": pid,
                    "time": paste.get("time") or "",
                    "tags": paste.get("tags") or "",
                    "length": paste.get("length") or 0,
                    "text": paste.get("text") or "",
                    "url": paste.get("url") or f"https://psbdmp.ws/dump/{pid}",
                    "source": "psbdmp",
                }
            )

    return result


def enrich_credentials_kanon(credentials: list[dict]) -> None:
    """Attach k-anon password exposure (XposedOrNot + HIBP) for plaintext creds.

    Both checks are k-anonymous — only a hash prefix ever leaves the machine.
    Results are memoized per password so repeated leaks don't re-query.
    """
    seen_pw: dict[str, dict] = {}
    seen_pw_hibp: dict[str, dict] = {}
    for cred in credentials:
        pw = cred.get("password") or ""
        if not pw or cred.get("type") == "log_hit":
            continue
        if pw in seen_pw:
            cred["password_corpus"] = seen_pw[pw]
            cred["password_corpus_hibp"] = seen_pw_hibp[pw]
            continue
        result = check_password_exposed(pw)
        time.sleep(0.35)
        summary = {
            "ok": result.get("ok"),
            "exposed": result.get("exposed"),
            "prefix": result.get("prefix"),
        }
        if result.get("error"):
            summary["error"] = result["error"]
        seen_pw[pw] = summary
        cred["password_corpus"] = summary

        hibp = check_password_hibp(pw)
        time.sleep(0.35)
        hibp_summary = {
            "ok": hibp.get("ok"),
            "exposed": hibp.get("exposed"),
            "count": hibp.get("count", 0),
            "prefix": hibp.get("prefix"),
        }
        if hibp.get("error"):
            hibp_summary["error"] = hibp["error"]
        seen_pw_hibp[pw] = hibp_summary
        cred["password_corpus_hibp"] = hibp_summary


EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
MASKED_EMAIL_RE = re.compile(
    r"[A-Za-z0-9*._%+-]+@[A-Za-z0-9*.-]+\.[A-Za-z*]{2,}"
)

# Scoring weights (plan defaults)
WEIGHT_BREACH = 3.0
WEIGHT_PROFILE = 2.0
WEIGHT_HOLEHE = 1.5
WEIGHT_WEB = 1.0
HOLEHE_SCORE_CAP = 6.0  # prevent candidate spam from dominating


def _norm_email(email: str) -> str:
    return (email or "").strip().lower()


def _is_plausible_email(email: str) -> bool:
    e = _norm_email(email)
    if not e or "@" not in e:
        return False
    # Allow masked recovery hints (a***@g***.com) as low-confidence leads
    if "*" in e:
        return bool(MASKED_EMAIL_RE.fullmatch(e))
    return bool(EMAIL_RE.fullmatch(e))


def extract_emails_from_text(text: str) -> list[str]:
    if not text:
        return []
    found = []
    for m in EMAIL_RE.findall(str(text)):
        e = _norm_email(m)
        if _is_plausible_email(e) and e not in found:
            found.append(e)
    return found


def _add_sighting(
    sightings: list[dict],
    seen: set[tuple[str, str, str]],
    email: str,
    site: str,
    kind: str,
    detail: str = "",
) -> None:
    email = _norm_email(email)
    if not _is_plausible_email(email):
        return
    site = (site or kind or "unknown").strip()
    kind = (kind or "web").strip()
    key = (email, site, kind)
    if key in seen:
        return
    seen.add(key)
    sightings.append(
        {
            "email": email,
            "site": site,
            "kind": kind,
            "detail": detail or "",
        }
    )


def parse_holehe_candidates(raw: Path) -> list[dict]:
    """Parse raw/holehe_candidates/batch_summary.json + per-email results into sightings."""
    sightings: list[dict] = []
    seen: set[tuple[str, str, str]] = set()
    base = raw / "holehe_candidates"
    summary = load_json(base / "batch_summary.json") or {}
    results = summary.get("results") if isinstance(summary, dict) else None
    if isinstance(results, dict):
        for email, info in results.items():
            if not isinstance(info, dict):
                continue
            for site in info.get("found_sites") or []:
                if site:
                    _add_sighting(
                        sightings,
                        seen,
                        email,
                        f"holehe:{site}",
                        "holehe",
                        "candidate_confirmed",
                    )
            # Even with zero sites, skip — no signal
    else:
        # Fallback: walk subdirs
        if base.is_dir():
            for sub in base.iterdir():
                if not sub.is_dir():
                    continue
                email_f = sub / "_email.txt"
                res_f = sub / "results.json"
                if not email_f.is_file() or not res_f.is_file():
                    continue
                email = email_f.read_text(encoding="utf-8", errors="replace").strip()
                data = load_json(res_f)
                sites = []
                if isinstance(data, list):
                    sites = data
                elif isinstance(data, dict):
                    sites = data.get("sites") or data.get("results") or []
                for s in sites:
                    if not isinstance(s, dict):
                        continue
                    if s.get("exists") and not s.get("rateLimit") and not s.get("error"):
                        name = s.get("name") or s.get("domain") or "unknown"
                        _add_sighting(
                            sightings,
                            seen,
                            email,
                            f"holehe:{name}",
                            "holehe",
                            "candidate_confirmed",
                        )
    return sightings


def parse_candidate_scan(raw: Path) -> list[dict]:
    """Parse raw/email_candidates_scan/<n>/ (user-scanner email mode per candidate)."""
    sightings: list[dict] = []
    seen: set[tuple[str, str, str]] = set()
    base = raw / "email_candidates_scan"
    if not base.is_dir():
        return sightings
    for sub in sorted(base.iterdir()):
        email_f = sub / "_email.txt"
        if not sub.is_dir() or not email_f.is_file():
            continue
        email = email_f.read_text(encoding="utf-8", errors="replace").strip()
        for acct in parse_user_scanner(sub).get("accounts") or []:
            # kind "holehe" = capped candidate-presence weight in rank_emails
            _add_sighting(
                sightings,
                seen,
                email,
                f"user_scanner:{acct.get('site') or 'unknown'}",
                "holehe",
                "candidate_confirmed",
            )
    return sightings


def parse_github_hints(raw: Path) -> list[dict]:
    data = load_json(raw / "github_hints" / "github_hints.json")
    if not isinstance(data, dict):
        return []
    out: list[dict] = []
    seen: set[tuple[str, str, str]] = set()
    for s in data.get("sightings") or []:
        if not isinstance(s, dict):
            continue
        _add_sighting(
            out,
            seen,
            s.get("email") or "",
            s.get("site") or "github",
            s.get("kind") or "github",
            s.get("detail") or "",
        )
    return out


def collect_email_sightings(
    *,
    target: str,
    ttype: str,
    credentials: list[dict],
    profile_cards: list[dict],
    recovery_contacts: list[dict],
    presence: list[dict],
    infostealer: list[dict],
    onion: list[dict],
    pastes: list[dict],
    raw: Path,
) -> list[dict]:
    """Gather email↔site sightings from all collectors for ranking."""
    sightings: list[dict] = []
    seen: set[tuple[str, str, str]] = set()

    if ttype == "email" and _is_plausible_email(target):
        _add_sighting(sightings, seen, target, "target", "target", "input")

    # Breach / credential hits
    for c in credentials:
        email = c.get("email") or ""
        if "@" not in str(email):
            continue
        src = c.get("source") or "breach"
        db = c.get("database_name") or c.get("proof") or src
        site = f"{src}:{db}" if db else src
        _add_sighting(sightings, seen, email, site, "breach", c.get("proof") or "")

    # Maigret / public profile scrape
    for card in profile_cards:
        site = card.get("site") or card.get("site_label") or "profile"
        blob = " ".join(
            str(x)
            for x in (
                card.get("bio"),
                card.get("website"),
                card.get("fullname"),
                card.get("url"),
            )
            if x
        )
        for email in extract_emails_from_text(blob):
            _add_sighting(
                sightings, seen, email, f"maigret:{site}", "profile", "profile_field"
            )
        for field in card.get("fields") or []:
            if isinstance(field, dict):
                for email in extract_emails_from_text(str(field.get("value") or "")):
                    _add_sighting(
                        sightings,
                        seen,
                        email,
                        f"maigret:{site}",
                        "profile",
                        field.get("key") or "field",
                    )

    # Recovery contacts (often masked)
    for r in recovery_contacts:
        email = r.get("recovery_email") or ""
        if email:
            _add_sighting(
                sightings,
                seen,
                email,
                f"recovery:{r.get('site') or r.get('source') or 'unknown'}",
                "recovery",
                r.get("source") or "",
            )

    # Presence emailrecovery fields
    for p in presence:
        email = p.get("emailrecovery") or ""
        if email:
            _add_sighting(
                sightings,
                seen,
                email,
                f"presence:{p.get('site') or 'unknown'}",
                "recovery",
                p.get("source") or "",
            )

    # HudsonRock top_logins often contain emails
    for st in infostealer:
        for login in st.get("top_logins") or []:
            for email in extract_emails_from_text(str(login)):
                _add_sighting(
                    sightings,
                    seen,
                    email,
                    f"hudsonrock:{st.get('computer') or 'machine'}",
                    "breach",
                    "infostealer_login",
                )

    # Onion titles / urls
    for h in onion:
        blob = f"{h.get('title') or ''} {h.get('url') or ''}"
        for email in extract_emails_from_text(blob):
            _add_sighting(
                sightings,
                seen,
                email,
                f"onion:{h.get('engine') or 'search'}",
                "web",
                h.get("title") or "",
            )

    # Pastebin dumps (psbdmp) — emails found in leaked paste text
    for paste in pastes:
        for email in extract_emails_from_text(str(paste.get("text") or "")):
            _add_sighting(
                sightings,
                seen,
                email,
                f"paste:{paste.get('id') or 'psbdmp'}",
                "web",
                paste.get("url") or "",
            )

    # Candidate presence batches (user-scanner default, Holehe opt-in)
    for s in parse_candidate_scan(raw) + parse_holehe_candidates(raw):
        _add_sighting(
            sightings,
            seen,
            s["email"],
            s["site"],
            s.get("kind") or "holehe",
            s.get("detail") or "",
        )

    # GitHub public hints
    for s in parse_github_hints(raw):
        _add_sighting(
            sightings,
            seen,
            s["email"],
            s["site"],
            s.get("kind") or "github",
            s.get("detail") or "",
        )

    # Primary Holehe run (email target) — sites where the known email exists
    if ttype == "email":
        hh = parse_holehe(raw)
        for acct in hh.get("accounts") or []:
            site = acct.get("site") or acct.get("domain") or "holehe"
            _add_sighting(
                sightings,
                seen,
                target,
                f"holehe:{site}",
                "holehe",
                "email_target_presence",
            )

    return sightings


def rank_emails(sightings: list[dict]) -> list[dict]:
    """Aggregate sightings → ranked email list with scores and site lists."""
    by_email: dict[str, dict] = {}

    for s in sightings:
        email = _norm_email(s.get("email") or "")
        if not email:
            continue
        entry = by_email.setdefault(
            email,
            {
                "email": email,
                "score": 0.0,
                "occurrences": 0,
                "sites": [],
                "sources": [],
                "holehe_points": 0.0,
                "kinds": set(),
            },
        )
        kind = (s.get("kind") or "web").lower()
        site = s.get("site") or kind
        detail = s.get("detail") or ""

        if site not in entry["sites"]:
            entry["sites"].append(site)
            entry["occurrences"] += 1

        entry["sources"].append({"kind": kind, "detail": detail or site, "site": site})
        entry["kinds"].add(kind)

        if kind == "breach":
            entry["score"] += WEIGHT_BREACH
        elif kind == "profile":
            entry["score"] += WEIGHT_PROFILE
        elif kind == "holehe":
            remain = HOLEHE_SCORE_CAP - entry["holehe_points"]
            add = min(WEIGHT_HOLEHE, remain) if remain > 0 else 0.0
            entry["score"] += add
            entry["holehe_points"] += add
        elif kind in ("github", "web", "onion"):
            entry["score"] += WEIGHT_WEB
        elif kind == "recovery":
            entry["score"] += WEIGHT_WEB * 0.75
        elif kind == "target":
            entry["score"] += WEIGHT_BREACH  # known input email
        else:
            entry["score"] += WEIGHT_WEB

    ranked: list[dict] = []
    for email, entry in by_email.items():
        kinds = entry["kinds"]
        score = round(entry["score"], 2)
        if "breach" in kinds or score >= 6:
            confidence = "high"
        elif "profile" in kinds or "github" in kinds or score >= 3:
            confidence = "medium"
        else:
            confidence = "low"
        # Masked emails never high
        if "*" in email:
            confidence = "low"
        ranked.append(
            {
                "email": email,
                "score": score,
                "occurrences": entry["occurrences"],
                "sites": entry["sites"],
                "sources": entry["sources"],
                "confidence": confidence,
            }
        )

    ranked.sort(key=lambda r: (-r["score"], -r["occurrences"], r["email"]))
    return ranked


def build_alerts(
    credentials: list[dict],
    infostealer: list[dict],
    breaches: list[dict],
    onion: list[dict],
    pastes: list[dict] | None = None,
) -> list[dict]:
    alerts: list[dict] = []
    plaintext = [
        c
        for c in credentials
        if (c.get("password") or (c.get("data") and c.get("source") == "h8mail"))
        and c.get("type") != "log_hit"
    ]
    if plaintext:
        sources = sorted({c.get("source") or "?" for c in plaintext})
        corpus_hits = sum(
            1
            for c in plaintext
            if (c.get("password_corpus") or {}).get("exposed") is True
            or (c.get("password_corpus_hibp") or {}).get("exposed") is True
        )
        alerts.append(
            {
                "severity": "critical",
                "kind": "plaintext_password",
                "count": len(plaintext),
                "sources": sources,
                "message": (
                    f"{len(plaintext)} plaintext password leak(s) matched this identity — "
                    "rotate passwords immediately."
                ),
                "corpus_reused": corpus_hits,
            }
        )
    if infostealer:
        alerts.append(
            {
                "severity": "critical",
                "kind": "infostealer",
                "count": len(infostealer),
                "sources": sorted({s.get("source") or "hudsonrock" for s in infostealer}),
                "message": (
                    f"{len(infostealer)} infostealer infection record(s) — "
                    "assume session cookies and passwords are compromised."
                ),
            }
        )
    if breaches:
        alerts.append(
            {
                "severity": "high",
                "kind": "breach",
                "count": len(breaches),
                "sources": sorted({b.get("source") or "?" for b in breaches}),
                "message": f"{len(breaches)} known breach(es) list this identity.",
            }
        )
    if onion:
        alerts.append(
            {
                "severity": "high",
                "kind": "onion_mention",
                "count": len(onion),
                "sources": ["onionsearch"],
                "message": (
                    f"{len(onion)} dark-web mention(s) — unverified index hits, not confirmed leaks."
                ),
            }
        )
    if pastes:
        alerts.append(
            {
                "severity": "high",
                "kind": "paste_mention",
                "count": len(pastes),
                "sources": ["psbdmp"],
                "message": (
                    f"{len(pastes)} Pastebin dump(s) mention this identity — "
                    "review for leaked credentials."
                ),
            }
        )
    return alerts


def _collect_pivot_dirs(raw: Path) -> list[tuple[str, Path]]:
    """Return (username, pivot_dir) for raw/pivots/<user>/."""
    pivots = raw / "pivots"
    if not pivots.is_dir():
        return []
    out = []
    for d in sorted(pivots.iterdir()):
        if d.is_dir() and not d.name.startswith("_"):
            out.append((d.name, d))
    return out


def merge(slug: str) -> dict:
    root = workspace_root()
    dash = root / "dashboards" / f"dashboard_{slug}"
    raw = dash / "raw"
    target_info = load_json(dash / "target.json") or {
        "type": "unknown",
        "target": slug,
        "slug": slug,
    }
    ttype = target_info.get("type")
    target = target_info.get("target") or slug

    presence: list[dict] = []
    inconclusive: list[dict] = []
    credentials: list[dict] = []
    onion: list[dict] = []
    phone: dict = {}
    breaches: list[dict] = []
    infostealer: list[dict] = []
    analytics: dict = {}
    breach_extra: dict = {}
    tools_run: list[str] = []
    ghunt_notes: list = []
    profile_cards: list[dict] = []
    related_identities: dict[str, str] = {}
    recovery_contacts: list[dict] = []
    stealer_crosschecks: list[dict] = []
    onion_meta: dict = {}

    def add_found(items: list[dict]) -> None:
        _merge_presence(presence, [i for i in items if i.get("status") == "found" or not i.get("status")])

    def add_inconclusive(items: list[dict]) -> None:
        _merge_presence(inconclusive, items)

    def add_related(items: list[dict]) -> None:
        for r in items:
            rid = (r.get("id") or "").strip()
            if rid:
                related_identities.setdefault(rid, r.get("type") or "username")

    def merge_breaches(new_breaches: list[dict]) -> None:
        by = {((b.get("name") or "").lower()): b for b in breaches if b.get("name")}
        for b in new_breaches:
            name = (b.get("name") or "").strip()
            if not name:
                continue
            key = name.lower()
            if key in by:
                cur = by[key]
                if b.get("date") and not cur.get("date"):
                    cur["date"] = b["date"]
                if b.get("source") and b["source"] not in (cur.get("source") or ""):
                    cur["source"] = f"{cur.get('source')},{b['source']}"
            else:
                breaches.append(b)
                by[key] = b

    # Top-level username tools (username targets + legacy)
    uname_for_files = target if ttype == "username" else ""
    if (raw / "sherlock").is_dir():
        tools_run.append("sherlock")
        sh = parse_sherlock(raw / "sherlock", uname_for_files or target)
        add_found(sh["accounts"])
    if (raw / "maigret").is_dir():
        tools_run.append("maigret")
        mg = parse_maigret(raw / "maigret", uname_for_files or target)
        add_found(mg["accounts"])
        profile_cards.extend(mg.get("profile_cards") or [])
        add_related(mg.get("related_identities") or [])

    if (raw / "holehe").is_dir():
        tools_run.append("holehe")
        hh = parse_holehe(raw)
        add_found(hh["accounts"])
        add_inconclusive(hh.get("inconclusive") or [])
        recovery_contacts.extend(hh.get("recovery_contacts") or [])

    for label, dirname in (
        ("user_scanner", "user_scanner"),
        ("user_scanner", "user_scanner_email"),
        ("user_scanner", "user_scanner_username"),
    ):
        d = raw / dirname
        if d.is_dir():
            if label not in tools_run:
                tools_run.append(label)
            us = parse_user_scanner(d, source_label=dirname)
            add_found(us["accounts"])
            add_inconclusive(us.get("inconclusive") or [])

    if (raw / "socialscan").is_dir():
        tools_run.append("socialscan")
        ss = parse_socialscan(raw / "socialscan")
        add_found(ss["accounts"])

    if (raw / "gravatar").is_dir():
        tools_run.append("gravatar")
        gv = parse_gravatar(raw / "gravatar")
        add_found(gv["accounts"])
        profile_cards.extend(gv.get("profile_cards") or [])
        add_related(gv.get("related_identities") or [])
        recovery_contacts.extend(gv.get("recovery_contacts") or [])

    if (raw / "ghunt").is_dir():
        tools_run.append("ghunt")
        gh = parse_ghunt(raw / "ghunt")
        add_found(gh["accounts"])
        ghunt_notes = gh.get("notes") or []

    if (raw / "local_import").is_dir():
        tools_run.append("local_import")
        li = parse_local_import(raw / "local_import")
        add_found(li["accounts"])

    # Username pivots
    for pivot_user, pivot_dir in _collect_pivot_dirs(raw):
        if (pivot_dir / "sherlock").is_dir():
            if "sherlock" not in tools_run:
                tools_run.append("sherlock")
            sh = parse_sherlock(pivot_dir / "sherlock", pivot_user)
            add_found(sh["accounts"])
        if (pivot_dir / "maigret").is_dir():
            if "maigret" not in tools_run:
                tools_run.append("maigret")
            mg = parse_maigret(pivot_dir / "maigret", pivot_user)
            add_found(mg["accounts"])
            profile_cards.extend(mg.get("profile_cards") or [])
            add_related(mg.get("related_identities") or [])
        if (pivot_dir / "user_scanner").is_dir():
            if "user_scanner" not in tools_run:
                tools_run.append("user_scanner")
            us = parse_user_scanner(pivot_dir / "user_scanner", source_label="user_scanner_pivot")
            add_found(us["accounts"])
            add_inconclusive(us.get("inconclusive") or [])

    if (raw / "h8mail").is_dir():
        tools_run.append("h8mail")
        credentials.extend(parse_h8mail(raw)["credentials"])
    if (raw / "pwndb").is_dir():
        tools_run.append("pwndb")
        credentials.extend(parse_pwndb(raw)["credentials"])
    pastes: list[dict] = []
    if (raw / "breach_apis").is_dir():
        tools_run.append("breach_apis")
        ba = safe_parse(
            "breach_apis",
            lambda: parse_breach_apis(raw),
            {
                "breaches": [],
                "infostealer": [],
                "analytics": {},
                "credentials": [],
                "pastes": [],
                "leakcheck_found": 0,
                "services_exposed": 0,
                "comb_reported_total": None,
                "comb_raw_lines": 0,
            },
        ) or {}
        merge_breaches(ba.get("breaches") or [])
        infostealer = ba.get("infostealer") or []
        analytics = ba.get("analytics") or {}
        credentials.extend(ba.get("credentials") or [])
        pastes = ba.get("pastes") or []
        breach_extra = {
            "leakcheck_found": ba.get("leakcheck_found") or 0,
            "services_exposed": ba.get("services_exposed") or 0,
            "comb_reported_total": ba.get("comb_reported_total"),
            "comb_raw_lines": ba.get("comb_raw_lines", 0),
            "pastes": len(pastes),
        }

    if (raw / "dehashed").is_dir():
        tools_run.append("dehashed")
        dh = parse_dehashed(raw)
        credentials.extend(dh["credentials"])
        merge_breaches(dh["breaches"])
        breach_extra["dehashed_entries"] = dh["count"]
        breach_extra["dehashed_meta"] = dh.get("meta") or {}

    if (raw / "sn0int").is_dir():
        tools_run.append("sn0int")
        sn = parse_sn0int(raw)
        merge_breaches(sn.get("breaches") or [])
        add_related(sn.get("usernames") or [])

    if (raw / "github_hints").is_dir():
        tools_run.append("github_hints")
    if (raw / "email_candidates").is_dir():
        tools_run.append("email_candidates")
    if (raw / "email_candidates_scan").is_dir():
        tools_run.append("email_candidates_scan")
    if (raw / "holehe_candidates").is_dir():
        tools_run.append("holehe_candidates")

    # Onion: top-level + per-pivot onion dirs
    onion_dirs = [raw / "onionsearch"] + [
        p / "onionsearch" for _, p in _collect_pivot_dirs(raw)
    ]
    for od in onion_dirs:
        if od.is_dir():
            if "onionsearch" not in tools_run:
                tools_run.append("onionsearch")
            onion.extend(
                (safe_parse(f"onionsearch:{od.name}", lambda d=od: parse_onionsearch(d), {"hits": []}) or {}).get("hits")
                or []
            )
            if (od / "_timeout").is_file():
                onion_meta["timed_out"] = True
    # dedupe onion
    seen_o = set()
    onion_uniq = []
    for h in onion:
        u = h.get("url") or ""
        if u and u not in seen_o:
            seen_o.add(u)
            onion_uniq.append(h)
    onion = onion_uniq

    # Skip reasons from status files
    skipped = lines_status(dash, "_skipped.txt")
    for line in skipped:
        if line.startswith("onionsearch:skipped:"):
            onion_meta["skipped_reason"] = line.split(":", 2)[-1]

    if (raw / "phonsint").is_dir():
        tools_run.append("phonsint")
        ps = safe_parse(
            "phonsint",
            lambda: parse_phonsint(raw),
            {"accounts": [], "inconclusive": [], "recovery_contacts": []},
        ) or {}
        add_found(ps.get("accounts") or [])
        add_inconclusive(ps.get("inconclusive") or [])
        recovery_contacts.extend(ps.get("recovery_contacts") or [])

    if (raw / "ignorant").is_dir():
        tools_run.append("ignorant")
        ig = safe_parse(
            "ignorant",
            lambda: parse_ignorant(raw),
            {"accounts": [], "inconclusive": [], "recovery_contacts": []},
        ) or {}
        add_found(ig.get("accounts") or [])
        add_inconclusive(ig.get("inconclusive") or [])
        recovery_contacts.extend(ig.get("recovery_contacts") or [])

    if (raw / "phoneinfoga").is_dir():
        tools_run.append("phoneinfoga")
        phone = safe_parse("phoneinfoga", lambda: parse_phoneinfoga(raw), {}) or {}

    # Cross-link phones recovered from holehe into phone section
    recovered_phones = sorted(
        {
            (p.get("phoneNumber") or "").strip()
            for p in presence
            if p.get("phoneNumber")
        }
    )
    if recovered_phones:
        phone = phone or {}
        phone["recovered_from_presence"] = recovered_phones

    # Also gather recovery from presence rows that may have been merged
    seen_rec = {(r.get("site"), r.get("recovery_email"), r.get("recovery_phone")) for r in recovery_contacts}
    for p in presence:
        email_rec = (p.get("emailrecovery") or "").strip()
        phone_rec = (p.get("phoneNumber") or "").strip()
        if not email_rec and not phone_rec:
            continue
        key = (p.get("site"), email_rec, phone_rec)
        if key in seen_rec:
            continue
        seen_rec.add(key)
        recovery_contacts.append(
            {
                "site": p.get("site") or "",
                "recovery_email": email_rec,
                "recovery_phone": phone_rec,
                "source": p.get("source") or "presence",
            }
        )

    safe_parse("password_kanon", lambda: (enrich_credentials_kanon(credentials), True)[1], True)
    stealer_crosschecks = (
        safe_parse(
            "stealer_crosschecks",
            lambda: correlate_stealer_dehashed(credentials, infostealer),
            [],
        )
        or []
    )
    alerts = (
        safe_parse(
            "alerts",
            lambda: build_alerts(credentials, infostealer, breaches, onion, pastes),
            [],
        )
        or []
    )

    # Email ranking (username / email / any)
    email_sightings = (
        safe_parse(
            "email_sightings",
            lambda: collect_email_sightings(
                target=target,
                ttype=ttype or "",
                credentials=credentials,
                profile_cards=profile_cards,
                recovery_contacts=recovery_contacts,
                presence=presence,
                infostealer=infostealer,
                onion=onion,
                pastes=pastes,
                raw=raw,
            ),
            [],
        )
        or []
    )
    email_ranking = safe_parse("rank_emails", lambda: rank_emails(email_sightings), []) or []

    pivots_meta = load_json(raw / "pivots.json") or {}

    tor_status = read_text(dash / "tor_status.txt").strip()
    ok = lines_status(dash, "_ok.txt")
    failed = lines_status(dash, "_failed.txt")

    presence_found = [p for p in presence if p.get("status", "found") == "found"]
    # Keep only found in presence; inconclusive separate
    presence = presence_found

    # Core identity hints — emails ordered by ranking when available
    emails: list[str] = []
    phones = set()
    usernames = set()
    if ttype == "email":
        emails.append(target)
    elif ttype == "phone":
        phones.add(target)
    elif ttype == "username":
        usernames.add(target)

    for r in email_ranking:
        e = r.get("email") or ""
        if e and e not in emails:
            emails.append(e)

    for c in credentials:
        if c.get("email") and "@" in str(c["email"]):
            e = str(c["email"]).strip()
            if e and e not in emails:
                emails.append(e)
        if c.get("username"):
            usernames.add(c["username"])
    for p in presence:
        if p.get("username"):
            usernames.add(p["username"])
    for r in recovery_contacts:
        if r.get("recovery_email"):
            e = str(r["recovery_email"]).strip()
            if e and e not in emails:
                emails.append(e)
        if r.get("recovery_phone"):
            phones.add(r["recovery_phone"])
    for ph in recovered_phones:
        phones.add(ph)

    related_list = [
        {"id": i, "type": t}
        for i, t in sorted(related_identities.items(), key=lambda x: (x[1], x[0].lower()))
        if i.lower() != (target or "").lower()
    ]

    breaches.sort(key=lambda b: (b.get("name") or "").lower())

    # Dedupe profile cards by site+url
    seen_cards = set()
    cards_uniq = []
    for card in profile_cards:
        key = f"{card.get('site')}|{card.get('url')}"
        if key in seen_cards:
            continue
        seen_cards.add(key)
        cards_uniq.append(card)
    profile_cards = cards_uniq

    dossier = {
        "brand": "Heimdall",
        "target": target,
        "type": ttype,
        "slug": slug,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "tor": {
            "status_file": tor_status,
            "ok": any(x.startswith("tor:ok") for x in ok),
        },
        "alerts": alerts,
        "core_identity": {
            "emails": emails,
            "phones": sorted(phones),
            "usernames": sorted(usernames),
        },
        "email_sightings": email_sightings,
        "email_ranking": email_ranking,
        "related_identities": related_list,
        "profile_cards": profile_cards,
        "recovery_contacts": recovery_contacts,
        "presence": presence,
        "presence_inconclusive": inconclusive,
        "credentials": credentials,
        "breaches": breaches,
        "infostealer": infostealer,
        "stealer_crosschecks": stealer_crosschecks,
        "analytics": analytics,
        "breach_extra": breach_extra,
        "onion": onion,
        "onion_meta": onion_meta,
        "pastes": pastes,
        "phone": phone,
        "pivots": pivots_meta,
        "ghunt_notes": ghunt_notes,
        "meta": {
            "tools_run": tools_run,
            "ok": ok,
            "skipped": skipped,
            "failed": failed,
            "collect_log": read_text(dash / "_collect_log.txt")[-12000:],
        },
        "counts": {
            "presence": len(presence),
            "presence_inconclusive": len(inconclusive),
            "credentials": len(credentials),
            "breaches": len(breaches),
            "infostealer_machines": len(infostealer),
            "services_exposed": breach_extra.get("services_exposed", 0),
            "leakcheck_found": breach_extra.get("leakcheck_found", 0),
            "dehashed_entries": breach_extra.get("dehashed_entries", 0),
            "profile_cards": len(profile_cards),
            "recovery_contacts": len(recovery_contacts),
            "related_identities": len(related_list),
            "onion": len(onion),
            "pastes": len(pastes),
            "phone_dorks": len(phone.get("dorks") or []) if phone else 0,
            "email_ranking": len(email_ranking),
            "email_sightings": len(email_sightings),
            "alerts_critical": sum(1 for a in alerts if a.get("severity") == "critical"),
            "alerts_high": sum(1 for a in alerts if a.get("severity") == "high"),
            "tools_ok": len(ok),
            "tools_skipped": len(skipped),
            "tools_failed": len(failed),
        },
    }

    out_path = dash / "dossier.json"
    out_path.write_text(json.dumps(dossier, ensure_ascii=False, indent=2), encoding="utf-8")
    c = dossier["counts"]
    print(f"Wrote {out_path}")
    print(
        f"emails_ranked={c['email_ranking']} sightings={c['email_sightings']} "
        f"breaches={c['breaches']} credentials={c['credentials']} "
        f"services_exposed={c['services_exposed']} leakcheck_found={c['leakcheck_found']} "
        f"dehashed={c['dehashed_entries']} profiles={c['profile_cards']} "
        f"recovery={c['recovery_contacts']} "
        f"presence={c['presence']} inconclusive={c['presence_inconclusive']} onion={c['onion']} "
        f"alerts_critical={c['alerts_critical']} "
        f"ok={c['tools_ok']} skipped={c['tools_skipped']} failed={c['tools_failed']}"
    )
    return dossier


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: merge_results.py <slug>", file=sys.stderr)
        return 1
    slug = sys.argv[1].strip()
    if not slug or "/" in slug or ".." in slug:
        print(f"Invalid slug: {slug!r}", file=sys.stderr)
        return 1
    merge(slug)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
