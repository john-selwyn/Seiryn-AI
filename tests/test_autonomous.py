"""Automatic runs use a fake desktop and model."""
from backend import control, windows
from tests.test_agent import model, TYPE, DONE  # noqa: F401
from tests.test_api import client  # noqa: F401
from tests.test_control import HEADERS, pc, typed  # noqa: F401


def start_auto(client, goal="Write a greeting."):
    return client.post("/api/agent/autonomous/start", headers=HEADERS, json={"goal": goal})


def advance(client, state):
    return client.post(f"/api/agent/{state['id']}/advance", headers=HEADERS,
                       json={"step": state["step"]})


def test_automatic_type_runs_without_approval(client, pc, model):
    model.extend([TYPE, DONE])
    state = start_auto(client).json()
    assert state["status"] == "waiting"
    result = advance(client, state)
    assert result.status_code == 200
    assert result.json()["status"] == "done"
    assert typed(pc) == "Hello from Seiryn"
    assert advance(client, state).status_code == 409


def test_manual_session_cannot_be_advanced_automatically(client, pc, model):
    model.append(TYPE)
    state = client.post("/api/agent/start", headers=HEADERS,
                        json={"goal": "Write a greeting."}).json()
    assert advance(client, state).status_code == 409
    assert typed(pc) == ""


def test_automatic_input_rejects_unapproved_program(client, pc, model):
    pc.window = {"title": "Browser", "process": "chrome.exe"}
    model.append(TYPE)
    state = start_auto(client).json()
    assert advance(client, state).status_code == 409
    assert typed(pc) == ""


def test_automatic_click_checks_window_at_point(client, pc, model, monkeypatch):
    monkeypatch.setattr(windows, "window_at_point",
                        lambda x, y: {"title": "Browser", "process": "chrome.exe"})
    model.append({"action": "click", "x": 100, "y": 50, "reason": "click"})
    state = start_auto(client).json()
    assert advance(client, state).status_code == 409
    pc.click.assert_not_called()


def test_emergency_stop_cancels_automatic_session(client, pc, model):
    model.append(TYPE)
    state = start_auto(client).json()
    assert client.post("/api/actions/stop", headers=HEADERS).status_code == 200
    assert advance(client, state).status_code == 409
    assert typed(pc) == ""
