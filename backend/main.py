from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend import database, ollama_client

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


@asynccontextmanager
async def lifespan(app):
    database.init_db()
    yield


app = FastAPI(title="Seiryn AI", lifespan=lifespan)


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


@app.get("/api/conversations")
def conversations():
    return database.list_conversations()


@app.get("/api/conversations/{conversation_id}/messages")
def messages(conversation_id: int):
    require_conversation(conversation_id)
    return database.get_messages(conversation_id)
