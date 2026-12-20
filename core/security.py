"""
core/security.py — who may talk to JARVIS over the web, and how fast.

Every browser (Mac or phone) must sign in once with the access token:

    python -m core.security        # prints the sign-in link

Opening that link stores a session cookie (HttpOnly, SameSite=Strict, Secure
over HTTPS) and removes the token from the address bar. The token is
ACCESS_TOKEN from .env, or a random one generated into data/access_token
the first time. Changing or deleting it signs out every device.

Further guards used by server.py:
  • origin_allowed(): a WebSocket from another website is refused, so a page
    you visit can't connect to JARVIS on your Mac in the background
  • RateLimiter: caps how many messages one connection can send
  • SECURITY_HEADERS: browser hardening (no framing, no outside scripts)
"""

import hashlib
import hmac
import logging
import os
import secrets
import time
from collections import deque
from pathlib import Path
from urllib.parse import urlsplit

import config

log = logging.getLogger(__name__)

COOKIE_NAME = "jarvis_session"
COOKIE_MAX_AGE = 365 * 24 * 3600
MIN_TOKEN_LENGTH = 16

_token: str | None = None


def access_token() -> str:
    """ACCESS_TOKEN from .env, else the generated one in data/access_token (created if missing)."""
    global _token
    if _token is None:
        _token = config.ACCESS_TOKEN or _load_or_create(Path(config.ACCESS_TOKEN_PATH))
    return _token


def _load_or_create(path: Path) -> str:
    if path.exists():
        token = path.read_text().strip()
        if len(token) >= MIN_TOKEN_LENGTH:
            return token
    path.parent.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(32)
    # Create readable by this user only, whatever the umask
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(token + "\n")
    log.info(f"🔑 Generated a new access token in {path}")
    return token


def token_valid(candidate: str | None) -> bool:
    return bool(candidate) and secrets.compare_digest(candidate, access_token())


def session_value() -> str:
    """What the cookie holds: derived from the token, so the token itself never sits in a cookie."""
    return hmac.new(access_token().encode(), b"jarvis-session-v1", hashlib.sha256).hexdigest()


def session_valid(cookie: str | None) -> bool:
    return bool(cookie) and secrets.compare_digest(cookie, session_value())


def bearer_valid(authorization: str | None) -> bool:
    """For non-browser clients (a future phone app): 'Authorization: Bearer <token>'."""
    if not authorization or not authorization.lower().startswith("bearer "):
        return False
    return token_valid(authorization[7:].strip())


def origin_allowed(origin: str | None, host: str | None) -> bool:
    """Browsers always send Origin on WebSockets; it must be this server itself.
    No Origin means a non-browser client, which still has to authenticate."""
    if origin is None:
        return True
    if origin.rstrip("/").lower() in config.ALLOWED_ORIGINS:
        return True
    if not host:
        return False
    return urlsplit(origin).netloc.lower() == host.lower()


def is_https(headers, scheme: str) -> bool:
    """True if the browser reached us over HTTPS (directly or via a proxy such as Tailscale)."""
    return scheme == "https" or headers.get("x-forwarded-proto", "").lower() == "https"


def sign_in_url(host: str = "localhost") -> str:
    return f"http://{host}:{config.PORT}/?token={access_token()}"


def security_headers(host: str) -> dict[str, str]:
    csp = "; ".join([
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' https://fonts.googleapis.com",
        "font-src https://fonts.gstatic.com",
        f"connect-src 'self' ws://{host} wss://{host}",
        "img-src 'self' data:",
        "frame-ancestors 'none'",   # no clickjacking: the page can't be embedded elsewhere
        "base-uri 'none'",
        "form-action 'self'",
    ])
    return {
        "Content-Security-Policy": csp,
        "X-Frame-Options": "DENY",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",   # never leak a URL (or token) to other sites
        "Cache-Control": "no-store",
    }


class RateLimiter:
    """At most `limit` events per `window` seconds (sliding window)."""

    def __init__(self, limit: int, window: float = 60.0):
        self.limit, self.window = limit, window
        self._times: deque[float] = deque()

    def allow(self) -> bool:
        now = time.monotonic()
        while self._times and now - self._times[0] > self.window:
            self._times.popleft()
        if len(self._times) >= self.limit:
            return False
        self._times.append(now)
        return True


if __name__ == "__main__":
    import socket
    print("Open this link once in each browser you use with JARVIS:")
    print(f"  This Mac:        {sign_in_url()}")
    try:
        print(f"  Same Wi-Fi:      {sign_in_url(socket.gethostname())}   (needs HOST=0.0.0.0)")
    except OSError:
        pass
    print("Keep it private: anyone with this link can control JARVIS.")
    print("To sign out every device, change ACCESS_TOKEN in .env (or delete data/access_token) and restart.")
