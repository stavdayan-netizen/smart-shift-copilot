# Security audit: OWASP Top 10:2025 (findings)

Target: Smart Shift Copilot / Shiftimizer, commit `4a0d6d7` (main, 2026-11-18). Audit date: 2026-12-01. Status: **findings as first reported, before fixes.** What was fixed, verified and left open is in [remediation.md](remediation.md).

## Method and limits

| Part | What was done |
|---|---|
| Automated, local | Bandit 1.9.4 on `app`, `alembic`, `scripts`, `evals`; pip-audit 2.10.1 and OSV-Scanner 2.7.1 (offline database) on the 10 pinned requirements **plus their transitive dependencies, resolved from PyPI metadata** (42 packages; the resolution is an approximation of what an install would pick); Gitleaks 8.30.1 and detect-secrets 1.5.0 on the working tree |
| Manual | Reading of `app/` (authentication, sessions, passwords, throttling, authorization, availability, submissions, logging, audit, agent and tools, configuration, seed, digest), `static/` (markdown renderer, page shell, DOM sinks by search), CI workflow, ignore rules and environment example |
| Not done | **No dynamic testing** (no running app, no HTTP probing, no TLS or deployment checks). **No Git history scan** (shallow clone). Files and lines flagged by the secret scanners (test fixtures, CI test values, one constant in `app/passwords.py`, example environment file) were **masked and not inspected**; they look like test or example values but this is unverified. Transitive dependency versions are inferred. Existing tests were **not run** yet |
| Independence | One reviewer plus tools. "No finding" means the reviewed code showed none, not that none exists |

## Result in one line

**No critical or high findings.** Ten findings (3 medium, 5 low, 2 informational); SC-09 is a deferred-risk note (to be scheduled, not accepted permanently) and the rest are planned fixes. The codebase shows deliberate security work: server-side authorization on every route (with a route-inventory test), scrypt-hashed random access codes, signed sessions, CSRF defence, DB-backed login throttling, secret-scrubbing logs, an append-only audit log, read-only AI tools, and a front end without HTML-injection sinks.

## Findings

