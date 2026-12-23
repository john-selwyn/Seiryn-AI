"""Approved apps, blocked programs, exact-window checks and the fallback."""
import json

import pytest

from backend import agent, apps, control, ollama_client
from tests.test_agent import DONE, approve, model  # noqa: F401
from tests.test_api import client  # noqa: F401
from tests.test_control import HEADERS, pc, typed  # noqa: F401
from tests.test_control import approve as approve_plan

CALC = {"title": "Calculator", "process": "calculatorapp.exe", "handle": 5}
OPEN_CALC = {"action": "open_app", "app": "calculator", "reason": "need it"}
SUM = {"action": "type", "text": "5+7=", "reason": "add"}


def start(client, goal="Work out five plus seven."):
    return client.post("/api/agent/start", headers=HEADERS, json={"goal": goal})


def test_natural_language_calculator(client, pc, model, monkeypatch):
    monkeypatch.setattr(control, "clear_clipboard", lambda: True)
    monkeypatch.setattr(control, "read_clipboard", lambda: "12")
    def opened(command):
        pc.window = CALC

    pc.popen.side_effect = opened
    model.extend([OPEN_CALC, SUM, DONE])
    first = start(client).json()
    assert pc.mock_calls == []
    second = approve(client, first).json()
    pc.popen.assert_called_once_with(["calc.exe"])
    assert approve(client, second).json()["status"] == "done"
    assert typed(pc) == "5+7="


@pytest.mark.parametrize("app", ["cmd", "powershell.exe", "C:\\x.exe", None, ["notepad"]])
def test_unapproved_apps_are_never_opened(client, pc, model, app):
    bad = {"action": "open_app", "app": app, "reason": ""}
    model.extend([bad, bad])
    state = start(client).json()
    assert state["status"] == "invalid" and state["action"] is None
    assert pc.mock_calls == []


def test_agent_never_types_in_a_terminal(client, pc, model):
    pc.window = {"title": "Command Prompt", "process": "cmd.exe", "handle": 2}
    model.append(SUM)
    response = start(client)
    assert response.status_code == 409 and "may not act" in response.json()["detail"]
    assert pc.mock_calls == []


def test_a_different_window_of_the_same_app_is_refused(client, pc, model, monkeypatch):
    pc.window = CALC
    monkeypatch.setattr(control, "focus_window", lambda handle: False)
    model.append(SUM)
    state = start(client).json()
    pc.window = {**CALC, "handle": 6}
    assert approve(client, state).status_code == 409
    assert typed(pc) == ""


def test_seen_window_is_brought_back(client, pc, model, monkeypatch):
    monkeypatch.setattr(control, "clear_clipboard", lambda: True)
    monkeypatch.setattr(control, "read_clipboard", lambda: "12")
    pc.window = CALC
    model.extend([SUM, DONE])
    state = start(client).json()
    pc.window = {"title": "Seiryn AI", "process": "chrome.exe", "handle": 1}

    def focus(handle):
        pc.window = CALC
        return True

    monkeypatch.setattr(control, "focus_window", focus)
    assert approve(client, state).status_code == 200
    assert typed(pc) == "5+7="


def offline(monkeypatch):
    def fail(*args, **kwargs):
        raise ollama_client.OllamaError("Ollama is not running.", 503)

    monkeypatch.setattr(ollama_client, "chat", fail)


def test_fallback_when_ollama_fails(client, pc, model, monkeypatch):
    offline(monkeypatch)
    state = start(client, "open paint").json()
    assert state["status"] == "fallback"
    assert pc.mock_calls == []  # still needs approval
    assert approve_plan(client, state["plan"]["id"], 0).status_code == 200
    pc.popen.assert_called_once_with(["mspaint.exe"])


def test_no_fallback_for_free_text(client, pc, model, monkeypatch):
    offline(monkeypatch)
    assert start(client).status_code == 503
    assert pc.mock_calls == []


def test_no_fallback_after_stop(client, pc, model, monkeypatch):
    def stop_then_fail(*args, **kwargs):
        agent.stop()
        raise ollama_client.OllamaError("boom")

    monkeypatch.setattr(ollama_client, "chat", stop_then_fail)
    assert start(client, "open paint").status_code == 502
    assert pc.mock_calls == []


def test_calculator_host_is_identified():
    assert apps.identify("applicationframehost.exe", "Calculator") == "calculatorapp.exe"
    assert apps.identify("applicationframehost.exe", "Settings") == "hosted:settings"


def test_schema_apps_match_the_allowlist():
    assert agent.SCHEMA["properties"]["app"]["enum"] == list(apps.APPS)
