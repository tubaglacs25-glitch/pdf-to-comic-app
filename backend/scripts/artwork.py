"""Hand-drawn backgrounds and props for comic panels.

Everything is plain SVG on the panel canvas (1200x900). Colours come from the
vintage paper theme so panels sit together with the app UI, and every shape
uses the same dark-brown ink outline as the Open Peeps characters that
build_assets.py lays on top.
"""

from __future__ import annotations

import random

INK = "#3B2F2F"
PAPER = "#F3E9D7"
CARD = "#FBF5E9"
SAGE = "#8A9A7B"
SAGE_DARK = "#6B7A5E"
SAGE_LIGHT = "#DDE4D2"
TERRA = "#9C4F37"
TERRA_LIGHT = "#BE6E52"
MUSTARD = "#C99A3D"
WOOD = "#C9A27E"
FLOOR = "#E3D5BC"
SHELF_BACK = "#D9C6A6"
BROWN = "#6B5049"

CANVAS_W = 1200
CANVAS_H = 900
PROP_SIZE = 300


def _svg(width: int, height: int, body: list[str]) -> str:
    return (
        f"<svg xmlns='http://www.w3.org/2000/svg' width='{width}' height='{height}' "
        f"viewBox='0 0 {width} {height}'>" + "".join(body) + "</svg>"
    )


def _rect(
    x: float,
    y: float,
    w: float,
    h: float,
    fill: str,
    *,
    rx: float = 6,
    sw: float = 5,
    stroke: str = INK,
) -> str:
    return (
        f"<rect x='{x}' y='{y}' width='{w}' height='{h}' rx='{rx}' fill='{fill}' "
        f"stroke='{stroke}' stroke-width='{sw}' stroke-linejoin='round'/>"
    )


def _line(x1: float, y1: float, x2: float, y2: float, *, sw: float = 5, stroke: str = INK) -> str:
    return (
        f"<line x1='{x1}' y1='{y1}' x2='{x2}' y2='{y2}' stroke='{stroke}' "
        f"stroke-width='{sw}' stroke-linecap='round'/>"
    )


def _circle(cx: float, cy: float, r: float, fill: str = "none", *, sw: float = 5, stroke: str = INK) -> str:
    return (
        f"<circle cx='{cx}' cy='{cy}' r='{r}' fill='{fill}' stroke='{stroke}' "
        f"stroke-width='{sw}'/>"
    )


def _path(d: str, fill: str = "none", *, sw: float = 5, stroke: str = INK) -> str:
    return (
        f"<path d='{d}' fill='{fill}' stroke='{stroke}' stroke-width='{sw}' "
        f"stroke-linecap='round' stroke-linejoin='round'/>"
    )


def _room(floor_y: int) -> list[str]:
    return [
        f"<rect width='{CANVAS_W}' height='{CANVAS_H}' fill='{PAPER}'/>",
        f"<rect y='{floor_y}' width='{CANVAS_W}' height='{CANVAS_H - floor_y}' fill='{FLOOR}'/>",
        _line(0, floor_y, CANVAS_W, floor_y, sw=5),
    ]


def _plant(x: float, base_y: float, scale: float = 1.0) -> list[str]:
    """A small potted plant with its pot resting on base_y."""
    s = scale
    pot_h, pot_top = 56 * s, base_y - 56 * s
    cx = x + 44 * s
    leaves = [
        f"M{cx} {pot_top} C{cx - 4 * s} {pot_top - 34 * s} {cx - 30 * s} {pot_top - 52 * s} {cx - 52 * s} {pot_top - 52 * s} "
        f"C{cx - 34 * s} {pot_top - 36 * s} {cx - 22 * s} {pot_top - 18 * s} {cx - 12 * s} {pot_top} Z",
        f"M{cx} {pot_top} C{cx + 2 * s} {pot_top - 40 * s} {cx + 22 * s} {pot_top - 66 * s} {cx + 44 * s} {pot_top - 70 * s} "
        f"C{cx + 30 * s} {pot_top - 46 * s} {cx + 22 * s} {pot_top - 24 * s} {cx + 10 * s} {pot_top} Z",
        f"M{cx} {pot_top} C{cx - 10 * s} {pot_top - 20 * s} {cx + 2 * s} {pot_top - 40 * s} {cx + 6 * s} {pot_top - 54 * s} "
        f"C{cx + 12 * s} {pot_top - 34 * s} {cx + 12 * s} {pot_top - 16 * s} {cx + 8 * s} {pot_top} Z",
    ]
    return [
        *[_path(d, SAGE) for d in leaves],
        _path(
            f"M{x + 10 * s} {pot_top} H{x + 78 * s} L{x + 68 * s} {base_y} H{x + 20 * s} Z",
            TERRA,
        ),
        _rect(x + 4 * s, pot_top - 8 * s, 80 * s, 14 * s, TERRA, rx=6, sw=5),
    ]


