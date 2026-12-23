"""Calls your REAL Ollama with a drawn test image. Never touches mouse or keyboard.

PowerShell:
    $env:SEIRYN_OLLAMA_TEST = "1"
    .venv\\Scripts\\python.exe -m pytest tests/test_ollama_integration.py -v -rxX
"""
import base64
import io
import json
import os

import pytest
from PIL import Image, ImageDraw

from backend import agent, ollama_client

pytestmark = pytest.mark.skipif(
    os.environ.get("SEIRYN_OLLAMA_TEST") != "1",
    reason="set SEIRYN_OLLAMA_TEST=1 to call the real Ollama",
)

# The earlier nested schema, kept only to show whether unions break your runner.
UNION = {"anyOf": [
    {"type": "object", "additionalProperties": False,
     "properties": {"action": {"type": "string", "enum": [kind]},
                    "reason": {"type": "string"}},
     "required": ["action", "reason"]}
    for kind in ("wait", "done")
]}


def ask(schema):
    image = Image.new("RGB", (448, 252), "white")
    ImageDraw.Draw(image).text((20, 20), "Empty desktop", fill="black")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return ollama_client.chat([{
        "role": "user",
        "content": 'Reply with one JSON object only: {"action": "open_app", "app": "notepad", "reason": "..."}',
        "images": [base64.b64encode(buffer.getvalue()).decode("ascii")],
    }], schema=schema)


def check(answer):
    assert "action" in agent._parse(answer)


def test_without_schema():
    """The fallback the app relies on."""
    check(ask(None))


def test_flat_schema():
    """What the app sends first."""
    check(ask(agent.SCHEMA))


def test_retry_schema_requires_text():
    """The schema used after a type action arrives without text."""
    assert "text" in agent._parse(ask(agent.retry_schema("type")))


@pytest.mark.xfail(reason="diagnostic only: the old union schema", strict=False)
def test_union_schema():
    check(ask(UNION))
