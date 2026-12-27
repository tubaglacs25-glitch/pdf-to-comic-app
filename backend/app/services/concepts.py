"""Comics, concept extraction, concept edits and quote verification.

Generation sends only the PDF's extracted text to the LLM, validates the
answer, caches it by (pdf_hash, page_range, mode, level, prompt+model version)
and stores one row per concept for the requested level. Every stored quote is
then checked against the page text (``services.citations``) so concepts come
back ``verified``, ``corrected_page`` or ``flagged``.
"""

from __future__ import annotations

import logging
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from ..config import settings
from ..errors import ApiError
from ..schemas import ConceptCreateRequest, ConceptUpdateRequest
from ..timeutil import utc_now
from . import cache, citations, prompts
from .llm import LLMClient, generate_checked

logger = logging.getLogger("comic_study.concepts")

MODE = "concepts"
SOURCE_AI = "ai"
SOURCE_USER = "user"
UNCHECKED = "unverified"
DEFAULT_IMPORTANCE = "supporting"

IMPORTANCE_ALIASES = {
    "core": "core",
    "key": "core",
    "essential": "core",
    "main": "core",
    "must-know": "core",
    "must know": "core",
    "supporting": "supporting",
    "support": "supporting",
    "important": "supporting",
    "secondary": "supporting",
    "detail": "detail",
    "details": "detail",
    "nice-to-know": "detail",
    "nice to know": "detail",
    "extra": "detail",
}

EDITABLE_FIELDS = (
    "title",
    "simple_meaning",
    "literal_meaning",
    "page_number",
    "quote",
    "importance",
)

_SELECT = """
    SELECT id, comic_id, level, position, title, simple_meaning, literal_meaning,
           page_number, quote, importance, source, citation_status, citation_note,
           created_at
    FROM concepts
"""


class _ModelConcept(BaseModel):
    """Shape of one concept as returned by the model (checked, then cleaned)."""

    model_config = ConfigDict(extra="ignore")

    title: str
    simple_meaning: str
    literal_meaning: str
    page_number: int
    quote: str
    importance: Any = None


def _clean_text(value: Any) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def _normalise_importance(value: Any) -> str:
    key = _clean_text(value).lower()
    return IMPORTANCE_ALIASES.get(key, DEFAULT_IMPORTANCE)


def validate_model_concepts(
    payload: dict[str, Any], pages: list[tuple[int, str]], max_concepts: int
) -> tuple[str, list[dict[str, Any]]]:
    """Turn raw model JSON into clean concepts, or raise ``ValueError``.

    Unusable items (blank fields, a page that has no text, a quote longer than
    the rules allow, duplicates) are dropped. Fewer than the minimum number of
    usable concepts counts as bad output, which triggers the single retry.
    """
    raw_concepts = payload.get("concepts")
    if not isinstance(raw_concepts, list):
        raise ValueError("'concepts' is missing or not a list")

    pages_with_text = {number for number, text in pages if text.strip()}
    title = _clip(_clean_text(payload.get("title")), prompts.MAX_TITLE_CHARS) or "Untitled comic"
    cleaned: list[dict[str, Any]] = []
    seen_titles: set[str] = set()

    for item in raw_concepts:
        try:
            concept = _ModelConcept.model_validate(item)
        except ValidationError:
            continue
        concept_title = _clip(_clean_text(concept.title), prompts.MAX_TITLE_CHARS)
        simple = _clip(_clean_text(concept.simple_meaning), prompts.MAX_SIMPLE_CHARS)
        literal = _clip(_clean_text(concept.literal_meaning), prompts.MAX_LITERAL_CHARS)
        quote = _clean_text(concept.quote)
        if not concept_title or not simple or not literal or not quote:
            continue
        if concept.page_number not in pages_with_text:
            continue
        if len(quote) > prompts.MAX_QUOTE_CHARS or len(quote.split()) > prompts.MAX_QUOTE_WORDS:
            continue
        marker = concept_title.casefold()
        if marker in seen_titles:
            continue
        seen_titles.add(marker)
        cleaned.append(
            {
                "title": concept_title,
                "simple_meaning": simple,
                "literal_meaning": literal,
                "page_number": concept.page_number,
                "quote": quote,
                "importance": _normalise_importance(concept.importance),
            }
        )
        if len(cleaned) >= max_concepts:
            break

    if len(cleaned) < prompts.MIN_CONCEPTS:
        raise ValueError(f"only {len(cleaned)} usable concept(s)")
    return title, cleaned


# --------------------------------------------------------------------------
# Comics
# --------------------------------------------------------------------------


