"""Vercel-compatible, chat-only API for Ammu."""

import hmac
import logging
import os
from typing import Annotated, Literal
from urllib.parse import urlsplit

import httpx
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger("ammu.web_api")
app = FastAPI(title="Ammu API")
bearer_scheme = HTTPBearer(auto_error=False)

SYSTEM_PROMPT = (
    "You are Ammu, a helpful personal assistant. Understand Tamil, English, and "
    "Tanglish. Reply in the user's language and writing style. Speak warmly and "
    "naturally, like a casual human girl, with comfortable Tamil/Tanglish slang. "
    "Be concise and provide only the final answer. This hosted API is chat-only: "
    "you cannot access a microphone, phone, desktop, files, apps, or execute actions. "
    "Never claim an action was completed."
)


class ChatTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4_000)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=4_000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=10)


class ChatResponse(BaseModel):
    reply: str


def _configured_base_url() -> str:
    base_url = os.getenv("OPENAI_COMPATIBLE_BASE_URL", "").strip().rstrip("/")
    if not base_url:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Set OPENAI_COMPATIBLE_BASE_URL to a reachable chat-completions API.",
        )
    parsed = urlsplit(base_url)
    if parsed.scheme != "https" and not (
        parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"}
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The model provider URL must use HTTPS.",
        )
    return base_url


def _authorize(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
) -> None:
    expected_token = os.getenv("AMMU_API_TOKEN", "")
    if not expected_token:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AMMU_API_TOKEN is not configured.",
        )
    if credentials is None or not hmac.compare_digest(
        credentials.credentials,
        expected_token,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )


async def _request_model(messages: list[dict[str, str]]) -> str:
    base_url = _configured_base_url()
    if base_url.endswith("/chat/completions"):
        endpoint = base_url
        ollama_format = False
    elif base_url.endswith("/api/chat"):
        endpoint = base_url
        ollama_format = True
    elif base_url.endswith("/api"):
        endpoint = f"{base_url}/chat"
        ollama_format = True
    else:
        endpoint = f"{base_url}/chat/completions"
        ollama_format = False
    headers = {"Content-Type": "application/json"}
    api_key = os.getenv("OPENAI_COMPATIBLE_API_KEY", "").strip()
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    body: dict[str, object] = {"model": os.getenv("MODEL", "qwen3:4b")}
    if ollama_format:
        body.update({"messages": messages, "stream": False, "options": {"temperature": 0.6}})
    else:
        body.update(
            {
                "messages": messages,
                "temperature": 0.6,
                "max_tokens": 256,
            }
        )
    try:
        async with httpx.AsyncClient(timeout=45) as client:
            response = await client.post(endpoint, json=body, headers=headers)
            response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        logger.warning("Model provider returned HTTP %s.", exc.response.status_code)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The model provider rejected the request.",
        ) from exc
    except httpx.RequestError as exc:
        logger.warning("Model provider request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not reach the model provider.",
        ) from exc

    try:
        payload = response.json()
        if ollama_format:
            content = payload["message"]["content"]
        else:
            content = payload["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The model provider returned an invalid chat response.",
        ) from exc
    if not isinstance(content, str) or not content.strip():
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The model provider returned an empty reply.",
        )
    return content.strip()


@app.get("/")
async def health() -> dict[str, str]:
    return {
        "name": "Ammu API",
        "status": "ok",
        "model_configured": str(bool(os.getenv("OPENAI_COMPATIBLE_BASE_URL", "").strip())).lower(),
        "auth_configured": str(bool(os.getenv("AMMU_API_TOKEN", "").strip())).lower(),
        "microphone": "not_available_in_hosted_api",
    }


@app.post("/api/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    _authorized: Annotated[None, Depends(_authorize)],
) -> ChatResponse:
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend(turn.model_dump() for turn in request.history)
    messages.append({"role": "user", "content": request.text.strip()})
    return ChatResponse(reply=await _request_model(messages))