| ID | Sev. | Top 10:2025 | Finding | Evidence | Planned fix |
|---|---|---|---|---|---|
| SC-01 | Medium | A02 | **No browser security headers**: no Content-Security-Policy, `X-Content-Type-Options`, clickjacking protection (`frame-ancestors`/`X-Frame-Options`), `Referrer-Policy`, `Permissions-Policy`, or HSTS. Already tracked upstream as "issue #15" and noted in `docs/deployment-plan.md`; the UI is CSP-ready (test `test_no_inline_styles_or_scripts...`) | `app/security.py` adds only `Cache-Control` on `/api`; search for header names finds nothing in `app/` | Add the headers in `SecurityMiddleware`: `default-src 'self'`, `frame-ancestors 'none'`, `base-uri 'none'`, `form-action 'self'`, `nosniff`, `Referrer-Policy: no-referrer`, HSTS in production only; tests for `/`, `/static`, `/api` |
| SC-02 | Medium | A02, A10 | **Insecure default: unset `APP_ENV` means "local"** (no `Secure` cookie, random per-process `APP_SECRET`, no strength checks). A production deploy that forgets `APP_ENV=production` fails open | `app/config.py` `load_settings` | Refuse to start when `APP_ENV` is unset and the database is not SQLite (fail closed); tests |
| SC-03 | Low | A02 | `/health` is unauthenticated and returns environment, model, provider, database kind, clock mode and problem text | `app/main.py` `health` | Public body reduced to status only; details stay in logs; tests updated |
| SC-04 | Low | A03, A08 | CI and dependency hygiene: no `permissions:` block (default token rights), actions pinned by tag not commit, `postgres:16` by tag, **transitive dependencies unpinned and no hashes**, no automated dependency updates | `.github/workflows/ci.yml`, `requirements.txt` | Add `permissions: contents: read` and Dependabot config for pip and Actions; **residual (documented, not fixed): hash-locking and commit-pinning need a verified resolution and live lookups** |
| SC-05 | Low | A04 | scrypt cost N=2^14, r=8, p=1 is below OWASP's primary recommendation. Random 50-bit employee codes are protected by throttling; the **human-chosen manager password** is the weaker secret | `app/passwords.py` | Use p=5 (an OWASP-listed equivalent at the same memory); stored parameters are self-describing, so existing hashes still verify; tests |
| SC-06 | Medium | A07 | **Logout does not revoke the session**: it only deletes the cookie. A stolen cookie works until it expires (24 hours) | `app/main.py` `logout`; `app/auth.py` token has no server-side state | On logout, bump the account's `token_version` (signs out everywhere, documented) and audit it; tests |
| SC-07 | Low | A09 | Security events (`auth_failed`, `login_blocked`, `csrf_blocked`, `forbidden`) carry no client address; no alerting hook. Forensics after an attack would lack the source | `app/auth.py`, `app/security.py`, `app/logging_setup.py` | Add the trusted client address (when configured) to those events; alerting stays a documented runbook item |
| SC-08 | Low | A10, A09 | **Raw exception text is exposed in two places**: unexpected tool errors return `Type: message` to the model (and it may relay it), and `runs.error` stores the full message (up to 2,000 chars), contradicting the module's own "never log messages" rule | `app/tools/registry.py`, `app/agent.py` `finish_run` | Return and store only the error type and a short stack; tests |
| SC-09 | Info | A06, A07 | Design notes, **accepted risk, to be documented**: one shared manager credential, no MFA; name-keyed lockout lets anyone lock a named account for up to 15 minutes (the usual trade-off) | `app/auth.py`, `app/throttle.py` | Document as a deferred risk in `remediation.md`; schedule a second factor and a lockout that cannot be abused against a named account; no code change now |
| SC-10 | Info | A02 | `.gitignore` covers `.env` but not `.env.*` variants or SQLite file extensions other than `.db` | `.gitignore` | Add `.env.*` (keeping `.env.example`) and `*.sqlite*` |

## Coverage by category

| Category | Methods | Result |
|---|---|---|
| A01 Broken Access Control | Manual review of every route and its dependency, owner checks (`owned_or_404`), mass-assignment (`extra="forbid"`), tests list; no dynamic test | **No finding.** Not tested live |
| A02 Security Misconfiguration | Manual: configuration, headers, defaults, health, ignore rules | SC-01, SC-02, SC-03, SC-10 |
| A03 Software Supply Chain Failures | pip-audit and OSV on 42 packages; CI review | **0 known vulnerabilities**; SC-04 |
| A04 Cryptographic Failures | Manual: hashing, signing, comparison, randomness, cookie flags. TLS and the deployment were **not tested** | SC-05 |
| A05 Injection | Manual plus Bandit: no raw SQL (one constant `SELECT 1`), ORM only, no `innerHTML`, markdown renderer uses text nodes and a fixed tag list, LLM prompt-injection handling in the system prompt and read-only manager-only tools | **No finding** in the app. Bandit reported 7 low or medium items, all in developer scripts (subprocess with fixed arguments, a localhost debug URL): not exploitable, noted only |
| A06 Insecure Design | Manual: threat-minded design is visible (read-only tools, spend cap, manager-only copilot, untrusted free text) | SC-09 |
| A07 Authentication Failures | Manual: login, throttling, enumeration resistance, session lifetime, rotation | SC-06, SC-09 |
| A08 Software or Data Integrity Failures | Manual: CI, audit log (append-only through the ORM only, not enforced in the database), signed cookies | SC-04 |
| A09 Security Logging and Alerting Failures | Manual: scrubbing, audit record, events | SC-07 |
| A10 Mishandling of Exceptional Conditions | Manual: fail-closed handlers, stream errors, tool errors | SC-08 |

Dynamic Top 10 checks (live authorization, header presence on the deployed site, rate limits in practice, TLS) were **not tested**.
