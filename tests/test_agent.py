"""The screen, model, mouse and keyboard are all mocked."""
import json

import pytest
from PIL import Image, ImageGrab

from backend import agent, control, ollama_client, screenshot
from tests.test_api import client  # noqa: F401
from tests.test_control import HEADERS, pc, typed  # noqa: F401

GOAL = "Write a greeting in Notepad."  # handled by the model
OPEN = {"action": "open_app", "app": "notepad", "reason": "need Notepad"}
TYPE = {"action": "type", "text": "Hello from Seiryn", "reason": "type it"}
DONE = {"action": "done", "reason": "text is visible"}


@pytest.fixture
def model(monkeypatch, pc):
    answers = []
    monkeypatch.setattr(agent, "SETTLE_SECONDS", 0)
    monkeypatch.setattr(screenshot, "capture_for_agent",
                        lambda: ("IMG", (960, 540), (1920, 1080)))
    def chat(messages, schema=None):
        if messages[0]["content"].startswith("Check whether the task is complete"):
            return json.dumps({"complete": True, "reason": "Result is visible."})
        return json.dumps(answers.pop(0))

    monkeypatch.setattr(ollama_client, "chat", chat)
    return answers


def closed_notepad(pc):
    """Start with only the desktop; Notepad comes forward once launched."""
    def launch(command):
        pc.window = {"title": "Untitled - Notepad", "process": "notepad.exe"}

    pc.window = {"title": "Program Manager", "process": "explorer.exe"}
    pc.popen.side_effect = launch


def start(client):
    return client.post("/api/agent/start", headers=HEADERS, json={"goal": GOAL})


def approve(client, state):
    return client.post(f"/api/agent/{state['id']}/approve", headers=HEADERS,
                       json={"step": state["step"]})


def test_demo(client, pc, model):
    closed_notepad(pc)
    model.extend([OPEN, TYPE, DONE])
    first = start(client).json()
    assert first["status"] == "waiting"
    assert pc.mock_calls == []  # nothing runs before approval

    second = approve(client, first).json()
    pc.popen.assert_called_once_with(["notepad.exe"])
    assert typed(pc) == ""
    assert approve(client, first).status_code == 409  # approval is single use

    assert approve(client, second).json()["status"] == "done"
    assert typed(pc) == "Hello from Seiryn"


def test_click_is_scaled_to_the_screen(client, pc, model):
    model.extend([{"action": "click", "x": 100, "y": 50, "reason": ""}, DONE])
    approve(client, start(client).json())
    pc.click.assert_called_once_with(x=200, y=100, clicks=1, button="left")


@pytest.mark.parametrize("answer", [
    {"action": "click", "x": 960, "y": 5},
    {"action": "click", "x": "1", "y": 5},
    {"action": "type", "text": "a\nb"},
    {"action": "scroll", "direction": "left", "amount": 1},
    {"action": "wait", "seconds": 999},
    {"action": "delete_files"},
])
def test_invalid_actions_end_the_session(client, pc, model, answer):
    model.extend([answer, answer])
    state = start(client).json()
    assert state["status"] == "invalid" and state["action"] is None
    assert len(state["rejected"]) == 2
    assert approve(client, state).status_code == 409
    assert pc.mock_calls == []


def test_never_acts_on_seiryn_itself(client, pc, model):
    pc.window = {"title": "Seiryn AI - Google Chrome", "process": "chrome.exe"}
    model.append({"action": "click", "x": 5, "y": 5})
    assert start(client).status_code == 409


def test_window_change_blocks_action(client, pc, model):
    model.append(TYPE)
    state = start(client).json()
    pc.window = {"title": "Command Prompt", "process": "cmd.exe"}
    assert approve(client, state).status_code == 409
    assert typed(pc) == ""


def test_stop(client, pc, model):
    closed_notepad(pc)
    model.append(OPEN)
    state = start(client).json()
    client.post("/api/actions/stop", headers=HEADERS)
    assert approve(client, state).status_code == 409
    assert pc.mock_calls == []


def test_stop_while_model_is_thinking(client, pc, model, monkeypatch):
    def slow(messages, schema=None):
        agent.stop()
        return json.dumps(OPEN)

    monkeypatch.setattr(ollama_client, "chat", slow)
    assert start(client).status_code == 409


def test_step_limit(client, pc, model, monkeypatch):
    closed_notepad(pc)
    monkeypatch.setattr(agent, "MAX_STEPS", 1)
    model.extend([OPEN, {"action": "wait", "seconds": 1, "reason": ""}])
    state = approve(client, start(client).json()).json()
    assert state["status"] == "limit" and state["action"] is None


def test_agent_capture_size(monkeypatch):
    monkeypatch.setattr(ImageGrab, "grab", lambda: Image.new("RGB", (1920, 1200)))
    _, (width, height), screen = screenshot.capture_for_agent()
    assert width % 28 == 0 and height % 28 == 0 and width * height <= 1_000_000
    assert screen == (1920, 1200)

