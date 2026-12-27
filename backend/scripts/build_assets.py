"""Build the comic art assets and the manifest the app and the LLM both read.

Characters are assembled from Open Peeps (CC0, Pablo Stanley) parts published in
the @opeepsfun/open-peeps package, then flattened into one SVG + PNG per
(character, pose, expression). Backgrounds and props come from scripts/artwork.py.
Every output is committed under app/assets/openpeeps, so the app never needs the
Open Peeps download at runtime.

Run from backend/ with the venv active:

    python -m scripts.build_assets

The first run downloads the Open Peeps source tarball (~1 MB) into
backend/.cache/open-peeps. Set PEEPS_SRC_DIR to reuse a local checkout.
"""

from __future__ import annotations

import io
import json
import os
import re
import tarfile
import urllib.request
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = BACKEND_DIR / "app" / "assets"
OUT_DIR = ASSETS_DIR / "openpeeps"
LAYOUTS_PATH = ASSETS_DIR / "layouts.json"
PEEPS_URL = "https://codeload.github.com/opeepsfun/open-peeps/tar.gz/refs/heads/master"
PEEPS_CACHE = BACKEND_DIR / ".cache" / "open-peeps"
ASSET_URL_PREFIX = "/assets/openpeeps"

# Vintage paper theme colours (same values as scripts/artwork.py).
INK = "#3B2F2F"
CARD = "#FBF5E9"

# Open Peeps composes every bust inside this fixed canvas (taken from Effigy.tsx).
BUST_VIEWBOX = (184.21621621621625, 210.7874999999999, 940.2702702702704, 1130.5875)
CHARACTER_PNG_SCALE = 0.64  # 940 x 1131 -> about 602 x 724 px

# --- The cast -----------------------------------------------------------------
# Open Peeps part names: body = lib/body/effigy/<Body>.tsx, head = lib/head/<Head>.tsx,
# face = lib/face/<Face>.tsx. Swap these to re-cast the comic.
CHARACTERS = {
    "mira": {
        "name": "Mira",
        "description": "Curious student with a dark top bun and a sage-green shirt.",
        "head": "Bun",
        "skin": "#E3B08A",
        "top": "#8A9A7B",
    },
    "dev": {
        "name": "Dev",
        "description": "Steady friend with short dark hair and a terracotta shirt.",
        "head": "ShortTwo",
        "skin": "#B67F5B",
        "top": "#9C4F37",
    },
}

POSES = {
    "rest": {
        "body": "Tee",
        "label": "Resting",
        "description": "Relaxed, arms down. Use for listening or a calm statement.",
    },
    "explain": {
        "body": "Explaining",
        "label": "Explaining",
        "description": "One hand out, palm up. Use when teaching a concept.",
    },
    "point": {
        "body": "PointingUp",
        "label": "Pointing up",
        "description": "One finger raised. Use for a key rule, a warning or 'remember this'.",
    },
    "notes": {
        "body": "Paper",
        "label": "Reading notes",
        "description": "Holds a sheet of paper. Use when quoting the book or checking a fact.",
    },
}

EXPRESSIONS = {
    "neutral": {
        "face": "Calm",
        "label": "Neutral",
        "description": "Calm and content. The safe everyday face.",
    },
    "happy": {
        "face": "BigSmile",
        "label": "Happy",
        "description": "A big open grin. Use for a win, a surprise or a fun fact.",
    },
    "confused": {
        "face": "Concerned",
        "label": "Confused",
        "description": "Worried frown with a sweat drop. Use for a common mistake or a tricky part.",
    },
}

BUBBLE_STYLES = {
    "speech": {
        "label": "Speech bubble",
        "description": "Words a character says out loud.",
    },
    "thought": {
        "label": "Thought bubble",
        "description": "A character's inner thinking, not spoken.",
    },
    "caption": {
        "label": "Caption box",
        "description": "The narrator setting the scene, taken from the book.",
    },
}

PROP_NONE = {
    "label": "No prop",
    "description": "Nothing extra in the scene.",
}


# --- Open Peeps source --------------------------------------------------------

def ensure_peeps_source() -> Path:
    """Return a folder that contains the Open Peeps `lib/` folder."""
    env_dir = os.getenv("PEEPS_SRC_DIR", "").strip()
    if env_dir:
        candidate = Path(env_dir).expanduser().resolve()
        if (candidate / "lib").is_dir():
            return candidate
        raise SystemExit(f"PEEPS_SRC_DIR={candidate} has no lib/ folder")

    cached = PEEPS_CACHE / "open-peeps-master"
    if (cached / "lib").is_dir():
        return cached

    print(f"Downloading Open Peeps source from {PEEPS_URL} ...")
    with urllib.request.urlopen(PEEPS_URL, timeout=60) as response:
        payload = response.read()
    PEEPS_CACHE.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as archive:
        archive.extractall(PEEPS_CACHE, filter="data")
    if not (cached / "lib").is_dir():
        raise SystemExit("Open Peeps download did not contain the expected lib/ folder")
    return cached


