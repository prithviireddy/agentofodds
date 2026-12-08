"""HTTP API for the v2 walking skeleton. Serves on 127.0.0.1 only and guards against DNS rebinding and cross-site calls."""
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.app.v2.service import ServiceError
from backend.app.v2.settings import ROOT

MAX_BODY_BYTES = 16384
DEFAULT_PORT = 8770


class StartBody(BaseModel):
    profile: str


class ApproveBody(BaseModel):
    proposal_id: str
    approved: bool = True


def _error(code: int, status: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"status": status, "message": message}}, status_code=code)


def create_app(service, port: int = DEFAULT_PORT, dist_dir: Path | None = None) -> FastAPI:
    """Build the app. Host and Origin must name this server's own loopback address."""
    expected_host = f"127.0.0.1:{port}"
    app = FastAPI(title="Agent of Odds v2", docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def guard_requests(request: Request, call_next):
        # Same rule as the v1 server (backend/app/ui.py): DNS-rebinding and cross-site requests are refused.
        origin = request.headers.get("origin")
        if request.headers.get("host", "") != expected_host or (
                origin is not None and origin != "http://" + expected_host):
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

    @app.exception_handler(ServiceError)
    async def service_error(request: Request, exc: ServiceError):
        return _error(exc.http_code, exc.status, str(exc))

    @app.exception_handler(RequestValidationError)
    async def invalid_body(request: Request, exc: RequestValidationError):
        return _error(422, "invalid_request", "Request body is missing a field or has the wrong type")

    @app.get("/api/v2/health")
    def health():
        return {"status": "ok", "service": "agent-of-odds-v2"}

    @app.post("/api/v2/runs")
    def start_run(body: StartBody):
        return service.start(body.profile)

    @app.get("/api/v2/runs/{run_id}")
    def get_run(run_id: str):
        return service.view(run_id)

    @app.post("/api/v2/runs/{run_id}/approve")
    def approve_run(run_id: str, body: ApproveBody):
        return service.approve(run_id, body.proposal_id, body.approved)

    dist = dist_dir if dist_dir is not None else ROOT / "frontend" / "dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    return app
