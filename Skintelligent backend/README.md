# Skintelligent Backend

FastAPI backend for the Skintelligent skincare recommendation app. It now uses a real database connection layer through SQLAlchemy and is designed to connect to MySQL.

## What is implemented

- `GET /health` for a quick service check.
- `POST /auth/register`, `POST /auth/login`, `POST /auth/logout`, and `GET /auth/me` for cookie-based authentication.
- `GET/PATCH /me`, `GET/PUT /me/profile`, `GET/POST/DELETE /me/saved-products`, `GET /me/recommendation-history`, `GET /me/recommendations`, `POST /me/recommendations/generate`, and `GET /me/explanations`.
- `GET/PATCH /users` plus `GET/PUT /users/{user_id}/profile`.
- `GET/POST/DELETE /users/{user_id}/saved-products`.
- `GET /users/{user_id}/recommendation-history`.
- `GET /products` and `GET /products/{product_id}` with filter support.
- `GET /recommendations?user_id=...` for live or cached recommendation results.
- `POST /recommendations/users/{user_id}/generate` to score products and persist a recommendation batch in the database.
- `GET /explanations?user_id=...&product_id=...` for human-readable recommendation reasoning.

## Project structure

```text
app/
  api/routes/             FastAPI routers
  core/                   Settings and password hashing
  data/                   Seed fixtures used by tests and local reference data
  db/                     SQLAlchemy engine, session, and ORM models
  models/                 Pydantic schemas
  repositories/           Database-backed persistence layer
  services/               Business logic and recommendation scoring
tests/                    API tests against an isolated SQLite database
```

## Recommendation logic

The scoring pipeline follows the proposal:

- `30%` ingredient compatibility
- `25%` skin-type and concern match
- `20%` review sentiment from similar skin profiles
- `15%` product popularity
- `10%` worth-the-hype score

The backend also generates:

- ranked recommendation output
- per-component score breakdowns
- reason codes
- warnings for avoided ingredients, irritation risk, or budget mismatch
- recommendation history to reduce repetitive suggestions over time

## Running locally

Set the database URL first:

```bash
set SKINTELLIGENT_DATABASE_URL=mysql+pymysql://username:password@localhost:3306/skintelligent
```

Or in PowerShell:

```powershell
$env:SKINTELLIGENT_DATABASE_URL="mysql+pymysql://username:password@localhost:3306/skintelligent"
```

Then start the API:

```bash
python -m uvicorn app.main:app --reload
```

Interactive docs at `http://127.0.0.1:8000/docs`.

For a browser frontend, send requests with credentials included so the session cookie is attached:

```ts
fetch("/me/recommendations", {
  method: "GET",
  credentials: "include",
});
```

Login and register requests should also use `credentials: "include"` so the browser stores the `httpOnly` session cookie issued by the backend.

For local HTTP development, explicitly opt out of the secure-cookie default:

```powershell
$env:SKINTELLIGENT_SESSION_COOKIE_SECURE="false"
```

Additional auth-related settings:

- `SKINTELLIGENT_SESSION_TOUCH_INTERVAL_MINUTES` to control how often authenticated requests refresh `last_seen_at`.
- `SKINTELLIGENT_SESSION_CLEANUP_INTERVAL_MINUTES` to control opportunistic cleanup of expired sessions and stale auth throttle rows.
- `SKINTELLIGENT_AUTH_MAX_FAILURES`, `SKINTELLIGENT_AUTH_FAILURE_WINDOW_MINUTES`, and `SKINTELLIGENT_AUTH_LOCKOUT_MINUTES` to tune DB-backed auth throttling.
- `SKINTELLIGENT_LOGIN_IP_MAX_ATTEMPTS`, `SKINTELLIGENT_LOGIN_IP_WINDOW_MINUTES`, and `SKINTELLIGENT_LOGIN_IP_BLOCK_MINUTES` to cap login bursts per client IP.
- `SKINTELLIGENT_REGISTER_IP_MAX_ATTEMPTS`, `SKINTELLIGENT_REGISTER_IP_WINDOW_MINUTES`, and `SKINTELLIGENT_REGISTER_IP_BLOCK_MINUTES` to cap signup volume per client IP.
- `SKINTELLIGENT_TRUSTED_PROXY_CIDRS` and `SKINTELLIGENT_FORWARDED_FOR_HEADER` to trust forwarded client IPs only when the immediate peer is one of your reverse proxies.
- `SKINTELLIGENT_SIGNUP_MIN_SUBMIT_SECONDS` and `SKINTELLIGENT_SIGNUP_DISPOSABLE_EMAIL_DOMAINS` to harden signups against basic automation.
- `SKINTELLIGENT_SIGNUP_TURNSTILE_SECRET_KEY` to require Cloudflare Turnstile verification on sign-in and registration. The backend also accepts the secret from `cloudflare_sk` or `CLOUDFLARE_SK`. Pair it with `VITE_TURNSTILE_SITE_KEY` in the frontend. Leave it unset in local development if you only want the honeypot, timing, and IP throttles.

## Running tests

```bash
pytest
```

## Auth notes

- User-owned routes should be called through `/me/*` from the frontend.
- The public signup surface is limited to `POST /auth/register`; the legacy anonymous `POST /users` route is intentionally disabled.
- Legacy `/users/{user_id}`, `/recommendations?user_id=...`, and `/explanations?user_id=...` routes now enforce that the authenticated session matches the requested user.
- The backend uses a server-side session table and an `httpOnly` cookie, so the frontend should not store auth tokens in local storage.
- Your existing database schema now also needs `auth_sessions` and `auth_rate_limits` tables matching the ORM models in `app/db/models.py`.
- When the API runs behind a reverse proxy, configure `SKINTELLIGENT_TRUSTED_PROXY_CIDRS` so rate limiting keys off the real client IP instead of the proxy hop.
