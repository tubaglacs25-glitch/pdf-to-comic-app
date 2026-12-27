import sqlite3
import uuid

from fastapi import APIRouter, Depends, File, UploadFile
from starlette.concurrency import run_in_threadpool

from ..config import settings
from ..db import get_db
from ..errors import ApiError
from ..schemas import DocumentInfo
from ..services.pdf_text import read_pdf
from ..timeutil import utc_now

router = APIRouter(tags=["documents"])


def _describe_size(num_bytes: int) -> str:
    megabytes = num_bytes / (1024 * 1024)
    if megabytes >= 1:
        return f"{megabytes:.0f} MB"
    return f"{num_bytes} bytes"


@router.post("/documents", response_model=DocumentInfo, status_code=201)
async def create_document(
    file: UploadFile = File(...),
    db: sqlite3.Connection = Depends(get_db),
) -> DocumentInfo:
    filename = (file.filename or "").strip() or "document.pdf"
    data = await file.read(settings.max_file_bytes + 1)
    await file.close()

    if not data:
        raise ApiError(422, "invalid_pdf", "That file is empty.")
    if len(data) > settings.max_file_bytes:
        raise ApiError(
            413,
            "too_large",
            f"This PDF is larger than {_describe_size(settings.max_file_bytes)}. "
            "Try compressing it or splitting it.",
        )

    # Text extraction is CPU work, so keep it off the event loop.
    result = await run_in_threadpool(read_pdf, data)

    document_id = str(uuid.uuid4())
    created_at = utc_now()
    with db:
        db.execute(
            """
            INSERT INTO documents
                (id, pdf_hash, filename, page_count, status, pages_without_text, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                document_id,
                result.pdf_hash,
                filename,
                result.page_count,
                "ok",
                result.pages_without_text,
                created_at,
            ),
        )
        db.executemany(
            "INSERT INTO pages (document_id, page_number, text) VALUES (?, ?, ?)",
            [
                (document_id, index + 1, text)
                for index, text in enumerate(result.pages)
            ],
        )

    return DocumentInfo(
        document_id=document_id,
        filename=filename,
        pdf_hash=result.pdf_hash,
        page_count=result.page_count,
        status="ok",
        pages_without_text=result.pages_without_text,
        created_at=created_at,
    )
