"""Prompt text and structured-output schemas for every LLM task.

Grounding rules live here once so concepts, panels and summaries all ask for
the same thing: facts only from the supplied pages, verbatim quotes, English
only. The page format (``[[PAGE n]]`` blocks) is also shared with the fake
client, which reads grounded sentences straight out of it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .assets import get_manifest


@dataclass(frozen=True)
class LevelSpec:
    key: str
    label: str
    tone: str


LEVELS: dict[str, LevelSpec] = {
    "eli2": LevelSpec(
        key="eli2",
        label="Explain like I'm 2",
        tone=(
            "Write for a very young child: tiny everyday words, playful comparisons, "
            "and one idea per sentence. Explain any technical word in the same breath."
        ),
    ),
    "little": LevelSpec(
        key="little",
        label="I know a little bit",
        tone=(
            "Write for a student who has heard the basics: plain language, define each "
            "key term in a short clause, and show how the ideas connect."
        ),
    ),
    "revising": LevelSpec(
        key="revising",
        label="I'm revising",
        tone=(
            "Write for a student revising for an exam: exact terms, compact definitions, "
            "and the facts an examiner would look for."
        ),
    ),
}
DEFAULT_LEVEL = "little"

IMPORTANCE_VALUES = ("core", "supporting", "detail")

MIN_CONCEPTS = 3
MAX_CONCEPTS = 12
MAX_TITLE_CHARS = 80
MAX_SIMPLE_CHARS = 240
MAX_LITERAL_CHARS = 280
MAX_QUOTE_CHARS = 400
MAX_QUOTE_WORDS = 30

MAX_CAPTION_CHARS = 240
MAX_NARRATION_CHARS = 240
MAX_WHAT_IT_MEANS_CHARS = 360
MAX_DIALOGUE_LINES = 2
MAX_DIALOGUE_CHARS = 140

DIAGRAM_TYPES = ("flow", "cycle", "layers", "compare")
MAX_DIAGRAM_TITLE_CHARS = 80
MAX_DIAGRAM_LABEL_CHARS = 40
MAX_DIAGRAM_DETAIL_CHARS = 90
MAX_DIAGRAM_EDGE_LABEL_CHARS = 40
MIN_DIAGRAM_NODES = 2
MAX_DIAGRAM_NODES = 6
MAX_DIAGRAM_EDGES = 8

MIN_TAKEAWAYS = 3
MAX_TAKEAWAYS = 8
MAX_TAKEAWAY_CHARS = 240

# Part of the cache key: bump it when prompt wording changes so old answers
# are not reused.
PROMPT_VERSION = "2026-12-27.3"

PAGE_MARKER_RE = re.compile(r"^\[\[PAGE (\d+)\]\]\s*$", re.MULTILINE)


def page_blocks(user_prompt: str) -> list[tuple[int, str]]:
    """Split a user prompt into ``(page_number, text)`` pairs at its page markers."""
    markers = list(PAGE_MARKER_RE.finditer(user_prompt))
    blocks: list[tuple[int, str]] = []
    for index, marker in enumerate(markers):
        end = markers[index + 1].start() if index + 1 < len(markers) else len(user_prompt)
        blocks.append((int(marker.group(1)), user_prompt[marker.end() : end].strip()))
    return blocks


def page_markers(pages: list[tuple[int, str]]) -> str:
    return "\n\n".join(f"[[PAGE {number}]]\n{text.strip()}" for number, text in pages)


CONCEPTS_JSON_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "title": {
            "type": "string",
            "description": "A short comic-style title for the document, max 80 characters.",
        },
        "concepts": {
            "type": "array",
            "description": "The main concepts, most important first.",
            "items": {
                "type": "object",
                "properties": {
                    "title": {
                        "type": "string",
                        "description": "Concept name or claim, max 80 characters.",
                    },
                    "simple_meaning": {
                        "type": "string",
                        "description": "Plain-language meaning for the reader, max 240 characters.",
                    },
                    "literal_meaning": {
                        "type": "string",
                        "description": "Precise textbook meaning, max 280 characters.",
                    },
                    "page_number": {
                        "type": "integer",
                        "description": "The page where the quote appears.",
                    },
                    "quote": {
                        "type": "string",
                        "description": "Word-for-word excerpt from that page, max 30 words.",
                    },
                    "importance": {
                        "type": "string",
                        "enum": list(IMPORTANCE_VALUES),
                        "description": "core = must-know, supporting = helps understanding, detail = nice to know.",
                    },
                },
                "required": [
                    "title",
                    "simple_meaning",
                    "literal_meaning",
                    "page_number",
                    "quote",
                    "importance",
                ],
            },
        },
    },
    "required": ["title", "concepts"],
}


def concepts_system_prompt(level: str) -> str:
    spec = LEVELS[level]
    return f"""You are the concept extractor for Comic Study, an app that turns a study PDF into a short comic.

