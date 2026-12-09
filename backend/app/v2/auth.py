"""Google sign-in settings and the OAuth client. The session holds only the user id; no Google tokens are kept."""
import os
from dataclasses import dataclass

from authlib.integrations.starlette_client import OAuth

GOOGLE_METADATA_URL = "https://accounts.google.com/.well-known/openid-configuration"


@dataclass(frozen=True)
class AuthSettings:
    public_url: str  # e.g. "http://localhost:8770", no trailing slash
    session_secret: str
    client_id: str | None
    client_secret: str | None
    allowed_emails: frozenset[str]  # lower-case; empty means no app-level allowlist

    @property
    def login_configured(self) -> bool:
        return bool(self.client_id and self.client_secret)


def auth_settings_from_env(port: int = 8770) -> AuthSettings:
    """Read the sign-in settings from the environment. Raises ValueError when the session secret is empty."""
    secret = os.environ.get("AOO_SESSION_SECRET", "").strip()
    if not secret:
        raise ValueError("AOO_SESSION_SECRET is not set")
    public_url = os.environ.get("AOO_PUBLIC_URL", "").strip() or f"http://localhost:{port}"
    allowed = frozenset(
        email.strip().lower() for email in os.environ.get("AOO_ALLOWED_EMAILS", "").split(",") if email.strip())
    return AuthSettings(
        public_url=public_url.rstrip("/"),
        session_secret=secret,
        client_id=os.environ.get("GOOGLE_CLIENT_ID", "").strip() or None,
        client_secret=os.environ.get("GOOGLE_CLIENT_SECRET", "").strip() or None,
        allowed_emails=allowed,
    )


def email_allowed(email: str, allowed: frozenset[str]) -> bool:
    return not allowed or email.lower() in allowed


def make_oauth_client(settings: AuthSettings):
    """The Google OAuth client, or None when client id or secret is missing."""
    if not settings.login_configured:
        return None
    oauth = OAuth()
    oauth.register(
        "google",
        client_id=settings.client_id,
        client_secret=settings.client_secret,
        server_metadata_url=GOOGLE_METADATA_URL,
        client_kwargs={"scope": "openid email profile", "code_challenge_method": "S256"},
    )
    return oauth.google