def classroom_svg() -> str:
    body = _room(floor_y=700)

    # Chalkboard with a wooden frame and a chalk tray.
    body += [
        _rect(70, 80, 640, 370, WOOD, rx=12, sw=6),
        _rect(94, 104, 592, 322, SAGE_DARK, rx=6, sw=5),
        _rect(112, 416, 250, 14, CARD, rx=6, sw=4),
        _rect(140, 404, 40, 12, CARD, rx=5, sw=4),
    ]
    # Chalk doodles: a cell-like circle, an arrow, a box and a wavy underline.
    body += [
        "<g fill='none' stroke='#F3E9D7' stroke-width='5' stroke-linecap='round' stroke-linejoin='round'>",
        "<circle cx='222' cy='236' r='58'/>",
        "<circle cx='222' cy='236' r='15' fill='#F3E9D7' stroke='none'/>",
        "<path d='M314 236 H428'/>",
        "<path d='M406 214 L430 236 L406 258'/>",
        "<rect x='476' y='188' width='104' height='94' rx='8'/>",
        "<path d='M148 352 q 30 -20 60 0 t 60 0 t 60 0 t 60 0'/>",
        "</g>",
    ]

    # Wall clock.
    body += [
        _circle(1022, 168, 76, CARD, sw=6),
        _circle(1022, 168, 60, "none", sw=6, stroke=MUSTARD),
        _line(1022, 168, 1022, 122, sw=7),
        _line(1022, 168, 1054, 186, sw=7),
        _circle(1022, 168, 8, INK, sw=0, stroke=INK),
    ]

    # Shelf with a stack of books and a plant.
    body += [
        _rect(796, 430, 316, 16, WOOD, rx=6, sw=5),
        _rect(870, 394, 130, 24, TERRA, rx=5, sw=5),
        _rect(882, 368, 106, 24, SAGE, rx=5, sw=5),
        _rect(866, 342, 138, 24, MUSTARD, rx=5, sw=5),
        *_plant(1030, 430, scale=0.82),
    ]
    return _svg(CANVAS_W, CANVAS_H, body)