GROUNDING RULES - never break these:
- Use only facts that appear in the PAGE texts given by the user. Never add outside facts, numbers, names, examples or opinions.
- Every quote must be copied word-for-word from a single page: one continuous excerpt of at most {MAX_QUOTE_WORDS} words. Do not fix spelling, grammar or punctuation.
- page_number must be the page that contains the quote.
- If the pages hold fewer than {MIN_CONCEPTS} solid concepts, return only the ones you can support. Never pad the list with invented ideas.
- Write everything in English.

TASK
Read the pages and return:
1. title - a short, lively comic-style title that is true to the pages (max {MAX_TITLE_CHARS} characters).
2. concepts - the {MIN_CONCEPTS} to {MAX_CONCEPTS} main concepts, most important first.

FOR EACH CONCEPT
- title: a clear name or claim (max {MAX_TITLE_CHARS} characters).
- simple_meaning: what it means in plain words for this reader (max {MAX_SIMPLE_CHARS} characters).
- literal_meaning: the precise, textbook wording of the idea (max {MAX_LITERAL_CHARS} characters).
- page_number: the single page where the quote appears.
- quote: the word-for-word excerpt (at most {MAX_QUOTE_WORDS} words).
- importance: "core" (must-know), "supporting" (helps understanding) or "detail" (nice to know).

READER LEVEL: {spec.label}
{spec.tone}

Return only JSON that matches the schema. No markdown, no commentary."""


def concepts_user_prompt(filename: str, pages: list[tuple[int, str]]) -> str:
    return f"PDF: {filename}\nPages with text: {len(pages)}\n\n{page_markers(pages)}"


CONCEPTS_RETRY_NOTE = (
    "Your previous answer could not be used. Reply with a single JSON object that follows the "
    "schema and every rule exactly: page_number must be one of the pages listed below, each quote "
    f"must be copied word-for-word from that page (at most {MAX_QUOTE_WORDS} words), and at least "
    f"{MIN_CONCEPTS} usable concepts are needed. No markdown, no commentary."
)

QUOTE_FIX_JSON_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "fixes": {
            "type": "array",
            "description": "One entry per item that can be supported with a verbatim quote.",
            "items": {
                "type": "object",
                "properties": {
                    "index": {
                        "type": "integer",
                        "description": "The item's index from the list.",
                    },
                    "page_number": {
                        "type": "integer",
                        "description": "The supplied page that contains the quote.",
                    },
                    "quote": {
                        "type": "string",
                        "description": f"Word-for-word excerpt from that page, max {MAX_QUOTE_WORDS} words.",
                    },
                },
                "required": ["index", "page_number", "quote"],
            },
        }
    },
    "required": ["fixes"],
}


def quote_fix_system_prompt() -> str:
    return f"""You are the quote checker for Comic Study, an app that turns a study PDF into a short comic.

Some items below have a quote that could not be found word-for-word in the PDF. Give each item a new quote that still supports its idea.

GROUNDING RULES - never break these:
- Choose one continuous excerpt of at most {MAX_QUOTE_WORDS} words from the PAGE text supplied by the user.
- Copy the excerpt word-for-word. Do not fix spelling, grammar or punctuation, and do not paraphrase.
- page_number must be the supplied page that contains your excerpt.
- The excerpt must support the same idea as the item. Do not change what the item claims.
- If none of the supplied text supports an item, leave that item out of "fixes". Never invent a quote.
- Write everything in English.

