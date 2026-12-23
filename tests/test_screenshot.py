import base64
import io

from PIL import Image, ImageGrab

from backend import ollama_client, screenshot
from tests.test_api import client  # noqa: F401  (shared test fixture)

HEADERS = {"X-Seiryn": "1"}


def test_capture_is_resized(monkeypatch):
    monkeypatch.setattr(ImageGrab, "grab", lambda: Image.new("RGB", (2560, 1440)))
    image = Image.open(io.BytesIO(base64.b64decode(screenshot.capture())))
    assert image.size == (1280, 720)


def test_capture_and_describe(client, monkeypatch):
    sent = []
    monkeypatch.setattr(screenshot, "capture", lambda: "FAKEIMAGE")
    monkeypatch.setattr(ollama_client, "chat", lambda m: sent.append(m) or "A desktop.")

    image = client.post("/api/screenshot", headers=HEADERS).json()["image"]
    assert sent == []  # capturing alone does not call the model

    data = client.post("/api/screenshot/describe", headers=HEADERS, json={"image": image}).json()
    assert data["reply"] == "A desktop."
    assert sent[0][0]["images"] == ["FAKEIMAGE"]
    saved = client.get(f"/api/conversations/{data['conversation_id']}/messages").json()
    assert "FAKEIMAGE" not in str(saved)


def test_capture_error(client, monkeypatch):
    def fail():
        raise OSError("no screen")

    monkeypatch.setattr(ImageGrab, "grab", fail)
    response = client.post("/api/screenshot", headers=HEADERS)
    assert response.status_code == 500
    assert "Could not capture" in response.json()["detail"]


def test_other_websites_are_blocked(client, monkeypatch):
    def must_not_run():
        raise AssertionError("captured without permission")

    monkeypatch.setattr(screenshot, "capture", must_not_run)
    assert client.post("/api/screenshot").status_code == 403
    bad_host = {**HEADERS, "Host": "evil.example"}
    assert client.post("/api/screenshot", headers=bad_host).status_code == 400
