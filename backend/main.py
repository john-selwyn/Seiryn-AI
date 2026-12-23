import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend import agent, control, database, ollama_client, screenshot, web_browser, browser_research, unified, task_router, task_progress

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


@asynccontextmanager
async def lifespan(app):
    database.init_db()
    yield
    await web_browser.worker.shutdown()


app = FastAPI(title="Seiryn AI", lifespan=lifespan)


# Only answer requests addressed to this PC. This stops a website from
# reaching the app by pointing its own domain name at 127.0.0.1.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@app.middleware("http")
async def block_framing(request, call_next):
    # Stops another website from hiding this page under a fake button.
    response = await call_next(request)
    response.headers["X-Frame-Options"] = "DENY"
    return response


app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.get("/")
def index():
    """The chat page."""
    return FileResponse(FRONTEND_DIR / "index.html")


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    conversation_id: int | None = None


def require_conversation(conversation_id):
    if not database.conversation_exists(conversation_id):
        raise HTTPException(404, "Conversation not found.")


@app.get("/api/health")
def health():
    """A simple check that the server is running."""
    return {"status": "ok", "app": "Seiryn AI"}


@app.post("/api/chat")
def chat(request: ChatRequest):
    text = request.message.strip()
    if not text:
        raise HTTPException(422, "Message cannot be empty.")

    history = []
    if request.conversation_id is not None:
        require_conversation(request.conversation_id)
        history = [
            {"role": m["role"], "content": m["content"]}
            for m in database.get_messages(request.conversation_id)
        ]

    try:
        reply = ollama_client.chat(history + [{"role": "user", "content": text}])
    except ollama_client.OllamaError as error:
        raise HTTPException(error.status_code, str(error))

    # Saved only after success, so failed attempts leave no half conversations.
    conversation_id = database.save_exchange(request.conversation_id, text, reply)
    return {"conversation_id": conversation_id, "reply": reply}


def require_app_header(x_seiryn: str | None = Header(None)):
    # Other websites cannot send this header, so they cannot use these features.
    if x_seiryn != "1":
        raise HTTPException(403, "This can only be requested by the Seiryn page.")


class DescribeRequest(BaseModel):
    image: str = Field(min_length=1, max_length=15_000_000)
    conversation_id: int | None = None


@app.post("/api/screenshot", dependencies=[Depends(require_app_header)])
def take_screenshot():
    try:
        return {"image": screenshot.capture()}
    except screenshot.ScreenshotError as error:
        raise HTTPException(500, str(error))


@app.post("/api/screenshot/describe", dependencies=[Depends(require_app_header)])
def describe_screenshot(request: DescribeRequest):
    if request.conversation_id is not None:
        require_conversation(request.conversation_id)

    # Only the screenshot is sent (no history), to fit the small model's memory.
    try:
        reply = ollama_client.chat([{
            "role": "user",
            "content": "Describe what is visible on this computer screen.",
            "images": [request.image],
        }])
    except ollama_client.OllamaError as error:
        raise HTTPException(error.status_code, str(error))

    # Only text is saved. The image is never stored.
    conversation_id = database.save_exchange(
        request.conversation_id, "[Screenshot] Describe my screen.", reply
    )
    return {"conversation_id": conversation_id, "reply": reply}


class PlanRequest(BaseModel):
    request: str = Field(min_length=1, max_length=1000)


class ApproveRequest(BaseModel):
    step: int = Field(ge=0)


@app.post("/api/actions/plan", dependencies=[Depends(require_app_header)])
def plan_actions(body: PlanRequest):
    """Only proposes actions. Nothing is executed here."""
    try:
        return control.create_plan(body.request)
    except control.ControlError as error:
        raise HTTPException(400, str(error))


@app.post("/api/actions/{plan_id}/approve", dependencies=[Depends(require_app_header)])
def approve_action(plan_id: str, body: ApproveRequest):
    try:
        window = control.run_step(plan_id, body.step, database.log_action)
    except control.ControlError as error:
        raise HTTPException(409, str(error))
    return {"status": "executed", "window": window}


@app.post("/api/actions/stop", dependencies=[Depends(require_app_header)])
async def stop_actions():
    agent.stop()  # also cancels any PC action
    unified.cancel()
    browser_research.cancel()
    await web_browser.worker.stop()
    return {"status": "stopped"}


class BrowserRequest(BaseModel):
    action: str = Field(max_length=20)
    value: str = Field(default="", max_length=2000)
    label: str = Field(default="", max_length=200)
    token: str = Field(default="", max_length=100)


