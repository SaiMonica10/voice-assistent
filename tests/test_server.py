import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import config
import server
from core import security
from core.assistant import Assistant

TOKEN = "test-token-0123456789abcdef"   # set in conftest


class EchoAgent:
    def respond(self, text):
        return f"echo: {text}"

    def reset(self):
        pass


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(server, "Assistant", lambda: Assistant(agent=EchoAgent(), voice_output=False))
    with TestClient(server.app, base_url="http://testserver") as c:
        yield c


@pytest.fixture
def signed_in(client):
    response = client.get(f"/?token={TOKEN}", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/"
    return client


def receive_until(ws, predicate):
    while True:
        event = ws.receive_json()
        if predicate(event):
            return event


def refused_code(client, url="/ws", **kwargs) -> int:
    with pytest.raises(WebSocketDisconnect) as info:
        with client.websocket_connect(url, **kwargs) as ws:
            ws.receive_json()
    return info.value.code


# ─── Signing in ───────────────────────────────────────────────────────────────
def test_page_needs_sign_in(client):
    response = client.get("/")
    assert response.status_code == 401
    assert "python -m core.security" in response.text


def test_wrong_token_is_refused(client):
    response = client.get("/?token=wrong", follow_redirects=False)
    assert response.status_code == 401
    assert security.COOKIE_NAME not in response.cookies


def test_sign_in_sets_a_safe_cookie_and_strips_the_token(client):
    response = client.get(f"/?token={TOKEN}", follow_redirects=False)
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert "secure" not in cookie          # plain http: a Secure cookie would be dropped
    assert TOKEN not in cookie             # the cookie holds a derived value, not the token
    assert response.headers["location"] == "/"


def test_cookie_is_secure_behind_https(client):
    response = client.get(f"/?token={TOKEN}", headers={"x-forwarded-proto": "https"}, follow_redirects=False)
    assert "secure" in response.headers["set-cookie"].lower()


def test_signed_in_browser_gets_the_page(signed_in):
    response = signed_in.get("/")
    assert response.status_code == 200 and "<html" in response.text.lower()


def test_changing_the_token_signs_everyone_out(signed_in, monkeypatch):
    monkeypatch.setattr(config, "ACCESS_TOKEN", "a-completely-new-token-123456")
    monkeypatch.setattr(security, "_token", None)
    assert signed_in.get("/").status_code == 401


# ─── WebSocket guards ─────────────────────────────────────────────────────────
def test_websocket_needs_sign_in(client):
    assert refused_code(client) == 4401
    assert refused_code(client, f"/ws?token={TOKEN}") == 4401   # tokens in URLs are not accepted


def test_websocket_from_another_website_is_refused_even_when_signed_in(signed_in):
    assert refused_code(signed_in, headers={"origin": "https://evil.example"}) == 4403


def test_signed_in_browser_can_talk(signed_in):
    with signed_in.websocket_connect("/ws", headers={"origin": "http://testserver"}) as ws:
        ws.send_text("not json")      # ignored, connection stays open
        ws.send_bytes(b"\x00\x01")    # ignored too
        ws.send_json([1, 2])          # not an object: ignored
        ws.send_json({"type": "user_text", "text": "ping"})
        reply = receive_until(ws, lambda e: e.get("role") == "jarvis" and e["text"].startswith("echo"))
        assert reply["text"] == "echo: ping"


def test_app_clients_can_use_a_bearer_token(client):
    with client.websocket_connect("/ws", headers={"authorization": f"Bearer {TOKEN}"}) as ws:
        assert "type" in ws.receive_json()
    assert refused_code(client, headers={"authorization": "Bearer wrong"}) == 4401


def test_messages_are_rate_limited(signed_in, monkeypatch):
    monkeypatch.setattr(config, "MAX_MESSAGES_PER_MINUTE", 2)
    with signed_in.websocket_connect("/ws") as ws:
        for i in range(3):
            ws.send_json({"type": "user_text", "text": f"m{i}"})
        slow_down = receive_until(ws, lambda e: e.get("role") == "jarvis" and "lot of messages" in e["text"])
        assert slow_down


# ─── Other endpoints ──────────────────────────────────────────────────────────
def test_security_headers_on_every_page(client):
    for path in ("/", "/health", "/static/script.js"):
        headers = client.get(path).headers
        assert headers["x-frame-options"] == "DENY"
        assert headers["referrer-policy"] == "no-referrer"
        assert "frame-ancestors 'none'" in headers["content-security-policy"]


def test_health_reveals_nothing_private(client):
    body = client.get("/health").json()
    assert body["status"] == "ok" and body["assistant_ready"] is True
    assert set(body["background"]) == {"assistant", "reminders"}
