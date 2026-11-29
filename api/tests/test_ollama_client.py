import asyncio

from app.ai_models import HeadlineMatches
from app.ollama_client import OllamaClient


def test_structured_generation_disables_thinking_and_uses_32k_context(
    monkeypatch,
) -> None:
    captured: dict[str, object] = {}

    class MockResponse:
        @staticmethod
        def raise_for_status() -> None:
            return None

        @staticmethod
        def json() -> dict[str, object]:
            return {"message": {"content": '{"matches": []}'}}

    class MockAsyncClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, _path, json):
            captured["payload"] = json
            return MockResponse()

    monkeypatch.setattr(
        "app.ollama_client.httpx.AsyncClient",
        MockAsyncClient,
    )

    result = asyncio.run(
        OllamaClient().generate("system", "user", HeadlineMatches)
    )

    payload = captured["payload"]
    assert result == HeadlineMatches(matches=[])
    assert payload["think"] is False
    assert payload["options"]["num_ctx"] == 32768
