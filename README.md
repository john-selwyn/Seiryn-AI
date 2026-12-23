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
2. Return to Seiryn and approve step 2. Notepad is brought forward automatically.

| Command | Example |
| --- | --- |
| Open an app | `open notepad`, `open calculator`, `open paint` |
| Type one line | `type Hello` (must be the last step) |
| Press keys | `press ctrl+s` (also enter, tab, esc, backspace, ctrl+a/c/v/x/z) |
| Move or click | `move mouse to 500, 300`, `click at 500, 300`, `right click at 500, 300`, `double click at 500, 300` |
| Scroll | `scroll down 3` (put the mouse over the target window) |

Join steps with `and` or `then`. These fixed commands are not interpreted by AI.

**To stop:** click **Emergency stop**, or push the mouse hard into any corner
of the main screen (PyAutoGUI fail-safe).

Safety notes:

- Coordinates are real screen pixels, not positions in the screenshot preview.
- Typing after "open notepad" only runs if the active program is
  `notepad.exe`. Other typing goes to the window you click within 10 seconds.
- Executed, failed and stopped actions, including typed text, are logged in
  `data/seiryn.db`. Never use this to type passwords.
- Do not run the terminal or app as Administrator.

## AI agent (experimental)

Describe a task and click **AI agent**. The model looks at your screen and
suggests **one action at a time**: open an approved app, click, type, scroll or
wait. You approve each one, then it looks again.

- **Approved apps:** Notepad, Calculator, Paint (list in `backend/apps.py`).
- **Never acted in:** Command Prompt, PowerShell, Windows Terminal, Registry Editor.
- **Another program:** switch to its window within 10 seconds of clicking
  **AI agent**. After that, Seiryn brings that same window back for each step.
- **Fallback:** if Ollama fails on the first step, and your request is also a
  fixed command (for example `open paint`), those steps are offered for approval.
- Calculator is recognised by its English window title.

Try: `What is 25 times 4? Use the calculator.`

A request that names Calculator (and no other app) opens or focuses it straight
away, without approval. The model may then only propose a calculation, which you
approve. Include "calculator" in the request to use this.

**Calculator:** the `calculate` action clears the display, enters the sum, presses
Equals, then copies the display (`Ctrl+C`) to check it. **This replaces whatever
is on your clipboard.** Sums may use `+ -` or `* /`, not both at once. Use
Standard or Scientific mode on English number format.

Demo (guided, no AI model needed):

1. Type `Open Notepad and type Hello from Seiryn` and click **AI agent**.
   Notepad is launched and brought forward without another approval.
2. Wait a moment, return to Seiryn, and click **Approve**.
3. Notepad comes forward again, the text is typed, and Seiryn reads Notepad's
   text to check it. Return to Seiryn to see the result.

If Windows will not bring Notepad forward, the agent stops and says why.

Other requests are planned by the model, one approved action at a time. For
those, switch to the target window within 10 seconds of starting or approving.

### Ollama grammar errors

If Ollama fails on the structured-output request (for example `Unexpected
empty grammar stack`), the agent asks again without it. The same Python checks
apply. To test your setup with a drawn image (no mouse or keyboard use):

    $env:SEIRYN_OLLAMA_TEST = "1"
    .venv\Scripts\python.exe -m pytest tests/test_ollama_integration.py -v -rxX
    Remove-Item Env:SEIRYN_OLLAMA_TEST

`XPASS` or `XFAIL` for the union test is only information.
If errors keep repeating, run `ollama stop qwen2.5vl:3b` and try again.

### Window diagnostics

The panel and the server terminal show the detected window title and program
(`before capture`, `during capture`, `before typing`). Include those lines when
reporting a problem. They can contain private text from window titles.

- An invalid answer is retried once. The panel shows what the model sent and
  why it was rejected. Nothing invalid runs. An on-screen coordinate can still
  be the wrong one, so always check the red circle.
- It stops on completion, an error, **Emergency stop**, or after 8 actions.
- Your screen is sent only to Ollama on your PC. Screenshots are not saved.
  Action labels, including typed text, are logged.
- A small model makes mistakes. **Read every suggestion.** For clicks, check
  the red circle. It may also claim it is done when it is not.
- Actions that act on a window are refused if a different app is active.
  This checks the app, not the exact tab or file.
- Clicking the desktop or taskbar may be refused (no window title).
- Start on the primary monitor, with private and important windows closed.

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


## Batch 8: progress and completion checks

For general model-driven tasks, Seiryn rejects an immediately repeated action
when the captured screen is unchanged. It retries the suggestion once and
stops if the model repeats it. A changed screen permits the same action again.

When the model proposes finishing a general task, Seiryn asks for a separate
visual assessment. If that check cannot confirm the visible result, the panel
shows completion as unverified and offers no further action. Visual assessment
can still be wrong; inspect the screen yourself. Guided Notepad and Calculator
result checks retain their existing behavior.

To test, open Paint and ask the agent to select a brush. Review each proposed
action and stop if it repeats without progress. For automated checks, install
requirements-dev.txt and run pytest as described above. Real Windows and Ollama
behavior still requires a local test.


## Automatic AI agent actions