Return only JSON that matches the schema: fixes is a list of {{index, page_number, quote}}. No markdown, no commentary."""


def quote_fix_user_prompt(items: list[dict[str, object]], pages: list[tuple[int, str]]) -> str:
    lines = ["Items that need a verbatim quote:"]
    for index, item in enumerate(items):
        lines.append(f'{index}. {item["label"]} (cited page {item["page_number"]})')
        lines.append(f'   Quote that failed: {item["quote"]}')
    return "\n".join(lines) + f"\n\nSupplied pages:\n{page_markers(pages)}"


# --------------------------------------------------------------------------
# Panels
# --------------------------------------------------------------------------

_MANIFEST = get_manifest()


def _build_panels_schema() -> dict[str, Any]:
    character_ids = list(_MANIFEST["characters"])
    return {
        "type": "object",
        "properties": {
            "panels": {
                "type": "array",
                "description": "One panel per concept, in the same order as the concept list.",
                "items": {
                    "type": "object",
                    "properties": {
                        "concept_title": {
                            "type": "string",
                            "description": "Copied exactly from the concept list.",
                        },
                        "kind": {
                            "type": "string",
                            "enum": ["scene", "diagram"],
                            "description": "scene for ideas and examples, diagram for processes and cycles.",
                        },
                        "caption": {
                            "type": "string",
                            "description": f"Scene-setting narration, max {MAX_CAPTION_CHARS} characters.",
                        },
                        "narration": {
                            "type": "string",
                            "description": f"One plain sentence telling the idea, max {MAX_NARRATION_CHARS} characters.",
                        },
                        "dialogue": {
                            "type": "array",
                            "description": f"Up to {MAX_DIALOGUE_LINES} short speech bubbles.",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "speaker": {"type": "string", "enum": character_ids},
                                    "text": {
                                        "type": "string",
                                        "description": f"Max {MAX_DIALOGUE_CHARS} characters.",
                                    },
                                },
                                "required": ["speaker", "text"],
                            },
                        },
                        "what_it_really_means": {
                            "type": "string",
                            "description": (
                                "One clear exam-ready sentence, "
                                f"max {MAX_WHAT_IT_MEANS_CHARS} characters."
                            ),
                        },
                        "page_number": {
                            "type": "integer",
                            "description": "The supplied page that contains the quote.",
                        },
                        "quote": {
                            "type": "string",
                            "description": f"Word-for-word excerpt from that page, max {MAX_QUOTE_WORDS} words.",
                        },
                        "assets": {
                            "type": "object",
                            "properties": {
                                "characters": {
                                    "type": "array",
                                    "description": "One or two characters in the panel.",
                                    "items": {
                                        "type": "object",
                                        "properties": {
                                            "id": {"type": "string", "enum": character_ids},
                                            "pose": {
                                                "type": "string",
                                                "enum": list(_MANIFEST["poses"]),
                                            },
                                            "expression": {
                                                "type": "string",
                                                "enum": list(_MANIFEST["expressions"]),
                                            },
                                        },
                                        "required": ["id", "pose", "expression"],
                                    },
                                },
                                "background": {
                                    "type": "string",
                                    "enum": list(_MANIFEST["backgrounds"]),
                                },
                                "prop": {"type": "string", "enum": list(_MANIFEST["props"])},
                                "layout": {"type": "string", "enum": list(_MANIFEST["layouts"])},
                                "bubble_style": {
                                    "type": "string",
                                    "enum": list(_MANIFEST["bubble_styles"]),
                                },
                            },
                            "required": [
                                "characters",
                                "background",
                                "prop",
                                "layout",
                                "bubble_style",
                            ],
                        },
                        "diagram": {
                            "type": "object",
                            "description": "Include only when kind is diagram: a flow, cycle, layers or compare chart.",
                            "properties": {
                                "type": {"type": "string", "enum": list(DIAGRAM_TYPES)},
                                "title": {"type": "string"},
                                "nodes": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "properties": {
                                            "id": {"type": "string"},
                                            "label": {
                                                "type": "string",
                                                "description": f"Max {MAX_DIAGRAM_LABEL_CHARS} characters.",
                                            },
                                            "detail": {
                                                "type": "string",
                                                "description": f"Max {MAX_DIAGRAM_DETAIL_CHARS} characters.",
                                            },
                                        },
                                        "required": ["id", "label", "detail"],
                                    },
                                },
                                "edges": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "properties": {
                                            "from": {"type": "string"},
                                            "to": {"type": "string"},
                                            "label": {"type": "string"},
                                        },
                                        "required": ["from", "to", "label"],
                                    },
                                },
                            },
                            "required": ["type", "title", "nodes", "edges"],
                        },
                    },
                    "required": [
                        "concept_title",
                        "kind",
                        "caption",
                        "narration",
                        "dialogue",
                        "what_it_really_means",
                        "page_number",
                        "quote",
                        "assets",
                    ],
                },
            }
        },
        "required": ["panels"],
    }


PANELS_JSON_SCHEMA: dict[str, Any] = _build_panels_schema()


def _asset_catalog(manifest: dict[str, Any]) -> str:
    def described(items: dict[str, Any]) -> str:
        parts = []
        for key, spec in items.items():
            description = spec.get("description") or spec.get("label") or key
            parts.append(f"{key} ({description})")
        return "; ".join(parts)

    character_list = "; ".join(
        f"{key} ({spec['name']}: {spec['description']})"
        for key, spec in manifest["characters"].items()
    )
    scene_layouts = "; ".join(
        f"{key} ({spec['description']})"
        for key, spec in manifest["layouts"].items()
        if spec["kind"] == "scene"
    )
    return "\n".join(
        [
            f"- characters: {character_list}",
            f"- poses: {described(manifest['poses'])}",
            f"- expressions: {described(manifest['expressions'])}",
            f"- backgrounds: {described(manifest['backgrounds'])}",
            f"- props: {described(manifest['props'])}",
            f"- scene layouts: {scene_layouts}",
            f"- bubble styles: {described(manifest['bubble_styles'])}",
        ]
    )


def panels_system_prompt(level: str) -> str:
    spec = LEVELS[level]
    catalog = _asset_catalog(_MANIFEST)
    return f"""You are the comic writer for Comic Study, an app that turns a study PDF into a short comic.

