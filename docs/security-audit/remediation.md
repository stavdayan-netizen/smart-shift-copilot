# Security audit: remediation and verification

Companion to [findings.md](findings.md) (OWASP Top 10:2025, audited commit `4a0d6d7`). Branch `security-audit-top10-2025`, pull request #55. Date: 2026-12-02.

**Status:** delivered through pull request #55, merged into `main` on 2026-12-02 after CI passed on the final commit. CI is green (SQLite, PostgreSQL 16 and the skipped-by-design `evals` job) after two fixes that the local run could not show; see below.

## Final status of the ten findings

| ID | Sev. | Finding | Status | What remains |
|---|---|---|---|---|
| SC-01 | Medium | No browser security headers | **Fixed** | Header behavior through Railway's edge and over HTTPS is unverified |
| SC-02 | Medium | Unset `APP_ENV` fails open | **Fixed** | CI needed `APP_ENV: local` (done). Owner confirmed `APP_ENV=production` on the production `web` service |
| SC-03 | Low | `/health` discloses configuration | **Fixed** | None |
| SC-04 | Low | CI and dependency hygiene | **Partially remediated** | Done: workflow token permissions, Dependabot. **Open:** hash-locked requirements, Actions pinned by commit, Postgres image by digest, unpinned transitive dependencies |
| SC-05 | Low | scrypt cost | **Fixed** | None |
| SC-06 | Medium | Logout did not revoke the session | **Fixed** | Behavior change: logout signs out every device |
| SC-07 | Low | Security events lacked a client reference | **Partially remediated** | Done: a keyed-hash `client` field (deliberately not the address). **Open:** behind Railway's proxy it identifies the proxy unless `CLIENT_IP_HEADER` is set (the right header is unverified); no alerting is implemented |
| SC-08 | Low | Exception text in tool results and `runs.error` | **Fixed** | None |
| SC-09 | Info | One shared manager credential, no MFA; name-keyed lockout | **Deferred risk** (not accepted permanently) | A second factor and a lockout that cannot be abused against a named account are design work to schedule before wider use. Until then it is mitigated by a 12-character minimum in production, throttling and logging |
| SC-10 | Info | `.gitignore` gaps | **Fixed** | None |

## Fixes

