"""Compose sample panels from the manifest to check the art and the layouts.

Run from backend/ with the venv active:

    python -m scripts.preview_panel

Writes backend/data/preview/panel-<layout>.{svg,png}, a 2x2 sheet.png and a tiny
index.html you can open in a browser. This is a dev check for Step 2: the real
panel renderer is the Next.js reader and the ReportLab PDF export built later.
"""

from __future__ import annotations

import json
import re

import pymupdf

from app.config import settings
from app.services.assets import asset_path, get_manifest, resolve_panel_assets
from scripts.build_assets import format_matrix, mat_mul, parse_transform, translate

INK = "#3B2F2F"
CARD = "#FBF5E9"
BUBBLE_FONT = "sans-serif"

_FRAME_RE = re.compile(
    r"<svg[^>]*width='([\d.]+)'\s+height='([\d.]+)'\s+viewBox='([\d.\- ]+)'", re.S
)


def _inner(svg: str) -> str:
    return svg[svg.find(">") + 1 : svg.rfind("</svg>")]


def _frame(svg: str) -> tuple[float, float, float, float]:
    """Return (x, y, width, height) of the SVG's viewBox."""
    match = _FRAME_RE.search(svg)
    if not match:
        raise ValueError("SVG has no width/height/viewBox")
    vx, vy, vw, vh = (float(n) for n in match.group(3).split())
    return vx, vy, vw, vh


def _placed(url: str, x: float, y: float, w: float, h: float, *, anchor: str = "center") -> str:
    """Fit an asset SVG inside a pixel box, keeping its aspect ratio."""
    svg = asset_path(url).read_text(encoding="utf-8")
    vx, vy, vw, vh = _frame(svg)
    scale = min(w / vw, h / vh)
    draw_w, draw_h = vw * scale, vh * scale
    tx = x + (w - draw_w) / 2
    ty = y + (h - draw_h) / 2 if anchor == "center" else y + h - draw_h
    matrix = mat_mul(
        translate(tx, ty), mat_mul((scale, 0.0, 0.0, scale, 0.0, 0.0), translate(-vx, -vy))
    )
    return f"<g transform='{format_matrix(matrix)}'>{_inner(svg)}</g>"


def _slot_px(slot: dict, canvas: dict) -> tuple[float, float, float, float]:
    return (
        slot["x"] * canvas["width"],
        slot["y"] * canvas["height"],
        slot["w"] * canvas["width"],
        slot["h"] * canvas["height"],
    )


def _wrap(text: str, max_chars: int) -> list[str]:
    lines: list[str] = []
    line = ""
    for word in text.split():
        candidate = f"{line} {word}".strip()
        if len(candidate) <= max_chars or not line:
            line = candidate
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def _fit_lines(text: str, width: float, height: float, *, largest: int = 30, smallest: int = 15) -> tuple[int, list[str]]:
    for size in range(largest, smallest - 1, -2):
        max_chars = max(8, int((width - 44) / (size * 0.52)))
        lines = _wrap(text, max_chars)
        if len(lines) * size * 1.28 <= height - 24:
            return size, lines
    max_chars = max(8, int((width - 44) / (smallest * 0.52)))
    return smallest, _wrap(text, max_chars)


def _bubble(x: float, y: float, w: float, h: float, style: str, text: str, side: str) -> str:
    parts: list[str] = []
    rx = {"speech": 26, "thought": 48, "caption": 12}[style]

    if style != "caption":
        tail = _tail(x, y, w, h, side)
        parts.append(f"<rect x='{x}' y='{y}' width='{w}' height='{h}' rx='{rx}' fill='{CARD}' stroke='{INK}' stroke-width='6'/>")
        parts.extend(tail)
    else:
        parts.append(f"<rect x='{x}' y='{y}' width='{w}' height='{h}' rx='{rx}' fill='{CARD}' stroke='{INK}' stroke-width='5'/>")

    size, lines = _fit_lines(text, w, h)
    line_h = size * 1.28
    top = y + (h - len(lines) * line_h) / 2 + size * 0.95
    spans = "".join(
        f"<tspan x='{x + w / 2:.1f}' y='{top + index * line_h:.1f}'>{line}</tspan>"
        for index, line in enumerate(lines)
    )
    parts.append(
        f"<text font-family='{BUBBLE_FONT}' font-size='{size}' fill='{INK}' "
        f"text-anchor='middle'>{spans}</text>"
    )
    return "".join(parts)


