import json
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener

from server.intelligence.settings import ReflectionSettings


class OllamaError(RuntimeError):
    pass


class OllamaClient:
    """Small non-streaming HTTP adapter for the local Ollama chat API."""

    def __init__(self, settings: ReflectionSettings):
        self.settings = settings

    def chat(self, messages: list[dict], schema: dict) -> str:
        payload = {
            "model": self.settings.model,
            "messages": messages,
            "format": schema,
            "stream": False,
            "keep_alive": "2m",
            "options": {
                "temperature": 0.4,
                "num_predict": 192,
                "num_ctx": 4096,
            },
        }
        request = Request(
            self.settings.base_url.rstrip("/") + "/api/chat",
            data=json.dumps(payload, allow_nan=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            opener = build_opener(ProxyHandler({}))
            with opener.open(request, timeout=self.settings.timeout) as response:
                body = response.read(65537)
        except (URLError, TimeoutError, OSError) as error:
            raise OllamaError(f"Ollama request failed: {error}") from error

        if len(body) > 65536:
            raise OllamaError("Ollama returned an oversized response")
        try:
            result = json.loads(body)
        except (ValueError, UnicodeError) as error:
            raise OllamaError("Ollama returned invalid JSON") from error
        if not isinstance(result, dict):
            raise OllamaError("Ollama returned an invalid response")
        if result.get("error"):
            raise OllamaError("Ollama reported an error")
        message = result.get("message")
        if (
            not result.get("done")
            or result.get("done_reason") == "length"
            or not isinstance(message, dict)
            or not isinstance(message.get("content"), str)
        ):
            raise OllamaError("Ollama did not return a complete chat message")
        return message["content"]
