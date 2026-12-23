"""Guided multi-app workflows use a simulated Windows desktop."""
import pytest

from backend import control, workflows
from tests.test_api import client  # noqa: F401
from tests.test_control import HEADERS, pc, typed  # noqa: F401
from tests.test_autonomous import start_auto, advance


@pytest.fixture
def desktop(pc, monkeypatch):
    calc = {"title": "Calculator", "process": "calculatorapp.exe", "handle": 5}
    note = {"title": "Untitled - Notepad", "process": "notepad.exe", "handle": 6}
    pc.window = calc
    monkeypatch.setattr(control, "STABLE_SECONDS", 0)

    def focus(process):
        if process == "calculatorapp.exe":
            pc.window = calc
            return True
        return False

    def launch(command):
        if command == ["notepad.exe"]:
            pc.window = note

    monkeypatch.setattr(control, "focus_process", focus)
    pc.popen.side_effect = launch
    monkeypatch.setattr(control, "read_editor_text", lambda handle: "")
    monkeypatch.setattr(control, "clear_clipboard", lambda: True)
    monkeypatch.setattr(control, "read_clipboard", lambda: "100")
    return pc


def test_calculate_and_transfer(client, desktop, monkeypatch):
    from backend import agent, screenshot
    monkeypatch.setattr(screenshot, "capture_for_agent",
                        lambda: ("IMG", (960, 540), (1920, 1080)))
    monkeypatch.setattr(control, "read_editor_text",
                        lambda handle: "100" if typed(desktop).endswith("100") else "")
    first = start_auto(client, "Calculate 25*4 then type the result into Notepad").json()
    assert first["action"]["kind"] == "calculate"
    second = advance(client, first).json()
    assert second["action"]["text"] == "100"
    assert second["check"] == "Verified: 25*4 = 100."
    result = advance(client, second).json()
    assert result["status"] == "done"
    assert typed(desktop) == "25*4=100"


def test_wrong_result_never_opens_notepad(client, desktop, monkeypatch):
    from backend import screenshot
    monkeypatch.setattr(screenshot, "capture_for_agent",
                        lambda: ("IMG", (960, 540), (1920, 1080)))
    monkeypatch.setattr(control, "read_clipboard", lambda: "99")
    first = start_auto(client, "Calculate 25*4 then type the result into Notepad").json()
    result = advance(client, first).json()
    assert result["status"] == "unverified"
    desktop.popen.assert_not_called()


def test_existing_notepad_text_stops_transfer(client, desktop, monkeypatch):
    from backend import screenshot
    monkeypatch.setattr(screenshot, "capture_for_agent",
                        lambda: ("IMG", (960, 540), (1920, 1080)))
    monkeypatch.setattr(control, "read_editor_text", lambda handle: "old note")
    first = start_auto(client, "Calculate 25*4 then type the result into Notepad").json()
    assert advance(client, first).status_code == 409
    assert typed(desktop) == "25*4="


def test_invalid_expression_is_rejected(client, desktop):
    response = start_auto(client, "Calculate 1/0 then type the result into Notepad")
    assert response.status_code == 409
    desktop.popen.assert_not_called()


def test_unrelated_requests_are_not_recognized():
    assert workflows.calculation_to_notepad("Open Notepad") is None


def test_unreadable_notepad_stops_transfer(client, desktop, monkeypatch):
    from backend import screenshot
    monkeypatch.setattr(screenshot, "capture_for_agent",
                        lambda: ("IMG", (960, 540), (1920, 1080)))
    monkeypatch.setattr(control, "read_editor_text", lambda handle: None)
    first = start_auto(client, "Calculate 25*4 then type the result into Notepad").json()
    assert advance(client, first).status_code == 409
    assert typed(desktop) == "25*4="