def _tail(x: float, y: float, w: float, h: float, side: str) -> list[str]:
    bottom = y + h
    if side == "center":
        cx = x + w * 0.5
        points = [(cx - w * 0.07, bottom), (cx + 8, bottom + 42), (cx + w * 0.08, bottom)]
    elif side == "left":
        points = [(x + w * 0.3, bottom), (x + w * 0.12, bottom + 46), (x + w * 0.18, bottom)]
    else:
        points = [(x + w * 0.82, bottom), (x + w * 0.88, bottom + 46), (x + w * 0.7, bottom)]
    (x1, y1), (x2, y2), (x3, y3) = points
    fill = f"<path d='M{x1:.1f} {y1:.1f} L{x2:.1f} {y2:.1f} L{x3:.1f} {y3:.1f} Z' fill='{CARD}'/>"
    stroke = (
        f"<path d='M{x1:.1f} {y1:.1f} L{x2:.1f} {y2:.1f} L{x3:.1f} {y3:.1f}' fill='none' "
        f"stroke='{INK}' stroke-width='6' stroke-linecap='round' stroke-linejoin='round'/>"
    )
    return [fill, stroke]


def _diagram(x: float, y: float, w: float, h: float, diagram: dict) -> str:
    parts = [
        f"<rect x='{x}' y='{y}' width='{w}' height='{h}' rx='24' fill='{CARD}' stroke='{INK}' stroke-width='6'/>"
    ]
    title = diagram.get("title", "")
    parts.append(
        f"<text x='{x + w / 2:.1f}' y='{y + 58:.1f}' font-family='{BUBBLE_FONT}' font-size='32' "
        f"font-weight='bold' fill='{INK}' text-anchor='middle'>{title}</text>"
    )
    nodes = diagram.get("nodes", [])
    if not nodes:
        return "".join(parts)

    count = len(nodes)
    node_w = min(250.0, (w - 80 - (count - 1) * 60) / count)
    gap = (w - 80 - node_w * count) / max(1, count - 1)
    node_h = 140.0
    node_y = y + h * 0.5 - node_h / 2 + 20
    fills = ["#8A9A7B", "#C99A3D", "#9C4F37"]
    for index, node in enumerate(nodes):
        nx = x + 40 + index * (node_w + gap)
        parts.append(
            f"<rect x='{nx:.1f}' y='{node_y:.1f}' width='{node_w:.1f}' height='{node_h}' rx='18' "
            f"fill='{fills[index % len(fills)]}' stroke='{INK}' stroke-width='5'/>"
        )
        size, lines = _fit_lines(node.get("label", ""), node_w - 10, node_h - 20, largest=24, smallest=13)
        line_h = size * 1.24
        top = node_y + (node_h - len(lines) * line_h) / 2 + size * 0.95
        spans = "".join(
            f"<tspan x='{nx + node_w / 2:.1f}' y='{top + i * line_h:.1f}'>{line}</tspan>"
            for i, line in enumerate(lines)
        )
        parts.append(
            f"<text font-family='{BUBBLE_FONT}' font-size='{size}' fill='{CARD}' "
            f"text-anchor='middle'>{spans}</text>"
        )
        if index < count - 1:
            ax1 = nx + node_w + 6
            ax2 = nx + node_w + gap - 6
            mid = node_y + node_h / 2
            parts.append(
                f"<line x1='{ax1:.1f}' y1='{mid:.1f}' x2='{ax2 - 12:.1f}' y2='{mid:.1f}' "
                f"stroke='{INK}' stroke-width='6' stroke-linecap='round'/>"
            )
            parts.append(
                f"<path d='M{ax2 - 18:.1f} {mid - 12:.1f} L{ax2:.1f} {mid:.1f} L{ax2 - 18:.1f} {mid + 12:.1f}' "
                f"fill='none' stroke='{INK}' stroke-width='6' stroke-linecap='round' stroke-linejoin='round'/>"
            )
    return "".join(parts)


