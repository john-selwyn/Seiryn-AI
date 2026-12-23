"""Planning uses fake model replies and a simulated desktop."""
import json

import pytest

from backend import agent, ollama_client, planning, screenshot
from tests.test_api import client  # noqa: F401
from tests.test_control import HEADERS, pc, typed  # noqa: F401
from tests.test_autonomous import advance
from tests.test_notepad_workflow import desktop  # noqa: F401


def start_plan(client, goal="Type Hello then type World in Notepad"):
    return client.post("/api/agent/planned/start", headers=HEADERS, json={"goal": goal})


@pytest.fixture
def replies(monkeypatch, pc):
    answers, calls = [], []
    monkeypatch.setattr(agent, "SETTLE_SECONDS", 0)
    monkeypatch.setattr(screenshot, "capture_for_agent",
                        lambda: ("IMG", (960, 540), (1920, 1080)))

    def chat(messages, schema=None):
        calls.append(messages[0]["content"])
        value = answers.pop(0)
        return json.dumps(value)

    monkeypatch.setattr(ollama_client, "chat", chat)
    return answers, calls


def test_milestones_are_verified_before_advancing(client, pc, replies):
    answers, calls = replies
    answers.extend([
        {"steps": ["Type Hello", "Type World"]},
        {"action": "type", "text": "Hello", "reason": "first"},
        {"action": "done", "reason": "first finished"},
        {"complete": True, "reason": "Hello visible"},
        {"action": "type", "text": "World", "reason": "second"},
        {"action": "done", "reason": "second finished"},
        {"complete": True, "reason": "World visible"},
        {"complete": True, "reason": "Both typed"},
    ])
    first = start_plan(client).json()
    assert first["milestones"] == ["Type Hello", "Type World"]
    assert first["milestone_index"] == 0
    second = advance(client, first).json()
    assert second["milestone_index"] == 1
    assert typed(pc) == "Hello"
    final = advance(client, second).json()
    assert final["status"] == "done"
    assert typed(pc) == "HelloWorld"
    assert "Task: Type Hello" in calls[3]
    assert "Task: Type Hello then type World in Notepad" in calls[-1]


def test_unverified_milestone_stops(client, pc, replies):
    answers, _ = replies
    answers.extend([
        {"steps": ["Type Hello", "Type World"]},
        {"action": "done", "reason": "finished"},
        {"complete": False, "reason": "No text visible"},
    ])
    state = start_plan(client).json()
    assert state["status"] == "unverified"
    assert state["milestone_index"] == 0
    assert typed(pc) == ""


@pytest.mark.parametrize("steps", [[], ["a"] * 2, ["a"] * 5, [None], ["a\nb"]])
def test_invalid_plans_do_not_run_actions(client, pc, replies, steps):
    replies[0].append({"steps": steps})
    assert start_plan(client).status_code == 409
    assert pc.mock_calls == []


def test_stop_during_planning(client, pc, monkeypatch):
    def stopped(messages, schema=None):
        agent.stop()
        return '{"steps":["Type Hello"]}'

    monkeypatch.setattr(ollama_client, "chat", stopped)
    assert start_plan(client).status_code == 409
    assert typed(pc) == ""


def test_planner_rejects_extra_fields():
    with pytest.raises(ValueError):
        planning.validate_steps({"steps": ["Open Paint"], "command": "anything"})


def test_final_request_must_also_be_verified(client, pc, replies):
    answers, _ = replies
    answers.extend([
        {"steps": ["Type Hello"]},
        {"action": "done", "reason": "looks done"},
        {"complete": True, "reason": "milestone visible"},
        {"complete": False, "reason": "overall request incomplete"},
    ])
    state = start_plan(client).json()
    assert state["status"] == "unverified"
    assert "overall request incomplete" in state["message"]
    assert typed(pc) == ""


def test_stop_blocks_next_planned_action(client, pc, replies):
    answers, _ = replies
    answers.extend([
        {"steps": ["Type Hello"]},
        {"action": "type", "text": "Hello", "reason": "enter text"},
    ])
    state = start_plan(client).json()
    client.post("/api/actions/stop", headers=HEADERS)
    assert advance(client, state).status_code == 409
    assert typed(pc) == ""


def test_explicit_open_hands_off_from_seiryn(client, pc, replies, monkeypatch):
    from backend import control
    answers, _ = replies
    pc.window = {"title": "Seiryn AI - Microsoft Edge", "process": "msedge.exe"}
    note = {"title": "Untitled - Notepad", "process": "notepad.exe", "handle": 6}
    monkeypatch.setattr(control, "STABLE_SECONDS", 0)

    def focus(process):
        if process == "notepad.exe":
            pc.window = note
            return True
        return False

    monkeypatch.setattr(control, "focus_process", focus)
    answers.extend([
        {"steps": ["Open Notepad", "Type Hello"]},
        {"action": "type", "text": "Hello", "reason": "enter text"},
    ])
    state = start_plan(client, "Open Notepad and write a greeting").json()
    assert state["status"] == "waiting"
    assert state["window"]["process"] == "notepad.exe"
    assert state["action"]["kind"] == "type"
    pc.click.assert_not_called()
    assert typed(pc) == ""


def test_browser_input_retries_as_open_app(client, pc, replies):
    answers, calls = replies
    pc.window = {"title": "Seiryn AI - Microsoft Edge", "process": "msedge.exe"}
    answers.extend([
        {"steps": ["Type Hello in Notepad"]},
        {"action": "type", "text": "Hello", "reason": "wrong window"},
        {"action": "open_app", "app": "notepad", "reason": "open target"},
    ])
    state = start_plan(client, "Type Hello in Notepad").json()
    assert state["status"] == "waiting"
    assert state["action"]["kind"] == "open_app"
    assert "not an approved app" in state["rejected"][0]["error"]
    assert typed(pc) == ""
    pc.click.assert_not_called()


def test_exact_notepad_task_uses_guided_typing(client, desktop):
    state = start_plan(client, "Open Notepad and type Hello from Seiryn.").json()
    assert state["action"]["kind"] == "type"
    assert state["milestone_index"] == 1
    result = advance(client, state).json()
    assert result["status"] == "done"
    assert typed(desktop) == "Hello from Seiryn"
    desktop.click.assert_not_called()