| ID | Change | Files | Tests |
|---|---|---|---|
| SC-01 | Strict CSP (`default-src 'self'`, no inline script or style, `frame-ancestors 'none'`, `object-src 'none'`, `base-uri 'none'`), `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, HSTS in production only. Added to every response, including blocked ones | `app/security.py` | headers on 5 paths, policy strictness, HSTS only in production, blocked responses |
| SC-02 | Startup refuses an unset `APP_ENV` when `DATABASE_URL` is a server database, and any `APP_ENV` other than `local`, `staging`, `production` | `app/config.py`, `.github/workflows/ci.yml` | 4 configuration cases plus 4 invalid names |
| SC-03 | `/health` returns `{"status": "ok"}` or 503 `{"status": "degraded"}`; causes stay in the `health_failed` log event | `app/main.py` | public body, cause kept in logs; two older tests updated that had asserted the disclosure |
| SC-04 | `permissions: contents: read` for the workflow; Dependabot for pip and GitHub Actions (update proposals only) | `.github/workflows/ci.yml`, `.github/dependabot.yml` | none (configuration) |
| SC-05 | scrypt p=5 (OWASP-listed equivalent at N=2^14, r=8); older hashes still verify | `app/passwords.py` | new hashes use p=5, old p=1 hashes verify |
| SC-06 | Logout bumps the account's `token_version`, so a copied cookie stops working; audited as `session.logout`; a missing, forged or stale cookie changes nothing | `app/auth.py`, `app/main.py` | copied cookie dead, all devices signed out and audited, invalid cookies harmless, stale cookie cannot sign out a newer session |
| SC-07 | `client` field on `auth_failed`, `login_blocked`, `csrf_blocked`, `forbidden`: a keyed hash of the address, not the address | `app/throttle.py`, `app/auth.py`, `app/security.py`, `runbook.md` | reference present, raw address absent |
| SC-08 | Tool results and `runs.error` hold the error type and place, never the message | `app/tools/registry.py`, `app/agent.py` | tool error and failed run with synthetic secrets |
| SC-10 | `.env.*` (except the example), `*.sqlite`, `*.sqlite3` ignored | `.gitignore` | none (configuration) |

Also added focused authorization tests: employees get 403 on every manager route, the manager gets 403 on employee routes, no session gives 401 everywhere, another manager's conversation is 404, and the cron endpoint needs its own secret. Documentation updated: `runbook.md` (security events, logout), `docs/deployment-plan.md`, `docs/deploy-railway.md` (section 3.5).

## Verification: what was and was not verified

**Verified locally (development machine, Windows, Python 3.12, synthetic data, mocked model):**

| Check | Result |
|---|---|
| Existing tests | 308 passed, 1 skipped before; unchanged tests still pass |
| New tests | 39. **21 fail with the fixes removed**; the other 18 (authorization checks) pass either way and guard against regression |
| Full suite after fixes | **347 passed, 1 skipped** (about 3 minutes 47 seconds; about 1 minute 7 seconds before. The slower hashing, p=5, accounts for most of that) |
| Dependencies, actual install | Isolated environment from `requirements.txt`, 42 packages, `pip check` clean, pip-audit: no known vulnerabilities (the earlier metadata-only estimate differed only by `colorama` on Windows and `uvloop` on Linux) |
| Bandit | 7 low or medium items, all in developer scripts, none in `app/` (unchanged by the fixes) |
| Running app on loopback | Headers present on `/`, login and mock-model chat work, no CSP violation in one browser's console, logout returns 204 and the session then gets 401 |

**Verified in CI (GitHub Actions, Ubuntu, SQLite and PostgreSQL 16):** the SQLite job passed on every run. The PostgreSQL job failed twice, both caused by the fail-closed `APP_ENV` check (SC-02) meeting a server `DATABASE_URL` without a stated environment: first the CI `alembic upgrade head` step (fixed by `APP_ENV: local` in the workflow), then three clock-override tests that cleared `APP_ENV` (fixed by stating it in the test). The third run passed all jobs. The `evals` job makes no model call without the `ANTHROPIC_API_KEY` secret, which is not configured; it only printed its skip message.

**Not verified (production and deployed behavior):**

- Any behavior of the **deployed Railway site**: headers through Railway's edge, HSTS and TLS, the platform health check against the new `/health` body, `Secure` cookie behavior over HTTPS.
- The production variables other than `APP_ENV` (the owner confirmed `APP_ENV=production` on `web`; the strength of `MANAGER_PASSWORD` and `APP_SECRET`, `CLIENT_IP_HEADER` and `ALLOWED_ORIGINS` were not checked).
- PostgreSQL 18 (production) behavior; CI uses 16 and local tests use SQLite.
- What existing production sessions and stored hashes do at the first deploy (old p=1 hashes are tested to verify; sessions stay valid until logout).
- Browsers other than one; dynamic security testing of any kind.

## Railway compatibility

The owner reports that the production environment has only the `web` service and Postgres, with `APP_ENV=production` set on `web`. Reading the repository:

| Point | Assessment |
|---|---|
| Startup | `.railway/railway.ts` starts `web` with `alembic upgrade head && uvicorn ...`; both read settings, and `APP_ENV` is set, so the new check passes. |
| Health check | `healthcheckPath: "/health"`; it needs status 200, which the new `{"status": "ok"}` body returns. |
| **No `digest` service** | **Does not affect merge readiness.** The `digest` service is defined in `railway.ts` but is not part of the running production environment, and nothing in `web` depends on it. If it is ever created (for example by `railway config apply`), it must also have `APP_ENV`, or it will refuse to start. `POST /internal/digest` on `web` simply answers 401 without a `CRON_SECRET`. |
| Cookies and HSTS | Unchanged requirement: `APP_ENV=production` also enables the `Secure` cookie and now HSTS. |

Conclusion: compatible with the described production setup. Remaining deployment risk is limited to the unverified items above.

## Behavior changes to know before deploying

1. **`APP_ENV` must be set** wherever `DATABASE_URL` is a server database (confirmed for `web`; CI now sets it for its PostgreSQL job).
2. **Logout signs the account out on every device.**
3. **`/health` no longer shows details.** The platform health check only needs the status code.
4. **The CSP assumes nothing is loaded from other origins and no inline script or style exists.** Adding a CDN, analytics script or inline style requires revisiting `app/security.py`; `tests/test_ui_shell.py` guards the inline rules.
5. Login now costs about five times the hashing work of before; the per-name and per-address throttles bound it.

## Secret-scanner findings: reviewed (2026-12-02)

The 19 flags (Gitleaks 1, detect-secrets 18) raised at the audited commit `4a0d6d7` were reviewed with a **local, deterministic classifier**. It never printed, logged or reported a value, a line or a hash, and nothing from the flagged lines went to a model. For each flag it recovered the flagged string exactly by testing the line's substrings against the scanner's own SHA-1 (all 19 were recovered; the Gitleaks flag shares its line with a detect-secrets flag and was matched to that value), then classified it from structure and context only: known real-token formats (Anthropic, OpenAI, AWS, GitHub, Slack, Stripe, JWT, private keys), marker words, placeholder syntax, repetition, whether it is a readable word or phrase rather than random, whether it appears anywhere outside tests and CI, and what the surrounding file does.

**Result: 13 confirmed test or example values, 6 confirmed by structure (test-only), 0 potential real credentials, 0 unresolved. No flag matched a known real-token format. No credential rotation is required on this evidence.**

| File (line at `4a0d6d7`) | Scanner and rule | Classification | Deterministic evidence (no value shown) |
|---|---|---|---|
| `.env.example` 21 | detect-secrets, Basic Auth Credentials | Confirmed example value | 4 characters, very low variety, an ordinary word that appears in 22 application files |
| `.github/workflows/ci.yml` 23, 24 | detect-secrets, Secret Keyword | Confirmed test value | Marker word, readable lowercase phrase, inside a CI job that runs the tests with the fake model, appears only in test and CI files |
| `.github/workflows/ci.yml` 38, 51 | detect-secrets, Secret Keyword; Basic Auth Credentials | Confirmed test value | 8-character ordinary word with a marker word, in the same CI test job, on the lines that configure the CI database service's own credentials |
| `app/passwords.py` 19 | detect-secrets, Base64 High Entropy String | Confirmed non-secret constant | 32 all-unique characters, used as the character set of `secrets.choice` (the access-code alphabet) |
| `docs/deploy-railway.md` 112 | detect-secrets, Secret Keyword | Confirmed non-credential text | A prose sentence of ordinary words, no digits; the keyword rule matched text, not a value |
| `docs/deploy-railway.md` 290; `tests/test_config.py` 64 | detect-secrets, Secret Keyword | Confirmed example value | 5-character ordinary word found in several application files |
| `tests/conftest.py` 18, 19, 23 | detect-secrets, Secret Keyword | Confirmed test value | Marker words, readable phrases or ordinary words, appear only in test and CI files |
| `tests/conftest.py` 19 | Gitleaks, generic-api-key | Confirmed test value | Same line and value as the detect-secrets flag above |
| `tests/test_auth.py` 164; `tests/test_clock.py` 48; `tests/test_config.py` 37, 47; `tests/test_logging.py` 10, 28 | detect-secrets, Secret Keyword; Hex High Entropy String | **Confirmed by structure (test-only)** | No marker word, but each string appears **only** in test files, in no application, configuration, example, CI or deployment file, with entropy below the range of random credentials |

**What this does and does not establish.** The six test-only values are confirmed by structure, not by an explicit marker: a deterministic check cannot prove that nobody once typed a real secret into a test literal. If the repository owner recognizes any of those six lines (`tests/test_auth.py` 164, `tests/test_clock.py` 48, `tests/test_config.py` 37 and 47, `tests/test_logging.py` 10 and 28) as something real, treat it as exposed and rotate it. The review covered only these 19 flags in the tree at the audited commit: **Git history was not scanned**, no other file was scanned, and detector recall is limited, so this does not show that the repository contains no secret.

## Deployment and manual functional verification (owner-reported)

The repository owner reports that pull request #55 was **deployed to Railway successfully** and that **manual post-deployment functional checks passed**. The specific checks were not recorded in this repository, and this report cannot add detail to them.

**This is not a production security audit.** It is a functional confirmation that the deployed application works. Not performed or not recorded: inspection of the response headers and HSTS through Railway's edge, TLS review, a check of the production variables beyond `APP_ENV=production` on `web` (owner-verified earlier), dynamic security testing, scanning of the production site, and a check of the session behavior at the first deploy. The "Not verified" list above therefore still applies to security behavior in production, except that startup, health and basic function are reported working.

## Other residual risk

| Item | Status |
|---|---|
| Audit log immutability | Enforced through the ORM only, not by the database; a database administrator can change rows |
| Alerting | A runbook recommendation only; no automatic alert on `login_blocked` or repeated `auth_failed` |
| Detection limits | One reviewer plus tools; no dynamic test, no TLS or hosting review, **no Git history scan** (the 19 flags are reviewed, history is not) |

## Reproduce

Isolated environment from `requirements.txt`, then `pytest` (nothing else to set; the tests use a temporary database and the mock model). Static checks: Bandit on `app alembic scripts evals`; pip-audit on `pip freeze`.