def _default_title(filename: str) -> str:
    stem = Path(filename).stem.replace("_", " ").replace("-", " ").strip()
    stem = " ".join(stem.split())
    if not stem:
        return "Untitled comic"
    return (stem[0].upper() + stem[1:])[: prompts.MAX_TITLE_CHARS]


def comic_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "document_id": row["document_id"],
        "title": row["title"],
        "page_count": row["page_count"],
        "created_at": row["created_at"],
    }


def get_comic(db: sqlite3.Connection, comic_id: str) -> sqlite3.Row:
    row = db.execute("SELECT * FROM comics WHERE id = ?", (comic_id,)).fetchone()
    if row is None:
        raise ApiError(404, "not_found", "We couldn't find that comic.")
    return row


def create_comic(db: sqlite3.Connection, document_id: str) -> dict[str, Any]:
    document = db.execute(
        "SELECT * FROM documents WHERE id = ?", (document_id,)
    ).fetchone()
    if document is None:
        raise ApiError(404, "not_found", "We couldn't find that PDF. Upload it again and retry.")
    comic_id = str(uuid.uuid4())
    title = _default_title(document["filename"])
    created_at = utc_now()
    with db:
        db.execute(
            """
            INSERT INTO comics (id, document_id, title, page_count, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (comic_id, document_id, title, document["page_count"], created_at),
        )
    return {
        "id": comic_id,
        "document_id": document_id,
        "title": title,
        "page_count": document["page_count"],
        "created_at": created_at,
    }


def require_level(level: str) -> None:
    if level not in prompts.LEVELS:
        raise ApiError(
            422, "validation_error", "Pick a reading level: eli2, little or revising."
        )


# --------------------------------------------------------------------------
# Concept generation
# --------------------------------------------------------------------------


def document_pages(db: sqlite3.Connection, document_id: str) -> list[tuple[int, str]]:
    rows = db.execute(
        "SELECT page_number, text FROM pages WHERE document_id = ? ORDER BY page_number",
        (document_id,),
    ).fetchall()
    # Blank pages are skipped so the model can never cite them.
    return [(row["page_number"], row["text"]) for row in rows if row["text"].strip()]


def _verify_concept_rows(
    db: sqlite3.Connection,
    rows: list[sqlite3.Row],
    pages: list[tuple[int, str]],
    llm: LLMClient | None = None,
) -> None:
    """Check the quotes on these concept rows and save the outcome.

    Found on the cited page -> ``verified``; found on another page -> that
    page number replaces the cited one and the row becomes ``corrected_page``.
    With an LLM available, AI-written quotes that are found nowhere are
    re-asked once with the text of their cited pages. Anything still
    unconfirmed, and every unconfirmed user-written quote, is kept as written
    and marked ``flagged``.
    """
    if not rows:
        return
    index = citations.PageIndex(pages)
    updates: list[tuple[int, str, str, str | None, str]] = []
    retry_rows: list[sqlite3.Row] = []
    retry_items: list[dict[str, Any]] = []

    for row in rows:
        check = citations.check_quote(index, row["quote"], row["page_number"])
        if check.status != citations.FLAGGED:
            updates.append(
                (check.page_number, row["quote"], check.status, check.note, row["id"])
            )
        elif llm is not None and row["source"] == SOURCE_AI:
            retry_rows.append(row)
            retry_items.append(
                {
                    "label": f'Concept "{row["title"]}"',
                    "quote": row["quote"],
                    "page_number": row["page_number"],
                }
            )
        else:
            updates.append(
                (
                    row["page_number"],
                    row["quote"],
                    citations.FLAGGED,
                    check.note,
                    row["id"],
                )
            )

    if retry_items and llm is not None:
        fixes = citations.request_quote_fixes(llm, index, retry_items)
        for position, row in enumerate(retry_rows):
            fix = fixes.get(position)
            if fix is None:
                updates.append(
                    (
                        row["page_number"],
                        row["quote"],
                        citations.FLAGGED,
                        citations.flagged_note(row["page_number"]),
                        row["id"],
                    )
                )
            else:
                updates.append(
                    (fix.page_number, fix.quote, fix.status, fix.note, row["id"])
                )

    with db:
        for page_number, quote, status, note, concept_id in updates:
            db.execute(
                """
                UPDATE concepts
                SET page_number = ?, quote = ?, citation_status = ?, citation_note = ?
                WHERE id = ?
                """,
                (page_number, quote, status, note, concept_id),
            )


def _verify_unverified_concepts(
    db: sqlite3.Connection,
    comic: sqlite3.Row,
    level: str,
    llm: LLMClient | None,
) -> None:
    rows = db.execute(
        _SELECT
        + " WHERE comic_id = ? AND level = ? AND citation_status = ? ORDER BY position, created_at",
        (comic["id"], level, UNCHECKED),
    ).fetchall()
    if rows:
        _verify_concept_rows(
            db, rows, document_pages(db, comic["document_id"]), llm
        )


def _concept_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "comic_id": row["comic_id"],
        "level": row["level"],
        "position": row["position"],
        "title": row["title"],
        "simple_meaning": row["simple_meaning"],
        "literal_meaning": row["literal_meaning"],
        "page_number": row["page_number"],
        "quote": row["quote"],
        "importance": row["importance"],
        "source": row["source"],
        "citation_status": row["citation_status"],
        "citation_note": row["citation_note"],
        "created_at": row["created_at"],
    }


def list_concepts(db: sqlite3.Connection, comic_id: str, level: str) -> list[dict[str, Any]]:
    rows = db.execute(
        _SELECT + " WHERE comic_id = ? AND level = ? ORDER BY position, created_at",
        (comic_id, level),
    ).fetchall()
    return [_concept_dict(row) for row in rows]


def get_concept(db: sqlite3.Connection, concept_id: str) -> dict[str, Any]:
    row = db.execute(_SELECT + " WHERE id = ?", (concept_id,)).fetchone()
    if row is None:
        raise ApiError(404, "not_found", "We couldn't find that concept.")
    return _concept_dict(row)


def _store_ai_concepts(
    db: sqlite3.Connection,
    comic_id: str,
    level: str,
    title: str,
    concepts: list[dict[str, Any]],
) -> None:
    """Replace the AI concepts for one level, keeping user-added ones after them."""
    now = utc_now()
    with db:
        db.execute(
            "DELETE FROM concepts WHERE comic_id = ? AND level = ? AND source = ?",
            (comic_id, level, SOURCE_AI),
        )
        user_rows = db.execute(
            """
            SELECT id FROM concepts
            WHERE comic_id = ? AND level = ? AND source = ?
            ORDER BY position, created_at
            """,
            (comic_id, level, SOURCE_USER),
        ).fetchall()
        for position, concept in enumerate(concepts):
            db.execute(
                """
                INSERT INTO concepts
                    (id, comic_id, level, position, title, simple_meaning, literal_meaning,
                     page_number, quote, importance, source, citation_status, citation_note,
                     created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)
                """,
                (
                    str(uuid.uuid4()),
                    comic_id,
                    level,
                    position,
                    concept["title"],
                    concept["simple_meaning"],
                    concept["literal_meaning"],
                    concept["page_number"],
                    concept["quote"],
                    concept["importance"],
                    SOURCE_AI,
                    UNCHECKED,
                    now,
                ),
            )
        for offset, row in enumerate(user_rows):
            db.execute(
                "UPDATE concepts SET position = ? WHERE id = ?",
                (len(concepts) + offset, row["id"]),
            )
        db.execute("UPDATE comics SET title = ? WHERE id = ?", (title, comic_id))


def _generation_result(
    db: sqlite3.Connection, comic: sqlite3.Row, level: str, *, cached: bool
) -> dict[str, Any]:
    return {
        "comic_id": comic["id"],
        "level": level,
        "title": comic["title"],
        "concepts": list_concepts(db, comic["id"], level),
        "cached": cached,
    }


def generate_concepts(
    db: sqlite3.Connection, comic_id: str, level: str, llm: LLMClient
) -> dict[str, Any]:
    """Extract the comic title and concepts for one level (cache-aware).

    Cache layers, cheapest first:
    1. rows already stored for (comic, level) - keeps user edits and removals;
    2. the llm_cache entry for (pdf_hash, page_range, mode, level, prompt+model);
    3. a real Gemini call, with one retry if its JSON is unusable.
    """
    require_level(level)
    comic = get_comic(db, comic_id)
    document = db.execute(
        "SELECT * FROM documents WHERE id = ?", (comic["document_id"],)
    ).fetchone()
    if document is None:
        raise ApiError(404, "not_found", "We couldn't find the PDF for this comic.")
    pages = document_pages(db, document["id"])
    if not pages:
        raise ApiError(422, "needs_ocr", "This PDF has no readable text to explain.")

    existing_ai = db.execute(
        "SELECT 1 FROM concepts WHERE comic_id = ? AND level = ? AND source = ? LIMIT 1",
        (comic_id, level, SOURCE_AI),
    ).fetchone()
    if existing_ai is not None:
        # Rows stored before the verifier existed (or left unverified) are
        # checked on this pass; rows already verified cost nothing.
        _verify_unverified_concepts(db, comic, level, llm)
        return _generation_result(db, comic, level, cached=True)

    page_range = f"1-{comic['page_count']}"
    key = cache.cache_key(
        pdf_hash=document["pdf_hash"],
        page_range=page_range,
        mode=MODE,
        level=level,
        prompt_version=f"{prompts.PROMPT_VERSION}:{llm.model}",
    )

    cached_payload = cache.get_cached(db, key)
    if cached_payload is not None:
        try:
            title, concepts = validate_model_concepts(
                cached_payload, pages, settings.concepts_max
            )
        except ValueError as exc:
            logger.warning("Ignored unusable cache entry %s: %s", key, exc)
        else:
            _store_ai_concepts(db, comic_id, level, title, concepts)
            _verify_unverified_concepts(db, comic, level, llm)
            return _generation_result(db, get_comic(db, comic_id), level, cached=True)

    title, concepts = generate_checked(
        llm,
        system=prompts.concepts_system_prompt(level),
        user=prompts.concepts_user_prompt(document["filename"], pages),
        schema=prompts.CONCEPTS_JSON_SCHEMA,
        parse=lambda payload: validate_model_concepts(payload, pages, settings.concepts_max),
        retry_note=prompts.CONCEPTS_RETRY_NOTE,
    )
    cache.store_cached(
        db,
        key,
        mode=MODE,
        level=level,
        page_range=page_range,
        response={"title": title, "concepts": concepts},
        model=llm.model,
    )
    _store_ai_concepts(db, comic_id, level, title, concepts)
    _verify_unverified_concepts(db, comic, level, llm)
    return _generation_result(db, get_comic(db, comic_id), level, cached=False)


# --------------------------------------------------------------------------
# User edits
# --------------------------------------------------------------------------


def _check_page_number(page_number: int, page_count: int) -> None:
    if not 1 <= page_number <= page_count:
        raise ApiError(
            422,
            "page_out_of_range",
            f"This PDF has {page_count} page{'s' if page_count != 1 else ''}, "
            f"so pick a page between 1 and {page_count}.",
            details={"page_number": page_number, "page_count": page_count},
        )


def add_concept(
    db: sqlite3.Connection, comic_id: str, payload: ConceptCreateRequest
) -> dict[str, Any]:
    require_level(payload.level)
    comic = get_comic(db, comic_id)
    _check_page_number(payload.page_number, comic["page_count"])
    next_position = db.execute(
        "SELECT COALESCE(MAX(position) + 1, 0) AS next FROM concepts WHERE comic_id = ? AND level = ?",
        (comic_id, payload.level),
    ).fetchone()["next"]
    concept_id = str(uuid.uuid4())
    with db:
        db.execute(
            """
            INSERT INTO concepts
                (id, comic_id, level, position, title, simple_meaning, literal_meaning,
                 page_number, quote, importance, source, citation_status, citation_note,
                 created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)
            """,
            (
                concept_id,
                comic_id,
                payload.level,
                next_position,
                payload.title,
                payload.simple_meaning,
                payload.literal_meaning,
                payload.page_number,
                payload.quote,
                payload.importance,
                SOURCE_USER,
                UNCHECKED,
                utc_now(),
            ),
        )
    row = db.execute(_SELECT + " WHERE id = ?", (concept_id,)).fetchone()
    _verify_concept_rows(db, [row], document_pages(db, comic["document_id"]))
    return get_concept(db, concept_id)


def update_concept(
    db: sqlite3.Connection, concept_id: str, payload: ConceptUpdateRequest
) -> dict[str, Any]:
    current = get_concept(db, concept_id)
    submitted = payload.model_dump(exclude_unset=True)
    changes = {
        field: value
        for field, value in submitted.items()
        if field in EDITABLE_FIELDS and value is not None
    }
    if not changes:
        return current
    comic = get_comic(db, current["comic_id"])
    if "page_number" in changes:
        _check_page_number(changes["page_number"], comic["page_count"])
    # Column names come from the EDITABLE_FIELDS allowlist, never from input.
    assignments = ", ".join(f"{field} = ?" for field in changes)
    with db:
        db.execute(
            f"UPDATE concepts SET {assignments}, citation_status = ?, citation_note = NULL WHERE id = ?",
            [*changes.values(), UNCHECKED, concept_id],
        )
    row = db.execute(_SELECT + " WHERE id = ?", (concept_id,)).fetchone()
    _verify_concept_rows(db, [row], document_pages(db, comic["document_id"]))
    return get_concept(db, concept_id)


def delete_concept(db: sqlite3.Connection, concept_id: str) -> None:
    get_concept(db, concept_id)
    with db:
        # Panels cascade through the foreign key on concepts.id.
        db.execute("DELETE FROM concepts WHERE id = ?", (concept_id,))
