import httpx
import pytest
from fastapi.testclient import TestClient

from backend import database, ollama_client
from backend.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    # Use a temporary database so tests never touch your real chats.
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "test.db")
    with TestClient(app, base_url="http://127.0.0.1") as test_client:
        yield test_client


def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_chat_saves_and_sends_history(client, monkeypatch):
    sent = []

    def fake_chat(messages):
        sent.append(messages)
        return "Hello!"

    monkeypatch.setattr(ollama_client, "chat", fake_chat)
    first = client.post("/api/chat", json={"message": "Hi"}).json()
    cid = first["conversation_id"]
    client.post("/api/chat", json={"message": "Again", "conversation_id": cid})

    assert [m["content"] for m in sent[1]] == ["Hi", "Hello!", "Again"]
    assert len(client.get("/api/conversations").json()) == 1
    assert len(client.get(f"/api/conversations/{cid}/messages").json()) == 4


def test_offline_ollama(client, monkeypatch):
    def fail(*args, **kwargs):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx, "post", fail)
    response = client.post("/api/chat", json={"message": "Hi"})
    assert response.status_code == 503
    assert "not running" in response.json()["detail"]
    assert client.get("/api/conversations").json() == []


def test_bad_requests(client):
    assert client.post("/api/chat", json={"message": "  "}).status_code == 422
    assert client.post("/api/chat", json={"message": "Hi", "conversation_id": 99}).status_code == 404
    assert client.get("/api/conversations/99/messages").status_code == 404


def test_frontend_is_served(client):
    assert "Seiryn AI" in client.get("/").text
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/style.css").status_code == 200
