# Security audit: remediation and verification

Companion to [findings.md](findings.md) (OWASP Top 10:2025, commit `4a0d6d7`). Branch `security-audit-top10-2025`. Date: 2026-12-01.

## Summary

All nine planned fixes (SC-01 to SC-08 and SC-10) are implemented with tests, SC-09 is documented as an accepted risk, and the CI hash-pinning part of SC-04 stays as a documented residual. The test suite went from **308 passed, 1 skipped** to **347 passed, 1 skipped** (39 new tests); the same Bandit, pip-audit and secret-scan results as before were reproduced after the changes. Nothing was pushed or merged.

## Fixes

| ID | Change | Files | Tests |
|---|---|---|---|
| SC-01 | Strict CSP (`default-src 'self'`, no inline script or style, `frame-ancestors 'none'`, `object-src 'none'`, `base-uri 'none'`), `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, HSTS in production only. Added to every response, including blocked ones | `app/security.py` | headers on 5 paths, policy strictness, HSTS only in production, blocked responses |
| SC-02 | Startup refuses an unset `APP_ENV` when `DATABASE_URL` is a server database, and any `APP_ENV` other than `local`, `staging`, `production` | `app/config.py` | 4 configuration cases plus 4 invalid names |
| SC-03 | `/health` returns `{"status": "ok"}` or 503 `{"status": "degraded"}`; causes stay in the `health_failed` log event | `app/main.py` | public body, cause kept in logs; two older tests updated that had asserted the disclosure |
| SC-04 | `permissions: contents: read` for the workflow; Dependabot for pip and GitHub Actions (update proposals only) | `.github/workflows/ci.yml`, `.github/dependabot.yml` | none (configuration) |
| SC-05 | scrypt p=5 (OWASP-listed equivalent at N=2^14, r=8); older hashes still verify | `app/passwords.py` | new hashes use p=5, old p=1 hashes verify |
| SC-06 | Logout bumps the account's `token_version`, so a copied cookie stops working; audited as `session.logout`; a missing, forged or stale cookie changes nothing | `app/auth.py`, `app/main.py` | copied cookie dead, all devices signed out and audited, invalid cookies harmless, stale cookie cannot sign out a newer session |
| SC-07 | `client` field on `auth_failed`, `login_blocked`, `csrf_blocked`, `forbidden`: a keyed hash of the address, not the address | `app/throttle.py`, `app/auth.py`, `app/security.py`, `runbook.md` | reference present, raw address absent |
| SC-08 | Tool results and `runs.error` hold the error type and place, never the message | `app/tools/registry.py`, `app/agent.py` | tool error and failed run with synthetic secrets |
| SC-10 | `.env.*` (except the example), `*.sqlite`, `*.sqlite3` ignored | `.gitignore` | none (configuration) |

Also added focused authorization tests: employees get 403 on every manager route, the manager gets 403 on employee routes, no session gives 401 everywhere, another manager's conversation is 404, and the cron endpoint needs its own secret. Documentation updated: `runbook.md` (security events), `docs/deployment-plan.md`.

## Verification

| Check | Result |
|---|---|
| Existing tests | 308 passed, 1 skipped before; unchanged tests still pass |
| New tests | 39. **21 of them fail with the fixes removed**; the other 18 (authorization checks) pass either way and guard against regression |
| Full suite after fixes | **347 passed, 1 skipped** (about 3 minutes 47 seconds; it was about 1 minute 7 seconds before. The slower hashing, p=5, accounts for most of that; a test-only cost override would restore the speed) |
| Dependencies, **actual install** | Isolated environment from `requirements.txt` with `--only-binary`: 42 packages. `pip check` clean. pip-audit: **no known vulnerabilities**. This replaces the earlier metadata-only estimate (the sets differed only by `colorama` on Windows and `uvloop` on Linux) |
| Bandit after | 7 low or medium items, all in developer scripts, none in `app/` (unchanged) |
| Secret scan after | One flag in `tests/conftest.py` (a test fixture line; masked and not inspected), unchanged |
| Running app, local only | Started on loopback with synthetic data and the mock model: headers present on `/`, page and login render, the chat stream works, no CSP violation in the browser console, logout returns 204 and the session then gets 401 |

## Behavior changes to know before deploying

1. **`APP_ENV` must be set** wherever `DATABASE_URL` is a server database. `docs/deploy-railway.md` already sets it for the web and digest services; a service without it will now refuse to start instead of running with local defaults.
2. **Logout signs the account out on every device.**
3. **`/health` no longer shows details.** Railway's health check only needs the status code.
4. **The CSP assumes nothing is loaded from other origins and no inline script or style exists.** Adding a CDN, analytics script or inline style requires revisiting `app/security.py`; `tests/test_ui_shell.py` already guards the inline rules.
5. Login now costs about five times the hashing work of before; the per-name and per-address throttles bound it.

## Residual risk and accepted risk

| Item | Status |
|---|---|
| SC-04 (hash-locked requirements, Actions pinned by commit, Postgres image by digest) | **Not fixed.** Needs a verified resolution and live lookups. Dependabot now proposes updates; transitive dependencies remain unpinned in `requirements.txt` |
| **SC-09** single shared manager credential, no MFA | **Accepted, documented.** The password is checked for length (12+) in production, throttled and logged. Adding a second factor is a design change for a later phase |
| SC-09 name-keyed lockout | **Accepted, documented.** Five failures lock a name for 60 seconds, doubling to 15 minutes; anyone who knows the manager's name can cause a short lockout. The per-address throttle is off in production without `CLIENT_IP_HEADER` |
| Audit log immutability | Enforced through the ORM only, not by the database; a database administrator can change rows |
| Detection limits | No dynamic test of the deployed site, no TLS or hosting review, no Git history scan, no browser matrix. The CSP was tried in one browser only. Secret-scanner flags in test and CI files were not inspected |

## Reproduce

Isolated environment from `requirements.txt`, then `pytest` (set nothing else; the tests use a temporary database and the mock model). Static checks: Bandit on `app alembic scripts evals`; pip-audit on `pip freeze`.
