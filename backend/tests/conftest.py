"""Test fixtures: real PostgreSQL (with pgvector) and Redis, no mocks for storage.

The LLM is the only thing replaced: embeddings are deterministic synthetic
vectors and the chat model is a stub, so tests are fast and reproducible and
do not need Ollama.
"""

import os
import re

_base_url = os.environ["DATABASE_URL"]
TEST_DB_URL = re.sub(r"/([^/?]+)(\?|$)", r"/\1_test\2", _base_url, count=1)
os.environ["DATABASE_URL"] = TEST_DB_URL
os.environ["REDIS_URL"] = re.sub(r"/\d+$", "/15", os.environ.get("REDIS_URL", "redis://redis:6379/0"))
os.environ.setdefault("UPLOAD_DIR", "/tmp/rag-test-uploads")  # noqa: S108 - test-only path
os.environ["RATE_LIMIT_PER_MINUTE"] = "100000"

import asyncio  # noqa: E402
import hashlib  # noqa: E402
import math  # noqa: E402
import uuid  # noqa: E402

import asyncpg  # noqa: E402
import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import func, insert, text  # noqa: E402

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.redis import get_redis  # noqa: E402
from app.core.security import issue_token  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models.chunk import DocumentChunk  # noqa: E402
from app.models.document import DepartmentEnum, DocStatus, Document  # noqa: E402
from app.services import llm  # noqa: E402
from app.services.text import index_text  # noqa: E402

DIM = get_settings().embedding_dim


def fake_vector(topic: str) -> list[float]:
    """Deterministic unit vector per topic: same topic -> similarity 1, different -> ~0."""
    seed = hashlib.sha256(topic.encode()).digest()
    v = [((seed[i % 32] * (i + 7)) % 251) / 125.0 - 1.0 for i in range(DIM)]
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v]


@pytest.fixture(scope="session", autouse=True)
async def _database():
    dsn = TEST_DB_URL.replace("postgresql+asyncpg://", "postgresql://")
    dbname = dsn.rsplit("/", 1)[1].split("?")[0]
    admin = await asyncpg.connect(dsn.rsplit("/", 1)[0] + "/postgres")
    if not await admin.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", dbname):
        await admin.execute(f'CREATE DATABASE "{dbname}"')
    await admin.close()
    cfg = Config("alembic.ini")
    cfg.attributes["database_url"] = TEST_DB_URL
    await asyncio.to_thread(command.upgrade, cfg, "head")
    yield
    await engine.dispose()


@pytest.fixture(autouse=True)
async def _clean_state():
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE chat_logs, document_chunks, documents CASCADE"))
    await get_redis().flushdb()
    os.makedirs(get_settings().upload_dir, exist_ok=True)
    yield


@pytest.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


def auth(dept: str, upload: bool = False) -> dict:
    return {"Authorization": f"Bearer {issue_token(f'test-{dept}', dept, upload)}"}


async def add_document(title: str, dept: str, chunks: list[tuple[str, str]]) -> uuid.UUID:
    """Insert a READY document whose chunks are (content, topic) pairs."""
    doc_id = uuid.uuid4()
    async with SessionLocal() as db:
        db.add(Document(id=doc_id, title=title, department=DepartmentEnum(dept), status=DocStatus.READY,
                        uploaded_by="test"))  # fmt: skip
        await db.flush()
        await db.execute(
            insert(DocumentChunk).values([
                {"id": uuid.uuid4(), "document_id": doc_id, "content": c, "embedding": fake_vector(t),
                 "search_vector": func.to_tsvector("simple", index_text(title + " " + c)),
                 "meta": {"page": 1, "chunk": i, "source": title}, "department": dept}
                for i, (c, t) in enumerate(chunks)
            ])
        )  # fmt: skip
        await db.commit()
    return doc_id


@pytest.fixture
def fake_llm(monkeypatch):
    """Embeddings keyed by topic words in the query; chat echoes the first source."""
    calls = {"chat": 0, "last_messages": None}
    topics = ["salary", "deploy", "budget", "vpn"]

    async def embed(texts, prefix=""):
        out = []
        for t in texts:
            topic = next((k for k in topics if k in t.lower()), t)
            out.append(fake_vector(topic))
        return out

    async def stream_chat(messages):
        calls["chat"] += 1
        calls["last_messages"] = messages
        for piece in ["根據資料", "，答案如下 [1]。"]:
            yield piece

    monkeypatch.setattr(llm, "embed", embed)
    monkeypatch.setattr(llm, "stream_chat", stream_chat)
    return calls
