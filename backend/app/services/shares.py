"""Read-only share links: create, delete, and the public allowlisted view.

One active link per comic. The token is random (128 bits, URL-safe) and the
link is bound to one reading level; creating a link while it already exists
returns the same link (and moves it to the requested level when that differs).

The public view is built from an explicit allowlist of fields: the comic
title, level, page count, the panels drawn so far and the summary. It never
returns the uploaded document, extracted page text, concept ids, editing ids,
video data or any file route. Deleting the row kills the token for good.
"""

from __future__ import annotations

import secrets
import sqlite3
from typing import Any

from ..config import settings
from ..errors import ApiError
from ..timeutil import utc_now
from .concepts import get_comic, require_level
from .panels import list_panels
from .summaries import get_summary

TOKEN_BYTES = 16
TOKEN_MAX_LENGTH = 128

# The only panel fields a share link may ever expose.
SHARED_PANEL_FIELDS = (
    "position",
    "kind",
    "caption",
    "dialogue",
    "narration",
    "what_it_really_means",
    "page_number",
    "quote",
    "citation_status",
    "citation_note",
    "assets",
    "diagram",
)

SHARE_NOT_FOUND_MESSAGE = "This share link doesn't exist or was removed."


def share_url(token: str) -> str:
    return f"{settings.frontend_base_url.rstrip('/')}/s/{token}"


def share_info(db: sqlite3.Connection, comic_id: str) -> dict[str, Any]:
    """The workspace's summary of the comic's active share link, if any."""
    row = db.execute(
        "SELECT token, created_at FROM shares WHERE comic_id = ?", (comic_id,)
    ).fetchone()
    if row is None:
        return {"exists": False, "url": None, "created_at": None}
    return {
        "exists": True,
        "url": share_url(row["token"]),
        "created_at": row["created_at"],
    }


def _share_out(row: sqlite3.Row, level: str | None = None) -> dict[str, Any]:
    return {
        "token": row["token"],
        "url": share_url(row["token"]),
        "level": level or row["level"],
        "created_at": row["created_at"],
    }


def create_share(
    db: sqlite3.Connection, comic_id: str, level: str
) -> tuple[dict[str, Any], bool]:
    """Create the link, or return the existing one. Returns ``(share, created)``."""
    require_level(level)
    get_comic(db, comic_id)

    existing = db.execute(
        "SELECT * FROM shares WHERE comic_id = ?", (comic_id,)
    ).fetchone()
    if existing is not None:
        if existing["level"] != level:
            with db:
                db.execute(
                    "UPDATE shares SET level = ? WHERE token = ?",
                    (level, existing["token"]),
                )
        return _share_out(existing, level), False

    token = secrets.token_urlsafe(TOKEN_BYTES)
    created_at = utc_now()
    try:
        with db:
            db.execute(
                "INSERT INTO shares (token, comic_id, level, created_at) VALUES (?, ?, ?, ?)",
                (token, comic_id, level, created_at),
            )
        created = True
    except sqlite3.IntegrityError:
        # A concurrent request created the link first: return that one.
        created = False

    if not created:
        row = db.execute(
            "SELECT * FROM shares WHERE comic_id = ?", (comic_id,)
        ).fetchone()
        if row is None:
            raise ApiError(409, "busy", "Couldn't create the share link. Try again.")
        return _share_out(row), False
    return (
        {"token": token, "url": share_url(token), "level": level, "created_at": created_at},
        True,
    )


def delete_share(db: sqlite3.Connection, comic_id: str) -> None:
    """Revoke the link; the old URL returns 404 from then on."""
    get_comic(db, comic_id)
    row = db.execute(
        "SELECT 1 FROM shares WHERE comic_id = ?", (comic_id,)
    ).fetchone()
    if row is None:
        raise ApiError(404, "share_not_found", "There's no share link to delete.")
    with db:
        db.execute("DELETE FROM shares WHERE comic_id = ?", (comic_id,))


def _shared_panel(panel: dict[str, Any]) -> dict[str, Any]:
    return {field: panel[field] for field in SHARED_PANEL_FIELDS}


def read_share(db: sqlite3.Connection, token: str) -> dict[str, Any]:
    """The public, read-only payload for a share token (allowlisted fields only)."""
    if not token or len(token) > TOKEN_MAX_LENGTH:
        raise ApiError(404, "share_not_found", SHARE_NOT_FOUND_MESSAGE)
    share = db.execute("SELECT * FROM shares WHERE token = ?", (token,)).fetchone()
    if share is None:
        raise ApiError(404, "share_not_found", SHARE_NOT_FOUND_MESSAGE)
    comic = db.execute(
        "SELECT * FROM comics WHERE id = ?", (share["comic_id"],)
    ).fetchone()
    if comic is None:
        raise ApiError(404, "share_not_found", SHARE_NOT_FOUND_MESSAGE)

    panels = list_panels(db, comic["id"], share["level"])
    summary = get_summary(db, comic["id"], share["level"])
    return {
        "title": comic["title"],
        "level": share["level"],
        "page_count": comic["page_count"],
        "panels": [_shared_panel(panel) for panel in panels],
        "summary": summary,
    }
