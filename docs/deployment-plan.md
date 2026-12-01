# Deployment plan — Smart Shift Copilot

**Status: PLAN. No Railway resources exist. Nothing here has been run.** Companion to the instructor's `docs/deploy-railway.md` (full CLI/dashboard walkthrough, kept as reference) and `architecture.md` §10.

## Minimal setup (course submission)

Dashboard route; nothing here has been run. The web service plus PostgreSQL is all that is needed; skip the digest service.

1. Railway: New Project, Deploy from GitHub repo `stavdayan-netizen/smart-shift-copilot` (allow Railway's GitHub app on the fork), then add the PostgreSQL database.
2. Web service, Settings: start command `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`; health check path `/health`; generate a public domain.
3. Web service, Variables: `APP_ENV=production`, `MANAGER_NAME`, `MANAGER_PASSWORD` (12+ chars), `APP_SECRET` (32+ chars, random), `DATABASE_URL=${{Postgres.DATABASE_URL}}`, `TIMEZONE=Asia/Jerusalem`, `MODEL=claude-sonnet-5-5`, `MODEL_EFFORT=medium`, `DAILY_CAP_USD=2`, `RATE_LIMIT_PER_HOUR=20`, `PYTHONUNBUFFERED=1`, and `ANTHROPIC_API_KEY` only after the owner approves paid calls (without it the Copilot reports a key error; the rest of the app works). Never set `CLOCK_OVERRIDE`.
4. Seed fictional data once, **inside the deployed container**: `railway ssh -- python -m app.seed --confirm-fictional` (needs the Railway CLI, `railway login`, `railway link`, and an SSH key registered with Railway). `railway run` is **not** reliable here: it runs the command on your own machine with Railway's variables, and `DATABASE_URL` points to the private host `postgres.railway.internal`, which a laptop cannot reach (the public TCP proxy, `DATABASE_PUBLIC_URL`, may not exist by default and adds egress cost; do not use it unless you accept that). The seed is idempotent and prints each new access code once to your terminal; never run it as a start command, because the codes would be written to the deploy logs. Verify afterwards: sign in as the manager and open the Copilot, or sign in as a seeded employee with a printed code. If a code is lost, rotate it: `railway ssh -- python -m app.users rotate "<name>"`.
   Do **not** run `railway config apply` with the current `.railway/railway.ts` for this minimal deployment: it also creates the `digest` cron service, which is not needed yet.
5. Check `/health`, sign in as the manager, open the form as an employee on a phone, ask the Copilot one question.
6. Spending protection, three layers: the Railway workspace usage limit (Usage page: soft and hard limit), the Anthropic Console spend limit for the key, and the app's `DAILY_CAP_USD`.

The form is only open between Thursday 22:00 and Tuesday 22:00 Asia/Jerusalem; outside it the form shows a Hebrew notice. Fictional data only; the security gates #8, #15, #24 remain open.

## First deployment: what actually happened (2026-11-15)

Done with the Railway CLI v5.74 on the Trial plan (one-time $5 credit; the Usage page and `railway usage limit` offer no spending limit on Trial, so the effective hard limit is the credit itself, plus `DAILY_CAP_USD` for the model). Project `smart-shift-copilot`, services `web` (GitHub repo, branch `main`) and `Postgres`; no digest service. Live URL: https://web-production-8700649a.up.railway.app (`/health` returned `status: ok`, `db: postgres`).

Lessons, so the next deployment is shorter:
- `railway environment edit --service-config` reported "No changes to apply" for the start command and health check. What worked: GraphQL `serviceInstanceUpdate(startCommand, healthcheckPath, healthcheckTimeout)` through `railway api --file query.graphql --variables @vars.json` (quote problems make inline queries fail in PowerShell). The dashboard (Settings > Deploy) does the same. Without a start command Railpack cannot start the app and the first build fails.
- Variables: `railway variable set KEY=VALUE --service web [--skip-deploys]`. **Do not pipe a secret with `--stdin` from PowerShell**: the trailing newline became part of `MANAGER_PASSWORD` and every login returned 401. Pass `KEY=VALUE` as an argument instead.
- Production refuses to start without `ANTHROPIC_API_KEY` unless `MODEL_PROVIDER=fake`. The deployment started with `MODEL_PROVIDER=fake` (no paid calls possible). On 2026-11-16, after the owner approved it and set the key in Railway, `MODEL_PROVIDER` was removed, `MODEL=claude-sonnet-5-5`, `MODEL_EFFORT=medium` and `DAILY_CAP_USD=0.25` were set, and two live tool-backed Copilot questions cost $0.0122 in total.
- `railway ssh -- <command>` hung on Windows (no output after 80 s). Plain OpenSSH works: register a dedicated key (`railway ssh keys add`), take the host and user from `railway ssh config -s web -i <key> --dry-run`, then `ssh -i <key> -o IdentitiesOnly=yes <user>@ssh.railway.com "python -m app.seed --confirm-fictional"`. Save the printed codes to a file outside the repository instead of the terminal.
- Postgres on Railway is currently version 18 (CI tests 16); migrations 0001-0004 ran cleanly on it.
- The scheduling clock is the real one in production (`CLOCK_OVERRIDE` is refused), so the form is only open between the weekly opening (Thursday 22:00 or first publication) and Tuesday 22:00 Asia/Jerusalem.
- Fixed on branch `security-audit-top10-2025` (pending review): HSTS in production, a strict CSP and other browser headers. Still open: no per-IP login throttle (`CLIENT_IP_HEADER` not verified), issue #24.

## Philosophy (from the instructor)
Plan first · test locally · CI as quality gate · secrets only in Variables · Postgres with persistent volume and backups · health check · documented rollback · watch cost and failures.

## Pre-deploy blockers
1. `.railway/railway.ts` still references `github("MaceTenth/bakery-copilot")` and project name `bakery-copilot` → change to our fork and `smart-shift-copilot` (part of M0).
2. Railway's GitHub app needs access to the fork (otherwise "repository not accessible").
3. Set `MANAGER_PASSWORD` (12+ chars) and `APP_SECRET` (32+ chars); the app refuses to start in production without them. Seed the demo data with `railway run python -m app.seed --confirm-fictional` (codes are printed once; keep them out of the repo) or issue codes with `python -m app.users create` against the production database and keep them out of the repo. **Verify Railway's client-IP header before setting `CLIENT_IP_HEADER`** (see `architecture.md` section 7); until then the per-IP login limit stays off.
4. CI green on SQLite and Postgres.

## Target
- `web`: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`, health `/health`, restart max 5.
- `Postgres` plugin + volume (alerts at 80/95/100%), backups enabled.
- `digest`: cron `30 4,5 * * *` UTC with an in-code Israel-local-time guard (DST-safe), `python -m app.digest`.
- Migration step: `alembic upgrade head` is now the prefix of the web start command in `.railway/railway.ts` (written in M0-2, not applied to any Railway project). It is idempotent, and `/health` fails if migrations are pending.
- Cost estimate (instructor's, to re-measure): Railway ≈ $4–6/month; Claude single-digit USD/month with caps.

## Sequence
1. **D1 (early deploy, after M2: availability form and read-only Copilot):** create Railway project, Postgres, `web`; set variables; `railway config plan` then `apply`; deploy; check `/health`; seed fictional data; employee form reachable on a phone.
2. `ANTHROPIC_API_KEY` is set only after the owner approves paid calls; add the `digest` service after M6.
3. Each later milestone deploys from `main` after PR merge; smoke test (`runbook.md` §17).

## Variables (names only)
See `architecture.md` §10. `CLOCK_OVERRIDE` is forbidden in production (startup check). Set `APP_ENV=production`, `TIMEZONE=Asia/Jerusalem`, `DAILY_CAP_USD` low (e.g. 2–3) until measured.

## Static assets
The UI loads nothing from other origins (fonts are self-hosted, no CDN scripts), so a strict Content-Security-Policy (`default-src 'self'`) is a candidate hardening step before real use; it is configured in `app/security.py` (see `docs/security-audit/remediation.md`); keep the UI free of inline script, inline style and other origins, or the policy must be revisited.

## Rollback
Deployments → previous green → Redeploy; migrations must be backward compatible one version (`runbook.md` §13, §15). Restore drill before demo day.

## Monitoring
Railway logs (JSON), `/health`, `/api/stats`, `runs` table cost, digest run records. Set a Railway usage alert.

## Approvals needed before executing
Creating Railway resources, adding `ANTHROPIC_API_KEY`, enabling spend, connecting GitHub to Railway.
