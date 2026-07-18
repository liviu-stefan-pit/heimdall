#!/usr/bin/env python3
"""Ignorant phone scan for Heimdall: throttled concurrency + rate-limit retry.

Ignorant (megadose) checks whether a phone number is registered on Amazon,
Instagram and Snapchat by probing public signup/login endpoints — no API key,
no login, and it does not alert the target (same model as Holehe for emails).

The phone must be split into an international country code and a national
number; we use the `phonenumbers` library for that. Output schema mirrors the
Holehe deep scanner (results.json with per-site {exists,rateLimit,error}) so
downstream parsing in merge_results.py stays uniform.

Usage: run_ignorant.py <phone> [--timeout 15] [--out-dir DIR]
                        [--concurrency 3] [--retries 2] [--country-code 40]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import trio

IGNORANT_MODULES = "ignorant.modules"


def split_phone(raw: str, default_cc: str | None) -> tuple[str, str]:
    """Return (country_code, national_number) as digit strings.

    Prefer libphonenumber parsing; fall back to a naive split when the target
    has a leading '+' but cannot be parsed for a specific region.
    """
    raw = (raw or "").strip()
    digits_plus = "".join(ch for ch in raw if ch.isdigit() or ch == "+")

    try:
        import phonenumbers  # type: ignore

        region = None
        parse_input = digits_plus if digits_plus.startswith("+") else raw
        try:
            num = phonenumbers.parse(parse_input, region)
        except Exception:
            num = None
        if num is None and default_cc:
            # Retry assuming the supplied national number belongs to default_cc.
            try:
                num = phonenumbers.parse("+" + default_cc + digits_plus.lstrip("+"), None)
            except Exception:
                num = None
        if num is not None and num.country_code:
            return str(num.country_code), str(num.national_number)
    except Exception:
        pass

    # Fallback: no phonenumbers or unparseable.
    only_digits = "".join(ch for ch in raw if ch.isdigit())
    if default_cc:
        cc = default_cc.lstrip("+")
        national = only_digits
        if national.startswith(cc):
            national = national[len(cc):]
        return cc, national
    if digits_plus.startswith("+") and len(only_digits) > 4:
        # Best-effort: assume a 2-digit country code.
        return only_digits[:2], only_digits[2:]
    return "", only_digits


def normalize_row(row: dict) -> dict:
    return {
        "name": row.get("name") or "",
        "domain": row.get("domain") or "",
        "method": row.get("method") or "",
        "frequent_rate_limit": bool(row.get("frequent_rate_limit")),
        "rateLimit": bool(row.get("rateLimit")),
        "error": bool(row.get("error")),
        "exists": bool(row.get("exists")),
        "emailrecovery": row.get("emailrecovery"),
        "phoneNumber": row.get("phoneNumber"),
    }


def _module_name(website) -> str:
    return getattr(website, "__name__", repr(website))


async def _run_modules(websites, phone, cc, timeout, concurrency, launch_module):
    limiter = trio.CapacityLimiter(concurrency)
    client = httpx.AsyncClient(timeout=timeout)
    out: list[dict] = []

    async def guarded(website):
        async with limiter:
            await launch_module(website, phone, cc, client, out)

    try:
        async with trio.open_nursery() as nursery:
            for website in websites:
                nursery.start_soon(guarded, website)
    finally:
        await client.aclose()
    return out


def _best_by_site(rows: list[dict]) -> dict[str, dict]:
    def score(r: dict) -> int:
        if r.get("exists") and not r.get("rateLimit") and not r.get("error"):
            return 3
        if r.get("rateLimit"):
            return 1
        if r.get("error"):
            return 0
        return 2

    best: dict[str, dict] = {}
    for r in rows:
        key = (r.get("name") or "").lower()
        if key not in best or score(r) > score(best[key]):
            best[key] = r
    return best


async def scan(phone, cc, timeout, concurrency, retries) -> list[dict]:
    from ignorant.core import (  # noqa: E402
        get_functions,
        import_submodules,
        launch_module,
    )

    modules = import_submodules(IGNORANT_MODULES)
    websites = get_functions(modules, args=None)
    by_stem = {_module_name(w).split(".")[-1].lower(): w for w in websites}

    raw = await _run_modules(websites, phone, cc, timeout, concurrency, launch_module)
    merged = _best_by_site(raw)

    attempt = 0
    while attempt < retries:
        limited = [k for k, v in merged.items() if v.get("rateLimit")]
        retry_mods = [by_stem[s] for s in limited if s in by_stem]
        if not retry_mods:
            break
        time.sleep(4 * (attempt + 1))
        again = await _run_modules(
            retry_mods, phone, cc, timeout, max(1, concurrency // 2), launch_module
        )
        for k, v in _best_by_site(again).items():
            cur = merged.get(k)
            if cur is None or (v.get("exists") and not v.get("rateLimit")):
                merged[k] = v
            elif cur.get("rateLimit") and not v.get("rateLimit"):
                merged[k] = v
        attempt += 1

    rows = [normalize_row(r) for r in merged.values()]
    rows.sort(key=lambda i: (i.get("name") or "").lower())
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description="Ignorant phone scan (throttled + retry)")
    ap.add_argument("phone")
    ap.add_argument("--timeout", type=int, default=15)
    ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--concurrency", type=int, default=3)
    ap.add_argument("--retries", type=int, default=2)
    ap.add_argument("--country-code", default=None)
    args = ap.parse_args()

    cc, national = split_phone(args.phone, args.country_code)
    out_dir = args.out_dir or Path.cwd()
    out_dir.mkdir(parents=True, exist_ok=True)

    if not cc or not national:
        payload = {
            "phone": args.phone,
            "country_code": cc,
            "national_number": national,
            "skipped": "unparseable_phone",
            "sites": [],
        }
        (out_dir / "results.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"[ignorant] SKIP: cannot split country code from {args.phone!r}", file=sys.stderr)
        return 2

    print(f"[ignorant] scanning +{cc} {national} (concurrency={args.concurrency})…")
    started = time.time()
    try:
        rows = trio.run(scan, national, cc, args.timeout, args.concurrency, args.retries)
    except ImportError as exc:
        print(f"[ignorant] SKIP: ignorant not importable ({exc})", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - network / trio crash → soft empty
        print(f"[ignorant] WARN: scan failed ({type(exc).__name__}: {exc})", file=sys.stderr)
        rows = []
        (out_dir / "_skipped").write_text(f"scan_error:{type(exc).__name__}\n", encoding="utf-8")
        payload = {
            "phone": args.phone,
            "country_code": cc,
            "national_number": national,
            "error": f"{type(exc).__name__}: {exc}",
            "sites": [],
        }
        (out_dir / "results.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return 2
    elapsed = time.time() - started

    payload = {
        "phone": args.phone,
        "country_code": cc,
        "national_number": national,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "elapsed_seconds": round(elapsed, 2),
        "sites": rows,
    }
    (out_dir / "results.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    found = sum(1 for r in rows if r["exists"] and not r["rateLimit"] and not r["error"])
    limited = sum(1 for r in rows if r["rateLimit"])
    print(f"Summary: total={len(rows)} found={found} rate_limited={limited}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
