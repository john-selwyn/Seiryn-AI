"""Bounded, advisory task plans. Only the agent can validate and run actions."""
import re

MAX_MILESTONES = 4
PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "steps": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["steps"],
}


def prompt(goal):
    return (
        "Break the user's task into 1 to 4 short, ordered milestones. "
        "Only use Notepad, Calculator and Paint, which are the available apps. "
        "Describe visible outcomes, not mouse coordinates or commands. "
        "Keep the user's exact requested content. Do not add unrelated work. "
        "If the request cannot be completed with these apps, return an empty steps array. "
        'Return only JSON like {"steps":["Open Notepad","Enter the requested text"]}.\n'
        f"User task: {goal}"
    )


def validate_steps(data):
    if not isinstance(data, dict) or set(data) != {"steps"}:
        raise ValueError("The planner must return a steps array.")
    steps = data["steps"]
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_MILESTONES:
        raise ValueError("The planner must return one to four milestones.")
    cleaned = []
    for step in steps:
        if (not isinstance(step, str) or not 1 <= len(step.strip()) <= 160
                or not re.fullmatch(r"[ -~]+", step.strip())):
            raise ValueError("A milestone must be a short, single-line description.")
        cleaned.append(step.strip())
    if len(set(s.casefold() for s in cleaned)) != len(cleaned):
        raise ValueError("The planner repeated a milestone.")
    return cleaned
