import hashlib
import re
from dataclasses import dataclass, field

import pymupdf

from ..config import settings
from ..errors import ApiError

MIN_READABLE_CHARS_PER_PAGE = 25
MIN_TOTAL_READABLE_CHARS = 2000
MAX_READABLE_PAGE_SHARE = 0.5


@dataclass
class PdfReadResult:
    pdf_hash: str
    page_count: int
    pages: list[str] = field(default_factory=list)
    pages_without_text: int = 0


def _clean_page_text(raw: str) -> str:
    text = raw.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in text.split("\n")]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def read_pdf(data: bytes) -> PdfReadResult:
    """Extract per-page text from PDF bytes. Raises ApiError for every rejection case."""
    if not data.startswith(b"%PDF-"):
        raise ApiError(
            415,
            "invalid_pdf",
            "That file doesn't look like a PDF. Please upload a real PDF.",
        )
    pdf_hash = hashlib.sha256(data).hexdigest()
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:
        raise ApiError(
            415, "invalid_pdf", "We couldn't open this PDF. It may be damaged."
        )

    with doc:
        if doc.needs_pass:
            raise ApiError(
                422,
                "password_protected",
                "This PDF is password-protected. Remove the password, then upload it again.",
            )
        page_count = doc.page_count
        if page_count == 0:
            raise ApiError(415, "invalid_pdf", "This PDF has no pages.")
        if page_count > settings.max_pages:
            raise ApiError(
                422,
                "too_many_pages",
                f"This PDF has {page_count} pages. The limit is {settings.max_pages} — "
                "split it and upload one part at a time.",
                details={"page_count": page_count, "max_pages": settings.max_pages},
            )
        pages: list[str] = []
        for page in doc:
            try:
                raw = page.get_text("text") or ""
            except Exception:
                raw = ""
            pages.append(_clean_page_text(raw))

    readable_pages = sum(
        1 for text in pages if len(text) >= MIN_READABLE_CHARS_PER_PAGE
    )
    total_chars = sum(len(text) for text in pages)
    looks_scanned = readable_pages == 0 or (
        readable_pages < page_count * MAX_READABLE_PAGE_SHARE
        and total_chars < MIN_TOTAL_READABLE_CHARS
    )
    if looks_scanned:
        raise ApiError(
            422,
            "needs_ocr",
            "We couldn't find selectable text in this PDF — it looks like a scan. "
            "Run it through OCR first, then upload it again.",
            details={"readable_pages": readable_pages, "page_count": page_count},
        )

    return PdfReadResult(
        pdf_hash=pdf_hash,
        page_count=page_count,
        pages=pages,
        pages_without_text=page_count - readable_pages,
    )