def lab_svg() -> str:
    body = _room(floor_y=720)

    # Wall shelf with glassware.
    body += [
        _rect(60, 250, 520, 16, WOOD, rx=6, sw=5),
        _rect(88, 266, 20, 44, WOOD, rx=4, sw=5),
        _rect(532, 266, 20, 44, WOOD, rx=4, sw=5),
    ]
    # Erlenmeyer flask with sage liquid.
    body += [
        _path("M124 250 L134 214 L136 176 Q136 168 144 168 H164 Q172 168 172 176 L174 214 L184 250 Z", SAGE_LIGHT),
        _path("M132 220 H176 L184 246 Q185 250 180 250 H136 Q131 250 132 246 Z", SAGE, sw=0, stroke=SAGE),
        _line(129, 220, 179, 220, sw=4),
    ]
    # Round-bottom flask with mustard liquid.
    body += [
        _rect(286, 130, 32, 46, SAGE_LIGHT, rx=5, sw=5),
        _circle(302, 208, 46, SAGE_LIGHT, sw=5),
        "<path d='M256 208 A46 46 0 0 0 348 208 Z' fill='%s'/>" % MUSTARD,
        _line(256, 208, 348, 208, sw=4),
        _circle(288, 226, 8, CARD, sw=4),
        _circle(318, 236, 5, CARD, sw=4),
    ]
    # Test tubes in a terracotta rack.
    for i, (liquid, top) in enumerate([(SAGE, 152), (MUSTARD, 164), (TERRA_LIGHT, 146)]):
        x = 396 + i * 22
        body += [
            _rect(x, top, 20, 88, SAGE_LIGHT, rx=10, sw=4),
            _rect(x + 3, top + 34, 14, 46, liquid, rx=7, sw=0, stroke=liquid),
        ]
    body += [_rect(382, 210, 118, 40, TERRA, rx=8, sw=5)]

    # Wall poster with a simple molecule.
    body += [
        _rect(744, 56, 356, 240, CARD, rx=8, sw=5),
        _line(852, 168, 940, 142, sw=6),
        _line(940, 142, 1010, 212, sw=6),
        _line(1010, 212, 902, 232, sw=6),
        _line(902, 232, 852, 168, sw=6),
        _circle(852, 168, 26, TERRA, sw=5),
        _circle(940, 142, 20, SAGE, sw=5),
        _circle(1010, 212, 26, MUSTARD, sw=5),
        _circle(902, 232, 18, SAGE_DARK, sw=5),
    ]

    # Lab bench with a tripod and a heated flask.
    body += [
        _rect(700, 520, 480, 24, WOOD, rx=6, sw=5),
        _rect(726, 544, 22, 176, WOOD, rx=4, sw=5),
        _rect(1132, 544, 22, 176, WOOD, rx=4, sw=5),
        _line(852, 468, 896, 518, sw=5),
        _line(932, 468, 888, 518, sw=5),
        _line(892, 468, 892, 518, sw=5),
        _path("M862 388 H926 L954 458 Q960 470 942 470 H846 Q828 470 834 458 Z", SAGE_LIGHT),
        _path("M850 424 H938 L950 456 Q954 464 942 464 H846 Q834 464 838 456 Z", SAGE, sw=0, stroke=SAGE),
        _line(849, 424, 939, 424, sw=4),
        _rect(870, 344, 40, 44, SAGE_LIGHT, rx=5, sw=5),
        _circle(880, 404, 9, CARD, sw=4),
        _circle(902, 390, 6, CARD, sw=4),
        _circle(896, 416, 5, CARD, sw=4),
    ]
    return _svg(CANVAS_W, CANVAS_H, body)


BOOK_COLORS = [TERRA, SAGE, MUSTARD, BROWN, CARD, SAGE_DARK, TERRA_LIGHT, WOOD, CARD, SAGE]


def _book_row(rng: random.Random, x0: int, x1: int, base_y: int, max_h: int) -> list[str]:
    parts: list[str] = []
    x = x0
    while x + 30 <= x1:
        if rng.random() < 0.08:
            x += rng.randint(26, 52)
            continue
        w = rng.choice([24, 28, 32, 36, 40])
        h = rng.randint(int(max_h * 0.6), max_h)
        color = rng.choice(BOOK_COLORS)
        if rng.random() < 0.1 and x + w + int(h * 0.24) < x1:
            parts.append(
                f"<g transform='rotate(11 {x + w} {base_y})'>"
                + _rect(x, base_y - h, w, h, color, rx=4, sw=4)
                + "</g>"
            )
            x += w + int(h * 0.24)
            continue
        parts.append(_rect(x, base_y - h, w, h, color, rx=4, sw=4))
        if rng.random() < 0.45:
            parts.append(f"<rect x='{x + 5}' y='{base_y - h + 20}' width='{w - 10}' height='9' rx='4' fill='{CARD}'/>")
        x += w + 2
    return parts


def library_svg() -> str:
    body = _room(floor_y=748)

    # Big wooden bookcase with four shelves of books.
    body += [
        _rect(70, 70, 1060, 678, WOOD, rx=12, sw=6),
        _rect(96, 96, 1008, 626, SHELF_BACK, rx=6, sw=5),
    ]
    rng = random.Random(20261227)
    shelves = [(240, 132), (396, 134), (552, 134), (722, 148)]
    for index, (base_y, max_h) in enumerate(shelves):
        if index < len(shelves) - 1:
            body.append(_rect(96, base_y, 1008, 16, WOOD, rx=6, sw=5))
        body += _book_row(rng, 112, 1090, base_y, max_h)
    return _svg(CANVAS_W, CANVAS_H, body)


