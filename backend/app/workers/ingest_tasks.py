"""Background ingestion: parse -> chunk -> embed -> store, then mark READY."""

import uuid
from pathlib import Path

import redis
from sqlalchemy import delete, func, insert

from app.core.config import get_settings
from app.core.logging import log
from app.db.session import sync_session
from app.models.chunk import DocumentChunk
from app.models.document import DocStatus, Document
from app.services import llm
from app.services.cache import bump_generation_sync
from app.services.chunker import chunk_text
from app.services.parser import ParseError, parse
from app.services.text import index_text
from app.workers.celery_app import celery_app


def _set_status(doc_id: uuid.UUID, status: DocStatus, error: str | None = None) -> None:
    with sync_session() as db:
        doc = db.get(Document, doc_id)
        if doc:
            doc.status = status
            doc.error_message = error
            db.commit()


def _store(doc_id: uuid.UUID, title: str, department: str, rows: list[dict], vectors: list[list[float]]) -> int:
    """Replace any previous chunks atomically (idempotent if the task is re-run)."""
    values = [
        {
            "id": uuid.uuid4(),
            "document_id": doc_id,
            "content": r["content"],
            "embedding": v,
            "search_vector": func.to_tsvector("simple", index_text(title + " " + r["content"])),
            "meta": {"page": r["page"], "chunk": r["index"], "source": title},
            "department": department,
        }
        for r, v in zip(rows, vectors, strict=True)
    ]
    with sync_session() as db:
        db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc_id))
        for i in range(0, len(values), 1000):  # PostgreSQL allows 65,535 parameters per statement
            db.execute(insert(DocumentChunk).values(values[i : i + 1000]))
        doc = db.get(Document, doc_id)
        doc.status = DocStatus.READY
        doc.error_message = None
        db.commit()
    return len(values)


@celery_app.task(name="ingest_document", bind=True, max_retries=3)
def ingest_document(self, document_id: str) -> dict:
    s = get_settings()
    doc_id = uuid.UUID(document_id)
    with sync_session() as db:
        doc = db.get(Document, doc_id)
        if doc is None:
            return {"status": "missing"}
        path, title, department = Path(doc.storage_path or ""), doc.title, doc.department.value
        doc.status = DocStatus.PROCESSING
        doc.error_message = None
        db.commit()

    try:
        pages = parse(path, title)
        rows = []
        for page in pages:
            for i, chunk in enumerate(chunk_text(page.text, s.chunk_size, s.chunk_overlap)):
                rows.append({"content": chunk, "page": page.number, "index": i})
        if not rows:
            raise ParseError("document produced no chunks")
        vectors = llm.embed_sync([llm.DOC_PREFIX + r["content"] for r in rows])
        n = _store(doc_id, title, department, rows, vectors)
    except ParseError as e:
        _set_status(doc_id, DocStatus.FAILED, str(e))
        log.warning("ingest_failed", document_id=document_id, error=str(e))
        return {"status": "FAILED", "error": str(e)}
    except Exception as e:  # embedding service or database unavailable etc.: retry with back-off
        reason = f"{type(e).__name__}: {e}".splitlines()[0][:300]  # database errors quote the whole statement
        if self.request.retries < self.max_retries:
            _set_status(doc_id, DocStatus.PENDING, f"retrying: {reason}")
            raise self.retry(exc=e, countdown=10 * 2**self.request.retries) from e
        _set_status(doc_id, DocStatus.FAILED, reason)
        log.error("ingest_failed", document_id=document_id, error=reason)
        return {"status": "FAILED", "error": reason}

    bump_generation_sync(redis.Redis.from_url(s.redis_url), department)
    log.info("ingest_done", document_id=document_id, chunks=n)
    return {"status": "READY", "chunks": n}
