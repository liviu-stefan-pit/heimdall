# Security notes

Short version of what matters when running Heimdall. The README expands on this.

## Do

- Keep `dashboards/` on disk only; it is gitignored.
- Store tokens and cookies in `.env` (gitignored), never in chat.
- Assume recovered passwords are burned — rotate them in the real services.
- Only target what you are allowed to investigate.

## Do not

- Commit, push, upload, or publish dossiers.
- Paste plaintext passwords or session cookies into an LLM chat.
- Enable GHunt / h8mail unless you understand the auth material you are providing.
- Host `dashboards/` on a public URL.

## Network

- Clearweb collectors talk to third-party hosts from your IP.
- OnionSearch uses Tor SOCKS (`127.0.0.1:9050`) when available.
- Password exposure checks send **hash prefixes only** (HIBP SHA-1 range, XposedOrNot Keccak-512 style k-anon) — not plaintext.

## Incident-ish checklist

If you leaked a dossier by mistake:

1. Take the file / host offline.
2. Rotate any passwords that appeared in the report.
3. Treat session-related findings (infostealer hits) as “assume cookies stolen.”
4. Do not try to “scrub” by force-pushing secrets that already left your machine — rotate instead.
