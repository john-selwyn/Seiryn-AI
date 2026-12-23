"""PC actions are always mocked here: tests never touch your mouse or keyboard."""
from unittest.mock import MagicMock

import pytest

from backend import control
from tests.test_api import client  # noqa: F401  (shared test fixture)

HEADERS = {"X-Seiryn": "1"}
DEMO = "Open Notepad and type Hello from Seiryn."


@pytest.fixture
def pc(monkeypatch):
    fake = MagicMock()
    fake.size.return_value = (1920, 1080)
    fake.window = {"title": "Untitled - Notepad", "process": "notepad.exe"}
    fake.focused = []

    def focus(name):  # by default switching does nothing
        fake.focused.append(name)
        return True

    monkeypatch.setattr(control, "focus_process", focus)
    monkeypatch.setattr(control, "HANDOFF_SECONDS", 0)
    monkeypatch.setattr(control, "FOCUS_SETTLE_SECONDS", 0)
    monkeypatch.setattr(control, "_gui", lambda: fake)
    monkeypatch.setattr(control, "active_window", lambda: fake.window)
    monkeypatch.setattr(control.subprocess, "Popen", fake.popen)
    monkeypatch.setattr(control, "COUNTDOWN_SECONDS", 0)
    control.stop()
    return fake


def plan(client, text=DEMO):
    return client.post("/api/actions/plan", headers=HEADERS, json={"request": text})


def approve(client, plan_id, step):
    return client.post(f"/api/actions/{plan_id}/approve", headers=HEADERS, json={"step": step})


def typed(pc):
    return "".join(call.args[0] for call in pc.write.call_args_list)


def test_demo_needs_approval_for_each_step(client, pc):
    proposal = plan(client).json()
    assert [a["kind"] for a in proposal["actions"]] == ["open_notepad", "type"]
    assert pc.mock_calls == []  # planning does nothing

    assert approve(client, proposal["id"], 1).status_code == 409  # no skipping
    assert approve(client, proposal["id"], 0).status_code == 200
    pc.popen.assert_called_once_with(["notepad.exe"])
    assert typed(pc) == ""
    assert approve(client, proposal["id"], 0).status_code == 409  # no repeats
    assert approve(client, proposal["id"], 1).status_code == 200
    assert typed(pc) == "Hello from Seiryn"

    log = client.get("/api/actions/log", headers=HEADERS).json()
    assert [e["status"] for e in log] == ["executed", "executed"]


def test_wrong_window_blocks_typing(client, pc):
    proposal = plan(client).json()
    approve(client, proposal["id"], 0)
    pc.window = {"title": "Command Prompt", "process": "cmd.exe"}
    assert approve(client, proposal["id"], 1).status_code == 409
    assert typed(pc) == ""


def test_stop_cancels_plan(client, pc):
    proposal = plan(client).json()
    assert client.post("/api/actions/stop", headers=HEADERS).status_code == 200
    assert approve(client, proposal["id"], 0).status_code == 409
    assert pc.mock_calls == []


def test_stop_interrupts_typing(client, pc):
    pc.write.side_effect = lambda character: control.stop()
    proposal = plan(client).json()
    approve(client, proposal["id"], 0)
    assert approve(client, proposal["id"], 1).status_code == 409
    assert typed(pc) == "H"


def test_failsafe(client, pc):
    class FailSafeException(Exception):
        pass

    pc.moveTo.side_effect = FailSafeException()
    proposal = plan(client, "move mouse to 10, 20").json()
    assert "Fail-safe" in approve(client, proposal["id"], 0).json()["detail"]
    assert client.get("/api/actions/log", headers=HEADERS).json()[0]["status"] == "stopped"


def test_mouse_and_keys(client, pc):
    text = "click at 100, 200 then right click 5,6 then scroll down 2 then press ctrl+s"
    proposal = plan(client, text).json()
    for step in range(4):
        assert approve(client, proposal["id"], step).status_code == 200
    pc.click.assert_any_call(x=100, y=200, clicks=1, button="left")
    pc.click.assert_any_call(x=5, y=6, clicks=1, button="right")
    assert pc.scroll.call_count == 2
    pc.hotkey.assert_called_once_with("ctrl", "s")


@pytest.mark.parametrize("text", [
    "delete my files", "press win+r", "click", "type a\nb", "scroll down 999",
])
def test_unsupported_requests_are_refused(client, pc, text):
    assert plan(client, text).status_code == 400
    assert pc.mock_calls == []


def test_header_required(client, pc):
    assert client.post("/api/actions/plan", json={"request": DEMO}).status_code == 403
    assert client.post("/api/actions/x/approve", json={"step": 0}).status_code == 403
