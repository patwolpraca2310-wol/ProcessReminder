# Security policy

## Supported version

Only the latest version on the default branch (currently 2.0.0) receives fixes. This is a personal
portfolio project, so no response time is guaranteed.

## Reporting a vulnerability

Please do not open a public issue with details of a vulnerability. Use GitHub's private reporting:
**Security → Report a vulnerability** on the repository page. Describe the affected version, the
steps to reproduce and the impact.

Do not attach real business data, passwords or other people's personal data to a report.

## Security model

ProcessReminder is a single-user desktop application without accounts or a server.

- It trusts the current Windows user. Anyone who can write to that user's profile can change the data.
- Data files are stored unencrypted; do not keep secrets in them.
- Links from data files are opened only if they are `http` or `https`.
- The local control channel accepts commands only with a per-user token.
- The installer is not code-signed. Build it from source if you need to verify what it contains.

## Known vulnerability: CVE-2026-137940 (Pillow)

Assessed on 30 December 2026.

| | |
|---|---|
| Advisory | [GHSA-rr9w-vmjp-9cg9](https://github.com/python-pillow/Pillow/security/advisories/GHSA-rr9w-vmjp-9cg9), moderate, published 22 December 2026 |
| Affected | every Pillow version up to and including 13.0.0, the latest release |
| Effect | integer overflow in `ImageMath` division or modulo by -1 crashes the process (availability only) |
| Fix | merged upstream ([pull request 10641](https://github.com/python-pillow/Pillow/pull/10641), milestone 13.1.0), not yet released |
| Reachable here | no |

Why it is not reachable:

- Neither this project nor CustomTkinter, pystray, darkdetect, packaging or six imports `ImageMath`.
- Running the application with import tracing, and opening its views and dialogs, never loads
  `PIL.ImageMath` or its native module.
- The only image files Pillow opens are the application's own icon; no user images are processed.

Pillow is required for the user interface graphics. Downgrading is not an option: 12.3.0 has the
same flaw and eleven further advisories that 13.0.0 fixes. The advisory stays visible in the CI
report; upgrade to 13.1.0 when it is released and then remove the CI exception.