class PeepsLibrary:
    """Reads the TSX part files and composes them the way Effigy.tsx does."""

    PATH_RE = re.compile(
        r"<path\s+d='([^']+)'\s+fill=(?:\"([^\"]+)\"|\{(\w+)\})\s*/>", re.S
    )
    SIGNATURE_RE = re.compile(r"const \w+ = \(\{([^}]*)\}\)")
    IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)

    def __init__(self, lib_dir: Path) -> None:
        self.lib_dir = lib_dir
        effigy = (lib_dir / "Effigy.tsx").read_text(encoding="utf-8")
        self.hair_offsets = self._offsets(effigy, "createHair", "head")
        self.head_offsets = self._offsets(effigy, "createHead", "body")

    @staticmethod
    def _offsets(effigy: str, function: str, variable: str) -> dict[str, str]:
        body = effigy[effigy.find(f"const {function} ") :]
        body = body[: body.find("\n};")]
        pattern = (
            r"if \(" + variable + r"\.type === \"(\w+)\"\)\s*\{\s*return <g transform='([^']+)'>"
        )
        return {match.group(1): match.group(2) for match in re.finditer(pattern, body)}

    def _load(self, relative_path: str) -> tuple[dict[str, str], list[tuple[str, str, bool]]]:
        text = (self.lib_dir / relative_path).read_text(encoding="utf-8")
        defaults: dict[str, str] = {}
        signature = self.SIGNATURE_RE.search(text)
        if signature:
            for part in signature.group(1).split(","):
                if "=" in part:
                    key, value = part.split("=", 1)
                    defaults[key.strip()] = value.strip().strip('"')
        jsx = text[text.find("=> {") :]
        paths: list[tuple[str, str, bool]] = []
        for match in self.PATH_RE.finditer(jsx):
            if match.group(3):
                paths.append((match.group(1), match.group(3), True))
            else:
                paths.append((match.group(1), match.group(2), False))
        if not paths:
            raise SystemExit(f"No paths found in Open Peeps part {relative_path}")
        return defaults, paths

    def _layer(self, relative_path: str, matrix: tuple, colors: dict[str, str]) -> str:
        defaults, paths = self._load(relative_path)
        shapes = []
        for d, value, is_prop in paths:
            fill = (colors.get(value) or defaults.get(value, INK)) if is_prop else value
            shapes.append(f"<path d='{d}' fill='{fill}'/>")
        return f"<g transform='{format_matrix(matrix)}'>" + "".join(shapes) + "</g>"

    def character_svg(self, body: str, head: str, face: str, colors: dict[str, str]) -> str:
        hair_matrix = mat_mul(
            mat_mul(parse_transform(self.head_offsets.get(body, "")), translate(342, 190)),
            parse_transform(self.hair_offsets.get(head, "")),
        )
        face_matrix = mat_mul(
            parse_transform(self.head_offsets.get(body, "")), translate(531, 366)
        )
        body_matrix = translate(147, 639)

        vx, vy, vw, vh = BUST_VIEWBOX
        return (
            f"<svg xmlns='http://www.w3.org/2000/svg' width='{vw:.2f}' height='{vh:.2f}' "
            f"viewBox='{vx} {vy} {vw} {vh}'>"
            + self._layer(f"body/effigy/{body}.tsx", body_matrix, colors)
            + self._layer(f"head/{head}.tsx", hair_matrix, colors)
            + self._layer(f"face/{face}.tsx", face_matrix, colors)
            + "</svg>"
        )


# --- Small affine helpers (SVG transform lists -> one matrix) -------------------

def mat_mul(outer: tuple, inner: tuple) -> tuple:
    a1, b1, c1, d1, e1, f1 = outer
    a2, b2, c2, d2, e2, f2 = inner
    return (
        a1 * a2 + c1 * b2,
        b1 * a2 + d1 * b2,
        a1 * c2 + c1 * d2,
        b1 * c2 + d1 * d2,
        a1 * e2 + c1 * f2 + e1,
        b1 * e2 + d1 * f2 + f1,
    )


def translate(tx: float, ty: float) -> tuple:
    return (1.0, 0.0, 0.0, 1.0, tx, ty)


def parse_transform(value: str) -> tuple:
    matrix = PeepsLibrary.IDENTITY
    for name, args in re.findall(r"(\w+)\(([^)]*)\)", value or ""):
        numbers = [float(n) for n in re.split(r"[ ,]+", args.strip()) if n]
        if name == "translate":
            step = translate(numbers[0], numbers[1] if len(numbers) > 1 else 0.0)
        elif name == "scale":
            sx = numbers[0]
            sy = numbers[1] if len(numbers) > 1 else sx
            step = (sx, 0.0, 0.0, sy, 0.0, 0.0)
        elif name == "matrix":
            step = tuple(numbers)
        else:
            raise ValueError(f"Unsupported transform: {value}")
        matrix = mat_mul(matrix, step)
    return matrix