@app.post("/api/browser/action", dependencies=[Depends(require_app_header)])
async def browser_action(body: BrowserRequest):
    if body.action == "close":
        unified.cancel()
        browser_research.cancel()
    elif browser_research.running():
        raise HTTPException(409, "Browser research is running. Use Emergency Stop to cancel.")
    try:
        return await web_browser.worker.act(body.action, body.value, body.label, body.token)
    except web_browser.BrowserError as error:
        raise HTTPException(409, str(error))


class ResearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)


@app.post("/api/browser/research", dependencies=[Depends(require_app_header)])
async def browser_research_task(body: ResearchRequest):
    try:
        return await browser_research.research(body.query)
    except web_browser.BrowserError as error:
        raise HTTPException(409, str(error))
    except ollama_client.OllamaError as error:
        raise HTTPException(error.status_code, str(error))


@app.post("/api/browser/research-notepad", dependencies=[Depends(require_app_header)])
async def research_notepad_task(body: ResearchRequest):
    try:
        return await unified.run(body.query, database.log_action)
    except web_browser.BrowserError as error:
        raise HTTPException(409, str(error))
    except ollama_client.OllamaError as error:
        raise HTTPException(error.status_code, str(error))
    except control.ControlError as error:
        raise HTTPException(409, str(error))
    except screenshot.ScreenshotError as error:
        raise HTTPException(500, str(error))


class AgentRequest(BaseModel):
    goal: str = Field(min_length=1, max_length=500)


def run_agent(function, *args):
    try:
        return function(*args)
    except ollama_client.OllamaError as error:
        raise HTTPException(error.status_code, str(error))
    except screenshot.ScreenshotError as error:
        raise HTTPException(500, str(error))
    except control.ControlError as error:
        raise HTTPException(409, str(error))


@app.post("/api/agent/start", dependencies=[Depends(require_app_header)])
def start_agent(body: AgentRequest):
    return run_agent(agent.start, body.goal, database.log_action)


@app.post("/api/agent/autonomous/start", dependencies=[Depends(require_app_header)])
def start_autonomous_agent(body: AgentRequest):
    state = run_agent(agent.start, body.goal, database.log_action, True)
    if state["status"] == "fallback":
        agent.stop()
        return {"status": "stopped", "message":
                "Autonomous task stopped because the model could not plan it. "
                "Use PC action for fixed commands."}
    return state


class PlannedRequest(AgentRequest):
    run_id: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9-]{1,64}$")


class ProgressRequest(BaseModel):
    run_id: str = Field(pattern=r"^[a-zA-Z0-9-]{1,64}$")


@app.post("/api/agent/progress", dependencies=[Depends(require_app_header)])
def task_progress_status(body: ProgressRequest):
    return task_progress.get(body.run_id)


@app.post("/api/agent/planned/start", dependencies=[Depends(require_app_header)])
async def start_planned_agent(body: PlannedRequest):
    with task_progress.track(body.run_id):
        kind, value = task_router.classify(body.goal)
        if kind == "research_notepad":
            result = await research_notepad_task(ResearchRequest(query=value))
            return {**result, "status": "unified_done", "result_status": result["status"]}
        if kind == "research":
            result = await browser_research_task(ResearchRequest(query=value))
            return {**result, "status": "tool_done", "message": result["summary"]}
        if kind == "math":
            expression, result = value
            task_progress.report("Calculating")
            return {"status": "tool_done", "message":
                    f"{expression} = {task_router.format_number(result)}"}
        if kind == "open_app":
            task_progress.report("Opening " + value.title())
            message = await asyncio.to_thread(run_agent, agent.open_only, value, database.log_action)
            return {"status": "tool_done", "message": message}
        if kind == "recipe":
            task_progress.report("Starting verified calculation")
            return await asyncio.to_thread(run_agent, agent.start, value, database.log_action, True, False)
        task_progress.report("Planning desktop task")
        return await asyncio.to_thread(run_agent, agent.start, body.goal, database.log_action, True, True)


@app.post("/api/agent/{session_id}/advance", dependencies=[Depends(require_app_header)])
def advance_autonomous_agent(session_id: str, body: ApproveRequest):
    return run_agent(agent.approve, session_id, body.step, database.log_action, True)


@app.post("/api/agent/{session_id}/approve", dependencies=[Depends(require_app_header)])
def approve_agent(session_id: str, body: ApproveRequest):
    return run_agent(agent.approve, session_id, body.step, database.log_action)


@app.get("/api/actions/log", dependencies=[Depends(require_app_header)])
def action_log():
    return database.list_actions()


@app.get("/api/conversations")
def conversations():
    return database.list_conversations()


@app.get("/api/conversations/{conversation_id}/messages")
def messages(conversation_id: int):
    require_conversation(conversation_id)
    return database.get_messages(conversation_id)

