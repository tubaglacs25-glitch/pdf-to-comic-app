import pytest

from app.errors import ApiError
from app.services.pdf_text import read_pdf
from scripts.pdf_factory import make_locked_pdf, make_scanned_pdf, make_text_pdf

BODY = (
    "Chlorophyll is the green pigment that absorbs light energy and transfers it "
    "to the reaction centre in the chloroplast. "
) * 4
PAGE = f"Photosynthesis\n\n{BODY}"


def test_reads_pages_in_order():
    result = read_pdf(make_text_pdf([PAGE + "First page tail.", PAGE + "Second page tail."]))

    assert result.page_count == 2
    assert len(result.pages) == 2
    assert "First page tail." in result.pages[0]
    assert "Second page tail." in result.pages[1]
    assert "Second page tail." not in result.pages[0]
    assert result.pages_without_text == 0
    assert len(result.pdf_hash) == 64


def test_hash_is_stable_for_same_bytes():
    data = make_text_pdf([PAGE])
    assert read_pdf(data).pdf_hash == read_pdf(data).pdf_hash


def test_rejects_bytes_without_pdf_header():
    with pytest.raises(ApiError) as err:
        read_pdf(b"hello, this is plain text, not a pdf")
    assert (err.value.status_code, err.value.code) == (415, "invalid_pdf")


def test_rejects_garbage_with_pdf_header():
    with pytest.raises(ApiError) as err:
        read_pdf(b"%PDF-1.7\nthis is not really a pdf")
    assert (err.value.status_code, err.value.code) == (415, "invalid_pdf")


def test_rejects_too_many_pages():
    with pytest.raises(ApiError) as err:
        read_pdf(make_text_pdf([PAGE] * 21))
    assert (err.value.status_code, err.value.code) == (422, "too_many_pages")
    assert err.value.details == {"page_count": 21, "max_pages": 20}


def test_allows_exactly_twenty_pages():
    assert read_pdf(make_text_pdf([PAGE] * 20)).page_count == 20


def test_rejects_password_protected_pdf():
    with pytest.raises(ApiError) as err:
        read_pdf(make_locked_pdf([PAGE]))
    assert (err.value.status_code, err.value.code) == (422, "password_protected")


def test_flags_image_only_scan():
    with pytest.raises(ApiError) as err:
        read_pdf(make_scanned_pdf([PAGE, PAGE]))
    assert (err.value.status_code, err.value.code) == (422, "needs_ocr")


def test_blank_pages_are_counted_but_not_fatal():
    result = read_pdf(make_text_pdf([PAGE, "", PAGE]))

    assert result.page_count == 3
    assert result.pages[1] == ""
    assert result.pages_without_text == 1
