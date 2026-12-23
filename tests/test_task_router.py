import asyncio
from decimal import Decimal
from unittest.mock import AsyncMock

import pytest

from backend import task_router, task_progress, browser_research
from tests.test_api import client  # noqa: F401
from tests.test_control import HEADERS


@pytest.mark.parametrize("goal,kind", [
    ("What is 25 times 4?", "math"),
    ("Calculate 2.5 + 3", "math"),
    ("Open Paint", "open_app"),
    ("Research PostgreSQL, summarize it, then type the summary into Notepad.", "research_notepad"),
    ("Research PostgreSQL, open Notepad and write a summary.", "research_notepad"),
    ("Research PostgreSQL summarize it", "research"),
    ("Calculate 1/0", "desktop"),
    ("Open Paint and draw a circle", "desktop"),
    ("Calculate 25*4 then type the result into Notepad", "recipe"),
    ("Calculate 2+3*4", "desktop"),
])
def test_classification(goal, kind):
    assert task_router.classify(goal)[0] == kind


def test_math_route_and_progress(client):
    response = client.post("/api/agent/planned/start", headers=HEADERS,
                           json={"goal": "What is 25 times 4?", "run_id": "test-math"})
    assert response.json() == {"status": "tool_done", "message": "25*4 = 100"}
    state = client.post("/api/agent/progress", headers=HEADERS,
                        json={"run_id": "test-math"}).json()
    assert state["status"] == "finished"
    assert "Calculating" in state["events"]
    assert task_router.format_number(Decimal("2.500")) == "2.5"


def test_research_route_uses_research_without_desktop(client, monkeypatch):
    research = AsyncMock(return_value={"summary": "A database", "sources": ["https://example.org"]})
    monkeypatch.setattr(browser_research, "research", research)
    response = client.post("/api/agent/planned/start", headers=HEADERS,
                           json={"goal": "Research PostgreSQL summarize it"})
    assert response.json()["status"] == "tool_done"
    research.assert_awaited_once_with("PostgreSQL")


def test_progress_is_scoped_and_stops_after_failure():
    with pytest.raises(ValueError):
        with task_progress.track("failure"):
            task_progress.report("Reading")
            raise ValueError()
    assert task_progress.get("failure")["status"] == "stopped"
    task_progress.report("Late")
    assert task_progress.get("failure")["stage"] == "Reading"
    assert task_progress.get("missing")["status"] == "unknown"
