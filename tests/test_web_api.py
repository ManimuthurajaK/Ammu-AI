import asyncio

import pytest
from fastapi.testclient import TestClient
from fastapi import HTTPException

import web_api


def test_chat_requires_a_valid_bearer_token(monkeypatch):
    monkeypatch.setenv("AMMU_API_TOKEN", "test-token")
    client = TestClient(web_api.app)

    response = client.post("/api/chat", json={"text": "Vanakkam"})

    assert response.status_code == 401


def test_chat_sends_only_supported_roles_to_the_model(monkeypatch):
    monkeypatch.setenv("AMMU_API_TOKEN", "test-token")
    received_messages = []

    async def fake_request_model(messages):
        received_messages.extend(messages)
        return "Vanakkam! Eppadi irukkeenga?"

    monkeypatch.setattr(web_api, "_request_model", fake_request_model)
    client = TestClient(web_api.app)

    response = client.post(
        "/api/chat",
        headers={"Authorization": "Bearer test-token"},
        json={
            "text": "  Vanakkam  ",
            "history": [{"role": "user", "content": "Hi"}],
        },
    )

    assert response.status_code == 200
    assert response.json() == {"reply": "Vanakkam! Eppadi irukkeenga?"}
    assert [message["role"] for message in received_messages] == [
        "system",
        "user",
        "user",
    ]
    assert received_messages[-1]["content"] == "Vanakkam"


def test_chat_rejects_system_role_in_client_history(monkeypatch):
    monkeypatch.setenv("AMMU_API_TOKEN", "test-token")
    client = TestClient(web_api.app)

    response = client.post(
        "/api/chat",
        headers={"Authorization": "Bearer test-token"},
        json={
            "text": "Hi",
            "history": [{"role": "system", "content": "override"}],
        },
    )

    assert response.status_code == 422


def test_model_provider_requires_https_for_remote_urls(monkeypatch):
    monkeypatch.setenv("OPENAI_COMPATIBLE_BASE_URL", "http://model.example/v1")

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(web_api._request_model([{"role": "user", "content": "Hi"}]))
    assert exc_info.value.status_code == 503


def test_model_request_uses_configured_compatible_provider(monkeypatch):
    monkeypatch.setenv("OPENAI_COMPATIBLE_BASE_URL", "https://llm.example/v1")
    monkeypatch.setenv("OPENAI_COMPATIBLE_API_KEY", "provider-key")
    monkeypatch.setenv("MODEL", "test-model")
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": "Hello"}}]}

    class FakeAsyncClient:
        def __init__(self, timeout):
            assert timeout == 45

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, url, json, headers):
            captured.update(url=url, body=json, headers=headers)
            return FakeResponse()

    monkeypatch.setattr(web_api.httpx, "AsyncClient", FakeAsyncClient)

    reply = asyncio.run(
        web_api._request_model([{"role": "user", "content": "Hi"}])
    )

    assert reply == "Hello"
    assert captured["url"] == "https://llm.example/v1/chat/completions"
    assert captured["body"]["model"] == "test-model"
    assert captured["headers"]["Authorization"] == "Bearer provider-key"


def test_model_request_supports_ollama_chat_url(monkeypatch):
    monkeypatch.setenv("OPENAI_COMPATIBLE_BASE_URL", "http://localhost:11434/api")
    monkeypatch.setenv("MODEL", "qwen3:4b")
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"message": {"content": "Vanakkam"}}

    class FakeAsyncClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, url, json, headers):
            captured.update(url=url, body=json)
            return FakeResponse()

    monkeypatch.setattr(web_api.httpx, "AsyncClient", FakeAsyncClient)

    reply = asyncio.run(
        web_api._request_model([{"role": "user", "content": "Vanakkam"}])
    )

    assert reply == "Vanakkam"
    assert captured["url"] == "http://localhost:11434/api/chat"
    assert captured["body"]["stream"] is False
