"""The guided Notepad workflow, with Windows, keyboard and screen mocked."""
import pytest

from backend import agent, control, ollama_client, screenshot
from tests.test_agent import approve
from tests.test_api import client  # noqa: F401
from tests.test_control import HEADERS, pc, typed  # noqa: F401

GOAL = "Open Notepad and type Hello from Seiryn"
BROWSER = {"title": "Seiryn AI - Chrome", "process": "chrome.exe", "handle": 1}
NOTEPAD = {"title": "Untitled - Notepad", "process": "notepad.exe", "handle": 7}


@pytest.fixture
def desktop(monkeypatch, pc):
    """A pretend Windows where activating Notepad works."""
    pc.window, pc.editor = BROWSER, ""

    def activate(_):
        pc.focused.append("notepad")
        pc.window = NOTEPAD
        return True

    def write(character):
        pc.editor += character

    def no_model(*args, **kwargs):
        raise AssertionError("this workflow must not need the model")

    monkeypatch.setattr(control, "focus_process", activate)
    monkeypatch.setattr(control, "focus_window", activate)
    monkeypatch.setattr(control, "read_editor_text", lambda handle: pc.editor)
    monkeypatch.setattr(control, "STABLE_SECONDS", 0)
    monkeypatch.setattr(screenshot, "capture_for_agent",
                        lambda: ("IMG", (960, 540), (1920, 1080)))
    monkeypatch.setattr(ollama_client, "chat", no_model)
    pc.write.side_effect = write
    return pc


def start(client):
    return client.post("/api/agent/start", headers=HEADERS, json={"goal": GOAL})


def test_full_workflow(client, desktop):
    state = start(client).json()
    desktop.popen.assert_called_once_with(["notepad.exe"])
    assert state["action"]["text"] == "Hello from Seiryn"
    assert typed(desktop) == ""  # typing waits for approval

    desktop.window = BROWSER  # the user clicked Approve in the browser
    done = approve(client, state).json()
    assert done["status"] == "done" and "Verified" in done["message"]
    assert typed(desktop) == "Hello from Seiryn"
    assert len(desktop.focused) == 2
    assert approve(client, state).status_code == 409


def test_activation_refused(client, desktop, monkeypatch):
    monkeypatch.setattr(control, "focus_process", lambda name: True)
    response = start(client)
    assert response.status_code == 409
    assert "did not bring Notepad to the front" in response.json()["detail"]
    assert typed(desktop) == ""


def test_refused_after_approval(client, desktop, monkeypatch):
    state = start(client).json()
    desktop.window = BROWSER
    monkeypatch.setattr(control, "focus_window", lambda handle: True)
    assert approve(client, state).status_code == 409
    assert typed(desktop) == ""


def test_another_notepad_window_is_not_used(client, desktop, monkeypatch):
    state = start(client).json()
    desktop.window = {**NOTEPAD, "handle": 99}
    monkeypatch.setattr(control, "focus_window", lambda handle: False)
    assert approve(client, state).status_code == 409
    assert typed(desktop) == ""


@pytest.mark.parametrize("after, words", [("HELLO", "exact text"), (None, "could not be read")])
def test_result_is_not_claimed_without_proof(client, desktop, monkeypatch, after, words):
    state = start(client).json()
    monkeypatch.setattr(control, "read_editor_text", lambda handle: after)
    done = approve(client, state).json()
    assert done["status"] == "unverified" and words in done["message"]


def test_stop_before_approval(client, desktop):
    state = start(client).json()
    client.post("/api/actions/stop", headers=HEADERS)
    assert approve(client, state).status_code == 409
    assert typed(desktop) == ""


def test_stop_while_typing(client, desktop):
    state = start(client).json()
    desktop.write.side_effect = lambda character: agent.stop()
    assert approve(client, state).status_code == 409
    assert typed(desktop) == "H"
