"""Regression tests for repeated actions and visual completion checks."""
import json

from backend import ollama_client, screenshot
from tests.test_agent import DONE, approve, model, start  # noqa: F401
from tests.test_api import client  # noqa: F401
from tests.test_control import pc  # noqa: F401


def test_unchanged_screen_stops_repeated_click(client, pc, model):
    click = {"action": "click", "x": 100, "y": 50, "reason": "select"}
    model.extend([click, click, click])
    state = start(client).json()
    assert state["status"] == "waiting"
    result = approve(client, state).json()
    assert result["status"] == "invalid"
    assert result["action"] is None
    assert all("screen is unchanged" in r["error"] for r in result["rejected"])
    assert pc.click.call_count == 1


def test_changed_screen_allows_same_click(client, pc, model, monkeypatch):
    click = {"action": "click", "x": 100, "y": 50, "reason": "select"}
    frames = iter(["FIRST", "SECOND"])
    monkeypatch.setattr(screenshot, "capture_for_agent",
                        lambda: (next(frames), (960, 540), (1920, 1080)))
    model.extend([click, click])
    result = approve(client, start(client).json()).json()
    assert result["status"] == "waiting"
    assert result["action"]["kind"] == "click"
    assert pc.click.call_count == 1


def test_done_requires_visual_evidence(client, pc, model, monkeypatch):
    def chat(messages, schema=None):
        if messages[0]["content"].startswith("Check whether the task is complete"):
            return json.dumps({"complete": False, "reason": "No greeting is visible."})
        return json.dumps(DONE)

    monkeypatch.setattr(ollama_client, "chat", chat)
    result = start(client).json()
    assert result["status"] == "unverified"
    assert result["action"] is None
    assert "No greeting is visible" in result["message"]


def test_malformed_visual_check_never_reports_done(client, pc, model, monkeypatch):
    def chat(messages, schema=None):
        if messages[0]["content"].startswith("Check whether the task is complete"):
            return json.dumps({"complete": "true", "reason": "wrong type"})
        return json.dumps(DONE)

    monkeypatch.setattr(ollama_client, "chat", chat)
    result = start(client).json()
    assert result["status"] == "unverified"
    assert result["action"] is None
