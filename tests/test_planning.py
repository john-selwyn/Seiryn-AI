"""Planning uses fake model replies and a simulated desktop."""
import json

import pytest

from backend import agent, ollama_client, planning, screenshot
from tests.test_api import client  # noqa: F401
from tests.test_control import HEADERS, pc, typed  # noqa: F401
from tests.test_autonomous import advance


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