def compose_panel(sample: dict) -> str:
    """Compose one panel SVG from a resolved selection plus sample text."""
    manifest = get_manifest()
    canvas = manifest["canvas"]
    width, height = canvas["width"], canvas["height"]
    assets = resolve_panel_assets(sample["selection"], previous=sample.get("previous"))
    slots = assets["layout"]["slots"]

    parts = [f"<svg xmlns='http://www.w3.org/2000/svg' width='{width}' height='{height}' viewBox='0 0 {width} {height}'>"]
    parts.append(_placed(assets["background"]["svg"], 0, 0, width, height))

    if "prop" in slots and assets["prop"].get("svg"):
        parts.append(_placed(assets["prop"]["svg"], *_slot_px(slots["prop"], canvas)))

    character_boxes: list[tuple[float, float, float, float]] = []
    for index, character in enumerate(assets["characters"]):
        slot = slots.get(f"character_{index + 1}")
        if not slot:
            continue
        box = _slot_px(slot, canvas)
        character_boxes.append(box)
        parts.append(_placed(character["svg"], *box, anchor="bottom"))

    for index, text in enumerate(sample.get("bubbles", [])):
        slot = slots.get(f"bubble_{index + 1}")
        if not slot:
            continue
        bx, by, bw, bh = _slot_px(slot, canvas)
        character_box = character_boxes[min(index, len(character_boxes) - 1)] if character_boxes else None
        if character_box:
            bubble_cx = bx + bw / 2
            char_cx = character_box[0] + character_box[2] / 2
            if abs(bubble_cx - char_cx) < 80:
                side = "center"
            else:
                side = "left" if bubble_cx > char_cx else "right"
        else:
            side = "left" if bx + bw / 2 > width / 2 else "right"
        parts.append(_bubble(bx, by, bw, bh, assets["bubble_style"], text, side))

    if sample.get("caption") and "caption" in slots:
        cx, cy, cw, ch = _slot_px(slots["caption"], canvas)
        parts.append(
            f"<rect x='{cx}' y='{cy}' width='{cw}' height='{ch}' rx='10' fill='{CARD}' stroke='{INK}' stroke-width='5'/>"
        )
        size, lines = _fit_lines(sample["caption"], cw - 30, ch, largest=26, smallest=15)
        line_h = size * 1.26
        top = cy + (ch - len(lines) * line_h) / 2 + size * 0.95
        spans = "".join(
            f"<tspan x='{cx + 24}' y='{top + i * line_h:.1f}'>{line}</tspan>"
            for i, line in enumerate(lines)
        )
        parts.append(
            f"<text font-family='{BUBBLE_FONT}' font-size='{size}' fill='{INK}'>{spans}</text>"
        )

    if sample.get("diagram") and "diagram" in slots:
        parts.append(_diagram(*_slot_px(slots["diagram"], canvas), sample["diagram"]))

    parts.append("</svg>")
    return "".join(parts)