def format_matrix(matrix: tuple) -> str:
    values = " ".join(f"{value:.4f}".rstrip("0").rstrip(".") for value in matrix)
    return f"matrix({values})"


# --- Rasterising ----------------------------------------------------------------

def write_svg_and_png(svg: str, svg_path: Path, png_path: Path, scale: float) -> None:
    # PyMuPDF rasterises SVG with the same engine the PDF export uses later.
    import pymupdf

    svg_path.parent.mkdir(parents=True, exist_ok=True)
    svg_path.write_text(svg, encoding="utf-8")

    document = pymupdf.open(stream=svg.encode("utf-8"), filetype="svg")
    try:
        pixmap = document[0].get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=True)
    finally:
        document.close()
    pixmap.save(str(png_path))


# --- Builders -------------------------------------------------------------------

def url_for(relative: str) -> str:
    return f"{ASSET_URL_PREFIX}/{relative}"


def build_characters(library: PeepsLibrary, files: dict) -> None:
    for character_id, spec in CHARACTERS.items():
        colors = {"outlineColor": INK, "skinColor": spec["skin"], "topColor": spec["top"], "paperColor": CARD}
        for pose_id, pose in POSES.items():
            for expression_id, expression in EXPRESSIONS.items():
                svg = library.character_svg(
                    pose["body"], spec["head"], expression["face"], colors
                )
                relative = f"characters/{character_id}/{pose_id}_{expression_id}"
                write_svg_and_png(
                    svg,
                    OUT_DIR / f"{relative}.svg",
                    OUT_DIR / f"{relative}.png",
                    CHARACTER_PNG_SCALE,
                )
                files[relative] = {"svg": url_for(f"{relative}.svg"), "png": url_for(f"{relative}.png")}


def build_backgrounds_and_props(files: dict) -> None:
    from scripts import artwork

    for background_id, spec in artwork.BACKGROUNDS.items():
        svg = spec["draw"]()
        relative = f"backgrounds/{background_id}"
        write_svg_and_png(svg, OUT_DIR / f"{relative}.svg", OUT_DIR / f"{relative}.png", 1.0)
        files[relative] = {"svg": url_for(f"{relative}.svg"), "png": url_for(f"{relative}.png")}

    for prop_id, spec in artwork.PROPS.items():
        svg = spec["draw"]()
        relative = f"props/{prop_id}"
        write_svg_and_png(svg, OUT_DIR / f"{relative}.svg", OUT_DIR / f"{relative}.png", 1.0)
        files[relative] = {"svg": url_for(f"{relative}.svg"), "png": url_for(f"{relative}.png")}


def build_manifest(files: dict, layouts_doc: dict) -> dict:
    from scripts import artwork

    return {
        "version": 1,
        "credits": "Character art: Open Peeps by Pablo Stanley (CC0, openpeeps.com). Backgrounds and props drawn for this app.",
        "canvas": layouts_doc["canvas"],
        "defaults": {
            "character": "mira",
            "pose": "rest",
            "expression": "neutral",
            "background": "classroom",
            "prop": "none",
            "layout": "wide_single",
            "bubble_style": "speech",
        },
        "characters": {
            character_id: {
                "name": spec["name"],
                "description": spec["description"],
                "poses": list(POSES),
                "default_pose": "rest",
            }
            for character_id, spec in CHARACTERS.items()
        },
        "poses": {
            pose_id: {"label": pose["label"], "description": pose["description"]}
            for pose_id, pose in POSES.items()
        },
        "expressions": {
            expression_id: {
                "label": expression["label"],
                "description": expression["description"],
            }
            for expression_id, expression in EXPRESSIONS.items()
        },
        "backgrounds": {
            background_id: {
                "label": spec["label"],
                "description": spec["description"],
            }
            for background_id, spec in artwork.BACKGROUNDS.items()
        },
        "props": {
            "none": PROP_NONE,
            **{
                prop_id: {"label": spec["label"], "description": spec["description"]}
                for prop_id, spec in artwork.PROPS.items()
            },
        },
        "layouts": layouts_doc["layouts"],
        "bubble_styles": BUBBLE_STYLES,
        "files": files,
    }


def main() -> None:
    library = PeepsLibrary(ensure_peeps_source() / "lib")
    layouts_doc = json.loads(LAYOUTS_PATH.read_text(encoding="utf-8"))

    files: dict[str, dict[str, str]] = {}
    build_characters(library, files)
    build_backgrounds_and_props(files)

    manifest = build_manifest(files, layouts_doc)
    manifest_path = ASSETS_DIR / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    pngs = len(list(OUT_DIR.rglob("*.png")))
    svgs = len(list(OUT_DIR.rglob("*.svg")))
    print(f"Built {svgs} SVG and {pngs} PNG files in {OUT_DIR}")
    print(f"Wrote {manifest_path} ({len(files)} asset entries)")


if __name__ == "__main__":
    main()
