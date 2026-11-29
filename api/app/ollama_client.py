import json
import os
from typing import TypeVar
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ValidationError

from app.prompts import load_prompt

ResponseModel = TypeVar("ResponseModel", bound=BaseModel)


class LocalModelError(RuntimeError):
    pass


class OllamaClient:
    def __init__(self) -> None:
        self.base_url = os.environ.get(
            "OLLAMA_BASE_URL", "http://127.0.0.1:11434"
        ).rstrip("/")
        self.model = os.environ.get("OLLAMA_MODEL", "qwen3.5:9b")
        hostname = urlsplit(self.base_url).hostname
        if hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("OLLAMA_BASE_URL must point to this machine")

    async def model_available(self) -> bool:
        try:
            async with httpx.AsyncClient(base_url=self.base_url, timeout=5) as client:
                response = await client.get("/api/tags")
                response.raise_for_status()
            installed = {
                item.get("name") or item.get("model")
                for item in response.json().get("models", [])
            }
            return self.model in installed
        except (httpx.HTTPError, json.JSONDecodeError, TypeError) as error:
            raise LocalModelError(f"Could not reach local Ollama: {error}") from error

    async def require_model(self) -> None:
        try:
            available = await self.model_available()
        except LocalModelError:
            raise
        if not available:
            raise LocalModelError(
                f"Ollama model '{self.model}' is not installed. Run: ollama pull {self.model}"
            )

    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: type[ResponseModel],
    ) -> ResponseModel:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "format": response_model.model_json_schema(),
            "stream": False,
            "think": False,
            "keep_alive": "10m",
            "options": {
                "temperature": 0.1,
                "num_ctx": 32768,
                "num_predict": 8192,
            },
        }
        try:
            async with httpx.AsyncClient(base_url=self.base_url, timeout=300) as client:
                response = await client.post("/api/chat", json=payload)
                response.raise_for_status()
                content = response.json()["message"]["content"]
            return response_model.model_validate_json(content)
        except httpx.HTTPStatusError as error:
            detail = error.response.text[:500]
            raise LocalModelError(
                f"Ollama returned HTTP {error.response.status_code}: {detail}"
            ) from error
        except httpx.HTTPError as error:
            raise LocalModelError(f"Local Ollama request failed: {error}") from error
        except (KeyError, TypeError, json.JSONDecodeError, ValidationError) as error:
            raise LocalModelError(
                f"Ollama returned invalid structured output: {error}"
            ) from error

    @staticmethod
    def system_prompt() -> str:
        return load_prompt("system.md")
