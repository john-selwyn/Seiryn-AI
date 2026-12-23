"""Recognize a small set of explicit multi-app requests."""
import re

from backend import calculator


def calculation_to_notepad(goal):
    """Return a validated expression, or None for an unrelated request."""
    match = re.fullmatch(
        r"\s*calculate\s+(.+?)\s+(?:and\s+)?then\s+"
        r"type\s+(?:the\s+)?result\s+(?:into|in)\s+notepad\s*\.?\s*",
        goal, re.I,
    )
    if not match:
        return None
    expression, _ = calculator.parse(match[1])
    return expression
