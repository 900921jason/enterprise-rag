import asyncio
import os
import re
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import Principal, get_principal, require_uploader
from app.db.session import get_db
from app.models.chunk import DocumentChunk
from app.models.document import DepartmentEnum, DocStatus, Document
from app.services.parser import SUPPORTED
from app.services.retriever import allowed_departments
from app.workers.ingest_tasks import ingest_document

router = APIRouter(prefix="/docs", tags=["documents"])


class DocumentOut(BaseModel):
    id: uuid.UUID
    title: str
    department: str
    status: DocStatus
    error_message: str | None
    uploaded_by: str
    created_at: datetime
    chunks: int = 0


class UploadAccepted(BaseModel):
    document_id: uuid.UUID
    task_id: str
    status: DocStatus


_SAFE = re.compile(r"[^\w.\- 一-鿿]")


def _safe_title(name: str) -> str:
    base = _SAFE.sub("_", Path(name.replace("\\", "/")).name).strip()
    ext = Path(base).suffix
    base = base.removesuffix(ext)[: 200 - len(ext)] + ext  # shorten the name, not the extension
    if not base or base in {".", ".."}:
        raise AppError(422, "DOC_INVALID_NAME", "File name is invalid.")
    return base


@router.post("/upload", status_code=status.HTTP_202_ACCEPTED, response_model=UploadAccepted)
async def upload(
    file: UploadFile = File(...),
    department: DepartmentEnum = Form(...),
    principal: Principal = Depends(require_uploader),
    db: AsyncSession = Depends(get_db),
):
    """Store the file and queue ingestion; returns immediately with a task id."""
    s = get_settings()
    if department.value not in allowed_departments(principal.department):
        raise AppError(403, "FORBIDDEN", "You can only upload to your own department or 'public'.")
    title = _safe_title(file.filename or "")
    if Path(title).suffix.lower() not in SUPPORTED:
        raise AppError(415, "DOC_TYPE_NOT_ALLOWED", f"Supported types: {', '.join(sorted(SUPPORTED))}.")

    limit = s.max_upload_mb * 1024 * 1024
    data = bytearray()
    while chunk := await file.read(1024 * 1024):
        data.extend(chunk)
        if len(data) > limit:
            raise AppError(413, "DOC_TOO_LARGE", f"File exceeds the {s.max_upload_mb} MB limit.")

    doc_id = uuid.uuid4()
    path = Path(s.upload_dir) / f"{doc_id}{Path(title).suffix.lower()}"
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)

    doc = Document(
        id=doc_id,
        title=title,
        department=department,
        status=DocStatus.PENDING,
        uploaded_by=principal.user,
        storage_path=str(path),
    )
    db.add(doc)
    await db.commit()
    try:
        task = await asyncio.to_thread(ingest_document.delay, str(doc_id))
    except Exception as e:  # broker down: do not leave a document stuck in PENDING
        doc.status = DocStatus.FAILED
        doc.error_message = "could not queue ingestion; please re-upload"
        await db.commit()
        raise AppError(503, "QUEUE_UNAVAILABLE", "Ingestion queue is unavailable, try again later.") from e
    doc.task_id = task.id
    await db.commit()
    return UploadAccepted(document_id=doc_id, task_id=task.id, status=DocStatus.PENDING)


@router.get("", response_model=list[DocumentOut])
async def list_documents(
    limit: int = Query(100, ge=1, le=500),
    principal: Principal = Depends(get_principal),
    db: AsyncSession = Depends(get_db),
):
    counts = select(DocumentChunk.document_id, func.count().label("n")).group_by(DocumentChunk.document_id).subquery()
    rows = (
        await db.execute(
            select(Document, func.coalesce(counts.c.n, 0))
            .outerjoin(counts, counts.c.document_id == Document.id)
            .where(Document.department.in_(allowed_departments(principal.department)))
            .order_by(Document.created_at.desc())
            .limit(limit)
        )
    ).all()
    return [
        DocumentOut(
            id=d.id,
            title=d.title,
            department=d.department.value,
            status=d.status,
            error_message=d.error_message,
            uploaded_by=d.uploaded_by,
            created_at=d.created_at,
            chunks=n,
        )
        for d, n in rows
    ]


@router.get("/{document_id}", response_model=DocumentOut)
async def get_document(
    document_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    db: AsyncSession = Depends(get_db),
):
    d = await db.get(Document, document_id)
    if d is None or d.department.value not in allowed_departments(principal.department):
        raise AppError(404, "DOC_NOT_FOUND", "Document not found.")
    n = await db.scalar(select(func.count()).where(DocumentChunk.document_id == d.id))
    return DocumentOut(
        id=d.id,
        title=d.title,
        department=d.department.value,
        status=d.status,
        error_message=d.error_message,
        uploaded_by=d.uploaded_by,
        created_at=d.created_at,
        chunks=n or 0,
    )