SAMPLES = [
    {
        "name": "wide-single",
        "selection": {
            "characters": [{"id": "mira", "pose": "explain", "expression": "happy"}],
            "background": "classroom",
            "prop": "bulb",
            "layout": "wide_single",
            "bubble_style": "speech",
        },
        "bubbles": ["Plants make their own food from sunlight!"],
        "caption": "Photosynthesis is how plants turn light into sugar.",
    },
    {
        "name": "two-shot-left",
        "selection": {
            "characters": [
                {"id": "mira", "pose": "rest", "expression": "confused"},
                {"id": "dev", "pose": "point", "expression": "neutral"},
            ],
            "background": "lab",
            "prop": "flask",
            "layout": "two_shot_left",
            "bubble_style": "speech",
        },
        "bubbles": ["Wait, why did it turn blue?", "Copper ions absorb red light."],
        "caption": "A quick test in the lab explains the colour change.",
    },
    {
        "name": "two-shot-right",
        "selection": {
            "characters": [
                {"id": "dev", "pose": "explain", "expression": "happy"},
                {"id": "mira", "pose": "notes", "expression": "neutral"},
            ],
            "background": "library",
            "prop": "book",
            "layout": "two_shot_right",
            "bubble_style": "speech",
        },
        "bubbles": ["This arrow shows the main steps.", "Let me write that down."],
        "caption": "Page 4 walks through the whole cycle in order.",
    },
    {
        "name": "diagram-full",
        "selection": {
            "characters": [{"id": "mira", "pose": "point", "expression": "neutral"}],
            "background": "classroom",
            "layout": "diagram_full",
            "bubble_style": "caption",
        },
        "bubbles": [],
        "caption": "The cycle repeats every day, powered by sunlight.",
        "diagram": {
            "title": "The water cycle",
            "nodes": [{"label": "Evaporation"}, {"label": "Condensation"}, {"label": "Rain"}],
        },
    },
]


def main() -> None:
    out_dir = settings.data_dir / "preview"
    out_dir.mkdir(parents=True, exist_ok=True)

    panels: list[tuple[str, str]] = []
    for sample in SAMPLES:
        svg = compose_panel(sample)
        name = sample["name"]
        (out_dir / f"panel-{name}.svg").write_text(svg, encoding="utf-8")
        document = pymupdf.open(stream=svg.encode("utf-8"), filetype="svg")
        document[0].get_pixmap(matrix=pymupdf.Matrix(1.0, 1.0)).save(str(out_dir / f"panel-{name}.png"))
        document.close()
        panels.append((name, svg))

    # 2x2 sheet for a quick visual check.
    gap, margin = 30, 20
    sheet_w = margin * 2 + 1200 * 2 + gap
    sheet_h = margin * 2 + 900 * 2 + gap
    sheet = [
        f"<svg xmlns='http://www.w3.org/2000/svg' width='{sheet_w}' height='{sheet_h}' viewBox='0 0 {sheet_w} {sheet_h}'>",
        f"<rect width='{sheet_w}' height='{sheet_h}' fill='{INK}'/>",
    ]
    for index, (_, svg) in enumerate(panels):
        col, row = index % 2, index // 2
        x = margin + col * (1200 + gap)
        y = margin + row * (900 + gap)
        sheet.append(f"<g transform='{format_matrix(parse_transform(f'translate({x} {y})'))}'>{_inner(svg)}</g>")
    sheet.append("</svg>")
    sheet_svg = "".join(sheet)
    document = pymupdf.open(stream=sheet_svg.encode("utf-8"), filetype="svg")
    document[0].get_pixmap(matrix=pymupdf.Matrix(0.5, 0.5)).save(str(out_dir / "sheet.png"))
    document.close()

    html_panels = "".join(
        f"<figure><figcaption>{name}</figcaption>{svg}</figure>" for name, svg in panels
    )
    (out_dir / "index.html").write_text(
        "<!doctype html><html lang='en'><meta charset='utf-8'>"
        "<title>Comic Study – sample panels</title>"
        "<style>"
        "body{margin:0;padding:24px;background:#F3E9D7;color:#3B2F2F;font-family:Georgia,serif}"
        "h1{font-size:22px;font-weight:normal}"
        "main{display:grid;grid-template-columns:repeat(auto-fit,minmax(420px,1fr));gap:24px}"
        "figure{margin:0}figcaption{font-size:14px;margin-bottom:8px}"
        "svg{width:100%;height:auto;display:block;border-radius:10px;box-shadow:0 6px 18px rgba(59,47,47,.18)}"
        "</style>"
        "<h1>Comic Study – sample panels built from manifest.json</h1>"
        f"<main>{html_panels}</main></html>",
        encoding="utf-8",
    )
    print(f"Wrote 4 sample panels + sheet.png + index.html to {out_dir}")


if __name__ == "__main__":
    main()
