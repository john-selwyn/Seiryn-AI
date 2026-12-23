"""An isolated, temporary Playwright browser. All methods run on the API event loop."""
import asyncio
import base64
import ipaddress
import secrets
import socket
import time
from urllib.parse import parse_qs, quote_plus, urlsplit

TIMEOUT = 12000
MAX_TEXT = 12000


class BrowserError(Exception):
    pass


def _url_parts(url):
    try:
        parts = urlsplit(url)
        if (parts.scheme not in ("http", "https") or not parts.hostname
                or parts.username is not None or parts.password is not None
                or parts.port not in (None, 80, 443)):
            raise ValueError()
        return parts
    except ValueError:
        raise BrowserError("Use a public HTTP or HTTPS URL without credentials.") from None


async def public_url(url):
    """Reject local/private destinations, including DNS names resolving to them."""
    parts = _url_parts(url)
    host = parts.hostname
    if host.lower().rstrip(".") in ("localhost", "localhost.localdomain") or "%" in host:
        raise BrowserError("Local addresses are blocked in the browser session.")
    try:
        records = await asyncio.wait_for(
            asyncio.get_running_loop().getaddrinfo(host, parts.port or
                (443 if parts.scheme == "https" else 80), type=socket.SOCK_STREAM), 4)
        addresses = [ipaddress.ip_address(record[4][0]) for record in records]
    except (OSError, ValueError, asyncio.TimeoutError):
        raise BrowserError("Could not resolve the website address.") from None
    if not addresses or any(not addr.is_global or addr.is_multicast for addr in addresses):
        raise BrowserError("Local and private addresses are blocked.")
    return url


CURSOR_SCRIPT = """
(() => {
  if (window.top !== window) return;
  let dot;
  function create() {
    if (dot || !document.documentElement) return;
    dot = document.createElement('div');
    dot.setAttribute('aria-hidden', 'true');
    dot.style.cssText = 'position:fixed;left:50%;top:50%;width:20px;height:20px;' +
      'border:3px solid #fff;border-radius:50%;background:#247aff99;' +
      'box-shadow:0 0 0 2px #1457c9,0 2px 8px #0008;box-sizing:border-box;' +
      'transform:translate(-50%,-50%);pointer-events:none;z-index:2147483647;';
    document.documentElement.appendChild(dot);
  }
  document.addEventListener('DOMContentLoaded', create, {once:true});
  document.addEventListener('pointermove', e => {
    create();
    if (dot) { dot.style.left = e.clientX + 'px'; dot.style.top = e.clientY + 'px'; }
  }, true);
})();
"""


def bing_result_url(href):
    """Extract public-looking organic result URLs; public_url checks DNS before navigation."""
    try:
        parts = urlsplit(href)
        host = (parts.hostname or "").lower()
        if host == "bing.com" or host.endswith(".bing.com"):
            encoded = parse_qs(parts.query).get("u", [""])[0]
            if not encoded.startswith("a1"):
                return None
            encoded = encoded[2:]
            href = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode()
        parts = _url_parts(href)
        host = parts.hostname.lower()
        if host == "bing.com" or host.endswith(".bing.com"):
            return None
        return href
    except (BrowserError, ValueError, UnicodeError):
        return None


def is_bing_search(url):
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return (host == "bing.com" or host.endswith(".bing.com")) and parts.path == "/search"


