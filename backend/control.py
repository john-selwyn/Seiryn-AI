"""Plans and runs PC actions. Nothing runs until the user approves each step."""
import ctypes
import re
import subprocess
import threading
import uuid

COUNTDOWN_SECONDS = 3  # time to click the window you want to control
MAX_TEXT = 500
# Only these keys can be pressed. The Windows key is deliberately left out.
ALLOWED_KEYS = {
    "enter", "tab", "esc", "backspace",
    "ctrl+a", "ctrl+c", "ctrl+v", "ctrl+x", "ctrl+z", "ctrl+s",
}
HELP = (
    "I understand: open notepad | type <text> | press ctrl+s | "
    "move mouse to 500, 300 | click at 500, 300 | right click at 500, 300 | "
    "double click at 500, 300 | scroll down 3. Join steps with 'and' or 'then'."
)

stop_event = threading.Event()
_lock = threading.Lock()
_plan = None  # the one plan waiting for approval
_running = False


class ControlError(Exception):
    pass


class Stopped(ControlError):
    pass


def parse(request):
    """Turn a request into a list of actions using fixed rules (no AI guessing)."""
    rest = request.strip()
    actions = []
    while rest:
        # "type" takes everything after it, so the text may contain "and".
        typed = re.fullmatch(r"type\s+(.+)", rest, re.I | re.S)
        if typed:
            text = typed[1]
            if len(text) > 1 and text[0] == text[-1] and text[0] in "\"'":
                text = text[1:-1]
            else:
                text = text.removesuffix(".")
            check_text(text)
            actions.append({"kind": "type", "text": text,
                            "label": f'Type "{text}"'})
            break
        parts = re.split(r"\s+(?:and then|and|then)\s+", rest, maxsplit=1, flags=re.I)
        actions.append(_parse_one(parts[0].strip().rstrip(".")))
        rest = parts[1] if len(parts) > 1 else ""

    if not actions:
        raise ControlError(HELP)
    # Typing right after opening Notepad must only ever go into Notepad.
    target = None
    for action in actions:
        if action["kind"] == "open_notepad":
            target = "Notepad"
        elif action["kind"] in ("click", "move"):
            target = None
        elif action["kind"] in ("type", "press") and target:
            action["window"] = target
            action["label"] += f" (only into {target})"
    return actions


def _parse_one(command):
    command = command.lower()
    if command == "open notepad":
        return {"kind": "open_notepad", "label": "Open Notepad"}

    match = re.fullmatch(r"press\s+(\S+)", command)
    if match and match[1] in ALLOWED_KEYS:
        return {"kind": "press", "keys": match[1], "label": f"Press {match[1]}"}

    match = re.fullmatch(
        r"(move(?: mouse)?(?: to)?|(?:right |double )?click(?: at)?)\s+(\d+)\s*,?\s+?(\d+)"
        r"|(move(?: mouse)?(?: to)?|(?:right |double )?click(?: at)?)\s+(\d+)\s*,\s*(\d+)",
        command,
    )
    if match:
        verb, x, y = [g for g in match.groups() if g is not None]
        x, y = int(x), int(y)
        if verb.startswith("move"):
            return {"kind": "move", "x": x, "y": y, "label": f"Move mouse to {x}, {y}"}
        button = "right" if verb.startswith("right") else "left"
        clicks = 2 if verb.startswith("double") else 1
        name = "Double click" if clicks == 2 else f"{button.title()} click"
        return {"kind": "click", "x": x, "y": y, "button": button,
                "clicks": clicks, "label": f"{name} at {x}, {y}"}

    match = re.fullmatch(r"scroll\s+(up|down)(?:\s+(\d+))?", command)
    if match:
        amount = int(match[2] or 3)
        if 1 <= amount <= 20:
            return {"kind": "scroll", "direction": match[1], "amount": amount,
                    "label": f"Scroll {match[1]} {amount} (where the mouse is)"}

    raise ControlError(f"I can't do '{command}'. {HELP}")


