from app.config import settings
from app.db import connect
from scripts.pdf_factory import make_locked_pdf, make_scanned_pdf, make_text_pdf

BODY = (
    "Mitosis produces two genetically identical daughter cells. "
    "The cycle has four phases: prophase, metaphase, anaphase and telophase. "
) * 4
PAGE = f"Cell Division\n\n{BODY}"


def upload(client, data: bytes, filename="notes.pdf", content_type="application/pdf"):
    return client.post("/api/documents", files={"file": (filename, data, content_type)})


def document_count() -> int:
    conn = connect()
    try:
        return conn.execute("SELECT COUNT(*) AS n FROM documents").fetchone()["n"]
    finally:
        conn.close()


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert isinstance(body["llm_configured"], bool)


def test_upload_stores_document_and_pages(client):
    pdf = make_text_pdf(
        [PAGE + " Page one tail.", PAGE + " Page two tail.", ""],
        title="Mitosis notes",
    )
    response = upload(client, pdf, filename="mitosis-notes.pdf")

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["filename"] == "mitosis-notes.pdf"
    assert body["page_count"] == 3
    assert body["pages_without_text"] == 1
    assert body["status"] == "ok"
    assert len(body["pdf_hash"]) == 64

    conn = connect()
    try:
        document = conn.execute(
            "SELECT * FROM documents WHERE id = ?", (body["document_id"],)
        ).fetchone()
        pages = conn.execute(
            "SELECT page_number, text FROM pages WHERE document_id = ? ORDER BY page_number",
            (body["document_id"],),
        ).fetchall()
    finally:
        conn.close()

    assert document is not None and document["status"] == "ok"
    assert [page["page_number"] for page in pages] == [1, 2, 3]
    assert "Page one tail." in pages[0]["text"]
    assert "Page two tail." in pages[1]["text"]
    assert pages[2]["text"] == ""


def test_scanned_pdf_returns_needs_ocr_and_stores_nothing(client):
    before = document_count()
    response = upload(client, make_scanned_pdf([PAGE]))

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "needs_ocr"
    assert error["message"]
    assert document_count() == before


def test_too_many_pages_returns_limits(client):
    response = upload(client, make_text_pdf([PAGE] * 21))

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "too_many_pages"
    assert error["details"] == {"page_count": 21, "max_pages": 20}


def test_password_protected_pdf(client):
    response = upload(client, make_locked_pdf([PAGE]))

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "password_protected"


def test_non_pdf_upload(client):
    response = upload(client, b"just some notes", filename="notes.txt", content_type="text/plain")

    assert response.status_code == 415
    assert response.json()["error"]["code"] == "invalid_pdf"


def test_empty_upload(client):
    response = upload(client, b"")

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_pdf"


def test_oversized_upload(client, monkeypatch):
    monkeypatch.setattr(settings, "max_file_bytes", 512)
    response = upload(client, make_text_pdf([PAGE]))

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "too_large"


def test_missing_file_field(client):
    response = client.post("/api/documents")

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_unknown_route_uses_error_envelope(client):
    response = client.get("/api/does-not-exist")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
