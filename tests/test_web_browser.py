"""Browser policy and confirmation tests without launching Chromium."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend import web_browser as web
from tests.test_api import client  # noqa: F401
from tests.test_control import HEADERS


@pytest.mark.parametrize("url", [
    "file:///etc/passwd", "http://localhost", "http://127.0.0.1",
    "http://169.254.169.254", "http://user:pass@example.com",
    "https://example.com:8443", "javascript:alert(1)",
])
def test_private_and_unsupported_urls_blocked(url):
    with pytest.raises(web.BrowserError):
        asyncio.run(web.public_url(url))


def fake_session(monkeypatch):
    session = web.BrowserSession()
    page = MagicMock()
    page.url = "https://example.com/form"
    page.goto = AsyncMock()
    page.bring_to_front = AsyncMock()
    button = MagicMock()
    button.evaluate = AsyncMock(return_value=True)
    button.click = AsyncMock()
    page.get_by_role.return_value = button
    field = MagicMock()
    field.evaluate = AsyncMock(return_value=False)
    field.fill = AsyncMock()
    page.get_by_label.return_value = field
    session.page = page
    session.context = SimpleNamespace(pages=[page])
    session._ensure = AsyncMock()
    session.snapshot = AsyncMock(return_value={"url": page.url, "text": "", "tabs": [], "links": []})
    monkeypatch.setattr(web, "public_url", AsyncMock(side_effect=lambda url: url))
    return session, page, button, field


def test_submit_requires_single_use_confirmation(monkeypatch):
    async def run():
        session, page, button, _ = fake_session(monkeypatch)
        with pytest.raises(web.BrowserError):
            await session.act("submit", token="wrong")
        preview = await session.act("prepare", label="Submit")
        button.click.assert_not_awaited()
        await session.act("submit", token=preview["confirmation"])
        button.click.assert_awaited_once()
        with pytest.raises(web.BrowserError):
            await session.act("submit", token=preview["confirmation"])
    asyncio.run(run())


def test_navigation_invalidates_confirmation(monkeypatch):
    async def run():
        session, page, button, _ = fake_session(monkeypatch)
        preview = await session.act("prepare", label="Submit")
        await session.act("navigate", value="https://example.com/other")
        with pytest.raises(web.BrowserError):
            await session.act("submit", token=preview["confirmation"])
        button.click.assert_not_awaited()
    asyncio.run(run())


def test_fill_blocks_password_and_file(monkeypatch):
    async def run():
        session, page, button, field = fake_session(monkeypatch)
        field.evaluate.return_value = True
        with pytest.raises(web.BrowserError):
            await session.act("fill", value="secret", label="Password")
        field.fill.assert_not_awaited()
    asyncio.run(run())


def test_search_and_follow(monkeypatch):
    async def run():
        session, page, _, _ = fake_session(monkeypatch)
        await session.act("search", value="hello world")
        page.goto.assert_awaited_with("https://www.bing.com/search?q=hello+world",
                                      wait_until="domcontentloaded", timeout=web.TIMEOUT)
        session.links = [{"name": "Example", "url": "https://example.com/"}]
        await session.act("follow", value="0")
        page.goto.assert_awaited_with("https://example.com/",
                                      wait_until="domcontentloaded", timeout=web.TIMEOUT)
    asyncio.run(run())


def test_route_blocks_unconfirmed_post_and_navigation():
    async def run():
        session = web.BrowserSession()
        route = MagicMock()
        route.abort = AsyncMock()
        route.continue_ = AsyncMock()
        route.request = SimpleNamespace(url="https://8.8.8.8/", method="POST",
                                        is_navigation_request=lambda: False)
        await session._route(route)
        route.abort.assert_awaited_once()
        route.abort.reset_mock()
        route.request = SimpleNamespace(url="https://8.8.8.8/", method="GET",
                                        is_navigation_request=lambda: True)
        await session._route(route)
        route.abort.assert_awaited_once()
        route.continue_.assert_not_awaited()
    asyncio.run(run())


def test_browser_api_requires_app_header(client):
    assert client.post("/api/browser/action", json={"action": "read"}).status_code == 403
    assert client.post("/api/browser/action", headers=HEADERS,
                       json={"action": "close"}).status_code == 200


def test_research_only_selects_valid_links():
    from backend import browser_research
    assert browser_research.selected_links('{"links":[0,0,-1,4,1,true]}', [{}, {}]) == [0, 1]
    assert browser_research.selected_links("invalid", [{}]) == []


def test_research_reads_only_listed_links(monkeypatch):
    from backend import browser_research
    async def run():
        act = AsyncMock(side_effect=[
            {"url": "https://example.com/search", "text": "results",
             "links": [{"name": "Article", "url": "https://example.com/article"}]},
            {"url": "https://example.com/article", "text": "facts"},
        ])
        monkeypatch.setattr(web.worker, "act", act)
        monkeypatch.setattr(browser_research.ollama_client, "chat",
                            MagicMock(side_effect=['{"links":[0,99]}', "Summary"]))
        result = await browser_research.research("topic")
        assert result["summary"] == "Summary"
        assert len(result["sources"]) == 2
        assert act.await_count == 2
    asyncio.run(run())
