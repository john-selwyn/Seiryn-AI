"""Plans and runs PC actions. Nothing runs until the user approves each step."""
import logging
import re
import subprocess
import threading
import time
import uuid

from backend import apps, calculator, windows

COUNTDOWN_SECONDS = 3  # time to place the mouse for manual mouse actions
HANDOFF_SECONDS = 10  # longest wait for the target window to come forward
FOCUS_SETTLE_SECONDS = 0.5
NOTEPAD = "notepad.exe"
STABLE_SECONDS = 1.0  # Notepad must stay unchanged in front this long
ACTIVATION_TRIES = 3
logger = logging.getLogger("uvicorn.error")  # shows in the server terminal
MAX_TEXT = 500
# Only these keys can be pressed. The Windows key is deliberately left out.
ALLOWED_KEYS = {
    "enter", "tab", "esc", "backspace",
    "ctrl+a", "ctrl+c", "ctrl+v", "ctrl+x", "ctrl+z", "ctrl+s",
}
HELP = (
    "I understand: open notepad (or calculator, paint) | type <text> | press ctrl+s | "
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


class PreInputError(ControlError):
    """A target check failed before any mouse or keyboard input was sent."""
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
        if action["kind"] == "open_app":
            target = apps.APPS[action["app"]][1]
        elif action["kind"] in ("click", "move"):
            target = None
        elif action["kind"] in ("type", "press") and target:
            action["window"] = target
            action["label"] += f" (only into {app_title(target)})"
    return actions


def _parse_one(command):
    command = command.lower()
    match = re.fullmatch(r"open\s+(\S+)", command)
    if match and match[1] in apps.APPS:
        return open_app_action(match[1])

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


def app_title(process):
    return process.removesuffix(".exe").removesuffix("app").title()


def open_app_action(name):
    if not isinstance(name, str) or name not in apps.APPS:
        raise ControlError(f"Only these apps can be opened: {', '.join(apps.APPS)}.")
    return {"kind": "open_app", "app": name, "label": f"Open {name.title()}"}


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


def prepare_task():
    """Cancel old plans without clearing a stop while input is still running."""
    global _plan
    with _lock:
        _plan = None
        if _running:
            stop_event.set()
            raise ControlError("The previous action is still stopping. Try again shortly.")
        stop_event.clear()


def stop():
    """Cancel the plan and interrupt the running action."""
    global _plan
    with _lock:
        stop_event.set()
        _plan = None


def run_step(plan_id, step, log, reset_stop=True):
    """Run one approved step. `log(label, status)` records the result."""
    global _plan, _running
    with _lock:
        if _running:
            raise ControlError("An action is already running.")
        if not _plan or _plan["id"] != plan_id or _plan["next"] != step:
            raise ControlError("That plan is no longer active. Plan the action again.")
        action = _plan["actions"][step]
        _running = True
        if reset_stop:
            stop_event.clear()

    status = "failed"
    try:
        window = _execute(action)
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
    return window  # where keyboard or agent input went, if checked


def _gui():
    import pyautogui  # imported late: it needs a real desktop

    pyautogui.FAILSAFE = True  # slam the mouse into a corner to abort
    return pyautogui


def active_window():
    return windows.foreground()


def focus_process(name):
    return windows.focus_process(name)


def focus_window(handle):
    return windows.focus_window(handle)


def read_editor_text(handle):
    return windows.read_editor_text(handle)


def clear_clipboard():
    return windows.clear_clipboard()


def read_clipboard():
    return windows.read_clipboard()


def bring_forward(process, handle=None):
    """Put an approved app in front and wait until it is stable."""
    name = app_title(process)
    deadline = time.monotonic() + HANDOFF_SECONDS
    tries, last, since = 0, None, 0
    while True:
        _check_stop()
        window = active_window()
        in_front = window["process"] == process and (
            handle is None or window.get("handle") == handle)
        if in_front:
            if window != last:
                last, since = window, time.monotonic()
            if time.monotonic() - since >= STABLE_SECONDS:
                logger.info("%s is ready: %s", name, describe(window))
                return window
        else:
            last = None
            if tries < ACTIVATION_TRIES:
                if focus_window(handle) if handle else focus_process(process):
                    tries += 1
                    if active_window()["process"] == process:
                        continue
        if time.monotonic() >= deadline:
            raise ControlError(
                f"Stopped: Windows did not bring {name} to the front (or it did not "
                f"stay there). Detected {describe(window)}. Nothing was typed. "
                f"Close any pop-up or full-screen app, check that {name} is not "
                "running as Administrator, and try again."
            )
        stop_event.wait(0.25)


def bring_notepad_forward(handle=None):
    return bring_forward(NOTEPAD, handle)


def describe(window):
    return f"'{window['title']}' ({window['process'] or 'unknown program'})"


def _check_stop():
    if stop_event.is_set():
        raise Stopped("Stopped.")


def is_allowed(window, target):
    """Is this a window we may act on? `target` is a program name or None."""
    # Our own page, in any browser. Notepad may show "Seiryn" in its title.
    own_page = "Seiryn AI" in window["title"] and window["process"] != NOTEPAD
    if own_page or not window["process"]:
        return False
    return window["process"] == target if target else True


def check_window(target, stage):
    """Check the window in front right now, and record what was found."""
    window = active_window()
    logger.info("%s: detected %s, expected %s", stage, describe(window),
                target or "any window except Seiryn")
    if not is_allowed(window, target):
        raise ControlError(
            f"Wrong window {stage}, so nothing more was done. Expected "
            f"{target or 'a window other than Seiryn'}, detected {describe(window)}."
        )
    return window


def wait_for_window(target, stage, handle=None):
    """Wait for the target window, bringing it forward when we can."""
    deadline = time.monotonic() + HANDOFF_SECONDS
    focused = False
    while True:
        _check_stop()
        window = active_window()
        if is_allowed(window, target) and (not handle or window.get("handle") == handle):
            break
        # Try only until it works once, so we never keep fighting the user.
        approved = {process for _, process in apps.APPS.values()}
        if (handle or target in approved) and not focused:
            focused = focus_window(handle) if handle else focus_process(target)
            if focused:
                continue
        if time.monotonic() >= deadline:
            break  # check_window below raises with the details
        stop_event.wait(0.25)
    if stop_event.wait(FOCUS_SETTLE_SECONDS):
        raise Stopped("Stopped.")
    try:
        window = check_window(target, stage)
    except ControlError as error:
        raise PreInputError(str(error)) from error
    if handle and window.get("handle") != handle:
        raise PreInputError(
            f"Stopped: a different window of this program is in front {stage}. "
            f"Detected {describe(window)}."
        )
    return window


def _execute(action):
    kind = action["kind"]
    if kind == "wait":
        if stop_event.wait(action["seconds"]):
            raise Stopped("Stopped.")
        return
    _check_stop()

    if action.get("workflow"):
        return _notepad_step(action)

    if action.get("launch"):
        command, process = apps.APPS[action["app"]]
        if not focus_process(process):  # reuse a window that is already open
            _check_stop()
            subprocess.Popen([command])
        return bring_forward(process)

    if kind == "open_app":
        command, process = apps.APPS[action["app"]]  # never a model-supplied command
        subprocess.Popen([command])
        try:
            wait_for_window(process, "after opening " + action["app"])
        except Stopped:
            raise
        except ControlError:
            pass  # it did open; the next step checks the window again
        return None

    if kind == "calculate":
        return _calculate(action)

    gui = _gui()
    target, window = action.get("window"), None
    if target or kind in ("type", "press"):
        stage = "before " + ("typing" if kind == "type" else kind)
        window = wait_for_window(target, stage, action.get("handle"))
        target = window["process"]  # stay with this program from here on
    elif stop_event.wait(COUNTDOWN_SECONDS):
        raise Stopped("Stopped.")

    if kind in ("move", "click"):
        width, height = gui.size()
        x, y = action["x"], action["y"]
        # The edges are excluded so a planned move never hits a fail-safe corner.
        if not (0 < x < width - 1 and 0 < y < height - 1):
            raise ControlError(f"Point must be inside the {width}x{height} screen.")
        if kind == "move":
            gui.moveTo(x, y, duration=0.3)
        else:
            def check_click_target():
                if action.get("autonomous"):
                    hit = windows.window_at_point(x, y)
                    if (hit["process"] != target or
                            (action.get("handle") and hit.get("handle") != action["handle"])):
                        raise PreInputError(
                            f"Stopped: click point belongs to {describe(hit)}, "
                            f"outside the target {target}."
                        )
            check_click_target()
            if action.get("autonomous"):
                gui.moveTo(x, y, duration=0.25)
                _check_stop()
                check_click_target()  # The window may have changed during movement.
            _check_stop()
            gui.click(x=x, y=y, clicks=action["clicks"], button=action["button"])
    elif kind == "scroll":
        sign = 1 if action["direction"] == "up" else -1
        for _ in range(action["amount"]):
            _check_stop()
            gui.scroll(sign * 120)  # one wheel notch on Windows
    elif kind == "type":
        for character in action["text"]:
            _check_stop()
            now = active_window()
            if not is_allowed(now, target):
                check_window(target, "while typing")  # logs and explains
            gui.write(character)
    elif kind == "press":
        gui.hotkey(*action["keys"].split("+"))
    return window


def _notepad_step(action):
    """The guided "open Notepad and type" workflow."""
    if action["kind"] == "open_app":
        subprocess.Popen([NOTEPAD])
        return bring_notepad_forward()

    handle, text = action["handle"], action["text"]
    window = bring_notepad_forward(handle)
    gui = _gui()
    before = read_editor_text(handle)
    for character in text:
        _check_stop()
        now = active_window()
        if now["process"] != NOTEPAD or now.get("handle") != handle:
            raise ControlError(
                f"Stopped while typing: {describe(now)} came to the front.")
        gui.write(character)
    if stop_event.wait(FOCUS_SETTLE_SECONDS):
        raise Stopped("Stopped.")
    after = read_editor_text(handle)
    # True only if one more copy of the text is there than before.
    verified = None
    if before is not None and after is not None:
        verified = after.count(text) > before.count(text)
    return {**window, "verified": verified}


def _calculate(action):
    """Enter a checked sum, press Equals, then copy the display to verify it."""
    expression, expected = calculator.parse(action["text"])
    target, handle = action["window"], action.get("handle")
    window = wait_for_window(target, "before calculating", handle)
    gui = _gui()

    def check():
        _check_stop()
        now = active_window()
        if not is_allowed(now, target) or (handle and now.get("handle") != handle):
            raise ControlError(f"Stopped: {describe(now)} came to the front.")

    check()
    gui.press("esc")  # clear any earlier sum
    for character in expression + "=":
        check()
        gui.write(character)
    if stop_event.wait(FOCUS_SETTLE_SECONDS):
        raise Stopped("Stopped.")
    check()
    matched = None
    if clear_clipboard():
        gui.hotkey("ctrl", "c")
        if stop_event.wait(FOCUS_SETTLE_SECONDS):
            raise Stopped("Stopped.")
        shown = read_clipboard()
        matched = calculator.matches(shown, expected)
    # Only report the copied text when it is a number.
    result = shown.strip() if matched is not None else None
    return {**window, "verified": matched, "result": result,
            "expected": format(expected.normalize(), "f")}