GROUNDING RULES - never break these:
- Use only facts that appear in the PAGE texts given by the user. Never add outside facts, numbers, names, examples or opinions.
- Every quote must be copied word-for-word from a single supplied page: one continuous excerpt of at most {MAX_QUOTE_WORDS} words. Do not fix spelling, grammar or punctuation.
- page_number must be the supplied page that contains the quote.
- The quote must support the concept its panel belongs to.
- Write everything in English.

TASK
Write exactly one comic panel for each concept in the "Concepts to illustrate" list, in the same order. Set concept_title to the concept's title, copied exactly.

STORY STYLE - make it fun to read:
- Mira is the curious learner and Dev explains. If there is only one character, they think aloud.
- Treat the panels as scenes of one story: a puzzle or question first, then the discovery. Do not repeat greetings.
- Open each caption with a hook (a small mystery, surprise or challenge). Never start two captions the same way.
- Dialogue is lively: question, reaction, "aha" answer. Light humour is welcome.
- You may use one everyday comparison, clearly introduced with "Imagine" or "It is like". It only illustrates; it must not add any new fact.
- what_it_really_means stays plain and factual, with no story or comparison.

FOR EACH PANEL
- kind: "scene" for ideas, definitions and examples; "diagram" for processes, cycles, stages, layers or comparisons.
- caption: short narration that sets the scene (max {MAX_CAPTION_CHARS} characters).
- narration: one plain sentence telling the reader the idea (max {MAX_NARRATION_CHARS} characters).
- dialogue: up to {MAX_DIALOGUE_LINES} short speech bubbles (max {MAX_DIALOGUE_CHARS} characters each). Each speaker must be a character id from the list below.
- what_it_really_means: one clear sentence a student could write in an exam (max {MAX_WHAT_IT_MEANS_CHARS} characters).
- page_number and quote: the citation from the supplied pages.
- assets: pick only names from these lists:
{catalog}
- Scene panels: pick a background, a scene layout (wide_single, two_shot_left or two_shot_right), one or two characters, one prop and a bubble_style. Vary the background and the layout from panel to panel.
- Diagram panels: set assets.layout to "diagram_full" and include the "diagram" object with type (one of {", ".join(DIAGRAM_TYPES)}), title, {MIN_DIAGRAM_NODES} to {MAX_DIAGRAM_NODES} nodes (label max {MAX_DIAGRAM_LABEL_CHARS} characters, detail max {MAX_DIAGRAM_DETAIL_CHARS} characters) and up to {MAX_DIAGRAM_EDGES} edges that connect node ids. For "cycle", connect the nodes in a loop. Diagram panels may have an empty dialogue list.

