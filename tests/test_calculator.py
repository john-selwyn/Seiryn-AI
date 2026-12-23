"""Missing text, and the validated Calculator action. Everything is mocked."""
import json
from decimal import Decimal

import pytest

from backend import agent, calculator, control, ollama_client
from tests.test_agent import DONE, approve, model, start  # noqa: F401
from tests.test_api import client  # noqa: F401
from tests.test_control import HEADERS, pc, typed  # noqa: F401

CALC = {"title": "Calculator", "process": "calculatorapp.exe", "handle": 5}
NO_TEXT = {"action": "type", "reason": "input the calculation 25*4"}  # real Qwen reply
SUM = {"action": "calculate", "text": "25*4", "reason": "multiply"}


@pytest.fixture
def display(monkeypatch, pc):
    """A pretend Calculator whose copied value we control."""
    pc.window, shown = CALC, {"value": "100"}
    monkeypatch.setattr(control, "clear_clipboard", lambda: True)
    monkeypatch.setattr(control, "read_clipboard", lambda: shown["value"])
    return shown


def record(monkeypatch, answers):
    calls = []

    def chat(messages, schema=None):
        calls.append((list(messages), schema))
        return json.dumps(answers.pop(0))

    monkeypatch.setattr(ollama_client, "chat", chat)
    return calls


def test_missing_text_retry_names_the_field(client, pc, model, display, monkeypatch):
    calls = record(monkeypatch, [NO_TEXT, SUM])
    state = start(client).json()
    messages, schema = calls[1]
    assert "'text' is missing" in messages[-1]["content"]
    assert "text" in schema["required"] and schema["properties"]["action"]["enum"] == ["type"]
    assert state["status"] == "waiting" and state["action"]["text"] == "25*4"
    assert pc.mock_calls == []  # still needs approval


def test_missing_text_twice_is_never_guessed(client, pc, model, display):
    model.extend([NO_TEXT, NO_TEXT])
    state = start(client).json()
    assert state["status"] == "invalid" and state["action"] is None
    assert approve(client, state).status_code == 409
    assert pc.mock_calls == []


@pytest.mark.parametrize("kind", ["type", "calculate"])
def test_calculation_is_entered_and_verified(client, pc, model, display, kind):
    model.extend([{**SUM, "action": kind}, DONE])
    state = start(client).json()
    assert state["action"]["kind"] == "calculate"
    result = approve(client, state).json()
    assert typed(pc) == "25*4="
    pc.press.assert_called_once_with("esc")
    pc.hotkey.assert_called_once_with("ctrl", "c")
    assert result["status"] == "done" and result["check"] == "Verified: 25*4 = 100."


def test_verified_sum_is_not_repeated(client, pc, model, display):
    model.extend([SUM, SUM])
    result = approve(client, start(client).json()).json()
    assert result["status"] == "done" and result["action"] is None


@pytest.mark.parametrize("shown, words", [("29", "Wrong result"), ("secret text", "could not be read"),
                                          (None, "could not be read")])
def test_unverified_result_stops(client, pc, model, display, shown, words):
    display["value"] = shown
    model.append(SUM)
    state = start(client).json()
    result = approve(client, state).json()
    assert result["status"] == "unverified" and words in result["check"]
    assert "secret" not in json.dumps(result)
    assert approve(client, result).status_code == 409


def test_emergency_stop_while_entering(client, pc, model, display):
    pc.write.side_effect = lambda character: agent.stop()
    model.append(SUM)
    state = start(client).json()
    assert approve(client, state).status_code == 409
    assert typed(pc) == "2"
    pc.hotkey.assert_not_called()


def test_calculate_needs_calculator(client, pc, model):
    model.extend([SUM, SUM])  # Notepad is in front
    assert start(client).json()["status"] == "invalid"


@pytest.mark.parametrize("text", ["2+3*4", "1/0", "abc", "2^8", "5", None, "__import__('os')"])
def test_unsafe_or_ambiguous_sums_are_rejected(text):
    with pytest.raises(ValueError):
        calculator.parse(text)


def test_expected_results():
    assert calculator.parse("25 * 4 =") == ("25*4", Decimal(100))
    assert calculator.matches("0.3333333333333333", calculator.parse("1/3")[1])
    assert calculator.matches("1,000,000", calculator.parse("1000*1000")[1])
    assert not calculator.matches("101", Decimal(100))


def test_every_retry_schema_requires_its_fields():
    for kind, fields in agent.FIELDS.items():
        schema = agent.retry_schema(kind)
        assert set(fields) <= set(schema["required"])
        assert "anyOf" not in json.dumps(schema)
