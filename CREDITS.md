# Credits

Heimdall orchestrates other people’s work. Credit belongs upstream. Links below are the projects and services this skill calls or installs. If something is missing, open a PR.

## Collectors (cloned / installed by setup or opt-in)

| Project | Role in Heimdall | Link |
| --- | --- | --- |
| Maigret | Username presence + public profile fields | https://github.com/soxoj/maigret |
| Holehe | Email registration checks across sites | https://github.com/megadose/holehe |
| ignorant | Phone existence checks (e.g. Amazon / Instagram / Snapchat modules) | https://github.com/megadose/ignorant |
| OnionSearch | Dark-web / onion search engines via Tor | https://github.com/megadose/OnionSearch |
| user-scanner | Username and email scanning | https://github.com/kaifcodec/user-scanner |
| socialscan | Username / email availability checks | https://github.com/iojw/socialscan |
| PhoneInfoga | Phone number OSINT (free scanners) | https://github.com/sundowndev/phoneinfoga |
| Sherlock | Optional username hunt (slow; overlaps Maigret) | https://github.com/sherlock-project/sherlock |
| GHunt | Optional Google account OSINT (requires cookies) | https://github.com/mxrch/GHunt |
| h8mail | Optional local breach-file hunting | https://github.com/khast3x/h8mail |
| sn0int | Optional modules (install yourself; not bundled by default) | https://github.com/kpcyrd/sn0int |
| Tor | SOCKS proxy for OnionSearch | https://www.torproject.org/ |
| uv | Preferred tool for creating Python venvs / installs | https://github.com/astral-sh/uv |

## Free HTTP APIs / data sources (no Heimdall API key)

| Service | Role | Link |
| --- | --- | --- |
| XposedOrNot | Email breach check / analytics; k-anon password corpus | https://xposedornot.com/ |
| Hudson Rock | Infostealer / free OSINT JSON endpoints | https://www.hudsonrock.com/ |
| LeakCheck (public API) | Public breach / source listing | https://leakcheck.io/ |
| ProxyNova COMB | Free COMB identity:password line search | https://www.proxynova.com/tools/comb/ |
| psbdmp.ws | Pastebin dump search | https://psbdmp.ws/ |
| Have I Been Pwned — Pwned Passwords | k-anonymous password range API | https://haveibeenpwned.com/Passwords |
| Gravatar | Public profile JSON for an email hash | https://en.gravatar.com/site/implement/profiles/ |
| GitHub API | Public profile / search hints (optional token) | https://docs.github.com/en/rest |

## Libraries (notable)

| Library | Role | Link |
| --- | --- | --- |
| pycryptodome | Hashing helpers for k-anon password checks | https://www.pycryptodome.org/ |
| phonenumbers | Parse / split phone country code for ignorant | https://github.com/daviddrysdale/python-phonenumbers |

## Intentionally not used / removed from default path

These appear in older notes or local clones elsewhere; Heimdall does **not** treat them as default collectors:

- DeHashed, pwndb — retired / unreliable for this skill’s free path  
- Toutatis — removed (required Instagram session cookie)  
- Osintgram / InstaCrawler — forbidden in the skill rules  

## License note

This repository’s original glue (skill docs, scripts, dashboard template) is MIT. Each upstream project and API keeps its own license and terms. Using Heimdall does not grant extra rights to those services.
