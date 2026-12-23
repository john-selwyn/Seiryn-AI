"""A task naming Calculator opens it first and never re-opens it."""
import json

import pytest

from backend import agent, control, ollama_client
from tests.test_agent import approve, model  # noqa: F401
from tests.test_api import client  # noqa: F401
from tests.test_control import HEADERS, pc, typed  # noqa: F401

GOAL = "What is 25 times 4? Use the calculator."
CALC = {"title": "Calculator", "process": "calculatorapp.exe", "handle": 5}
BROWSER = {"title": "Seiryn AI - Chrome", "process": "chrome.exe", "handle": 1}
SUM = {"action": "calculate", "text": "25*4", "reason": "multiply"}
CLICK = {"action": "click", "x": 50, "y": 50, "reason": "open the Calculator icon"}
OPEN = {"action": "open_app", "app": "calculator", "reason": "open it"}
DONE = {"action": "done", "reason": "shown"}


@pytest.fixture
def desktop(monkeypatch, pc):
    """Calculator is not running until calc.exe is started."""
    pc.window, pc.running = BROWSER, False

    def launch(command):
        pc.running, pc.window = True, CALC

    def focus(_):
        if pc.running:
            pc.window = CALC
        return pc.running

    pc.popen.side_effect = launch
    monkeypatch.setattr(control, "focus_process", focus)
    monkeypatch.setattr(control, "focus_window", focus)
    monkeypatch.setattr(control, "STABLE_SECONDS", 0)
    monkeypatch.setattr(control, "clear_clipboard", lambda: True)
    monkeypatch.setattr(control, "read_clipboard", lambda: "100")
    return pc


def start(client, goal=GOAL):
    return client.post("/api/agent/start", headers=HEADERS, json={"goal": goal})


def test_full_workflow(client, desktop, model, monkeypatch):
    seen = []
    answers = [SUM, DONE]

    def chat(messages, schema=None):
        seen.append((messages[0]["content"], schema))
        return json.dumps(answers.pop(0))

    monkeypatch.setattr(ollama_client, "chat", chat)
    state = start(client).json()
    desktop.popen.assert_called_once_with(["calc.exe"])
    prompt, schema = seen[0]
    assert "ALREADY OPEN" in prompt
    assert schema["properties"]["action"]["enum"] == ["calculate", "done"]
    assert state["action"]["text"] == "25*4" and typed(desktop) == ""

    desktop.window = BROWSER  # the user clicked Approve
    result = approve(client, state).json()
    assert result["status"] == "done" and typed(desktop) == "25*4="


def test_open_calculator_is_reused(client, desktop, model):
    desktop.running = True
    model.append(SUM)
    assert start(client).json()["status"] == "waiting"
    desktop.popen.assert_not_called()


@pytest.mark.parametrize("redundant", [CLICK, OPEN, DONE])
def test_redundant_actions_are_rejected(client, desktop, model, redundant):
    model.extend([redundant, SUM])
    state = start(client).json()
    assert state["action"]["kind"] == "calculate"
    assert len(state["rejected"]) == 1
    desktop.click.assert_not_called()


def test_redundant_actions_twice_never_run(client, desktop, model):
    model.extend([CLICK, CLICK])
    state = start(client).json()
    assert state["status"] == "invalid" and approve(client, state).status_code == 409
    desktop.click.assert_not_called()


def test_opening_the_front_app_is_rejected_generally(client, pc, model):
    open_notepad = {"action": "open_app", "app": "notepad", "reason": ""}
    model.extend([open_notepad, open_notepad])
    state = start(client, "Write a greeting").json()
    assert "already open" in state["rejected"][0]["error"]
    pc.popen.assert_not_called()


def test_refused_activation_stops_before_the_model(client, desktop, model, monkeypatch):
    desktop.popen.side_effect = None  # it never comes forward
    response = start(client)
    assert response.status_code == 409
    assert "did not bring Calculator" in response.json()["detail"]
    assert typed(desktop) == ""


def test_stop_during_launch(client, desktop, model):
    desktop.popen.side_effect = lambda command: agent.stop()
    assert start(client).status_code == 409
    assert typed(desktop) == ""


def test_which_requests_launch_first():
    assert agent.wants_calculator(GOAL)
    assert not agent.wants_calculator("open calculator")
    assert not agent.wants_calculator("Copy the calculator result into Notepad")
    assert not agent.wants_calculator("What is 25 times 4?")
