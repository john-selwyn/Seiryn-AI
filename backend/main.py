from fastapi import FastAPI

app = FastAPI(title="Seiryn AI")

@app.get("/api/health")
def health():
    return {"status": "ok", "app": "Seiryn AI"}