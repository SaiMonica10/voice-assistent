import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import config
import server
from core.assistant import Assistant


class EchoAgent:
    def respond(self, text):
        return f"echo: {text}"

    def reset(self):
        pass


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(server, "Assistant", lambda: Assistant(agent=EchoAgent(), voice_output=False))
    with TestClient(server.app) as c:
        yield c


def receive_until(ws, predicate):
    while True:
        event = ws.receive_json()
        if predicate(event):
            return event


def test_index_is_served(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "<html" in response.text.lower()


def test_health(client):
    body = client.get("/health").json()
    assert body["status"] == "ok" and body["assistant_ready"] is True
    assert set(body["background"]) == {"assistant", "reminders"}


def test_user_text_gets_a_reply(client):
    with client.websocket_connect("/ws") as ws:
        ws.send_text("not json")   # ignored, connection stays open
        ws.send_json({"type": "user_text", "text": "ping"})
        reply = receive_until(ws, lambda e: e.get("role") == "jarvis" and e["text"].startswith("echo"))
        assert reply["text"] == "echo: ping"


def test_token_is_required_when_set(client, monkeypatch):
    monkeypatch.setattr(config, "ACCESS_TOKEN", "secret")

    with pytest.raises(WebSocketDisconnect) as info:
        with client.websocket_connect("/ws?token=wrong") as ws:
            ws.receive_json()
    assert info.value.code == 4401

    with client.websocket_connect("/ws?token=secret") as ws:
        assert "type" in ws.receive_json()