READER LEVEL: {spec.label}
{spec.tone}

Return only JSON that matches the schema. No markdown, no commentary."""


def panels_user_prompt(
    filename: str, concepts: list[dict[str, Any]], pages: list[tuple[int, str]]
) -> str:
    lines = [f"PDF: {filename}", "Concepts to illustrate (one panel each, in this order):"]
    for index, concept in enumerate(concepts, start=1):
        lines.append(f'{index}. Concept: {concept["title"]}')
        lines.append(f'   Page: {concept["page_number"]}')
        lines.append(f'   Means: {concept["simple_meaning"]}')
        lines.append(f'   Literal: {concept["literal_meaning"]}')
        lines.append(f'   Quote: "{concept["quote"]}"')
    return "\n".join(lines) + f"\n\nPages these concepts cite:\n{page_markers(pages)}"


PANELS_RETRY_NOTE = (
    "Your previous answer could not be used. Reply with a single JSON object that follows the "
    "schema and every rule exactly: one panel per concept listed below, concept_title copied "
    "exactly, page_number on a supplied page, and each quote copied word-for-word from that page "
    f"(at most {MAX_QUOTE_WORDS} words). No markdown, no commentary."
)

PANELS_MISSING_NOTE = (
    "Write one panel for each concept listed below. Panels for the other concepts are already "
    "done, so return only these. Follow every grounding rule."
)


# --------------------------------------------------------------------------
# Summary
# --------------------------------------------------------------------------

SUMMARY_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "takeaways": {
            "type": "array",
            "description": "Short exam takeaways, most important first.",
            "items": {
                "type": "object",
                "properties": {
                    "text": {
                        "type": "string",
                        "description": f"One short exam takeaway, max {MAX_TAKEAWAY_CHARS} characters.",
                    },
                    "page_number": {
                        "type": "integer",
                        "description": "The page where the quote appears.",
                    },
                    "quote": {
                        "type": "string",
                        "description": f"Word-for-word excerpt from that page, max {MAX_QUOTE_WORDS} words.",
                    },
                },
                "required": ["text", "page_number", "quote"],
            },
        }
    },
    "required": ["takeaways"],
}


def summary_system_prompt(level: str) -> str:
    spec = LEVELS[level]
    return f"""You are the revision coach for Comic Study, an app that turns a study PDF into a short comic.

GROUNDING RULES - never break these:
- Use only facts that appear in the PAGE texts given by the user. Never add outside facts, numbers, names, examples or opinions.
- Every quote must be copied word-for-word from a single page: one continuous excerpt of at most {MAX_QUOTE_WORDS} words. Do not fix spelling, grammar or punctuation.
- page_number must be the page that contains the quote.
- If the pages hold fewer than {MIN_TAKEAWAYS} solid takeaways, return only the ones you can support. Never pad the list with invented ideas.
- Write everything in English.

TASK
Read the pages and return {MIN_TAKEAWAYS} to {MAX_TAKEAWAYS} short exam takeaways, most important first (aim for 5 to 8).
Each takeaway has:
- text: one short sentence a student can revise from (max {MAX_TAKEAWAY_CHARS} characters).
- page_number: the single page where the quote appears.
- quote: the word-for-word excerpt that backs it up (at most {MAX_QUOTE_WORDS} words).

READER LEVEL: {spec.label}
{spec.tone}

Return only JSON that matches the schema. No markdown, no commentary."""


def summary_user_prompt(filename: str, pages: list[tuple[int, str]]) -> str:
    return f"PDF: {filename}\nPages with text: {len(pages)}\n\n{page_markers(pages)}"


SUMMARY_RETRY_NOTE = (
    "Your previous answer could not be used. Reply with a single JSON object that follows the "
    f"schema and every rule exactly: {MIN_TAKEAWAYS} to {MAX_TAKEAWAYS} takeaways, page_number must "
    "be one of the pages listed below, and each quote must be copied word-for-word from that page "
    f"(at most {MAX_QUOTE_WORDS} words). No markdown, no commentary."
)
