"""Ollama failures, with the HTTP call mocked."""
import json

import httpx
import pytest

from backend import agent, ollama_client
from tests.test_agent import approve, closed_notepad, start  # noqa: F401
from tests.test_api import client  # noqa: F401
from tests.test_control import pc  # noqa: F401
from backend import screenshot

GRAMMAR = "Unexpected empty grammar stack after accepting piece: 8 (23)"
GOOD = json.dumps({"action": "open_app", "app": "notepad", "reason": "ok"})


def reply(status, body):
    request = httpx.Request("POST", "http://localhost:11434/api/chat")
    return httpx.Response(status, json=body, request=request)


@pytest.fixture
def ollama(monkeypatch, pc):
    """Queue HTTP replies; records each request body."""
    replies, sent = [], []

    def post(url, json, **kwargs):
        sent.append(json)
        return replies.pop(0)

    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr(screenshot, "capture_for_agent",
                        lambda: ("IMG", (960, 540), (1920, 1080)))
    return replies, sent


def content(text):
    return reply(200, {"message": {"content": text}})


def test_underlying_error_is_shown(client, ollama):
    ollama[0].append(reply(500, {"error": GRAMMAR}))
    response = client.post("/api/chat", json={"message": "hi"})
    assert response.status_code == 502
    assert GRAMMAR in response.json()["detail"]


@pytest.mark.parametrize("failure", [reply(500, {"error": GRAMMAR}), content("")])
def test_grammar_failure_falls_back(client, pc, ollama, failure):
    closed_notepad(pc)
    replies, sent = ollama
    replies.extend([failure, content(f"```json\n{GOOD}\n```")])
    state = start(client).json()
    assert state["status"] == "waiting" and state["schema_error"]
    assert "format" in sent[0] and "format" not in sent[1]
    assert pc.mock_calls == []  # still needs approval


def test_fallback_is_validated_just_as_strictly(client, pc, ollama):
    bad = content('{"action": "click", "reason": "no point"}')
    ollama[0].extend([reply(500, {"error": GRAMMAR}), bad, bad])
    state = start(client).json()
    assert state["status"] == "invalid"
    assert approve(client, state).status_code == 409
    assert pc.mock_calls == []


def test_second_500_shows_the_error(client, ollama):
    ollama[0].extend([reply(500, {"error": GRAMMAR})] * 2)
    response = start(client)
    assert response.status_code == 502 and GRAMMAR in response.json()["detail"]


def test_stop_prevents_fallback(client, pc, ollama, monkeypatch):
    calls = []

    def post(url, json, **kwargs):
        calls.append(1)
        agent.stop()
        return reply(500, {"error": GRAMMAR})

    monkeypatch.setattr(httpx, "post", post)
    assert start(client).status_code == 409
    assert len(calls) == 1
