#!/usr/bin/env python3
"""Build dark offline Heimdall dashboard HTML from dossier.json."""

from __future__ import annotations

import json
import sys
from pathlib import Path


def workspace_root() -> Path:
    return Path(__file__).resolve().parents[4]


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: build_report.py <slug>", file=sys.stderr)
        return 1
    slug = sys.argv[1].strip()
    if not slug or "/" in slug or ".." in slug:
        print(f"Invalid slug: {slug!r}", file=sys.stderr)
        return 1

    root = workspace_root()
    dash = root / "dashboards" / f"dashboard_{slug}"
    dossier_path = dash / "dossier.json"
    if not dossier_path.is_file():
        print(f"dossier.json not found: {dossier_path}", file=sys.stderr)
        return 1

    payload = json.loads(dossier_path.read_text(encoding="utf-8"))
    template_path = Path(__file__).resolve().parents[1] / "templates" / "dashboard.html"
    template = template_path.read_text(encoding="utf-8")
    embedded = json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c")

    target = payload.get("target") or slug
    generated = payload.get("generated_at") or ""
    html = (
        template.replace("__TARGET__", target)
        .replace("__SLUG__", slug)
        .replace("__GENERATED_AT__", generated)
        .replace("__OSINT_DATA_JSON__", embedded)
    )

    out = dash / "index.html"
    out.write_text(html, encoding="utf-8")
    c = payload.get("counts") or {}
    print(f"Wrote {out}")
    print(
        f"emails_ranked={c.get('email_ranking', 0)} sightings={c.get('email_sightings', 0)} "
        f"presence={c.get('presence', 0)} inconclusive={c.get('presence_inconclusive', 0)} "
        f"credentials={c.get('credentials', 0)} breaches={c.get('breaches', 0)} "
        f"profiles={c.get('profile_cards', 0)} "
        f"recovery={c.get('recovery_contacts', 0)} onion={c.get('onion', 0)} "
        f"alerts_critical={c.get('alerts_critical', 0)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
