"""Exam summaries: short takeaways, each with a verified page citation.

The summary is stored once per (comic, level). The model answer is cached by
(pdf_hash, whole page range, mode, level, prompt+model) so switching levels
and coming back is instant and never repeats the call.

Quotes go through the same verifier as concepts: found on the cited page ->
``verified``; found on another page -> page fixed, ``corrected_page``; AI
quotes found nowhere get one retry, and a takeaway whose quote still cannot
be confirmed keeps its text but loses the quote and becomes ``unverified``.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from ..errors import ApiError
from ..timeutil import utc_now
from . import cache, citations, prompts
from .concepts import document_pages, get_comic, require_level
from .llm import LLMClient, generate_checked

logger = logging.getLogger("comic_study.summaries")

MODE = "summary"
UNVERIFIED = "unverified"


class _ModelTakeaway(BaseModel):
    """Shape of one takeaway as returned by the model."""

    model_config = ConfigDict(extra="ignore")

    text: str
    page_number: int
    quote: str


def _clean(value: Any) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def dropped_quote_note(page_number: int) -> str:
    return f"Quote not confirmed on page {page_number}, so it was removed."


def validate_model_takeaways(
    payload: dict[str, Any], pages: list[tuple[int, str]]
) -> list[dict[str, Any]]:
    """Turn raw model JSON into clean takeaways, or raise ``ValueError``.

    Unusable items (blank text, a page without text, a quote that breaks the
    word or length rules, duplicate text) are dropped. Too few usable items
    counts as bad output, which triggers the single retry.
    """
    raw_items = payload.get("takeaways")
    if not isinstance(raw_items, list):
        raise ValueError("'takeaways' is missing or not a list")

    pages_with_text = {number for number, text in pages if text.strip()}
    cleaned: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw_items:
        try:
            takeaway = _ModelTakeaway.model_validate(item)
        except ValidationError:
            continue
        text = _clip(_clean(takeaway.text), prompts.MAX_TAKEAWAY_CHARS)
        quote = _clean(takeaway.quote)
        if not text or not quote:
            continue
        if takeaway.page_number not in pages_with_text:
            continue
        if (
            len(quote) > prompts.MAX_QUOTE_CHARS
            or len(quote.split()) > prompts.MAX_QUOTE_WORDS
        ):
            continue
        marker = text.casefold()
        if marker in seen:
            continue
        seen.add(marker)
        cleaned.append(
            {"text": text, "page_number": takeaway.page_number, "quote": quote}
        )
        if len(cleaned) >= prompts.MAX_TAKEAWAYS:
            break

    if len(cleaned) < prompts.MIN_TAKEAWAYS:
        raise ValueError(f"only {len(cleaned)} usable takeaway(s)")
    return cleaned


def _verify_takeaways(
    takeaways: list[dict[str, Any]],
    pages: list[tuple[int, str]],
    llm: LLMClient | None,
) -> list[dict[str, Any]]:
    index = citations.PageIndex(pages)
    verified: list[dict[str, Any]] = []
    retry_slots: list[int] = []
    retry_items: list[dict[str, Any]] = []

    for takeaway in takeaways:
        check = citations.check_quote(index, takeaway["quote"], takeaway["page_number"])
        entry: dict[str, Any] = {
            "text": takeaway["text"],
            "page_number": check.page_number,
            "quote": takeaway["quote"],
            "citation_status": check.status,
            "citation_note": check.note,
        }
        if check.status == citations.FLAGGED:
            if llm is not None:
                retry_slots.append(len(verified))
                retry_items.append(
                    {
                        "label": f'Takeaway "{takeaway["text"][:60]}"',
                        "quote": takeaway["quote"],
                        "page_number": takeaway["page_number"],
                    }
                )
            else:
                entry["quote"] = None
                entry["citation_status"] = UNVERIFIED
                entry["citation_note"] = dropped_quote_note(takeaway["page_number"])
        verified.append(entry)

    if retry_items and llm is not None:
        fixes = citations.request_quote_fixes(llm, index, retry_items)
        for position, slot in enumerate(retry_slots):
            fix = fixes.get(position)
            entry = verified[slot]
            if fix is None:
                entry["quote"] = None
                entry["citation_status"] = UNVERIFIED
                entry["citation_note"] = dropped_quote_note(entry["page_number"])
            else:
                entry["quote"] = fix.quote
                entry["page_number"] = fix.page_number
                entry["citation_status"] = fix.status
                entry["citation_note"] = fix.note
    return verified


def get_summary(db: sqlite3.Connection, comic_id: str, level: str) -> dict[str, Any] | None:
    row = db.execute(
        "SELECT takeaways_json, created_at FROM summaries WHERE comic_id = ? AND level = ?",
        (comic_id, level),
    ).fetchone()
    if row is None:
        return None
    try:
        takeaways = json.loads(row["takeaways_json"])
    except json.JSONDecodeError:
        takeaways = []
    return {
        "takeaways": takeaways if isinstance(takeaways, list) else [],
        "created_at": row["created_at"],
    }


def _store_summary(
    db: sqlite3.Connection,
    comic_id: str,
    level: str,
    takeaways: list[dict[str, Any]],
    created_at: str,
) -> None:
    with db:
        db.execute(
            """
            INSERT INTO summaries (comic_id, level, takeaways_json, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(comic_id, level) DO UPDATE SET
                takeaways_json = excluded.takeaways_json,
                created_at     = excluded.created_at
            """,
            (comic_id, level, json.dumps(takeaways, ensure_ascii=False), created_at),
        )


def generate_summary(
    db: sqlite3.Connection, comic_id: str, level: str, llm: LLMClient
) -> dict[str, Any]:
    """Return the exam takeaways for one level (stored, LLM-cached, or fresh)."""
    require_level(level)
    comic = get_comic(db, comic_id)

    existing = get_summary(db, comic_id, level)
    if existing is not None:
        return {
            "comic_id": comic_id,
            "level": level,
            "takeaways": existing["takeaways"],
            "created_at": existing["created_at"],
            "cached": True,
        }

    document = db.execute(
        "SELECT * FROM documents WHERE id = ?", (comic["document_id"],)
    ).fetchone()
    if document is None:
        raise ApiError(404, "not_found", "We couldn't find the PDF for this comic.")
    pages = document_pages(db, document["id"])
    if not pages:
        raise ApiError(422, "needs_ocr", "This PDF has no readable text to summarise.")

    page_range = f"1-{comic['page_count']}"
    key = cache.cache_key(
        pdf_hash=document["pdf_hash"],
        page_range=page_range,
        mode=MODE,
        level=level,
        prompt_version=f"{prompts.PROMPT_VERSION}:{llm.model}",
    )

    raw: list[dict[str, Any]] | None = None
    cached = False
    cached_payload = cache.get_cached(db, key)
    if cached_payload is not None:
        try:
            raw = validate_model_takeaways(cached_payload, pages)
        except ValueError as exc:
            logger.warning("Ignored unusable summary cache entry %s: %s", key, exc)
        else:
            cached = True

    if raw is None:
        raw = generate_checked(
            llm,
            system=prompts.summary_system_prompt(level),
            user=prompts.summary_user_prompt(document["filename"], pages),
            schema=prompts.SUMMARY_JSON_SCHEMA,
            parse=lambda payload: validate_model_takeaways(payload, pages),
            retry_note=prompts.SUMMARY_RETRY_NOTE,
        )
        cache.store_cached(
            db,
            key,
            mode=MODE,
            level=level,
            page_range=page_range,
            response={"takeaways": raw},
            model=llm.model,
        )

    takeaways = _verify_takeaways(raw, pages, llm)
    created_at = utc_now()
    _store_summary(db, comic_id, level, takeaways, created_at)
    return {
        "comic_id": comic_id,
        "level": level,
        "takeaways": takeaways,
        "created_at": created_at,
        "cached": cached,
    }
