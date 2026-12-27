"""Builds small test PDFs in memory so tests and samples never depend on downloads."""

import pymupdf

PAGE_WIDTH = 595  # A4 in points
PAGE_HEIGHT = 842
MARGIN = 56


def make_text_pdf(pages: list[str], *, title: str | None = None) -> bytes:
    """A normal, selectable-text PDF: one string per page (first line becomes a heading)."""
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
        heading, _, body = text.partition("\n")
        y = MARGIN + 18
        if heading.strip():
            page.insert_text((MARGIN, y), heading.strip(), fontsize=16, fontname="helv")
            y += 30
        rect = pymupdf.Rect(MARGIN, y, PAGE_WIDTH - MARGIN, PAGE_HEIGHT - MARGIN)
        remaining = page.insert_textbox(
            rect, body.strip(), fontsize=11, fontname="helv", lineheight=1.45
        )
        if remaining < 0:
            raise ValueError("Sample text does not fit on one page — shorten it.")
    if title:
        doc.set_metadata({"title": title})
    result = doc.tobytes()
    doc.close()
    return result


def make_scanned_pdf(pages: list[str], *, dpi: int = 90) -> bytes:
    """An image-only PDF that simulates a scanned handout (no text layer)."""
    source = pymupdf.open(stream=make_text_pdf(pages), filetype="pdf")
    scanned = pymupdf.open()
    for page in source:
        pixmap = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
        new_page = scanned.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
        new_page.insert_image(new_page.rect, stream=pixmap.tobytes("jpeg"))
    source.close()
    result = scanned.tobytes()
    scanned.close()
    return result


def make_locked_pdf(
    pages: list[str], *, user_pw: str = "secret", owner_pw: str = "owner"
) -> bytes:
    """A password-protected PDF."""
    doc = pymupdf.open(stream=make_text_pdf(pages), filetype="pdf")
    result = doc.tobytes(
        encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=user_pw, owner_pw=owner_pw
    )
    doc.close()
    return result