Clicking **AI agent** now authorizes the task once. Seiryn runs validated
steps automatically, updates the panel, and stops on errors, repeated actions,
completion, or the step limit. There is no per-step Approve button for this
mode. **Emergency stop** cancels further steps. The separate **PC action**
workflow still asks for approval.

Automatic input is limited to the approved Notepad, Calculator and Paint
programs. A named approved app can be brought forward automatically. Clicks
are checked against the target program at the click position. These checks
cannot determine whether every click is harmless. Use blank test documents,
close sensitive windows and monitor the task. Calculator verification replaces
the clipboard. Windows focus changes or model mistakes can still stop a task.


## Guided multi-app tasks

In **AI agent**, try `Calculate 25*4 then type the result into Notepad`.
Seiryn opens Calculator, verifies its displayed result, opens Notepad and
types the verified number into a blank tab. The workflow stops if the result
cannot be verified or the Notepad tab cannot be confirmed blank. Calculator
verification replaces the clipboard. Windows must allow Seiryn to focus the
apps and read the Notepad editor. If either check fails, the task stops.

This guided workflow accepts one arithmetic expression supported by Calculator.
Other requests continue through the existing agent. Test with blank documents
and use **Emergency stop** to interrupt the task.

## Batch 9 — General task planning

Enter a task and click **Plan & run**. Seiryn asks the local model for up to
four short milestones, displays the plan and executes validated actions
automatically. Each milestone requires a separate visual completion check.
The original request is checked again at the end. The run stops on an
unverified milestone, invalid plan, repeated action, error or the 12-action
limit. **Emergency stop** remains available.

Try `Open Notepad and type Hello from Seiryn` or
`Open Paint and select the brush tool`. Plans are suggestions and the small
local model may misunderstand them. Use blank documents and watch the screen.
Only the existing Notepad, Calculator and Paint controls are available.
The ordinary **AI agent** and guided workflows remain available.

## Batch 10 — Task recovery

**Plan & run** can recheck the screen after a target check fails before any
input is sent. It asks for a new validated action and allows at most two
recoveries per task. The same failed action on an unchanged screen is rejected.
Emergency Stop cancels recovery.

Seiryn stops when input may already have been sent, including a failure partway
through typing. Inspect the target before starting a new task. Guided Notepad
workflows and application launches do not automatically retry.

## Batch 11 — Browser tools

In Windows PowerShell, from the project folder, install the new dependency
and Chromium once.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium
```

Start Seiryn and expand **Browser tools**. Search or navigate to a public
website, read its text and links, follow a numbered link, or switch between
listed tabs. Fill a field by its exact accessible label. To submit a form,
enter the submit button's accessible name, select **Review submit**, then
**Confirm submission**. The confirmation expires after 60 seconds.

This opens a separate temporary Chromium session. It does not use your
existing Edge profile. Password and file fields and private addresses are
blocked. Some websites may block automation or run scripts when a field is
filled. Avoid entering sensitive information. **Emergency stop** closes the
browser session. Browser tools have their own controls and AI research mode. They are not
yet connected to the model's autonomous desktop planner.

For AI-assisted research, enter a query in the Browser tools value field and
click **Research with AI**. Seiryn searches once, reads up to two selected
result links and summarizes the excerpts with source URLs using local Ollama.
Emergency Stop cancels further research. Search queries are sent to Bing and
selected public sites are visited. Form submission remains a separate action.

## Batch 12 — Research to Notepad

With Ollama running and the Batch 11 Chromium installation complete, enter
`Search for PostgreSQL documentation, summarize it, then type the summary into Notepad.`
in the main message box and click **Plan & run**. You can also enter a query
under **Browser tools** and click **Research → Notepad**.

Seiryn searches Bing, reads selected public sources, summarizes locally and
types a short plain-text note with one source URL into a confirmed blank
Notepad tab. The note is limited to 500 ASCII characters. The full source
list is shown in the browser panel when using its button. Seiryn stops if
no usable source or blank tab can be verified. Inspect Notepad if typing
is interrupted. Emergency Stop cancels further work.

## Batch 13 — Faster research and visible pointer

For Bing search pages with recognizable organic results, research visits up
to two ranked results from different hosts without a separate model selection
request. Other result layouts retain the model selection fallback. Research
shows elapsed time in the Browser tools panel. Actual speed depends on the
sites and local model.

The separate Seiryn Chromium window displays a blue pointer during link
navigation. Autonomous desktop clicks move the Windows pointer before
clicking and recheck the target after movement. Emergency Stop and target
checks remain enabled. This does not control your existing Edge session.

## Batch 14 — Task routing and progress

Enter a task in the main message box and click **Plan & run**.
Explicit arithmetic, app launches and research requests are routed to
dedicated tools. For example, try `What is 25 times 4?`,
`Open Paint`, or `Research PostgreSQL, open Notepad and write a summary.`
Other desktop tasks use the existing visual planner and its bounded recovery.

The agent panel displays research and execution stages while the request
runs. Existing desktop actions still show their own step and verification
status. Research-to-Notepad requires a visited source and a confirmed blank
tab. Emergency Stop cancels further work. A model request already in flight
may continue on Ollama until it returns.