def check_text(text):
    # Line breaks would press Enter without a separate approval.
    if (not isinstance(text, str) or not text or len(text) > MAX_TEXT
            or not all(" " <= c <= "~" for c in text)):
        raise ControlError(
            f"Text must be 1-{MAX_TEXT} plain English characters on one line."
        )


def create_plan(request):
    return load_plan(parse(request))


def load_plan(actions):
    """Store already validated actions until they are approved."""
    global _plan
    with _lock:
        if _running:
            raise ControlError("An action is still running.")
        _plan = {"id": uuid.uuid4().hex, "actions": actions, "next": 0}
        return dict(_plan)


def stop():
    """Cancel the plan and interrupt the running action."""
    global _plan
    with _lock:
        stop_event.set()
        _plan = None


def run_step(plan_id, step, log):
    """Run one approved step. `log(label, status)` records the result."""
    global _plan, _running
    with _lock:
        if _running:
            raise ControlError("An action is already running.")
        if not _plan or _plan["id"] != plan_id or _plan["next"] != step:
            raise ControlError("That plan is no longer active. Plan the action again.")
        action = _plan["actions"][step]
        _running = True
        stop_event.clear()

    status = "failed"
    try:
        _execute(action)
        status = "executed"
    except Stopped:
        status = "stopped"
        raise
    except ControlError:
        raise
    except Exception as error:
        if type(error).__name__ == "FailSafeException":
            status = "stopped"
            raise Stopped("Fail-safe: the mouse was in a screen corner.") from error
        raise ControlError(f"The action failed: {error}") from error
    finally:
        log(action["label"], status)
        with _lock:
            _running = False
            if _plan and _plan["id"] == plan_id:
                if status == "executed":
                    _plan["next"] += 1
                else:
                    _plan = None  # never continue after a problem


def _gui():
    import pyautogui  # imported late: it needs a real desktop

    pyautogui.FAILSAFE = True  # slam the mouse into a corner to abort
    return pyautogui


def active_window():
    """Title of the window that would receive typing (Windows only)."""
    user32 = ctypes.windll.user32
    title = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(user32.GetForegroundWindow(), title, 256)
    return title.value


def _check_stop():
    if stop_event.is_set():
        raise Stopped("Stopped.")


def _check_window(expected):
    title = active_window()
    if not title or "Seiryn" in title or (expected and expected not in title):
        wanted = expected or "the window you want to type in"
        raise ControlError(f"Wrong window, so nothing more was done. Click {wanted} during the countdown.")


def _execute(action):
    kind = action["kind"]
    if kind == "wait":
        if stop_event.wait(action["seconds"]):
            raise Stopped("Stopped.")
        return
    if kind != "open_notepad" and stop_event.wait(COUNTDOWN_SECONDS):
        raise Stopped("Stopped.")
    _check_stop()

    if kind == "open_notepad":
        subprocess.Popen(["notepad.exe"])
        return

    gui = _gui()
    if kind in ("click", "scroll") and action.get("window"):
        _check_window(action["window"])
    if kind in ("move", "click"):
        width, height = gui.size()
        x, y = action["x"], action["y"]
        # The edges are excluded so a planned move never hits a fail-safe corner.
        if not (0 < x < width - 1 and 0 < y < height - 1):
            raise ControlError(f"Point must be inside the {width}x{height} screen.")
        if kind == "move":
            gui.moveTo(x, y, duration=0.3)
        else:
            gui.click(x=x, y=y, clicks=action["clicks"], button=action["button"])
    elif kind == "scroll":
        sign = 1 if action["direction"] == "up" else -1
        for _ in range(action["amount"]):
            _check_stop()
            gui.scroll(sign * 120)  # one wheel notch on Windows
    elif kind == "type":
        for character in action["text"]:
            _check_stop()
            _check_window(action.get("window"))
            gui.write(character)
    elif kind == "press":
        _check_window(action.get("window"))
        gui.hotkey(*action["keys"].split("+"))
