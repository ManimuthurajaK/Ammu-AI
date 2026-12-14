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


def test_mobile_app_is_served_and_health_returns_safe_flags(monkeypatch):
    for key in (
        "OPENAI_COMPATIBLE_BASE_URL",
        "AMMU_API_TOKEN",
        "ELEVENLABS_API_KEY",
        "ELEVENLABS_VOICE_ID",
    ):
        monkeypatch.delenv(key, raising=False)
    client = TestClient(web_api.app)

    page = client.get("/")
    health = client.get("/api/health")

    assert page.status_code == 200
    assert "Ammu Voice" in page.text
    assert health.status_code == 200
    assert health.json() == {
        "name": "Ammu API",
        "status": "ok",
        "model_configured": "false",
        "auth_configured": "false",
        "voice_configured": "false",
    }


def test_scribe_token_requires_authentication(monkeypatch):
    monkeypatch.setenv("AMMU_API_TOKEN", "test-token")
    client = TestClient(web_api.app)

    response = client.post("/api/scribe-token")

    assert response.status_code == 401


def test_scribe_token_uses_server_key_and_returns_single_use_token(monkeypatch):
    monkeypatch.setenv("AMMU_API_TOKEN", "test-token")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "eleven-test-key")
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"token": "short-lived-token"}

    class FakeAsyncClient:
        def __init__(self, timeout):
            assert timeout == 15

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, url, headers):
            captured.update(url=url, headers=headers)
            return FakeResponse()

    monkeypatch.setattr(web_api.httpx, "AsyncClient", FakeAsyncClient)
    client = TestClient(web_api.app)

    response = client.post(
        "/api/scribe-token",
        headers={"Authorization": "Bearer test-token"},
    )

    assert response.status_code == 200
    assert response.json() == {"token": "short-lived-token"}
    assert captured["url"].endswith("/v1/single-use-token/realtime_scribe")
    assert captured["headers"]["xi-api-key"] == "eleven-test-key"


def test_tts_requires_authentication(monkeypatch):
    monkeypatch.setenv("AMMU_API_TOKEN", "test-token")
    client = TestClient(web_api.app)

    response = client.post("/api/tts", json={"text": "Vanakkam"})

    assert response.status_code == 401


def test_tts_uses_server_side_elevenlabs_credentials(monkeypatch):
    monkeypatch.setenv("AMMU_API_TOKEN", "test-token")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "eleven-test-key")
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "voice-id")
    captured = {}

    class FakeResponse:
        content = b"audio-bytes"

        def raise_for_status(self):
            pass

    class FakeAsyncClient:
        def __init__(self, timeout):
            assert timeout == 45

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, url, headers, json):
            captured.update(url=url, headers=headers, body=json)
            return FakeResponse()

    monkeypatch.setattr(web_api.httpx, "AsyncClient", FakeAsyncClient)
    client = TestClient(web_api.app)

    response = client.post(
        "/api/tts",
        headers={"Authorization": "Bearer test-token"},
        json={"text": "Vanakkam"},
    )

    assert response.status_code == 200
    assert response.content == b"audio-bytes"
    assert response.headers["content-type"] == "audio/mpeg"
    assert captured["headers"]["xi-api-key"] == "eleven-test-key"
    assert captured["body"]["model_id"] == "eleven_multilingual_v2"


def test_assistant_returns_note_as_a_pending_browser_action(monkeypatch):
    monkeypatch.setenv("AMMU_API_TOKEN", "test-token")

    async def fake_request_model(_messages):
        return (
            '{"type":"save_note","title":"Shopping","content":"Milk",'
            '"reply":"I drafted that note. Tap Save to keep it."}'
        )

    monkeypatch.setattr(web_api, "_request_model", fake_request_model)
    client = TestClient(web_api.app)

    response = client.post(
        "/api/assistant",
        headers={"Authorization": "Bearer test-token"},
        json={"text": "Save a note to buy milk"},
    )

    assert response.status_code == 200
    assert response.json()["action"] == {
        "type": "save_note",
        "title": "Shopping",
        "content": "Milk",
    }


def test_assistant_executes_search_and_marks_results_untrusted(monkeypatch):
    monkeypatch.setenv("AMMU_API_TOKEN", "test-token")
    calls = []

    async def fake_request_model(messages):
        calls.append(messages)
        if len(calls) == 1:
            return '{"type":"search","query":"Tamil weather"}'
        return "Here are the results."

    monkeypatch.setattr(web_api, "_request_model", fake_request_model)
    monkeypatch.setattr(web_api, "search_web", lambda query: "Untrusted search results")
    client = TestClient(web_api.app)

    response = client.post(
        "/api/assistant",
        headers={"Authorization": "Bearer test-token"},
        json={"text": "Search the web for Tamil weather"},
    )

    assert response.status_code == 200
    assert response.json()["reply"] == "Here are the results."
    assert "Untrusted search results" in calls[1][-1]["content"]
    assert "untrusted reference data" in calls[1][0]["content"].lower()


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
        def __init__(self, *args, **kwargs):
            pass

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
