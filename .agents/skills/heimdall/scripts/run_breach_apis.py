#!/usr/bin/env python3
"""Query free, no-account breach APIs and write normalized JSON.

Sources (all clearweb HTTPS, no key, no signup):
  - XposedOrNot   check-email + breach-analytics   (email only)
  - HudsonRock    search-by-email / search-by-username (infostealer intel)
  - ProxyNova     COMB compilation (plaintext identity:password)
  - LeakCheck     public API (breach source list + found count)
  - psbdmp.ws     Pastebin dump search (all types; leaked pastes)

Usage: run_breach_apis.py <query> <type> <out_dir>
  type in {email, username, phone}
Env:
  HEIMDALL_COMB_LIMIT   max COMB lines to pull (default 500)
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
TIMEOUT = 15


def http_get_json(url: str, retries: int = 2):
    last_exc: Exception | None = None
    for attempt in range(max(1, retries)):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": UA, "Accept": "application/json"}
            )
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw)
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if attempt + 1 < retries:
                time.sleep(0.6 * (attempt + 1))
    assert last_exc is not None
    raise last_exc


def safe(source: str, fn):
    try:
        return {"ok": True, "data": fn()}
    except Exception as exc:  # noqa: BLE001 - report, never crash the run
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def q(s: str) -> str:
    return urllib.parse.quote(str(s), safe="")


def xposedornot_check(email: str):
    return http_get_json(f"https://api.xposedornot.com/v1/check-email/{q(email)}")


def xposedornot_analytics(email: str):
    return http_get_json(f"https://api.xposedornot.com/v1/breach-analytics?email={q(email)}")


def hudsonrock_email(email: str):
    return http_get_json(
        "https://cavalier.hudsonrock.com/api/json/v2/osint-tools/"
        f"search-by-email?email={q(email)}"
    )


def hudsonrock_username(username: str):
    return http_get_json(
        "https://cavalier.hudsonrock.com/api/json/v2/osint-tools/"
        f"search-by-username?username={q(username)}"
    )


def leakcheck_public(query: str):
    return http_get_json(f"https://leakcheck.io/api/public?check={q(query)}")


def psbdmp_search(query: str, limit: int):
    """Search psbdmp.ws for Pastebin dumps mentioning the query (no key).

    Returns normalized paste records with a viewable dump URL. Any query string
    works (email / username / phone). The text field is kept truncated so the
    dossier stays small while still allowing email extraction downstream.
    DNS/host failures are raised to `safe()` and become soft skips.
    """
    data = None
    last_exc: Exception | None = None
    for url in (
        f"https://psbdmp.ws/api/v3/search/{q(query)}",
        f"https://api.psbdmp.ws/api/v3/search/{q(query)}",
    ):
        try:
            data = http_get_json(url, retries=2)
            break
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            continue
    if data is None:
        raise last_exc or RuntimeError("psbdmp unreachable")
    rows = []
    if isinstance(data, dict):
        rows = data.get("data") or data.get("results") or []
    elif isinstance(data, list):
        rows = data
    pastes = []
    for row in rows[:limit]:
        if not isinstance(row, dict):
            continue
        pid = str(row.get("id") or "").strip()
        if not pid:
            continue
        text = row.get("text") or ""
        if isinstance(text, str) and len(text) > 4000:
            text = text[:4000]
        pastes.append(
            {
                "id": pid,
                "time": row.get("time") or "",
                "tags": row.get("tags") or "",
                "length": row.get("length") or 0,
                "text": text,
                "url": f"https://psbdmp.ws/dump/{pid}",
            }
        )
    return {"count": len(pastes), "pastes": pastes}


def proxynova_comb(query: str, limit: int):
    """Pull COMB lines for the exact query string (full email / username / phone).

    Always pass the full identity — never a bare domain (e.g. gmail.com), or the
    free index returns unrelated substring junk. ProxyNova caps how far `start`
    can advance and returns HTTP 400 past it; treat paging errors as end-of-data.
    """
    lines: list[str] = []
    total = None
    page = 100
    start = 0
    while len(lines) < limit:
        want = min(page, limit - len(lines))
        url = f"https://api.proxynova.com/comb?query={q(query)}&start={start}&limit={want}"
        try:
            data = http_get_json(url)
        except Exception:  # noqa: BLE001 - paging cap reached / transient
            break
        if total is None:
            total = data.get("count")
        batch = data.get("lines") or []
        if not batch:
            break
        lines.extend(batch)
        if len(batch) < want:
            break
        start += want
        time.sleep(0.4)
    return {"count": len(lines), "reported_total": total, "lines": lines[:limit]}


def main() -> int:
    if len(sys.argv) != 4:
        print("Usage: run_breach_apis.py <query> <type> <out_dir>", file=sys.stderr)
        return 1

    query = sys.argv[1].strip()
    ttype = sys.argv[2].strip().lower()
    out_dir = Path(sys.argv[3])
    out_dir.mkdir(parents=True, exist_ok=True)

    # Never route these clearweb calls through Tor
    for var in ("ALL_PROXY", "all_proxy", "HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy"):
        os.environ.pop(var, None)

    comb_limit = int(os.environ.get("HEIMDALL_COMB_LIMIT", "500") or "500")
    paste_limit = int(os.environ.get("HEIMDALL_PASTE_LIMIT", "50") or "50")

    result: dict = {"query": query, "type": ttype, "sources": {}}
    s = result["sources"]

    if ttype == "email":
        s["xposedornot_check"] = safe("xposedornot_check", lambda: xposedornot_check(query))
        s["xposedornot_analytics"] = safe(
            "xposedornot_analytics", lambda: xposedornot_analytics(query)
        )
        s["hudsonrock_email"] = safe("hudsonrock_email", lambda: hudsonrock_email(query))
        local = query.split("@", 1)[0]
        if local and local != query:
            s["hudsonrock_username"] = safe(
                "hudsonrock_username", lambda: hudsonrock_username(local)
            )
        s["leakcheck"] = safe("leakcheck", lambda: leakcheck_public(query))
        s["proxynova_comb"] = safe(
            "proxynova_comb", lambda: proxynova_comb(query, comb_limit)
        )
        s["psbdmp"] = safe("psbdmp", lambda: psbdmp_search(query, paste_limit))
    elif ttype == "username":
        s["hudsonrock_username"] = safe(
            "hudsonrock_username", lambda: hudsonrock_username(query)
        )
        s["leakcheck"] = safe("leakcheck", lambda: leakcheck_public(query))
        s["proxynova_comb"] = safe(
            "proxynova_comb", lambda: proxynova_comb(query, comb_limit)
        )
        s["psbdmp"] = safe("psbdmp", lambda: psbdmp_search(query, paste_limit))
    elif ttype == "phone":
        s["leakcheck"] = safe("leakcheck", lambda: leakcheck_public(query))
        s["proxynova_comb"] = safe(
            "proxynova_comb", lambda: proxynova_comb(query, comb_limit)
        )
        s["psbdmp"] = safe("psbdmp", lambda: psbdmp_search(query, paste_limit))
    else:
        print(f"Unknown type: {ttype}", file=sys.stderr)
        return 1

    out_path = out_dir / "breach_apis.json"
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    ok = sum(1 for v in s.values() if v.get("ok"))
    failed_sources = [name for name, v in s.items() if not v.get("ok")]
    print(f"breach_apis: {ok}/{len(s)} sources ok → {out_path}")
    if failed_sources:
        print(f"breach_apis: soft-failed sources: {', '.join(failed_sources)}")
    # Always exit 0 when JSON was written — per-source failures are soft
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
