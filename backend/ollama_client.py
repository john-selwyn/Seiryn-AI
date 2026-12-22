"""Talks to the local Ollama server."""
import httpx

OLLAMA_URL = "http://localhost:11434"
MODEL = "qwen2.5vl:3b"


class OllamaError(Exception):
    """A problem we can explain to the user."""

    def __init__(self, message, status_code=502):
        super().__init__(message)
        self.status_code = status_code


def chat(messages, schema=None):
    """Send the conversation to Ollama and return the reply text."""
    body = {"model": MODEL, "messages": messages, "stream": False}
    if schema:  # ask for JSON in this exact shape
        body.update(format=schema, options={"temperature": 0})
    try:
        response = httpx.post(
            f"{OLLAMA_URL}/api/chat",
            json=body,
            # Local models can be slow, especially on the first message.
            timeout=httpx.Timeout(300, connect=5),
            trust_env=False,  # never send local requests through a proxy
        )
        response.raise_for_status()
        reply = response.json()["message"]["content"]
    except (httpx.ConnectError, httpx.ConnectTimeout):
        raise OllamaError("Ollama is not running. Start the Ollama app and try again.", 503)
    except httpx.TimeoutException:
        raise OllamaError("Ollama took too long to reply.", 504)
    except httpx.HTTPStatusError as error:
        if error.response.status_code == 404:
            raise OllamaError(f"Model not found. Run: ollama pull {MODEL}", 503)
        raise OllamaError(f"Ollama returned error {error.response.status_code}.")
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise OllamaError("Could not get a valid reply from Ollama.")
    return reply
