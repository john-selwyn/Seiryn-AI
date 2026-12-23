"""Regression tests for the browser-to-Notepad handoff."""
from backend import control
from tests.test_agent import DONE, OPEN, TYPE, approve, closed_notepad, model, start  # noqa: F401
from tests.test_api import client  # noqa: F401
from tests.test_control import HEADERS, pc, plan, typed  # noqa: F401
from tests.test_control import approve as approve_plan

BROWSER = {"title": "Seiryn AI - Google Chrome", "process": "chrome.exe"}
NOTEPAD = {"title": "Untitled - Notepad", "process": "notepad.exe"}


def switching_works(monkeypatch, pc):
    def focus(name):
        pc.focused.append(name)
        pc.window = NOTEPAD
        return True

    monkeypatch.setattr(control, "focus_process", focus)


def test_agent_brings_notepad_forward(client, pc, model, monkeypatch):
    switching_works(monkeypatch, pc)
    pc.window = BROWSER
    model.extend([OPEN, TYPE, DONE])
    first = start(client).json()
    second = approve(client, first).json()
    assert second["window"]["process"] == "notepad.exe"
    pc.window = BROWSER  # the user went back to approve
    third = approve(client, second).json()
    assert third["input_window"] == NOTEPAD
    assert typed(pc) == "Hello from Seiryn"


def test_title_containing_seiryn_is_still_notepad(client, pc, model):
    """Windows 11 Notepad shows the typed text in its title."""
    closed_notepad(pc)
    def write(character):
        pc.window = {"title": "*Hello from Seiryn AI - Notepad", "process": "notepad.exe"}

    pc.write.side_effect = write
    model.extend([OPEN, TYPE, DONE])
    state = approve(client, start(client).json()).json()
    assert approve(client, state).json()["status"] == "done"
    assert typed(pc) == "Hello from Seiryn"


def test_browser_tab_named_notepad_is_refused(client, pc):
    proposal = plan(client).json()
    approve_plan(client, proposal["id"], 0)
    pc.window = {"title": "Notepad online - Google Chrome", "process": "chrome.exe"}
    response = approve_plan(client, proposal["id"], 1)
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert "Notepad online" in detail and "chrome.exe" in detail
    assert typed(pc) == ""


def test_focus_change_while_typing_stops(client, pc):
    def write(character):
        pc.window = BROWSER

    pc.write.side_effect = write
    proposal = plan(client).json()
    approve_plan(client, proposal["id"], 0)
    assert approve_plan(client, proposal["id"], 1).status_code == 409
    assert typed(pc) == "H"


def test_stop_during_handoff(client, pc, monkeypatch):
    def focus(name):
        control.stop()
        return False

    monkeypatch.setattr(control, "focus_process", focus)
    monkeypatch.setattr(control, "HANDOFF_SECONDS", 5)
    proposal = plan(client).json()
    pc.window = BROWSER
    assert approve_plan(client, proposal["id"], 0).status_code == 409
    log = client.get("/api/actions/log", headers=HEADERS).json()
    assert log[0]["status"] == "stopped"
    assert typed(pc) == ""


def test_diagnostics_are_logged(client, pc, model, caplog):
    caplog.set_level("INFO", logger="uvicorn.error")
    model.extend([OPEN, TYPE, DONE])
    approve(client, approve(client, start(client).json()).json())
    assert "during capture: detected 'Untitled - Notepad' (notepad.exe)" in caplog.text
    assert "before typing: detected 'Untitled - Notepad' (notepad.exe)" in caplog.text
