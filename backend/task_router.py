"""Route explicit, bounded tasks to tools before asking the visual planner."""
import re
from decimal import Decimal

from backend import calculator, unified, workflows


def classify(goal):
    query = unified.parse_task(goal)
    if query:
        return "research_notepad", query
    match = re.fullmatch(r"\s*(?:research|search for)\s+(.+?)\s*,?\s+summarize(?:\s+it|\s+the results)?\s*\.?\s*", goal, re.I)
    if match and not re.search(r"\b(?:then|notepad|and type|and write)\b", match[1], re.I):
        return "research", match[1].strip().rstrip(",")
    match = re.fullmatch(r"\s*(?:what is|calculate)\s+(.+?)\s*[?=.]?\s*", goal, re.I)
    if match:
        expression = match[1].lower()
        for words, symbol in (("times", "*"), ("multiplied by", "*"),
                              ("divided by", "/"), ("plus", "+"), ("minus", "-")):
            expression = re.sub(r"\b" + words + r"\b", symbol, expression)
        try:
            expression, result = calculator.parse(expression)
            return "math", (expression, result)
        except ValueError:
            pass
    match = re.fullmatch(r"\s*(?:open|launch|start)\s+(notepad|calculator|paint)\s*\.?\s*", goal, re.I)
    if match:
        return "open_app", match[1].lower()
    try:
        expression = workflows.calculation_to_notepad(goal)
        if expression:
            return "recipe", goal
    except ValueError:
        pass
    return "desktop", goal


def format_number(value: Decimal):
    return format(value, "f").rstrip("0").rstrip(".") if value % 1 else str(int(value))
