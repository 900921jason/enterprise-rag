"""Embedding and chat-completion clients for Ollama (local) and OpenAI.

Both providers are called over plain HTTP with httpx, so there is no SDK
lock-in and streaming works the same way for both.
"""

import json
from collections.abc import AsyncIterator

import httpx

from app.core.config import get_settings


class LLMError(Exception):
    pass


def _openai_headers() -> dict:
    key = get_settings().openai_api_key
    if not key:
        raise LLMError("OPENAI_API_KEY is not set")
    return {"Authorization": f"Bearer {key}"}


def _check_dim(vectors: list[list[float]]) -> list[list[float]]:
    dim = get_settings().embedding_dim
    for v in vectors:
        if len(v) != dim:
            raise LLMError(f"embedding model returned {len(v)} dimensions, EMBEDDING_DIM is {dim}")
    return vectors


# ---------------------------------------------------------------- embeddings


def embed_sync(texts: list[str]) -> list[list[float]]:
    """Used by the Celery worker."""
    s = get_settings()
    out: list[list[float]] = []
    with httpx.Client(timeout=s.llm_timeout_s) as client:
        for i in range(0, len(texts), s.embed_batch_size):
            batch = texts[i : i + s.embed_batch_size]
            if s.llm_provider == "ollama":
                r = client.post(f"{s.ollama_base_url}/api/embed", json={"model": s.embedding_model, "input": batch})
                r.raise_for_status()
                out.extend(r.json()["embeddings"])
            else:
                r = client.post(
                    f"{s.openai_base_url}/embeddings",
                    json={"model": s.embedding_model, "input": batch},
                    headers=_openai_headers(),
                )
                r.raise_for_status()
                out.extend(d["embedding"] for d in sorted(r.json()["data"], key=lambda d: d["index"]))
    return _check_dim(out)


async def embed(texts: list[str], prefix: str = "") -> list[list[float]]:
    s = get_settings()
    texts = [prefix + t for t in texts]
    async with httpx.AsyncClient(timeout=s.llm_timeout_s) as client:
        try:
            if s.llm_provider == "ollama":
                r = await client.post(
                    f"{s.ollama_base_url}/api/embed", json={"model": s.embedding_model, "input": texts}
                )
                r.raise_for_status()
                return _check_dim(r.json()["embeddings"])
            r = await client.post(
                f"{s.openai_base_url}/embeddings",
                json={"model": s.embedding_model, "input": texts},
                headers=_openai_headers(),
            )
            r.raise_for_status()
            return _check_dim([d["embedding"] for d in sorted(r.json()["data"], key=lambda d: d["index"])])
        except httpx.HTTPError as e:
            raise LLMError(f"embedding request failed: {e}") from e


# Some embedding models are trained with task prefixes (nomic-embed-text); most are not.
_PREFIXES = {"nomic-embed-text": ("search_query: ", "search_document: ")}
QUERY_PREFIX, DOC_PREFIX = _PREFIXES.get(get_settings().embedding_model.split(":")[0], ("", ""))


# ---------------------------------------------------------------- chat


async def stream_chat(messages: list[dict]) -> AsyncIterator[str]:
    """Yield answer text as it is generated."""
    s = get_settings()
    timeout = httpx.Timeout(s.llm_timeout_s, connect=10.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        try:
            if s.llm_provider == "ollama":
                body = {
                    "model": s.chat_model,
                    "messages": messages,
                    "stream": True,
                    "options": {"temperature": s.llm_temperature, "num_predict": s.llm_max_tokens},
                }
                async with client.stream("POST", f"{s.ollama_base_url}/api/chat", json=body) as r:
                    r.raise_for_status()
                    async for line in r.aiter_lines():
                        if not line:
                            continue
                        data = json.loads(line)
                        if data.get("error"):
                            raise LLMError(data["error"])
                        piece = data.get("message", {}).get("content", "")
                        if piece:
                            yield piece
                        if data.get("done"):
                            break
            else:
                body = {
                    "model": s.chat_model,
                    "messages": messages,
                    "stream": True,
                    "temperature": s.llm_temperature,
                    "max_tokens": s.llm_max_tokens,
                }
                async with client.stream(
                    "POST", f"{s.openai_base_url}/chat/completions", json=body, headers=_openai_headers()
                ) as r:
                    r.raise_for_status()
                    async for line in r.aiter_lines():
                        if not line.startswith("data: "):
                            continue
                        payload = line[6:]
                        if payload == "[DONE]":
                            break
                        delta = json.loads(payload)["choices"][0]["delta"].get("content")
                        if delta:
                            yield delta
        except httpx.HTTPError as e:
            raise LLMError(f"chat request failed: {e}") from e
