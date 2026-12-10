"""HTTP API for the v2 app. Serves on 127.0.0.1, signs users in with Google, and guards against DNS rebinding and cross-site calls."""
from pathlib import Path
from urllib.parse import urlparse

import httpx
from authlib.integrations.starlette_client import OAuthError
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.sessions import SessionMiddleware

from backend.app.v2.auth import AuthSettings, email_allowed
from backend.app.v2.service import ServiceError
from backend.app.v2.settings import ROOT

MAX_BODY_BYTES = 16384
DEFAULT_PORT = 8770
SESSION_COOKIE = "aoo_session"
SESSION_MAX_AGE = 7 * 24 * 3600


class StartBody(BaseModel):
    profile: str


class ApproveBody(BaseModel):
    proposal_id: str
    approved: bool = True


class _NotSignedIn(Exception):
    pass


def _error(code: int, status: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"status": status, "message": message}}, status_code=code)


def _login_not_configured() -> JSONResponse:
    return _error(503, "login_not_configured", "Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env")


def create_app(service, auth: AuthSettings, oauth_client=None, dist_dir: Path | None = None) -> FastAPI:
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

    @app.post("/api/v2/runs")
    def start_run(body: StartBody, request: Request):
        return service.start(body.profile, user_id=current_user(request)["user_id"])

    @app.get("/api/v2/runs/{run_id}")
    def get_run(run_id: str, request: Request):
        return service.view(run_id, user_id=current_user(request)["user_id"])

    @app.post("/api/v2/runs/{run_id}/approve")
    def approve_run(run_id: str, body: ApproveBody, request: Request):
        return service.approve(run_id, body.proposal_id, body.approved, user_id=current_user(request)["user_id"])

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
            return RedirectResponse("/v2/?login_error=failed", status_code=302)
        try:
            token = await oauth_client.authorize_access_token(request)
        except OAuthError:
            return _error(400, "login_failed", "Google sign-in could not be completed. Start again.")
        except Exception:  # httpx errors (network) and malformed token responses; the user restarts login
            request.session.clear()
            return RedirectResponse("/v2/?login_error=failed", status_code=302)
        info = token["userinfo"]
        email = info.get("email") or ""
        if not info.get("email_verified") or not email or not email_allowed(email, auth.allowed_emails):
            request.session.clear()
            return RedirectResponse("/v2/?login_error=not_allowed", status_code=302)
        user_id = service.store.upsert_user(info["sub"], email, info.get("name"))
        request.session.clear()
        request.session["user_id"] = user_id
        return RedirectResponse("/v2/", status_code=302)

    @app.post("/auth/logout")
    def logout(request: Request):
        request.session.clear()
        return {"status": "signed_out"}

    dist = dist_dir if dist_dir is not None else ROOT / "frontend" / "dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    return app
