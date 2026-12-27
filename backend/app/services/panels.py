"""Comic panels: lazy chunks, diagrams, asset picks and quote checks.

Concepts without a panel are drawn in small chunks (three by default) so each
model call stays short. Asset picks are validated against the manifest and the
background and scene layout never repeat on consecutive panels, including
across chunk boundaries. Every panel quote goes through the same verifier as
concepts (auto page-fix, one retry, then flag). A per-(comic, level) lock plus
the unique ``concept_id`` constraint stops a double-click from generating the
same chunk twice: the second caller gets ``409 busy``.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import sqlite3
import threading
import uuid
from collections.abc import Iterator
from typing import Any

from ..config import settings
from ..errors import ApiError
from ..timeutil import utc_now
from . import cache, citations, prompts
from .assets import DIAGRAM_LAYOUT, resolve_panel_assets
from .concepts import document_pages, get_comic, list_concepts, require_level
from .llm import LLMClient, LLMError, generate_checked, parse_json_object

logger = logging.getLogger("comic_study.panels")

MODE = "panels"
UNCHECKED = "unverified"
SCENE = "scene"
DIAGRAM = "diagram"

AUTO_FILLED_NOTE = "Panel filled from the concept card because the model didn't write one."

_SELECT = """
    SELECT id, comic_id, concept_id, level, position, kind, caption, dialogue_json,
           narration, whats_really_means, page_number, quote, citation_status,
           citation_note, assets_json, diagram_json, created_at
    FROM panels
