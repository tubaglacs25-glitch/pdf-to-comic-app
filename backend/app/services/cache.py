"""LLM response cache keyed by (pdf_hash, page_range, mode, level) plus versions.

The prompt version and model ID are folded into ``prompt_version`` by the
caller, so changing either starts a clean cache. ``input_fingerprint`` lets
panel chunks (same page span, different concepts) keep separate entries.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any

from ..timeutil import utc_now


def cache_key(
    *,
    pdf_hash: str,
    page_range: str,
    mode: str,
    level: str,
    prompt_version: str,
    input_fingerprint: str = "",
) -> str:
    raw = "|".join([pdf_hash, page_range, mode, level, prompt_version, input_fingerprint])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def get_cached(db: sqlite3.Connection, key: str) -> dict[str, Any] | None:
    """Return a cached JSON object and count the hit, or ``None`` on a miss."""
    row = db.execute(
        "SELECT response_json FROM llm_cache WHERE cache_key = ?", (key,)
    ).fetchone()
    if row is None:
        return None
    try:
        value = json.loads(row["response_json"])
    except json.JSONDecodeError:
        return None
    if not isinstance(value, dict):
        return None
    with db:
        db.execute("UPDATE llm_cache SET hits = hits + 1 WHERE cache_key = ?", (key,))
    return value


def store_cached(
    db: sqlite3.Connection,
    key: str,
    *,
    mode: str,
    level: str,
    page_range: str,
    response: dict[str, Any],
    model: str,
) -> None:
    with db:
        db.execute(
            """
            INSERT INTO llm_cache
                (cache_key, mode, level, page_range, response_json, model, hits, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 0, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                response_json = excluded.response_json,
                model        = excluded.model,
                created_at   = excluded.created_at
            """,
            (
                key,
                mode,
                level,
                page_range,
                json.dumps(response, ensure_ascii=False),
                model,
                utc_now(),
            ),
        )
