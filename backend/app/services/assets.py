"""Art manifest access for panel generation.

The LLM may only pick names listed in manifest.json. Anything unknown or
malformed quietly falls back to a manifest default, so one bad pick can never
break a panel. Two visible things are also never repeated on consecutive
panels: the background and the scene layout.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
MANIFEST_PATH = ASSETS_DIR / "manifest.json"
ASSET_URL_PREFIX = "/assets/openpeeps"
DIAGRAM_LAYOUT = "diagram_full"

MAX_CHARACTERS = 2


@lru_cache(maxsize=1)
def get_manifest() -> dict[str, Any]:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def asset_path(url: str) -> Path:
    """Turn a manifest file URL (``/assets/openpeeps/...``) into a local path."""
    if not url.startswith(ASSET_URL_PREFIX + "/"):
        raise ValueError(f"Not an asset URL: {url}")
    relative = url[len(ASSET_URL_PREFIX) + 1 :]
    path = (ASSETS_DIR / "openpeeps" / relative).resolve()
    root = (ASSETS_DIR / "openpeeps").resolve()
    if root not in path.parents:
        raise ValueError(f"Asset URL escapes the asset folder: {url}")
    return path


def _key(value: Any) -> str:
    """Normalise an LLM-provided name: trim and lower-case, empty when unusable."""
    return value.strip().lower() if isinstance(value, str) else ""


def _choose(value: Any, options: Any, default: str) -> str:
    candidate = _key(value)
    return candidate if candidate in options else default


def _files(manifest: dict[str, Any], relative: str) -> dict[str, str]:
    return manifest["files"][relative]


def _character_ids(manifest: dict[str, Any]) -> list[str]:
    return list(manifest["characters"])


def resolve_character(pick: Any, manifest: dict[str, Any] | None = None) -> dict[str, Any]:
    manifest = manifest or get_manifest()
    defaults = manifest["defaults"]
    if not isinstance(pick, dict):
        pick = {"id": pick}

    character_id = _choose(pick.get("id") or pick.get("character"), manifest["characters"], defaults["character"])
    spec = manifest["characters"][character_id]
    pose = _choose(pick.get("pose"), spec["poses"], spec["default_pose"])
    expression = _choose(pick.get("expression"), manifest["expressions"], defaults["expression"])
    files = _files(manifest, f"characters/{character_id}/{pose}_{expression}")
    return {
        "id": character_id,
        "pose": pose,
        "expression": expression,
        "svg": files["svg"],
        "png": files["png"],
    }


def resolve_characters(picks: Any, manifest: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    manifest = manifest or get_manifest()
    if isinstance(picks, dict):
        picks = [picks]
    if not isinstance(picks, list):
        picks = []

    resolved: list[dict[str, Any]] = []
    seen: set[str] = set()
    for pick in picks:
        character = resolve_character(pick, manifest)
        if character["id"] in seen:
            continue
        seen.add(character["id"])
        resolved.append(character)
        if len(resolved) == MAX_CHARACTERS:
            break
    if not resolved:
        resolved.append(resolve_character(None, manifest))
    return resolved


def _previous_id(previous: Any, field: str) -> str | None:
    """Accept either a resolved panel (``{"background": {"id": ...}}``) or raw picks."""
    if not isinstance(previous, dict):
        return None
    value = previous.get(field)
    if isinstance(value, dict):
        value = value.get("id")
    return value if isinstance(value, str) else None


def _next_option(options: list[str], current: str) -> str:
    return options[(options.index(current) + 1) % len(options)]


def resolve_panel_assets(
    selection: Any, previous: Any = None
) -> dict[str, Any]:
    """Resolve the LLM's asset picks for one panel.

    Unknown names become manifest defaults. When ``previous`` (the previous
    panel's resolved assets or raw picks) is given, the background and scene
    layout are moved to the next manifest option if they would repeat.
    ``diagram_full`` is structural, so it is allowed to repeat.
    """
    manifest = get_manifest()
    defaults = manifest["defaults"]
    selection = selection if isinstance(selection, dict) else {}
    adjusted: list[str] = []

    characters = resolve_characters(selection.get("characters"), manifest)
    background_id = _choose(selection.get("background"), manifest["backgrounds"], defaults["background"])
    prop_id = _choose(selection.get("prop"), manifest["props"], defaults["prop"])
    layout_id = _choose(selection.get("layout"), manifest["layouts"], defaults["layout"])
    bubble_style = _choose(selection.get("bubble_style"), manifest["bubble_styles"], defaults["bubble_style"])

    if _previous_id(previous, "background") == background_id:
        background_id = _next_option(list(manifest["backgrounds"]), background_id)
        adjusted.append("background")

    layout_spec = manifest["layouts"][layout_id]
    if layout_spec["kind"] == "scene" and _previous_id(previous, "layout") == layout_id:
        scene_layouts = [
            key for key, spec in manifest["layouts"].items() if spec["kind"] == "scene"
        ]
        layout_id = _next_option(scene_layouts, layout_id)
        layout_spec = manifest["layouts"][layout_id]
        adjusted.append("layout")

    background_files = _files(manifest, f"backgrounds/{background_id}")
    prop = {"id": prop_id}
    if prop_id != "none":
        prop.update(_files(manifest, f"props/{prop_id}"))

    return {
        "characters": characters,
        "background": {"id": background_id, **background_files},
        "prop": prop,
        "layout": {
            "id": layout_id,
            "kind": layout_spec["kind"],
            "slots": layout_spec["slots"],
        },
        "bubble_style": bubble_style,
        "adjusted": adjusted,
    }