"""

_LOCKS: dict[tuple[str, str], threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()
_MAX_TRACKED_LOCKS = 512


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------


def _clean(value: Any) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    return None


def _loads_list(value: str | None) -> list[Any]:
    try:
        parsed = json.loads(value or "[]")
    except json.JSONDecodeError:
        return []
    return parsed if isinstance(parsed, list) else []


def _loads_dict(value: str | None) -> dict[str, Any]:
    try:
        parsed = json.loads(value or "{}")
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _join_notes(first: str, second: str | None) -> str:
    return f"{first} {second}" if second else first


# --------------------------------------------------------------------------
# Validating what the model wrote
# --------------------------------------------------------------------------


def _clean_dialogue(raw: Any) -> list[dict[str, str]]:
    if not isinstance(raw, list):
        return []
    lines: list[dict[str, str]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        text = _clip(_clean(item.get("text")), prompts.MAX_DIALOGUE_CHARS)
        if not text:
            continue
        speaker = _clean(item.get("speaker")).lower()
        lines.append({"speaker": speaker, "text": text})
        if len(lines) >= prompts.MAX_DIALOGUE_LINES:
            break
    return lines


def _validate_diagram(raw: Any) -> dict[str, Any] | None:
    """Keep a diagram only when it has at least two real nodes connected by ids."""
    if not isinstance(raw, dict):
        return None
    raw_nodes = raw.get("nodes")
    if not isinstance(raw_nodes, list):
        return None

    nodes: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    for item in raw_nodes:
        if not isinstance(item, dict):
            continue
        label = _clip(_clean(item.get("label")), prompts.MAX_DIAGRAM_LABEL_CHARS)
        if not label:
            continue
        node_id = _clean(item.get("id"))[:24] or f"n{len(nodes) + 1}"
        while node_id in seen_ids:
            node_id = f"{node_id}_{len(nodes) + 1}"
        seen_ids.add(node_id)
        nodes.append(
            {
                "id": node_id,
                "label": label,
                "detail": _clip(_clean(item.get("detail")), prompts.MAX_DIAGRAM_DETAIL_CHARS),
            }
        )
        if len(nodes) >= prompts.MAX_DIAGRAM_NODES:
            break
    if len(nodes) < prompts.MIN_DIAGRAM_NODES:
        return None

    edges: list[dict[str, str]] = []
    raw_edges = raw.get("edges")
    if isinstance(raw_edges, list):
        for item in raw_edges:
            if not isinstance(item, dict):
                continue
            source = _clean(item.get("from"))
            target = _clean(item.get("to"))
            if source not in seen_ids or target not in seen_ids or source == target:
                continue
            edges.append(
                {
                    "from": source,
                    "to": target,
                    "label": _clip(_clean(item.get("label")), prompts.MAX_DIAGRAM_EDGE_LABEL_CHARS),
                }
            )
            if len(edges) >= prompts.MAX_DIAGRAM_EDGES:
                break

    diagram_type = _clean(raw.get("type")).lower()
    if diagram_type not in prompts.DIAGRAM_TYPES:
        diagram_type = "flow"
    return {
        "type": diagram_type,
        "title": _clip(_clean(raw.get("title")), prompts.MAX_DIAGRAM_TITLE_CHARS),
        "nodes": nodes,
        "edges": edges,
    }


def _validate_one_panel(
    item: dict[str, Any], concept: dict[str, Any], pages_with_text: set[int]
) -> dict[str, Any] | None:
    kind = _clean(item.get("kind")).lower()
    if kind not in (SCENE, DIAGRAM):
        kind = SCENE

    caption = _clip(_clean(item.get("caption")), prompts.MAX_CAPTION_CHARS)
    narration = _clip(_clean(item.get("narration")), prompts.MAX_NARRATION_CHARS)
    if caption and not narration:
        narration = caption
    if narration and not caption:
        caption = narration
    if not caption:
        return None

    means = _clip(_clean(item.get("what_it_really_means")), prompts.MAX_WHAT_IT_MEANS_CHARS)
    if not means:
        means = _clip(_clean(concept["literal_meaning"]), prompts.MAX_WHAT_IT_MEANS_CHARS)

    page_number = _as_int(item.get("page_number"))
    quote = _clean(item.get("quote"))
    if page_number is None or page_number not in pages_with_text:
        return None
    if (
        not quote
        or len(quote) > prompts.MAX_QUOTE_CHARS
        or len(quote.split()) > prompts.MAX_QUOTE_WORDS
    ):
        return None

    diagram = _validate_diagram(item.get("diagram")) if kind == DIAGRAM else None
    if kind == DIAGRAM and diagram is None:
        # A diagram panel without a usable chart is better drawn as a scene.
        kind = SCENE

    picks = item.get("assets")
    return {
        "concept_id": concept["id"],
        "concept_title": concept["title"],
        "kind": kind,
        "caption": caption,
        "dialogue": _clean_dialogue(item.get("dialogue")),
        "narration": narration,
        "what_it_really_means": means,
        "page_number": page_number,
        "quote": quote,
        "assets": dict(picks) if isinstance(picks, dict) else {},
        "diagram": diagram,
    }


def validate_model_panels(
    payload: dict[str, Any],
    concepts: list[dict[str, Any]],
    pages: list[tuple[int, str]],
) -> list[dict[str, Any]]:
    """Turn raw model JSON into clean panel picks, in concept order.

    Panels are matched to concepts by ``concept_title`` (case-insensitive).
    Unknown and duplicate panels are ignored. Fewer panels than concepts is
    fine here: the caller retries the missing concepts once, then fills them
    from their concept card. Raises ``ValueError`` when nothing is usable.
    """
    raw_panels = payload.get("panels")
    if not isinstance(raw_panels, list):
        raise ValueError("'panels' is missing or not a list")

    pages_with_text = {number for number, text in pages if text.strip()}
    waiting: dict[str, list[dict[str, Any]]] = {}
    for concept in concepts:
        waiting.setdefault(_clean(concept["title"]).casefold(), []).append(concept)

    matched: dict[str, dict[str, Any]] = {}
    for item in raw_panels:
        if not isinstance(item, dict):
            continue
        bucket = waiting.get(_clean(item.get("concept_title")).casefold())
        if not bucket:
            continue
        concept = bucket[0]
        panel = _validate_one_panel(item, concept, pages_with_text)
        if panel is None:
            continue
        bucket.pop(0)
        matched[concept["id"]] = panel

    if not matched:
        raise ValueError("no usable panels")
    return [matched[concept["id"]] for concept in concepts if concept["id"] in matched]


# --------------------------------------------------------------------------
# Asset resolution, fallback panels and quote checks
# --------------------------------------------------------------------------


def _resolve_panel(
    raw: dict[str, Any], previous: dict[str, Any] | None
) -> dict[str, Any]:
    kind = raw["kind"]
    picks = dict(raw["assets"]) if isinstance(raw["assets"], dict) else {}
    if kind == DIAGRAM:
        picks["layout"] = DIAGRAM_LAYOUT
    elif _clean(picks.get("layout")).lower() == DIAGRAM_LAYOUT:
        # A scene panel cannot use the diagram layout.
        picks.pop("layout", None)

    resolved_assets = resolve_panel_assets(picks, previous=previous)
    panel_characters = [character["id"] for character in resolved_assets["characters"]]
    dialogue: list[dict[str, str]] = []
    for index, line in enumerate(raw["dialogue"]):
        speaker = line["speaker"]
        if speaker not in panel_characters:
            speaker = panel_characters[min(index, len(panel_characters) - 1)]
        dialogue.append({"speaker": speaker, "text": line["text"]})

    return {
        "kind": kind,
        "caption": raw["caption"],
        "dialogue": dialogue,
        "narration": raw["narration"],
        "what_it_really_means": raw["what_it_really_means"],
        "page_number": raw["page_number"],
        "quote": raw["quote"],
        "assets": resolved_assets,
        "diagram": raw["diagram"],
    }


def _fallback_panel(
    concept: dict[str, Any], previous: dict[str, Any] | None
) -> dict[str, Any]:
    """A readable panel built from the concept card, used when the model skipped it."""
    return {
        "kind": SCENE,
        "caption": _clip(_clean(concept["title"]), prompts.MAX_CAPTION_CHARS),
        "dialogue": [],
        "narration": _clip(_clean(concept["simple_meaning"]), prompts.MAX_NARRATION_CHARS),
        "what_it_really_means": _clip(
            _clean(concept["literal_meaning"]), prompts.MAX_WHAT_IT_MEANS_CHARS
        ),
        "page_number": concept["page_number"],
        "quote": concept["quote"],
        "assets": resolve_panel_assets({}, previous=previous),
        "diagram": None,
    }


def _check_panel_quotes(
    panels: list[dict[str, Any]], pages: list[tuple[int, str]], llm: LLMClient | None
) -> None:
    """Verify each panel quote; model-written quotes that fail get one retry."""
    if not panels:
        return
    index = citations.PageIndex(pages)
    retry_panels: list[dict[str, Any]] = []
    retry_items: list[dict[str, Any]] = []

    for panel in panels:
        check = citations.check_quote(index, panel["quote"], panel["page_number"])
        if panel.get("auto_filled"):
            # The panel was filled from its concept card, so it is always
            # flagged even though its concept quote may check out.
            panel["page_number"] = check.page_number
            panel["citation_status"] = citations.FLAGGED
            panel["citation_note"] = _join_notes(
                AUTO_FILLED_NOTE,
                check.note if check.status == citations.FLAGGED else None,
            )
        elif check.status != citations.FLAGGED:
            panel["page_number"] = check.page_number
            panel["citation_status"] = check.status
            panel["citation_note"] = check.note
        elif llm is not None:
            retry_panels.append(panel)
            retry_items.append(
                {
                    "label": f'Panel "{panel["concept_title"]}"',
                    "quote": panel["quote"],
                    "page_number": panel["page_number"],
                }
            )
        else:
            panel["citation_status"] = citations.FLAGGED
            panel["citation_note"] = check.note

    if not retry_items or llm is None:
        return
    fixes = citations.request_quote_fixes(llm, index, retry_items)
    for position, panel in enumerate(retry_panels):
        fix = fixes.get(position)
        if fix is None:
            panel["citation_status"] = citations.FLAGGED
            panel["citation_note"] = citations.flagged_note(panel["page_number"])
        else:
            panel["quote"] = fix.quote
            panel["page_number"] = fix.page_number
            panel["citation_status"] = fix.status
            panel["citation_note"] = fix.note


# --------------------------------------------------------------------------
# Reading and storing
# --------------------------------------------------------------------------


def _panel_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "comic_id": row["comic_id"],
        "concept_id": row["concept_id"],
        "level": row["level"],
        "position": row["position"],
        "kind": row["kind"],
        "caption": row["caption"],
        "dialogue": _loads_list(row["dialogue_json"]),
        "narration": row["narration"],
        "what_it_really_means": row["whats_really_means"],
        "page_number": row["page_number"],
        "quote": row["quote"],
        "citation_status": row["citation_status"],
        "citation_note": row["citation_note"],
        "assets": _loads_dict(row["assets_json"]),
        "diagram": _loads_dict(row["diagram_json"]) if row["diagram_json"] else None,
        "created_at": row["created_at"],
    }


def list_panels(db: sqlite3.Connection, comic_id: str, level: str) -> list[dict[str, Any]]:
    rows = db.execute(
        _SELECT + " WHERE comic_id = ? AND level = ? ORDER BY position, created_at",
        (comic_id, level),
    ).fetchall()
    return [_panel_dict(row) for row in rows]


def get_panels(db: sqlite3.Connection, comic_id: str, level: str) -> dict[str, Any]:
    require_level(level)
    get_comic(db, comic_id)
    panels = list_panels(db, comic_id, level)
    total = len(list_concepts(db, comic_id, level))
    return {
        "comic_id": comic_id,
        "level": level,
        "panels": panels,
        "progress": {"generated": len(panels), "total": total},
    }


def _store_panels(
    db: sqlite3.Connection, comic_id: str, level: str, panels: list[dict[str, Any]]
) -> set[str]:
    now = utc_now()
    inserted: set[str] = set()
    try:
        with db:
            for panel in panels:
                panel_id = str(uuid.uuid4())
                db.execute(
                    """
                    INSERT INTO panels
                        (id, comic_id, concept_id, level, position, kind, caption,
                         dialogue_json, narration, whats_really_means, page_number, quote,
                         citation_status, citation_note, assets_json, diagram_json, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        panel_id,
                        comic_id,
                        panel["concept_id"],
                        level,
                        panel["position"],
                        panel["kind"],
                        panel["caption"],
                        json.dumps(panel["dialogue"], ensure_ascii=False),
                        panel["narration"],
                        panel["what_it_really_means"],
                        panel["page_number"],
                        panel["quote"],
                        panel.get("citation_status", UNCHECKED),
                        panel.get("citation_note"),
                        json.dumps(panel["assets"], ensure_ascii=False),
                        json.dumps(panel["diagram"], ensure_ascii=False)
                        if panel["diagram"]
                        else None,
                        now,
                    ),
                )
                inserted.add(panel_id)
    except sqlite3.IntegrityError as exc:
        # The unique concept_id constraint fired: a concept changed or another
        # process stored this panel first.
        logger.warning("Panel insert conflicted: %s", exc)
        raise ApiError(
            409,
            "busy",
            "The concepts changed while the panels were being drawn. Try again.",
        ) from exc
    return inserted