class BrowserSession:
    def __init__(self):
        self.driver = self.browser = self.context = self.page = None
        self.lock = asyncio.Lock()
        self.generation = 0
        self.pending = None
        self.submission = None
        self.navigation = False
        self.links = []
        self.results = []

    async def _route(self, route):
        try:
            await public_url(route.request.url)
        except BrowserError:
            await route.abort()
            return
        if route.request.is_navigation_request() and not self.navigation:
            await route.abort()
            return
        # Filling a page must not send POST/PUT requests without confirmation.
        if route.request.method not in ("GET", "HEAD", "OPTIONS"):
            allowed = getattr(self, "submission", None)
            if not allowed or time.monotonic() > allowed[1] or not route.request.url.startswith(allowed[0]):
                await route.abort()
                return
        await route.continue_()

    async def _ensure(self, generation):
        if self.context:
            return
        try:
            from playwright.async_api import async_playwright
            driver = await async_playwright().start()
            try:
                browser = await driver.chromium.launch(headless=False, timeout=20000)
                try:
                    context = await browser.new_context(
                        accept_downloads=False, service_workers="block")
                    await context.add_init_script(CURSOR_SCRIPT)
                    await context.route("**/*", self._route)
                    page = await context.new_page()
                except BaseException:
                    await browser.close()
                    raise
            except BaseException:
                await driver.stop()
                raise
        except ImportError:
            raise BrowserError("Install Playwright and Chromium first. See README.") from None
        except Exception as error:
            raise BrowserError("Could not start Chromium. Run: python -m playwright install chromium") from error
        if generation != self.generation:
            await context.close()
            await browser.close()
            await driver.stop()
            raise BrowserError("Browser stopped.")
        self.driver, self.browser, self.context, self.page = driver, browser, context, page

    async def stop(self):
        self.generation += 1
        self.pending = None
        self.submission = None
        self.navigation = False
        self.links = []
        self.results = []
        context, browser, driver = self.context, self.browser, self.driver
        self.context = self.browser = self.driver = self.page = None
        for obj, method in ((context, "close"), (browser, "close"), (driver, "stop")):
            if obj:
                try:
                    await getattr(obj, method)()
                except Exception:
                    pass

    async def point_to_link(self, href, generation):
        """Move the browser pointer visibly before following a listed link."""
        try:
            point = await self.page.evaluate("""href => {
              const link = Array.from(document.querySelectorAll('a[href]'))
                .find(a => a.href === href);
              if (!link) return null;
              link.scrollIntoView({block:'center', behavior:'instant'});
              const r = link.getBoundingClientRect();
              const x = r.left + r.width / 2, y = r.top + r.height / 2;
              return r.width && r.height && x >= 0 && y >= 0 &&
                x < innerWidth && y < innerHeight ? {x,y} : null;
            }""", href)
            if not point:
                return
            viewport = self.page.viewport_size or {"width": 800, "height": 600}
            x, y = viewport["width"] / 2, viewport["height"] / 2
            for step in range(1, 9):
                if generation != self.generation:
                    raise BrowserError("Browser stopped.")
                await self.page.mouse.move(x + (point["x"] - x) * step / 8,
                                           y + (point["y"] - y) * step / 8)
                await asyncio.sleep(0.015)
        except BrowserError:
            raise
        except Exception:
            # Cursor decoration must never prevent read-only navigation.
            return

    async def snapshot(self):
        page = self.page
        text = await page.locator("body").inner_text(timeout=TIMEOUT)
        links = await page.locator("a[href]").evaluate_all(
            """els => els.filter(e => e.innerText.trim() && e.getClientRects().length)
                .slice(0, 30).map(e => ({name: e.innerText.trim().slice(0, 100), url: e.href}))""")
        self.links = links
        self.results = []
        if is_bing_search(page.url):
            organic = await page.locator("li.b_algo h2 a[href]").evaluate_all(
                """els => els.slice(0, 12).map(a => ({name: a.innerText.trim().slice(0, 150), href: a.href}))""")
            seen = set()
            for item in organic:
                url = bing_result_url(item["href"])
                if url and url not in seen:
                    seen.add(url)
                    self.results.append({"name": item["name"], "url": url, "href": item["href"]})
        return {"url": page.url, "title": await page.title(), "text": text[:MAX_TEXT],
                "links": links, "results": self.results, "tabs": [{"index": i, "url": p.url}
                         for i, p in enumerate(self.context.pages)]}

    async def act(self, action, value="", label="", token=""):
        generation = self.generation
        async with self.lock:
            if generation != self.generation:
                raise BrowserError("Browser stopped.")
            if action == "close":
                await self.stop()
                return {"closed": True}
            if action not in ("navigate", "search", "follow", "visit", "read", "new", "tab", "fill", "prepare", "submit"):
                raise BrowserError("Unsupported browser action.")
            await self._ensure(generation)
            try:
                if action != "submit":
                    self.pending = None
                if action in ("navigate", "search", "follow", "visit"):
                    href = None
                    if action == "visit":
                        try:
                            index = int(value)
                            if index < 0:
                                raise ValueError()
                            item = self.results[index]
                            value, href = item["url"], item["href"]
                        except (ValueError, IndexError):
                            raise BrowserError("Choose a listed search result.") from None
                    if action == "follow":
                        try:
                            index = int(value)
                            if index < 0:
                                raise ValueError()
                            value = self.links[index]["url"]
                            href = value
                        except (ValueError, IndexError):
                            raise BrowserError("Choose a listed link number.") from None
                    if not value.strip():
                        raise BrowserError("Enter a URL or search phrase.")
                    url = (value.strip() if action != "search" else
                           "https://www.bing.com/search?q=" + quote_plus(value.strip()))
                    await public_url(url)
                    if href:
                        await self.point_to_link(href, generation)
                    if generation != self.generation:
                        raise BrowserError("Browser stopped.")
                    self.navigation = True
                    try:
                        await self.page.goto(url, wait_until="domcontentloaded", timeout=TIMEOUT)
                    finally:
                        self.navigation = False
                    await public_url(self.page.url)
                elif action == "new":
                    self.page = await self.context.new_page()
                    await self.page.bring_to_front()
                elif action == "tab":
                    try:
                        index = int(value)
                        if index < 0:
                            raise ValueError()
                        self.page = self.context.pages[index]
                    except (ValueError, IndexError):
                        raise BrowserError("Choose an existing tab number.") from None
                    await self.page.bring_to_front()
                elif action == "fill":
                    if not label.strip():
                        raise BrowserError("Enter the field label.")
                    field = self.page.get_by_label(label, exact=True)
                    # Refuse password and file inputs. Some sites may auto-submit on input.
                    if await field.evaluate("(el) => ['password','file'].includes(el.type)", timeout=TIMEOUT):
                        raise BrowserError("Password and file fields are blocked.")
                    await field.fill(value, timeout=TIMEOUT)
                elif action == "prepare":
                    if not label.strip():
                        raise BrowserError("Enter the submit button's accessible name.")
                    button = self.page.get_by_role("button", name=label, exact=True)
                    if not await button.evaluate("(el) => el.type === 'submit' && !!el.form", timeout=TIMEOUT):
                        raise BrowserError("Only form submit buttons can be confirmed.")
                    self.pending = {"token": secrets.token_urlsafe(24), "url": self.page.url,
                                    "page": self.page, "label": label,
                                    "expires": time.monotonic() + 60}
                    return {"confirmation": self.pending["token"], "url": self.page.url,
                            "button": label}
                elif action == "submit":
                    pending, self.pending = self.pending, None
                    if (not pending or not secrets.compare_digest(token, pending["token"])
                            or time.monotonic() > pending["expires"]
                            or pending["page"] is not self.page or pending["url"] != self.page.url):
                        raise BrowserError("Submission confirmation expired. Prepare it again.")
                    button = self.page.get_by_role("button", name=pending["label"], exact=True)
                    if not await button.evaluate("(el) => el.type === 'submit' && !!el.form", timeout=TIMEOUT):
                        raise BrowserError("The submit button changed.")
                    parts = urlsplit(self.page.url)
                    origin = f"{parts.scheme}://{parts.netloc}/"
                    self.submission = (origin, time.monotonic() + 15)
                    self.navigation = True
                    try:
                        await button.click(timeout=TIMEOUT)
                    finally:
                        self.submission = None
                        self.navigation = False
                result = await self.snapshot()
                if generation != self.generation:
                    raise BrowserError("Browser stopped.")
                return result
            except BrowserError:
                raise
            except Exception as error:
                raise BrowserError("Browser action failed. Check the page and try again.") from error


session = BrowserSession()


class BrowserWorker:
    """Run Playwright on its own event loop, including on Windows with reload."""
    def __init__(self):
        import threading
        self._mutex = threading.Lock()
        self._loop = self._thread = None

    def _start(self):
        import sys
        import threading
        with self._mutex:
            if self._loop:
                return self._loop
            ready = threading.Event()

            def run():
                loop = (asyncio.ProactorEventLoop() if sys.platform == "win32"
                        else asyncio.new_event_loop())
                asyncio.set_event_loop(loop)
                self._loop = loop
                ready.set()
                loop.run_forever()
                loop.close()

            self._thread = threading.Thread(target=run, daemon=True, name="seiryn-browser")
            self._thread.start()
            ready.wait()
            return self._loop

    async def act(self, action, value="", label="", token=""):
        loop = self._start()
        future = asyncio.run_coroutine_threadsafe(
            session.act(action, value, label, token), loop)
        return await asyncio.wrap_future(future)

    async def stop(self):
        if self._loop:
            future = asyncio.run_coroutine_threadsafe(session.stop(), self._loop)
            await asyncio.wrap_future(future)

    async def shutdown(self):
        await self.stop()
        if self._loop:
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._loop = self._thread = None


worker = BrowserWorker()
