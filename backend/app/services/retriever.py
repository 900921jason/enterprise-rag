"""Hybrid retrieval: pgvector (HNSW, cosine) + PostgreSQL full-text, fused with
Reciprocal Rank Fusion, always filtered to the caller's departments.

    RRF(d) = 1 / (k + rank_vector(d)) + 1 / (k + rank_fulltext(d)),  k = 60
"""

import uuid
from dataclasses import dataclass, field
from typing import Literal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.services import llm
from app.services.text import identifier_tsquery, tsquery

Mode = Literal["hybrid", "vector", "fulltext"]


@dataclass
class Hit:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    title: str
    content: str
    page: int | None
    department: str
    vector_rank: int | None = None
    vector_similarity: float | None = None
    text_rank: int | None = None
    score: float = 0.0
    extra: dict = field(default_factory=dict)


def allowed_departments(user_department: str) -> list[str]:
    """A user sees their own department's documents plus public ones."""
    return sorted({user_department, "public"})


_VECTOR_SQL = text("""
    SELECT c.id, c.document_id, d.title, c.content, c.metadata, c.department,
           1 - (c.embedding <=> CAST(:qvec AS vector)) AS similarity
    FROM document_chunks c JOIN documents d ON d.id = c.document_id
    WHERE c.department = ANY(:depts) AND d.status = 'READY'
    ORDER BY c.embedding <=> CAST(:qvec AS vector)
    LIMIT :k
""")

# ts_rank_cd has no IDF, so a chunk that contains an exact identifier from the question
# (E-4012, PN-77410, ETCH-7) gets a fixed bonus that outranks generic word overlap.
_TEXT_SQL = text("""
    SELECT c.id, c.document_id, d.title, c.content, c.metadata, c.department,
           ts_rank_cd(c.search_vector, q)
             + CASE WHEN CAST(:idq AS text) IS NOT NULL
                         AND c.search_vector @@ to_tsquery('simple', CAST(:idq AS text))
                    THEN 1.0 ELSE 0.0 END AS rank
    FROM document_chunks c JOIN documents d ON d.id = c.document_id,
         to_tsquery('simple', :tsq) AS q
    WHERE c.department = ANY(:depts) AND d.status = 'READY' AND c.search_vector @@ q
    ORDER BY rank DESC, c.id
    LIMIT :k
""")


def _vec_literal(v: list[float]) -> str:
    return "[" + ",".join(f"{x:.7f}" for x in v) + "]"


def rrf_fuse(vector_hits: list[Hit], text_hits: list[Hit], k: int, top: int, min_sim: float) -> list[Hit]:
    by_id: dict[uuid.UUID, Hit] = {}
    for rank, h in enumerate(vector_hits, 1):
        h.vector_rank = rank
        by_id[h.chunk_id] = h
    for rank, h in enumerate(text_hits, 1):
        if h.chunk_id in by_id:
            by_id[h.chunk_id].text_rank = rank
        else:
            h.text_rank = rank
            by_id[h.chunk_id] = h
    fused: list[Hit] = []
    for h in by_id.values():
        # Relevance gate: a vector-only hit must be similar enough.
        if h.text_rank is None and (h.vector_similarity or 0.0) < min_sim:
            continue
        h.score = (1 / (k + h.vector_rank) if h.vector_rank else 0.0) + (1 / (k + h.text_rank) if h.text_rank else 0.0)
        fused.append(h)
    fused.sort(key=lambda h: h.score, reverse=True)
    return fused[:top]


def _rows_to_hits(rows, kind: str) -> list[Hit]:
    hits = []
    for r in rows:
        h = Hit(
            chunk_id=r.id,
            document_id=r.document_id,
            title=r.title,
            content=r.content,
            page=(r.metadata or {}).get("page"),
            department=r.department,
        )
        if kind == "vector":
            h.vector_similarity = float(r.similarity)
        hits.append(h)
    return hits


async def search(
    db: AsyncSession,
    query: str,
    user_department: str,
    mode: Mode = "hybrid",
    query_vector: list[float] | None = None,
) -> list[Hit]:
    s = get_settings()
    depts = allowed_departments(user_department)
    vector_hits: list[Hit] = []
    text_hits: list[Hit] = []

    if mode in ("hybrid", "vector"):
        if query_vector is None:
            query_vector = (await llm.embed([query], prefix=llm.QUERY_PREFIX))[0]
        # Keep scanning the HNSW graph until enough rows pass the department filter.
        await db.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
        rows = (
            await db.execute(_VECTOR_SQL, {"qvec": _vec_literal(query_vector), "depts": depts, "k": s.candidate_k})
        ).all()
        vector_hits = _rows_to_hits(rows, "vector")

    if mode in ("hybrid", "fulltext"):
        tsq = tsquery(query)
        if tsq:
            params = {"tsq": tsq, "idq": identifier_tsquery(query), "depts": depts, "k": s.candidate_k}
            rows = (await db.execute(_TEXT_SQL, params)).all()
            text_hits = _rows_to_hits(rows, "text")

    if mode == "vector":
        return rrf_fuse(vector_hits, [], s.rrf_k, s.final_k, s.min_vector_similarity)
    if mode == "fulltext":
        return rrf_fuse([], text_hits, s.rrf_k, s.final_k, 0.0)
    return rrf_fuse(vector_hits, text_hits, s.rrf_k, s.final_k, s.min_vector_similarity)
