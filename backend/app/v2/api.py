"""HTTP API for the v2 app. Serves on 127.0.0.1, signs users in with Google, and guards against DNS rebinding and cross-site calls."""
from pathlib import Path
from urllib.parse import urlparse

import httpx
from authlib.integrations.starlette_client import OAuthError
from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel
from starlette.middleware.sessions import SessionMiddleware

from backend.app.v2 import universe
from backend.app.v2.auth import AuthSettings, email_allowed
from backend.app.v2.service import ServiceError
from backend.app.v2.settings import ROOT

MAX_BODY_BYTES = 16384
DEFAULT_PORT = 8770
SESSION_COOKIE = "aoo_session"
SESSION_MAX_AGE = 7 * 24 * 3600
USAGE_RANGES = ('today', '7d', '30d', 'all')


class StartBody(BaseModel):
    profile: str
    symbols: list[str] | None = None  # None means every company; otherwise checked by the service
    portfolio_id: str | None = None  # None means the user's oldest active portfolio


class NameBody(BaseModel):
    name: str  # trimmed and checked by the service (422 invalid_name)


class ApproveBody(BaseModel):
    proposal_id: str
    approved: bool = True


class _NotSignedIn(Exception):
    pass


def _error(code: int, status: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"status": status, "message": message}}, status_code=code)


def _login_not_configured() -> JSONResponse:
    return _error(503, "login_not_configured", "Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env")