def bulb_svg() -> str:
    body = [
        f"<rect width='{PROP_SIZE}' height='{PROP_SIZE}' fill='none'/>",
        # rays
        _line(150, 34, 150, 10, sw=6),
        _line(64, 66, 46, 48, sw=6),
        _line(236, 66, 254, 48, sw=6),
        _line(34, 140, 10, 140, sw=6),
        _line(266, 140, 290, 140, sw=6),
        _line(64, 214, 46, 232, sw=6),
        _line(236, 214, 254, 232, sw=6),
        # bulb
        _path(
            "M150 46 C98 46 64 86 64 132 C64 168 86 192 112 206 L112 226 "
            "Q112 240 126 240 H174 Q188 240 188 226 L188 206 C214 192 236 168 236 132 "
            "C236 86 202 46 150 46 Z",
            MUSTARD,
            sw=6,
        ),
        _path("M130 190 V160 Q130 148 142 148 H158 Q170 148 170 160 V190", sw=6),
        _line(126, 256, 174, 256, sw=7),
        _line(134, 272, 166, 272, sw=7),
    ]
    return _svg(PROP_SIZE, PROP_SIZE, body)


def book_svg() -> str:
    body = [
        f"<rect width='{PROP_SIZE}' height='{PROP_SIZE}' fill='none'/>",
        "<g transform='rotate(-7 150 150)'>",
        _rect(76, 50, 160, 200, CARD, rx=8, sw=6),
        _rect(56, 44, 28, 212, TERRA, rx=8, sw=6),
        _rect(78, 44, 158, 212, TERRA, rx=8, sw=6),
        _line(108, 44, 108, 256, sw=4),
        _line(132, 110, 212, 110, sw=6, stroke=CARD),
        _line(132, 134, 190, 134, sw=6, stroke=CARD),
        _rect(176, 44, 22, 74, MUSTARD, rx=4, sw=4),
        "</g>",
    ]
    return _svg(PROP_SIZE, PROP_SIZE, body)


def flask_svg() -> str:
    body = [
        f"<rect width='{PROP_SIZE}' height='{PROP_SIZE}' fill='none'/>",
        _rect(122, 22, 56, 66, SAGE_LIGHT, rx=6, sw=6),
        _path("M112 88 H188 L250 250 Q256 270 234 270 H66 Q44 270 50 250 Z", SAGE_LIGHT, sw=6),
        _path("M96 176 H204 L240 250 Q244 262 230 262 H70 Q56 262 60 250 Z", SAGE, sw=0, stroke=SAGE),
        _line(96, 176, 204, 176, sw=5),
        _circle(122, 226, 11, CARD, sw=5),
        _circle(162, 206, 8, CARD, sw=5),
        _circle(180, 240, 6, CARD, sw=5),
        _line(206, 196, 226, 196, sw=5),
        _line(214, 222, 238, 222, sw=5),
    ]
    return _svg(PROP_SIZE, PROP_SIZE, body)


BACKGROUNDS = {
    "classroom": {
        "label": "Classroom",
        "description": "A green chalkboard, a wall clock and a shelf of books.",
        "draw": classroom_svg,
    },
    "lab": {
        "label": "Science lab",
        "description": "A shelf of glassware, a molecule poster and a lab bench.",
        "draw": lab_svg,
    },
    "library": {
        "label": "Library",
        "description": "A tall wooden bookcase packed with colourful books.",
        "draw": library_svg,
    },
}

PROPS = {
    "bulb": {
        "label": "Light bulb",
        "description": "A bright idea, a key insight or a light-bulb moment.",
        "draw": bulb_svg,
    },
    "book": {
        "label": "Book",
        "description": "A textbook, a definition or something quoted from the reading.",
        "draw": book_svg,
    },
    "flask": {
        "label": "Lab flask",
        "description": "An experiment, a chemical or a science lab topic.",
        "draw": flask_svg,
    },
}
