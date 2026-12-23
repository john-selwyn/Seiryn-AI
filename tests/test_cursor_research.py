"""Fast research and visible pointer behavior with a simulated browser."""
import asyncio
import base64
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend import browser_research, web_browser


def test_bing_redirect_is_decoded_and_filtered():
    url = "https://www.postgresql.org/docs/"
    encoded = base64.urlsafe_b64encode(url.encode()).decode().rstrip("=")
    assert web_browser.bing_result_url("https://www.bing.com/ck/a?u=a1" + encoded) == url
    assert web_browser.bing_result_url("https://www.bing.com/search?q=test") is None
    assert web_browser.bing_result_url("file:///etc/passwd") is None
    assert web_browser.bing_result_url("https://www.bing.com/ck/a?u=a1%%%") is None


def test_ranked_results_skip_selection_model(monkeypatch):
    async def run():
        act = AsyncMock(side_effect=[
            {"url": "https://www.bing.com/search?q=test", "text": "results",
             "results": [{"url": "https://example.org/a"},
                         {"url": "https://example.org/b"},
                         {"url": "https://example.net/c"}]},
            {"url": "https://example.org/a", "text": "first"},
            {"url": "https://example.net/c", "text": "second"},
        ])
        model = MagicMock(return_value="Summary")
        monkeypatch.setattr(web_browser.worker, "act", act)
        monkeypatch.setattr(browser_research.ollama_client, "chat", model)
        result = await browser_research.research("test")
        assert result["summary"] == "Summary"
        assert model.call_count == 1
        assert [call.args for call in act.await_args_list] == [
            ("search", "test"), ("visit", "0"), ("visit", "2")]
        assert result["elapsed_seconds"] >= 0
    asyncio.run(run())


def test_pointer_moves_and_stop_interrupts():
    async def run():
        session = web_browser.BrowserSession()
        session.page = MagicMock()
        session.page.evaluate = AsyncMock(return_value={"x": 300, "y": 200})
        session.page.mouse.move = AsyncMock()
        session.page.viewport_size = {"width": 800, "height": 600}
        await session.point_to_link("https://example.org/", session.generation)
        assert session.page.mouse.move.await_count == 8
        assert session.page.mouse.move.await_args.args == (300, 200)
        session.generation += 1
        with pytest.raises(web_browser.BrowserError, match="stopped"):
            await session.point_to_link("https://example.org/", session.generation - 1)
    asyncio.run(run())
