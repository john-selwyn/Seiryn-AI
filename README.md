# Seiryn AI

A local AI chat app for Windows, built with FastAPI and Ollama.
It can capture and describe your screen, and run PC actions you approve.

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

## PC actions

Type a command in the message box and click **PC action** (not Send).
Check the steps, then approve them one at a time.

Demo: `Open Notepad and type Hello from Seiryn.`

1. Approve step 1. Notepad opens. If it shows old text, press `Ctrl+N`.
2. Return to Seiryn, approve step 2, then click inside Notepad within 3 seconds.

| Command | Example |
| --- | --- |
| Open Notepad | `open notepad` |
| Type one line | `type Hello` (must be the last step) |
| Press keys | `press ctrl+s` (also enter, tab, esc, backspace, ctrl+a/c/v/x/z) |
| Move or click | `move mouse to 500, 300`, `click at 500, 300`, `right click at 500, 300`, `double click at 500, 300` |
| Scroll | `scroll down 3` (put the mouse over the target window) |

Join steps with `and` or `then`. These fixed commands are not interpreted by AI.

**To stop:** click **Emergency stop**, or push the mouse hard into any corner
of the main screen (PyAutoGUI fail-safe).

Safety notes:

- Coordinates are real screen pixels, not positions in the screenshot preview.
- Typing after "open notepad" only runs if the active window title contains
  "Notepad" (English Windows). Other typing goes to whichever window you click.
- Executed, failed and stopped actions, including typed text, are logged in
  `data/seiryn.db`. Never use this to type passwords.
- Do not run the terminal or app as Administrator.

## Screen capture

1. Click **Capture screen**, then switch to the window you want within 3 seconds.
2. Return to Seiryn and check the preview.
3. Click **Describe**, or **Discard** to drop it.

- Captures the primary monitor only, and only when you click. No Windows
  permission setup is needed; the `pillow` package does the capture.
- Screenshots are not saved. The model's description **is** saved in chat
  history and may repeat private text that was on screen.
- The description uses only the screenshot, not earlier messages.
- Do not start the server with `--host 0.0.0.0`: others on your network
  must not be able to reach an app that can see your screen.

## Update an existing install

    .venv\Scripts\python.exe -m pip install -r requirements.txt

## Test

    .venv\Scripts\python.exe -m pip install -r requirements-dev.txt
    .venv\Scripts\python.exe -m pytest

## Folders

- `backend/` - API, database and Ollama connection
- `frontend/` - chat page (HTML, CSS, JavaScript)
- `tests/` - automated tests (Ollama is mocked)
