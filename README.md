# Seiryn AI

A local AI chat app for Windows, built with FastAPI and Ollama.
PC control is planned for a later batch.

## Setup (first time)

Install [Python](https://www.python.org/downloads/) 3.13,
[Git](https://git-scm.com/download/win) and [Ollama](https://ollama.com/download).
Then, in PowerShell:

    git clone https://github.com/john-selwyn/Seiryn-AI
    cd Seiryn-AI
    python -m venv .venv
    .venv\Scripts\python.exe -m pip install -r requirements.txt
    ollama pull qwen2.5vl:3b

## Run

Make sure Ollama is running, then from the `Seiryn-AI` folder:

    .venv\Scripts\python.exe -m uvicorn backend.main:app --reload

Open http://127.0.0.1:8000. Press `Ctrl+C` to stop.

Enter sends a message; Shift+Enter adds a new line.
Chats are saved on your PC in `data/seiryn.db`.

## Test

    .venv\Scripts\python.exe -m pip install -r requirements-dev.txt
    .venv\Scripts\python.exe -m pytest

## Folders

- `backend/` - API, database and Ollama connection
- `frontend/` - chat page (HTML, CSS, JavaScript)
- `tests/` - automated tests (Ollama is mocked)
