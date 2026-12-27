"""The comic workspace payload: everything the reader screen needs for one level."""

from __future__ import annotations

import sqlite3
from typing import Any

from ..config import settings
from . import concepts, panels, shares, summaries


def get_workspace(db: sqlite3.Connection, comic_id: str, level: str) -> dict[str, Any]:
    concepts.require_level(level)
    comic = concepts.get_comic(db, comic_id)
    concept_list = concepts.list_concepts(db, comic_id, level)
    panel_list = panels.list_panels(db, comic_id, level)
    return {
        "comic": concepts.comic_dict(comic),
        "level": level,
        "concepts": concept_list,
        "panels": panel_list,
        "progress": {"generated": len(panel_list), "total": len(concept_list)},
        "summary": summaries.get_summary(db, comic_id, level),
        "video": None,  # Steps 7 adds the MP4 job state here.
        "share": shares.share_info(db, comic_id),
        "video_available": comic["page_count"] <= settings.video_max_pages,
    }
