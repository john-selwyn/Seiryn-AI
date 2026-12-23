"""Unified research-to-Notepad uses simulated research and desktop input."""
import asyncio
from unittest.mock import AsyncMock

import pytest

from backend import agent, browser_research, control, unified
from tests.test_api import client  # noqa: F401
from tests.test_control import HEADERS, pc, typed  # noqa: F401
from tests.test_notepad_workflow import desktop  # noqa: F401


def test_note_contains_real_source_and_fits_limit():
    text = unified.note_text("A useful summary. " * 100, [
        "https://www.postgresql.org/docs/current/"])
    assert len(text) <= control.MAX_TEXT
    assert text.endswith("Source: https://www.postgresql.org/docs/current/")
    control.check_text(text)


@pytest.mark.parametrize("summary,sources", [
    ("", ["https://example.com/"]), ("text", []), ("text", ["file:///secret"]),
])
def test_invalid_note_never_types(summary, sources):
    with pytest.raises(control.ControlError):
        unified.note_text(summary, sources)


def test_research_then_verified_notepad(client, desktop, monkeypatch):
    monkeypatch.setattr(browser_research, "research", AsyncMock(return_value={
        "summary": "PostgreSQL is a relational database.",
        "sources": ["https://www.bing.com/search?q=postgres",
                    "https://www.postgresql.org/about/"],
    }))
    response = client.post("/api/browser/research-notepad", headers=HEADERS,
                           json={"query": "PostgreSQL"})
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "done" and "Verified" in result["message"]
    assert typed(desktop) == result["note"]
    assert "Source: https://www.postgresql.org/about/" in result["note"]
    desktop.click.assert_not_called()


def test_no_source_never_opens_notepad(client, desktop, monkeypatch):
    monkeypatch.setattr(browser_research, "research", AsyncMock(return_value={
        "summary": "A summary", "sources": ["https://www.bing.com/search?q=test"],
    }))
    response = client.post("/api/browser/research-notepad", headers=HEADERS,
                           json={"query": "test"})
    assert response.status_code == 409
    desktop.popen.assert_not_called()
    assert typed(desktop) == ""


def test_existing_note_stops_before_typing(client, desktop, monkeypatch):
    monkeypatch.setattr(control, "read_editor_text", lambda handle: "Existing note")
    monkeypatch.setattr(browser_research, "research", AsyncMock(return_value={
        "summary": "A summary", "sources": ["https://example.com/search", "https://example.com/article"],
    }))
    response = client.post("/api/browser/research-notepad", headers=HEADERS,
                           json={"query": "test"})
    assert response.status_code == 409
    assert typed(desktop) == ""


def test_stop_during_research_never_opens_desktop(desktop, monkeypatch):
    async def run():
        started = asyncio.Event()
        async def slow(query):
            started.set()
            await asyncio.sleep(60)
        monkeypatch.setattr(browser_research, "research", slow)
        task = asyncio.create_task(unified.run("test", lambda *args: None))
        await started.wait()
        agent.stop()
        unified.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    asyncio.run(run())
    desktop.popen.assert_not_called()
    assert typed(desktop) == ""


def test_cannot_restart_while_input_is_stopping(monkeypatch):
    monkeypatch.setattr(control, "_running", True)
    with pytest.raises(control.ControlError):
        control.prepare_task()
    assert control.stop_event.is_set()


def test_main_planner_routes_research_to_notepad(client, desktop, monkeypatch):
    goal = "Search for PostgreSQL documentation, summarize it, then type the summary into Notepad."
    assert unified.parse_task(goal) == "PostgreSQL documentation"
    research = AsyncMock(return_value={
        "summary": "PostgreSQL is a database.",
        "sources": ["https://www.bing.com/search?q=postgres", "https://www.postgresql.org/"],
    })
    monkeypatch.setattr(browser_research, "research", research)
    response = client.post("/api/agent/planned/start", headers=HEADERS, json={"goal": goal})
    assert response.status_code == 200
    assert response.json()["status"] == "unified_done"
    assert response.json()["result_status"] == "done"
    research.assert_awaited_once_with("PostgreSQL documentation")
    assert typed(desktop) == response.json()["note"]


def test_unrelated_tasks_keep_existing_planner():
    assert unified.parse_task("Open Notepad and type Hello") is None
