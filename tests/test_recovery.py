"""Recovery never replays an action after input may have been sent."""
from backend import agent, control, ollama_client, windows
from tests.test_api import client  # noqa: F401
from tests.test_control import pc, typed  # noqa: F401
from tests.test_planning import replies, start_plan  # noqa: F401
from tests.test_autonomous import advance


def click(x):
    return {"action": "click", "x": x, "y": 50, "reason": "select target"}


def test_failed_click_rechecks_and_can_choose_typing(client, pc, replies, monkeypatch):
    answers, calls = replies
    monkeypatch.setattr(windows, "window_at_point",
                        lambda x, y: {"title": "Browser", "process": "msedge.exe"})
    answers.extend([{"steps": ["Enter Hello"]}, click(100), click(100),
                    {"action": "type", "text": "Hello", "reason": "type directly"}])
    first = start_plan(client, "Enter Hello").json()
    recovered = advance(client, first).json()
    assert recovered["status"] == "waiting"
    assert recovered["action"]["kind"] == "type"
    assert "Recovery 1/2" in recovered["recovery_note"]
    assert "unchanged screen" in recovered["rejected"][0]["error"]
    assert "Recovery information" in calls[2]
    pc.click.assert_not_called()
    assert typed(pc) == ""


def test_recovery_limit_stops(client, pc, replies, monkeypatch):
    answers, _ = replies
    monkeypatch.setattr(windows, "window_at_point",
                        lambda x, y: {"title": "Browser", "process": "msedge.exe"})
    answers.extend([{"steps": ["Select target"]}, click(100), click(200), click(300)])
    state = start_plan(client, "Select target").json()
    state = advance(client, state).json()
    state = advance(client, state).json()
    response = advance(client, state)
    assert response.status_code == 409
    assert "Recovery limit" in response.json()["detail"]
    pc.click.assert_not_called()


def test_stop_during_recovery_does_not_resume(client, pc, replies, monkeypatch):
    answers, _ = replies
    answers.extend([{"steps": ["Select target"]}, click(100)])
    monkeypatch.setattr(windows, "window_at_point",
                        lambda x, y: {"title": "Browser", "process": "msedge.exe"})
    state = start_plan(client, "Select target").json()

    def stop_while_thinking(messages, schema=None):
        agent.stop()
        return '{"action":"type","text":"Hello","reason":"retry"}'

    monkeypatch.setattr(ollama_client, "chat", stop_while_thinking)
    assert advance(client, state).status_code == 409
    pc.click.assert_not_called()
    assert typed(pc) == ""


def test_partial_typing_is_never_retried(client, pc, replies):
    answers, calls = replies
    answers.extend([{"steps": ["Enter Hello"]},
                    {"action": "type", "text": "Hello", "reason": "enter"}])
    state = start_plan(client, "Enter Hello").json()
    def fail(character):
        raise control.ControlError("Keyboard failure")
    pc.write.side_effect = fail
    response = advance(client, state)
    assert response.status_code == 409
    assert len(calls) == 2
    assert pc.write.call_count == 1
