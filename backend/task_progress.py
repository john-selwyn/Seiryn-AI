"""Bounded in-memory progress for a single browser request's run ID."""
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
from threading import Lock

_current = ContextVar("seiryn_run", default=None)
_runs = OrderedDict()
_lock = Lock()


@contextmanager
def track(run_id):
    token = _current.set(run_id)
    if run_id:
        with _lock:
            _runs[run_id] = {"status": "running", "stage": "Choosing a tool", "events": ["Choosing a tool"]}
            _runs.move_to_end(run_id)
            while len(_runs) > 64:
                _runs.popitem(last=False)
    try:
        yield
    except BaseException:
        finish("stopped")
        raise
    else:
        finish("finished")
    finally:
        _current.reset(token)


def report(stage):
    run_id = _current.get()
    with _lock:
        run = _runs.get(run_id)
        if run and run["status"] == "running" and run["stage"] != stage:
            run["stage"] = stage
            run["events"] = (run["events"] + [stage])[-30:]


def finish(status):
    with _lock:
        run = _runs.get(_current.get())
        if run:
            run["status"] = status


def get(run_id):
    with _lock:
        run = _runs.get(run_id)
        return {**run, "events": list(run["events"])} if run else {"status": "unknown"}
