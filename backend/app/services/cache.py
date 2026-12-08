"""Redis cache for answers to repeated questions.

Key = hash(visible departments, their document "generation", masked query).
Every successful ingestion bumps the department's generation, so cached
answers are never served after the underlying documents change.
"""

import hashlib
import json
import re

from app.core.config import get_settings
from app.core.redis import get_redis


def _normalise(q: str) -> str:
    return re.sub(r"\s+", " ", q.strip().lower())


async def _generations(depts: list[str]) -> list[str]:
    vals = await get_redis().mget([f"rag:gen:{d}" for d in depts])
    return [v or "0" for v in vals]


async def cache_key(depts: list[str], masked_query: str) -> str:
    gens = await _generations(depts)
    raw = json.dumps([depts, gens, _normalise(masked_query)], ensure_ascii=False)
    return "rag:answer:" + hashlib.sha256(raw.encode()).hexdigest()


async def get(key: str) -> dict | None:
    raw = await get_redis().get(key)
    return json.loads(raw) if raw else None


async def put(key: str, value: dict) -> None:
    await get_redis().set(key, json.dumps(value, ensure_ascii=False), ex=get_settings().cache_ttl_s)


def bump_generation_sync(redis_client, department: str) -> None:
    redis_client.incr(f"rag:gen:{department}")
