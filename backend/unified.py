"""Research a topic and place a verified, sourced short note in Notepad."""
import asyncio
import re
import unicodedata
from urllib.parse import urlsplit

from backend import agent, browser_research, control, web_browser, task_progress

_task = None
_session = None


def parse_task(goal):
    """Recognize a research-to-Notepad request in the main task box."""
    match = re.fullmatch(
        r"\s*(?:search|research)\s+(?:for\s+)?(.+?)\s*,?\s+"
        r"(?:and\s+)?summarize\s+(?:it|the results|the information)\s*,?\s+"
        r"(?:and\s+)?then\s+(?:type|write)\s+(?:the|its)\s+summary\s+"
        r"(?:into|in|to)\s+notepad\s*\.?\s*", goal, re.I,
    )
    if not match:
        match = re.fullmatch(
            r"\s*(?:research|search for)\s+(.+?)\s*,?\s+(?:then\s+)?"
            r"(?:open|launch)\s+notepad\s+and\s+(?:write|type)\s+"
            r"(?:a|the)\s+summary(?:\s+(?:of it|into it))?\s*\.?\s*", goal, re.I)
    return match[1].strip().rstrip(",") if match else None


def note_text(summary, sources):
    """Fit a plain-text note and at least one real source URL into Notepad's limit."""
    source = None
    for url in sources:
        if not isinstance(url, str) or not url.isascii() or len(url) > 300:
            continue
        try:
            if web_browser.is_bing_search(url):
                continue
            parts = urlsplit(url)
            if parts.scheme in ("http", "https") and parts.hostname and not parts.username:
                source = url
                break
        except ValueError:
            continue
    if not source:
        raise control.ControlError("No usable source URL was found. Nothing was typed.")
    if not isinstance(summary, str):
        raise control.ControlError("The research summary was empty. Nothing was typed.")
    text = unicodedata.normalize("NFKD", summary).encode("ascii", "ignore").decode()
    text = re.sub(r"https?://\S+", "", text)
    text = " ".join(re.sub(r"[^ -~]", " ", text).split())
    if not text:
        raise control.ControlError("The research summary was empty. Nothing was typed.")
    suffix = " Source: " + source
    available = control.MAX_TEXT - len(suffix)
    if len(text) > available:
        text = text[:available - 3].rsplit(" ", 1)[0].rstrip(" ,.;:") + "..."
    result = text + suffix
    control.check_text(result)
    return result


async def run(query, log):
    global _task, _session
    if _task or browser_research.running():
        raise control.ControlError("A browser research task is already running.")
    current = asyncio.current_task()
    session = agent.reserve_unified(query)
    _task, _session = current, session
    try:
        research = await browser_research.research(query)
        agent.check_reserved(session)
        # The first source is the search results page. Require a visited result.
        text = note_text(research["summary"], research["sources"][1:])
        task_progress.report("Opening Notepad and verifying the note")
        result = await asyncio.to_thread(agent.deliver_unified_note, session, text, log)
        return {"status": result["status"], "message": result["message"],
                "note": text, "sources": research["sources"]}
    finally:
        agent.release_unified(session)
        if _task is current:
            _task = _session = None


def cancel():
    if _task:
        if _session:
            agent.cancel_unified(_session)
        _task.cancel()