def create_app(service, auth: AuthSettings, oauth_client=None, dist_dir: Path | None = None, prices=None,
               usage=None) -> FastAPI:
    """Build the app. Host and Origin must name the public address of this server."""
    expected_host = urlparse(auth.public_url).netloc
    app = FastAPI(title="Agent of Odds v2", docs_url=None, redoc_url=None, openapi_url=None)
    # Added before the guard below, so the guard is the outermost middleware and runs first.
    app.add_middleware(SessionMiddleware, secret_key=auth.session_secret, session_cookie=SESSION_COOKIE,
                       max_age=SESSION_MAX_AGE, same_site="lax", https_only=False)

    @app.middleware("http")
    async def guard_requests(request: Request, call_next):
        # Same idea as the v1 server (backend/app/ui.py): DNS-rebinding and cross-site requests are refused.
        origin = request.headers.get("origin")
        if request.headers.get("host", "") != expected_host or (
                origin is not None and origin != auth.public_url):
            return _error(403, "forbidden", "Requests must use the local address of this server")
        length = request.headers.get("content-length")
        if length is not None:
            try:
                declared = int(length)
            except ValueError:
                return _error(400, "invalid_request", "Content-Length is not a number")
            if declared > MAX_BODY_BYTES:
                return _error(413, "payload_too_large", f"Request body is limited to {MAX_BODY_BYTES} bytes")
        return await call_next(request)

    def current_user(request: Request) -> dict:
        user_id = request.session.get("user_id")
        user = service.store.get_user(user_id) if user_id else None
        if user is None:
            raise _NotSignedIn()
        return user

    @app.exception_handler(_NotSignedIn)
    async def not_signed_in(request: Request, exc: _NotSignedIn):
        return _error(401, "not_signed_in", "Sign in first")

    @app.exception_handler(ServiceError)
    async def service_error(request: Request, exc: ServiceError):
        return _error(exc.http_code, exc.status, str(exc))

    @app.exception_handler(RequestValidationError)
    async def invalid_body(request: Request, exc: RequestValidationError):
        return _error(422, "invalid_request", "Request body is missing a field or has the wrong type")

    @app.get("/api/v2/health")
    def health():
        return {"status": "ok", "service": "agent-of-odds-v2", "login_configured": auth.login_configured}

    @app.get("/api/v2/me")
    def me(request: Request):
        user = current_user(request)
        return {"user_id": user["user_id"], "email": user["email"], "name": user["name"]}

    @app.get("/api/v2/universe")
    def get_universe():
        return service.universe()

    @app.get("/api/v2/portfolios")
    def list_portfolios(request: Request):
        return service.list_portfolios(current_user(request)["user_id"])

    @app.post("/api/v2/portfolios", status_code=201)
    def create_portfolio(body: NameBody, request: Request):
        return service.create_portfolio(current_user(request)["user_id"], body.name)

    @app.patch("/api/v2/portfolios/{portfolio_id}")
    def rename_portfolio(portfolio_id: str, body: NameBody, request: Request):
        return service.rename_portfolio(current_user(request)["user_id"], portfolio_id, body.name)

    @app.delete("/api/v2/portfolios/{portfolio_id}", status_code=204)
    def archive_portfolio(portfolio_id: str, request: Request):
        service.archive_portfolio(current_user(request)["user_id"], portfolio_id)
        return Response(status_code=204)

    @app.post("/api/v2/runs")
    def start_run(body: StartBody, request: Request):
        return service.start(body.profile, user_id=current_user(request)["user_id"],
                             portfolio_id=body.portfolio_id, symbols=body.symbols)

    @app.get("/api/v2/runs")
    def list_runs(request: Request, portfolio_id: str | None = Query(None)):
        return service.list_runs(current_user(request)["user_id"], portfolio_id)

    @app.get("/api/v2/runs/{run_id}")
    def get_run(run_id: str, request: Request):
        return service.view(run_id, user_id=current_user(request)["user_id"])

    @app.post("/api/v2/runs/{run_id}/approve")
    def approve_run(run_id: str, body: ApproveBody, request: Request):
        return service.approve(run_id, body.proposal_id, body.approved, user_id=current_user(request)["user_id"])

    @app.get("/api/v2/watchlist")
    def get_watchlist(request: Request):
        current_user(request)
        if prices is None:
            return _error(503, "prices_unavailable", "Price charts are not configured")
        return prices.watchlist()

    @app.get("/api/v2/portfolio")
    def get_portfolio(request: Request, portfolio_id: str | None = Query(None)):
        return service.portfolio(current_user(request)["user_id"], portfolio_id)

    @app.get("/api/v2/prices/{symbol}")
    def get_prices(symbol: str, request: Request, range_name: str = Query("1d", alias="range")):
        current_user(request)
        if prices is None:
            return _error(503, "prices_unavailable", "Price charts are not configured")
        return prices.chart(symbol, range_name)

    @app.get("/api/v2/prices/{symbol}/history")
    def get_price_history(symbol: str, request: Request, range_name: str = Query("1d", alias="range"),
                          before: str | None = Query(None)):
        current_user(request)
        if prices is None:
            return _error(503, "prices_unavailable", "Price charts are not configured")
        return prices.history(symbol, range_name, before)

    @app.get("/api/v2/usage")
    def get_usage(request: Request, range_name: str = Query("30d", alias="range")):
        user = current_user(request)
        if usage is None:
            return _error(503, "usage_unavailable", "Usage tracking is not configured")
        if range_name not in USAGE_RANGES:
            return _error(422, "invalid_range", "Choose range today, 7d, 30d or all")
        return usage.summary(range_name, user["user_id"])

    @app.get("/api/v2/usage/runs/{run_id}")
    def get_run_usage(run_id: str, request: Request):
        user = current_user(request)
        if usage is None:
            return _error(503, "usage_unavailable", "Usage tracking is not configured")
        totals = usage.run_cost(run_id, user["user_id"])
        if totals is None:
            return _error(404, "run_not_found", "No run has this identifier")
        return totals

    @app.get("/api/v2/estimate")
    def get_estimate(request: Request, companies: str = Query("")):
        current_user(request)
        if usage is None:
            return _error(503, "usage_unavailable", "Usage tracking is not configured")
        try:
            count = int(companies)
        except ValueError:
            count = 0
        if not 2 <= count <= len(universe.SYMBOLS):
            return _error(422, "invalid_companies", f"Choose from 2 to {len(universe.SYMBOLS)} companies")
        return usage.estimate(count)

    @app.get("/auth/login")
    async def login(request: Request):
        if oauth_client is None:
            return _login_not_configured()
        try:
            return await oauth_client.authorize_redirect(request, auth.public_url + "/auth/callback")
        except httpx.HTTPError:
            return _error(502, "login_unavailable", "Could not reach Google. Check the network and try again.")

    @app.get("/auth/callback")
    async def callback(request: Request):
        if oauth_client is None:
            return _login_not_configured()
        if request.query_params.get("error"):
            return RedirectResponse("/?login_error=failed", status_code=302)
        try:
            token = await oauth_client.authorize_access_token(request)
        except OAuthError:
            return _error(400, "login_failed", "Google sign-in could not be completed. Start again.")
        except Exception:  # httpx errors (network) and malformed token responses; the user restarts login
            request.session.clear()
            return RedirectResponse("/?login_error=failed", status_code=302)
        info = token["userinfo"]
        email = info.get("email") or ""
        if not info.get("email_verified") or not email or not email_allowed(email, auth.allowed_emails):
            request.session.clear()
            return RedirectResponse("/?login_error=not_allowed", status_code=302)
        user_id = service.store.upsert_user(info["sub"], email, info.get("name"))
        service.store.ensure_default_portfolio(user_id)  # a new user starts with "My portfolio"
        request.session.clear()
        request.session["user_id"] = user_id
        return RedirectResponse("/", status_code=302)

    @app.post("/auth/logout")
    def logout(request: Request):
        request.session.clear()
        return {"status": "signed_out"}

    # The web app is one single-page app served from frontend/dist/v2/index.html at every path that is not an API path,
    # an auth path or an existing built file. The old v1 dist/index.html is never served.
    dist = (dist_dir if dist_dir is not None else ROOT / "frontend" / "dist").resolve()
    spa_index = dist / "v2" / "index.html"
    api_methods = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]

    def built_file(relative: str) -> Path | None:
        """The file under dist at this relative path, or None. Paths that leave dist (../, encoded or not) give None."""
        try:
            target = (dist / relative).resolve()
        except (ValueError, OSError):
            return None
        if not target.is_relative_to(dist) or not target.is_file():
            return None
        return target

    def single_page_app() -> Response:
        if not spa_index.is_file():
            return _error(503, "frontend_not_built", "The web app is not built. Run: cd frontend && npm run build")
        return FileResponse(spa_index, headers={"Cache-Control": "no-cache"})

    @app.api_route("/api", methods=api_methods, include_in_schema=False)
    @app.api_route("/api/{rest:path}", methods=api_methods, include_in_schema=False)
    def unknown_api(rest: str = ""):
        return _error(404, "not_found", "No such API path")

    @app.api_route("/auth", methods=api_methods, include_in_schema=False)
    @app.api_route("/auth/{rest:path}", methods=api_methods, include_in_schema=False)
    def unknown_auth(rest: str = ""):
        return _error(404, "not_found", "No such sign-in path")

    @app.get("/v2", include_in_schema=False)
    @app.get("/v2/{rest:path}", include_in_schema=False)
    def old_address(request: Request, rest: str = ""):
        # Old bookmarks: the browser keeps the #fragment across this redirect and the client reads it.
        query = request.url.query
        return RedirectResponse("/" + (f"?{query}" if query else ""), status_code=307)

    @app.get("/", include_in_schema=False)
    @app.get("/{full_path:path}", include_in_schema=False)
    def serve(full_path: str = ""):
        if full_path.startswith("assets/"):
            target = built_file(full_path)
            return FileResponse(target) if target is not None else _error(404, "not_found", "No such file")
        target = None if full_path in ("", "index.html") else built_file(full_path)
        if target is not None:
            return FileResponse(target)
        return single_page_app()

    return app
