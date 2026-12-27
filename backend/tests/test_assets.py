import json

import pytest

from app.services.assets import (
    MANIFEST_PATH,
    asset_path,
    get_manifest,
    resolve_character,
    resolve_characters,
    resolve_panel_assets,
)
from scripts.build_assets import format_matrix, mat_mul, parse_transform


def test_manifest_endpoint_serves_the_manifest_file(client):
    response = client.get("/api/assets/manifest")

    assert response.status_code == 200
    assert response.json() == json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    assert "max-age" in response.headers["cache-control"]


def test_every_manifest_file_exists_and_is_served(client):
    manifest = get_manifest()

    for entry in manifest["files"].values():
        svg_response = client.get(entry["svg"])
        assert svg_response.status_code == 200, entry["svg"]
        assert svg_response.headers["content-type"].startswith("image/svg+xml")

        png_response = client.get(entry["png"])
        assert png_response.status_code == 200, entry["png"]
        assert png_response.headers["content-type"] == "image/png"
        assert png_response.content.startswith(b"\x89PNG")


def test_manifest_covers_every_combination():
    manifest = get_manifest()
    files = manifest["files"]

    for character_id, character in manifest["characters"].items():
        for pose in character["poses"]:
            for expression in manifest["expressions"]:
                key = f"characters/{character_id}/{pose}_{expression}"
                assert key in files, key
    for background_id in manifest["backgrounds"]:
        assert f"backgrounds/{background_id}" in files
    for prop_id in manifest["props"]:
        if prop_id != "none":
            assert f"props/{prop_id}" in files

    defaults = manifest["defaults"]
    assert defaults["character"] in manifest["characters"]
    assert defaults["pose"] in manifest["poses"]
    assert defaults["expression"] in manifest["expressions"]
    assert defaults["background"] in manifest["backgrounds"]
    assert defaults["prop"] in manifest["props"]
    assert defaults["layout"] in manifest["layouts"]
    assert defaults["bubble_style"] in manifest["bubble_styles"]


def test_layout_slots_stay_on_the_canvas():
    manifest = get_manifest()
    for layout_id, layout in manifest["layouts"].items():
        assert layout["slots"], layout_id
        for slot_name, slot in layout["slots"].items():
            assert slot["w"] > 0 and slot["h"] > 0, (layout_id, slot_name)
            assert 0 <= slot["x"] and slot["x"] + slot["w"] <= 1.0001, (layout_id, slot_name)
            assert 0 <= slot["y"] and slot["y"] + slot["h"] <= 1.0001, (layout_id, slot_name)


def test_resolve_character_uses_manifest_fallbacks():
    character = resolve_character({"id": "ghost", "pose": "backflip", "expression": "angry"})

    assert character["id"] == "mira"
    assert character["pose"] == "rest"
    assert character["expression"] == "neutral"
    assert character["svg"].endswith("/characters/mira/rest_neutral.svg")


def test_resolve_character_normalises_names_and_accepts_a_bare_string():
    character = resolve_character("  Dev ")

    assert character["id"] == "dev"
    assert character["pose"] == "rest"

    picked = resolve_character({"id": "DEV", "pose": "Point", "expression": "HAPPY"})
    assert (picked["id"], picked["pose"], picked["expression"]) == ("dev", "point", "happy")


def test_resolve_characters_limits_dedupes_and_defaults():
    assert [c["id"] for c in resolve_characters([])] == ["mira"]
    assert [c["id"] for c in resolve_characters("nonsense")] == ["mira"]
    assert [c["id"] for c in resolve_characters({"id": "dev"})] == ["dev"]

    many = resolve_characters([{"id": "dev"}, {"id": "mira"}, {"id": "dev"}])
    assert [c["id"] for c in many] == ["dev", "mira"]


def test_resolve_panel_assets_falls_back_for_junk():
    resolved = resolve_panel_assets(
        {
            "characters": [{"id": "ghost", "pose": "fly"}],
            "background": "outer space",
            "prop": 7,
            "layout": "grid",
            "bubble_style": "screaming",
        }
    )

    assert resolved["characters"][0]["id"] == "mira"
    assert resolved["characters"][0]["pose"] == "rest"
    assert resolved["background"]["id"] == "classroom"
    assert resolved["prop"] == {"id": "none"}
    assert resolved["layout"]["id"] == "wide_single"
    assert resolved["layout"]["slots"]
    assert resolved["bubble_style"] == "speech"
    assert resolved["adjusted"] == []


def test_resolve_panel_assets_handles_missing_selection():
    resolved = resolve_panel_assets(None)

    assert [c["id"] for c in resolved["characters"]] == ["mira"]
    assert resolved["background"]["id"] == "classroom"
    assert resolved["layout"]["id"] == "wide_single"


def test_no_repeat_moves_background_and_scene_layout_forward():
    previous = {"background": "classroom", "layout": "wide_single"}
    resolved = resolve_panel_assets(
        {"background": "classroom", "layout": "wide_single"}, previous=previous
    )

    assert resolved["background"]["id"] == "lab"
    assert resolved["layout"]["id"] == "two_shot_left"
    assert resolved["adjusted"] == ["background", "layout"]


def test_no_repeat_wraps_around_in_manifest_order():
    previous = {"background": "library", "layout": "two_shot_right"}
    resolved = resolve_panel_assets(
        {"background": "library", "layout": "two_shot_right"}, previous=previous
    )

    assert resolved["background"]["id"] == "classroom"
    assert resolved["layout"]["id"] == "wide_single"


def test_no_repeat_leaves_different_picks_alone():
    previous = {"background": "classroom", "layout": "wide_single"}
    resolved = resolve_panel_assets(
        {"background": "library", "layout": "two_shot_left"}, previous=previous
    )

    assert resolved["background"]["id"] == "library"
    assert resolved["layout"]["id"] == "two_shot_left"
    assert resolved["adjusted"] == []


def test_no_repeat_accepts_the_previous_resolved_panel():
    first = resolve_panel_assets({"background": "lab", "layout": "two_shot_left"})
    second = resolve_panel_assets({"background": "lab", "layout": "two_shot_left"}, previous=first)

    assert first["background"]["id"] == "lab"
    assert second["background"]["id"] == "library"
    assert second["layout"]["id"] == "two_shot_right"


def test_diagram_layout_is_allowed_to_repeat():
    previous = {"background": "classroom", "layout": "diagram_full"}
    resolved = resolve_panel_assets(
        {"background": "classroom", "layout": "diagram_full"}, previous=previous
    )

    assert resolved["layout"]["id"] == "diagram_full"
    assert resolved["layout"]["kind"] == "diagram"
    assert "layout" not in resolved["adjusted"]
    assert resolved["background"]["id"] == "lab"


def test_asset_path_stays_inside_the_asset_folder():
    manifest = get_manifest()
    path = asset_path(manifest["files"]["backgrounds/classroom"]["png"])
    assert path.is_file()

    with pytest.raises(ValueError):
        asset_path("/assets/openpeeps/../../manifest.json")
    with pytest.raises(ValueError):
        asset_path("/etc/passwd")


def test_transform_helpers_compose_like_svg():
    # translate(342 190) translate(-20 -30) == translate(322 160)
    matrix = mat_mul(parse_transform("translate(342 190)"), parse_transform("translate(-20 -30)"))
    assert format_matrix(matrix) == "matrix(1 0 0 1 322 160)"

    # scale then translate: x' = 0.5x + 10
    scaled = mat_mul(parse_transform("translate(10 0)"), parse_transform("scale(0.5)"))
    assert format_matrix(scaled) == "matrix(0.5 0 0 0.5 10 0)"
