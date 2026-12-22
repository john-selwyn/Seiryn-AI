# Seiryn AI - Batch 2

Extract into your `Seiryn-AI` folder. This replaces `backend/main.py`;
the other files are new. `requirements.txt` is unchanged.

Run these in PowerShell from the `Seiryn-AI` folder.

## Test (Ollama not needed)

    .venv\Scripts\python.exe -m pip install -r requirements-dev.txt
    .venv\Scripts\python.exe -m pytest

## Try it for real

    ollama pull qwen2.5vl:3b
    .venv\Scripts\python.exe -m uvicorn backend.main:app --reload

In a second PowerShell window:

    $r = Invoke-RestMethod http://127.0.0.1:8000/api/chat -Method Post -ContentType "application/json" -Body '{"message":"My name is John"}'
    $r.reply
    $body = @{message="What is my name?"; conversation_id=$r.conversation_id} | ConvertTo-Json
    (Invoke-RestMethod http://127.0.0.1:8000/api/chat -Method Post -ContentType "application/json" -Body $body).reply
    Invoke-RestMethod http://127.0.0.1:8000/api/conversations
    Invoke-RestMethod "http://127.0.0.1:8000/api/conversations/$($r.conversation_id)/messages"
