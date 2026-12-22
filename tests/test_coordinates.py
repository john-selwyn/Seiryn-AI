"""Regression tests for click answers without usable coordinates."""
import json

import pytest

from backend import agent, ollama_client
from tests.test_agent import approve, model, start  # noqa: F401
from tests.test_api import client  # noqa: F401
from tests.test_control import HEADERS, pc  # noqa: F401

GOOD = {"action": "click", "x": 100, "y": 50, "reason": "ok"}
BAD = [
    {"action": "click", "reason": "no coordinates"},
    {"action": "click", "x": None, "y": None, "reason": "null"},
    {"action": "click", "x": 100, "reason": "no y"},
    {"action": "click", "x": 100, "y": 5000, "reason": "off screen"},
]


@pytest.mark.parametrize("bad", BAD)
def test_one_retry_with_feedback(client, pc, monkeypatch, model, bad):
    sent = []
    answers = [bad, GOOD]

    def chat(messages, schema=None):
        sent.append(list(messages))
        return json.dumps(answers.pop(0))

    monkeypatch.setattr(ollama_client, "chat", chat)
    state = start(client).json()
    assert state["status"] == "waiting"
    assert "Rejected:" in sent[1][-1]["content"]
    assert state["rejected"][0]["answer"] == json.dumps(bad)
    assert pc.mock_calls == []  # a corrected answer still needs approval


@pytest.mark.parametrize("bad", BAD)
def test_two_bad_answers_never_execute(client, pc, model, bad):
    model.extend([bad, bad, GOOD])
    state = start(client).json()
    assert state["status"] == "invalid"
    assert len(model) == 1  # only one retry
    assert approve(client, state).status_code == 409
    assert pc.mock_calls == []


def test_stop_prevents_retry(client, pc, model, monkeypatch):
    calls = []

    def chat(messages, schema=None):
        calls.append(1)
        agent.stop()
        return json.dumps(BAD[0])

    monkeypatch.setattr(ollama_client, "chat", chat)
    assert start(client).status_code == 409
    assert len(calls) == 1


def test_only_click_has_coordinates():
    for shape in agent.answer_schema(960, 532)["anyOf"]:
        is_click = shape["properties"]["action"]["enum"] == ["click"]
        assert ("x" in shape["required"]) == is_click
        assert ("y" in shape["required"]) == is_click
        assert ("x" in shape["properties"]) == is_click