# --------------------------------------------------------------------------
# Chunk planning and locking
# --------------------------------------------------------------------------


@contextlib.contextmanager
def _chunk_lock(comic_id: str, level: str) -> Iterator[None]:
    key = (comic_id, level)
    with _LOCKS_GUARD:
        lock = _LOCKS.get(key)
        if lock is None:
            if len(_LOCKS) >= _MAX_TRACKED_LOCKS:
                for stale in [k for k, value in _LOCKS.items() if not value.locked()]:
                    _LOCKS.pop(stale, None)
            lock = threading.Lock()
            _LOCKS[key] = lock
    if not lock.acquire(blocking=False):
        raise ApiError(
            409,
            "busy",
            "Those panels are already being generated. Give it a second, then try again.",
        )
    try:
        yield
    finally:
        lock.release()


def _concepts_without_panels(
    concepts: list[dict[str, Any]], panels: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    drawn = {panel["concept_id"] for panel in panels}
    return [concept for concept in concepts if concept["id"] not in drawn]


def _previous_assets(
    db: sqlite3.Connection, comic_id: str, level: str, before_position: int
) -> dict[str, Any] | None:
    row = db.execute(
        """
        SELECT assets_json FROM panels
        WHERE comic_id = ? AND level = ? AND position < ?
        ORDER BY position DESC LIMIT 1
        """,
        (comic_id, level, before_position),
    ).fetchone()
    if row is None:
        return None
    return _loads_dict(row["assets_json"]) or None


def _chunk_fingerprint(concepts: list[dict[str, Any]]) -> str:
    """Tie a panel cache entry to the exact concepts (and wording) in the chunk."""
    canonical = [
        [
            concept["title"],
            concept["simple_meaning"],
            concept["literal_meaning"],
            concept["page_number"],
            concept["quote"],
            concept["importance"],
        ]
        for concept in concepts
    ]
    raw = json.dumps(canonical, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


# --------------------------------------------------------------------------
# Model calls
# --------------------------------------------------------------------------


def _merge_in_order(
    chunk: list[dict[str, Any]],
    primary: list[dict[str, Any]],
    extra: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for group in (primary, extra):
        for panel in group:
            merged.setdefault(panel["concept_id"], panel)
    return [merged[concept["id"]] for concept in chunk if concept["id"] in merged]


def _request_missing_panels(
    llm: LLMClient,
    filename: str,
    level: str,
    missing: list[dict[str, Any]],
    pages: list[tuple[int, str]],
) -> list[dict[str, Any]]:
    """One extra call for concepts the first answer left out."""
    try:
        response = llm.generate(
            system=prompts.panels_system_prompt(level),
            user=prompts.PANELS_MISSING_NOTE
            + "\n\n"
            + prompts.panels_user_prompt(filename, missing, pages),
            schema=prompts.PANELS_JSON_SCHEMA,
        )
        payload = parse_json_object(response.text)
        return validate_model_panels(payload, missing, pages)
    except (LLMError, ValueError) as exc:
        logger.warning(
            "Missing-panel retry failed; filling those concepts from their cards: %s", exc
        )
        return []


def _model_panels(
    db: sqlite3.Connection,
    document: sqlite3.Row,
    level: str,
    chunk: list[dict[str, Any]],
    chunk_pages: list[tuple[int, str]],
    llm: LLMClient,
) -> list[dict[str, Any]]:
    page_range = f"{chunk_pages[0][0]}-{chunk_pages[-1][0]}"
    key = cache.cache_key(
        pdf_hash=document["pdf_hash"],
        page_range=page_range,
        mode=MODE,
        level=level,
        prompt_version=f"{prompts.PROMPT_VERSION}:{llm.model}",
        input_fingerprint=_chunk_fingerprint(chunk),
    )
    cached_payload = cache.get_cached(db, key)
    if cached_payload is not None:
        try:
            return validate_model_panels(cached_payload, chunk, chunk_pages)
        except ValueError as exc:
            logger.warning("Ignored unusable panel cache entry %s: %s", key, exc)

    raw = generate_checked(
        llm,
        system=prompts.panels_system_prompt(level),
        user=prompts.panels_user_prompt(document["filename"], chunk, chunk_pages),
        schema=prompts.PANELS_JSON_SCHEMA,
        parse=lambda payload: validate_model_panels(payload, chunk, chunk_pages),
        retry_note=prompts.PANELS_RETRY_NOTE,
    )

    present = {panel["concept_id"] for panel in raw}
    missing = [concept for concept in chunk if concept["id"] not in present]
    if missing:
        pages_by_number = dict(chunk_pages)
        missing_pages = [
            (number, pages_by_number[number])
            for number in sorted({concept["page_number"] for concept in missing})
        ]
        extra = _request_missing_panels(
            llm, document["filename"], level, missing, missing_pages
        )
        raw = _merge_in_order(chunk, raw, extra)

    cache.store_cached(
        db,
        key,
        mode=MODE,
        level=level,
        page_range=page_range,
        response={
            "panels": [
                {field: value for field, value in panel.items() if field != "concept_id"}
                for panel in raw
            ]
        },
        model=llm.model,
    )
    return raw


# --------------------------------------------------------------------------
# Public entry point
# --------------------------------------------------------------------------


def generate_next_panels(
    db: sqlite3.Connection,
    comic_id: str,
    level: str,
    llm: LLMClient,
    count: int | None = None,
) -> dict[str, Any]:
    """Draw the next chunk of concepts that have no panel yet for this level."""
    require_level(level)
    comic = get_comic(db, comic_id)
    document = db.execute(
        "SELECT * FROM documents WHERE id = ?", (comic["document_id"],)
    ).fetchone()
    if document is None:
        raise ApiError(404, "not_found", "We couldn't find the PDF for this comic.")
    pages = document_pages(db, document["id"])
    if not pages:
        raise ApiError(422, "needs_ocr", "This PDF has no readable text to illustrate.")

    with _chunk_lock(comic_id, level):
        # Re-read inside the lock: a second click may have finished while we waited.
        concepts = list_concepts(db, comic_id, level)
        existing = list_panels(db, comic_id, level)
        queued = _concepts_without_panels(concepts, existing)
        if not queued:
            return {
                "comic_id": comic_id,
                "level": level,
                "panels": [],
                "progress": {"generated": len(existing), "total": len(concepts)},
                "done": True,
            }

        chunk_size = max(1, settings.chunk_size)
        limit = max(1, min(count or chunk_size, chunk_size))
        chunk = queued[:limit]

        pages_by_number = dict(pages)
        cited_pages = sorted(
            {
                concept["page_number"]
                for concept in chunk
                if concept["page_number"] in pages_by_number
            }
        )
        if not cited_pages:
            raise ApiError(
                422,
                "needs_ocr",
                "The concepts for this level don't cite any page with readable text.",
            )
        chunk_pages = [(number, pages_by_number[number]) for number in cited_pages]

        raw = _model_panels(db, document, level, chunk, chunk_pages, llm)
        raw_by_id = {panel["concept_id"]: panel for panel in raw}

        previous = _previous_assets(db, comic_id, level, chunk[0]["position"])
        prepared: list[dict[str, Any]] = []
        for concept in chunk:
            model_panel = raw_by_id.get(concept["id"])
            if model_panel is None:
                panel = _fallback_panel(concept, previous)
            else:
                panel = _resolve_panel(model_panel, previous)
            panel["concept_id"] = concept["id"]
            panel["concept_title"] = concept["title"]
            panel["position"] = concept["position"]
            panel["auto_filled"] = model_panel is None
            prepared.append(panel)
            previous = panel["assets"]

        _check_panel_quotes(prepared, pages, llm)
        new_ids = _store_panels(db, comic_id, level, prepared)

        panels = list_panels(db, comic_id, level)
        progress = {"generated": len(panels), "total": len(concepts)}
        return {
            "comic_id": comic_id,
            "level": level,
            "panels": [panel for panel in panels if panel["id"] in new_ids],
            "progress": progress,
            "done": progress["generated"] >= progress["total"],
        }
