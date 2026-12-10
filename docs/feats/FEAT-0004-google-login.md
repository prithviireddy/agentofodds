# FEAT-0004: Google login (Phase 3)

Status: implemented (owner signed in live 2026-12-10; second-account check pending)

Authorization/scope basis: the owner added Google OAuth login as Phase 3 on 2026-12-08 and asked for this spec on 2026-12-09. Roadmap in the [ADR-0001 addendum](../adrs/ADR-0001-v2-three-agent-stack.md#roadmap-addendum-2026-12-08). Implementation needs owner approval. Per AGENTS.md, Haiku subagents write the code from a lead plan.

Owning platform chapters: [03 Data and persistence](../platform/03-data-and-persistence.md), [06 Interface](../platform/06-interface.md), [07 Security and budget](../platform/07-security-and-budget.md)

Related ADR: [ADR-0001](../adrs/ADR-0001-v2-three-agent-stack.md). This changes the trust boundary from a single local operator to several signed-in users.

## Problem and intended outcome

Today anyone who can reach `127.0.0.1:8770` sees every run, and runs have no owner. The deck promises login. After Phase 3:

1. Opening the app shows a sign-in screen with a **"Sign in with Google"** button.
2. After choosing a Google account, the user is back in the app with their name and a **Sign out** button in the header.
3. Each user sees and approves **only their own** runs and paper portfolios. Another user's run behaves as if it doesn't exist.

To keep sign-in to the team, set `AOO_ALLOWED_EMAILS`. Correction found in review (2026-12-09): Google's Testing mode does **not** restrict basic `openid email profile` sign-in to test users, so the app's allowlist is the real restriction. With it empty, any verified Google account can sign in, but still sees only its own runs.

## Scope and exclusions

In scope:
- **Sign-in flow.** Google OAuth 2.0 / OpenID Connect with the authorization-code flow and PKCE, using the Authlib Starlette client. Scopes are `openid email profile`. The identity token is checked (issuer, audience, expiry, nonce) and `email_verified` must be true.
- **Optional allowlist.** If `AOO_ALLOWED_EMAILS` (comma-separated) is set, only those emails may sign in; others get "not allowed".
- **Session.** Starlette `SessionMiddleware`, a signed cookie (itsdangerous) holding only the user ID, not tokens.
  - Cookie name `aoo_session`, HttpOnly, SameSite=Lax, valid for 7 days.
  - Secret `AOO_SESSION_SECRET`, generated locally into `.env`.
  - `https_only` is off, because the app is served over plain http on localhost.
- **Users table.** Migration `0003`: `users(user_id text primary key, google_sub text unique not null, email text not null, name text, created_at, last_login_at)`, plus a nullable `runs.user_id` foreign key. No Google access or refresh tokens are stored.
- **Ownership.**
  - Creating a run records its owner.
  - `GET /api/v2/runs/{id}` and `POST /approve` return **404 `run_not_found`** when the signed-in user is not the owner, the same response as a missing run, so other users' runs are not revealed.
  - Runs created before Phase 3 have no owner and are visible to nobody.
- **New endpoints.**

| Endpoint | Behaviour |
| --- | --- |
| `GET /auth/login` | Redirects to Google |
| `GET /auth/callback` | Completes login, then redirects to `/v2/` |
| `POST /auth/logout` | Clears the session |
| `GET /api/v2/me` | Returns `{user_id, email, name}`, or 401 `not_signed_in` |

- **Protected endpoints.** All `/api/v2/runs*` endpoints require sign-in (401 `not_signed_in`). `/api/v2/health`, `/auth/*` and the static page stay public.
- **One address.** The app's canonical address becomes **`http://localhost:8770`** (`AOO_PUBLIC_URL`), because Google redirect URIs and cookies need one stable host.
  - The Host check accepts `localhost:8770` only.
  - The server still binds to 127.0.0.1.
  - The existing Origin rule stays: a request whose `Origin` header is present and differs from the public URL gets 403. Together with SameSite=Lax, this is the CSRF protection. (Owner-approved simplification, 2026-12-09: an absent Origin is not rejected.)
  - Sign-in works on the built app at `http://localhost:8770/v2/` only. The Vite dev server is not supported for v2 from this phase.
- **UI pass.**
  - Sign-in screen in the existing visual style.
  - Header with the user's name and Sign out.
  - A 401 response returns to the sign-in screen.
  - A remembered run ID that now gives 404 is forgotten.
  - Friendly messages for "not allowed" and "sign-in failed".
- **Dependencies.** Add `authlib` and `itsdangerous`, and move `httpx` from dev to a main dependency, because Authlib's Starlette client uses it.
- **Secrets.** `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` and `AOO_SESSION_SECRET` go only in `.env`; `.env.example` gets placeholders.

Excluded:
- roles and an admin console;
- other sign-in providers or passwords;
- sharing runs between users;
- publishing the consent screen beyond Testing mode;
- HTTPS or any deployment beyond localhost;
- migrating old runs to an owner.

## Contracts and compatibility

- **Errors.**
  - `/auth/callback` with a bad or missing `state` returns 400 `login_failed`.
  - An unverified or non-allowlisted email returns a redirect to `/v2/?login_error=not_allowed`.
  - A Google error returns a redirect with `login_error=failed`.
  - A tampered or expired cookie is treated as signed out.
- **No dev bypass.** Production code has no "fake login" switch. Tests replace Authlib's token exchange with a stub at the boundary.
- **Missing config.** With `GOOGLE_CLIENT_ID` or `GOOGLE_CLIENT_SECRET` unset, the server still starts, `/auth/login` returns 503 `login_not_configured`, and the UI explains what to set.
- **Data.** Migration 0003 is additive. Earlier runs keep working in the database but have no owner. The LangGraph checkpoints are unchanged, and the run ID stays the thread ID.
- **Review.** This is security-sensitive, so the AGENTS.md bar applies strictly: an access-control or session flaw counts as data leakage and blocks. One independent Astra review round of the implementation is planned before commit.

## Owner setup (one time, in Google Cloud Console)

1. Create a project, e.g. "Agent of Odds".
2. **OAuth consent screen:** user type *External*, status *Testing*, an app name, your support email, scopes `openid`, `email`, `profile`, and **test users**: your team's and your guide's Google accounts.
3. **Credentials → Create OAuth client ID → Web application:**
   - Authorized JavaScript origin: `http://localhost:8770`
   - Authorized redirect URI: `http://localhost:8770/auth/callback`
4. Put the client ID and secret in `.env` as `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`. The lead generates `AOO_SESSION_SECRET` locally.
5. Optionally, set `AOO_ALLOWED_EMAILS` in `.env`.

These steps are not yet checked against Google's current console. Whether Google accepts `http://localhost` for a web client is verified during step 3.

## Acceptance criteria

All offline unless marked live; Google's token exchange is stubbed in tests.
- Login callback with a stubbed verified identity creates the user, sets the session and redirects to `/v2/`; `/api/v2/me` returns the user.
- `email_verified` false, or an email outside `AOO_ALLOWED_EMAILS`, gives no session and the `not_allowed` redirect.
- A wrong `state` gives 400 `login_failed`; a tampered cookie gives 401 on `/me`.
- `/api/v2/runs*` without a session gives 401.
- **Cross-user check:** user A creates and approves a run; user B gets 404 on both view and approve, and A's book is unchanged.
- Logout clears the session (then `/me` gives 401).
- A request with a foreign `Origin` gives 403; Host `127.0.0.1:8770` gives 403; Host `localhost:8770` is accepted.
- Missing Google config: the server starts and `/auth/login` gives 503 `login_not_configured`.
- Migration 0003 upgrades cleanly twice; runs from before Phase 3 are invisible to every user.
- All existing tests still pass, adjusted for sign-in. Frontend build and prettier pass.
- **Live (owner):** sign in with a real test-user account in the browser, create a run, sign out, and confirm a second test account cannot see it.

## Verification route

1. Unit tests for the session and allowlist helpers.
2. API tests with TestClient and the stubbed OAuth client, including the cross-user check.
3. Database tests for migration 0003 on `aoo_test`.
4. Full test suite, because the dependencies change.
5. Frontend build.
6. One independent Astra review round of the diff.
7. The owner's live browser sign-in.

## Closeout evidence

**Process.** The lead wrote the plan; three Haiku agents implemented it: (A) migration 0003, store and service ownership; (B) `auth.py`, API and server entry; (C) the sign-in screen and header. The lead reviewed the diffs and reran the checks.

**Checks (2026-12-09).**
- All backend test modules: 370 tests OK (v1 and v2), including the cross-user test and the tests for login success, not-allowed, failed, tampered cookie, logout, Host/Origin and missing config.
- `alembic upgrade head` twice on the dev database: 0002 → 0003, then no change.
- `npm --prefix frontend run build` OK; prettier OK.
- Server smoke on `localhost:8770`: health shows `login_configured: false`, `/api/v2/me` gives 401, `/v2/` serves the page.
- The owner's Windows browser reaches `http://localhost:8770` through WSL.

**Independent review.** GPT-6 Astra (max) via codex, read-only, one round: **SHIP**, no blockers. Notes, not fixed (below the review bar):
- The tampered-cookie test sets a cookie domain the test client doesn't send, so it really tests a missing cookie.
- The OAuth tests stub Authlib's token step, so state, PKCE, nonce and signature checks are Authlib's and not tested here.
- Audience validation uses Authlib's defaults; making `aud` explicit would be stricter.
- Network or token-signature errors in the callback give a 500 instead of the friendly "sign-in failed" redirect (they fail closed).
- Testing mode does not restrict sign-in (corrected above); set `AOO_ALLOWED_EMAILS`.
- Keeping existing rows across 0002 → 0003 is not tested with a populated database (the migration only adds things).

**Also noted.** A request that is both unsigned and malformed gets 422 before 401. The Vite dev server isn't supported for v2.

**Live fix (2026-12-10).** The first live sign-in returned 500: HTTPS connections from this WSL machine to `accounts.google.com` are reset by the network, so Authlib's discovery fetch failed. A Haiku agent switched to static Google endpoints (token, JWKS and userinfo hosts are reachable; only the browser opens `accounts.google.com`). Network errors now give 502 `login_unavailable` at login and the `failed` redirect at callback. 35 API tests OK. The owner then signed in live (callback 302, `/api/v2/me` 200).

**Pending.** The second-account check: a run made by one account must be invisible to another.
