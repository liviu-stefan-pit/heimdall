#!/usr/bin/env python3
"""Deep Holehe scan for Heimdall: throttled concurrency + rate-limit retry.

The shared /holehe run_scan.py fires every module at once, so a burst gets
~half the sites rate-limited. This variant caps concurrency with a
trio.CapacityLimiter and re-runs rate-limited modules once after a pause,
merging the best result per site. Output schema matches run_scan.py
(results.json / results.csv) so downstream parsing is unchanged.

Usage: run_holehe_deep.py <email> [--timeout 15] [--out-dir DIR]
                          [--concurrency 4] [--retries 3]
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import trio

HOLEHE_ROOT = Path(__file__).resolve().parents[4] / "holehe"
if str(HOLEHE_ROOT) not in sys.path:
    sys.path.insert(0, str(HOLEHE_ROOT))

from holehe.core import (  # noqa: E402
    get_functions,
    import_submodules,
    is_email,
    launch_module,
)

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
FIELDNAMES = [
    "name",
    "domain",
    "method",
    "frequent_rate_limit",
    "rateLimit",
    "error",
    "exists",
    "emailrecovery",
    "phoneNumber",
    "others",
]


def email_to_slug(email: str) -> str:
    return email.lower().replace("@", "_at_")


def normalize_row(row: dict) -> dict:
    others = row.get("others")
    if others is not None and not isinstance(others, (dict, str)):
        others = str(others)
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
        "others": others,
    }


def module_name(website) -> str:
    return getattr(website, "__name__", repr(website))


async def run_modules(websites, email: str, timeout: int, concurrency: int) -> list[dict]:
    limiter = trio.CapacityLimiter(concurrency)
    client = httpx.AsyncClient(timeout=timeout)
    out: list[dict] = []

    async def guarded(website):
        async with limiter:
            await launch_module(website, email, client, out)

    try:
        async with trio.open_nursery() as nursery:
            for website in websites:
                nursery.start_soon(guarded, website)
    finally:
        await client.aclose()
    return out


def best_by_site(rows: list[dict]) -> dict[str, dict]:
    """Keep the most informative row per site name."""
    def score(r: dict) -> int:
        if r.get("exists") and not r.get("rateLimit") and not r.get("error"):
            return 3
        if r.get("rateLimit"):
            return 1
        if r.get("error"):
            return 0
        return 2  # clean not-found

    best: dict[str, dict] = {}
    for r in rows:
        key = (r.get("name") or "").lower()
        if key not in best or score(r) > score(best[key]):
            best[key] = r
    return best


async def scan_deep(email: str, timeout: int, concurrency: int, retries: int) -> list[dict]:
    modules = import_submodules("holehe.modules")
    websites = get_functions(modules, args=None)
    by_name = {module_name(w): w for w in websites}

    raw = await run_modules(websites, email, timeout, concurrency)
    merged = best_by_site(raw)

    # Map site name -> module for retries
    name_to_module: dict[str, object] = {}
    for w in websites:
        # launch_module tags rows with r["name"]; approximate by module name stem
        stem = module_name(w).split(".")[-1]
        name_to_module[stem.lower()] = w

    attempt = 0
    while attempt < retries:
        limited = [k for k, v in merged.items() if v.get("rateLimit")]
        if not limited:
            break
        retry_mods = []
        for site in limited:
            mod = name_to_module.get(site)
            if mod is not None:
                retry_mods.append(mod)
        if not retry_mods:
            break
        # Backoff grows each attempt: 5s, 10s, 15s…
        time.sleep(5 * (attempt + 1))
        # smaller concurrency on retry to be gentle
        again = await run_modules(retry_mods, email, timeout, max(2, concurrency // 2))
        for k, v in best_by_site(again).items():
            cur = merged.get(k)
            if cur is None:
                merged[k] = v
            else:
                # replace only if retry is strictly better
                if v.get("exists") and not v.get("rateLimit"):
                    merged[k] = v
                elif cur.get("rateLimit") and not v.get("rateLimit"):
                    merged[k] = v
        attempt += 1

    rows = [normalize_row(r) for r in merged.values()]
    rows.sort(key=lambda i: (i.get("name") or "").lower())
    return rows


def write_outputs(out_dir: Path, email: str, rows: list[dict], elapsed: float) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "email.txt").write_text(email + "\n", encoding="utf-8")
    payload = {
        "email": email,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "elapsed_seconds": round(elapsed, 2),
        "sites": rows,
    }
    (out_dir / "results.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    with (out_dir / "results.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            csv_row = dict(row)
            if isinstance(csv_row.get("others"), dict):
                csv_row["others"] = json.dumps(csv_row["others"], ensure_ascii=False)
            writer.writerow(csv_row)


def main() -> int:
    parser = argparse.ArgumentParser(description="Holehe deep scan (throttled + retry)")
    parser.add_argument("email")
    parser.add_argument("--timeout", type=int, default=15)
    parser.add_argument("--out-dir", type=Path, default=None)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--retries", type=int, default=3)
    args = parser.parse_args()

    email = args.email.strip().lower()
    if not EMAIL_RE.fullmatch(email) or not is_email(email) or "/" in email or ".." in email:
        print(f"Invalid email: {args.email!r}", file=sys.stderr)
        return 1

    root = Path(__file__).resolve().parents[4]
    out_dir = args.out_dir or (root / "holehe" / "output" / email_to_slug(email))

    print(f"[holehe-deep] scanning {email} (concurrency={args.concurrency}, retries={args.retries})…")
    started = time.time()
    rows = trio.run(scan_deep, email, args.timeout, args.concurrency, args.retries)
    elapsed = time.time() - started
    write_outputs(out_dir, email, rows, elapsed)

    found = sum(1 for r in rows if r["exists"] and not r["rateLimit"] and not r["error"])
    limited = sum(1 for r in rows if r["rateLimit"])
    errors = sum(1 for r in rows if r["error"])
    print(f"Summary: total={len(rows)} found={found} rate_limited={limited} errors={errors}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
