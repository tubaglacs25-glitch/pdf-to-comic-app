"""Citation checks: confirm that every quote really is on the page it cites.

Both sides are normalized before comparing: NFKC ligatures, curly quotes and
dashes, soft hyphens, words hyphenated across a line break, runs of
whitespace, and case. Stored quotes are never rewritten by normalization —
only compared through it. There is no fuzzy matching: a near miss never
counts as verified.

Outcome for one quote:

1. found on the cited page -> ``verified``;
2. found on another page -> page number fixed, ``corrected_page``;
3. not found anywhere -> AI-written items are re-sent to the model once with
   the text of the cited pages, then checked again;
4. still unconfirmed -> the content is kept but the item is ``flagged``.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Literal

from . import prompts
from .llm import LLMClient, LLMError, parse_json_object

logger = logging.getLogger("comic_study.citations")

Status = Literal["verified", "corrected_page", "flagged"]

VERIFIED: Status = "verified"
CORRECTED: Status = "corrected_page"
FLAGGED: Status = "flagged"

# Join a word split by a hyphen (or soft hyphen) at the end of a line:
# "exam-\nple" -> "example".
_LINE_BREAK_HYPHEN_RE = re.compile(r"(?<=\w)[-\u2010\u2011\u00ad][ \t]*\n[ \t]*(?=\w)")
# Invisible marks that some PDFs leave inside words.
_INVISIBLE_RE = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff]")
_WHITESPACE_RE = re.compile(r"\s+")
_CHAR_TRANSLATION = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201a": "'",
        "\u201b": "'",
        "\u2032": "'",
        "\u0060": "'",
        "\u00b4": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u201e": '"',
        "\u201f": '"',
        "\u2033": '"',
        "\u00ab": '"',
        "\u00bb": '"',
        "\u2010": "-",
        "\u2011": "-",
        "\u2012": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2015": "-",
        "\u2212": "-",
        "\u00ad": "",
    }
)


def normalize_text(text: str) -> str:
    """Normalize text for exact quote comparison (never for display)."""
    if not text:
        return ""
    value = unicodedata.normalize("NFKC", text)
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    value = _INVISIBLE_RE.sub("", value)
    value = _LINE_BREAK_HYPHEN_RE.sub("", value)
    value = value.translate(_CHAR_TRANSLATION)
    value = _WHITESPACE_RE.sub(" ", value).strip()
    return value.casefold()


@dataclass(frozen=True)
class QuoteMatch:
    page_number: int
    corrected: bool


class PageIndex:
    """Normalized page texts, ready to answer "where is this quote?"."""

    def __init__(self, pages: list[tuple[int, str]]) -> None:
        self._raw = {number: text for number, text in pages}
        self._normalized: dict[int, str] = {}
        for number, text in pages:
            normalized = normalize_text(text)
            if normalized:
                self._normalized[number] = normalized

    def has_text(self, page_number: int) -> bool:
        return page_number in self._normalized

    def text(self, page_number: int) -> str:
        return self._raw.get(page_number, "")

    def locate(self, quote: str, cited_page: int) -> QuoteMatch | None:
        """Find ``quote`` in the document; the cited page wins when it matches.

        When the quote appears on several other pages (a repeated header, say),
        the page nearest the cited one is picked, with the lower page number
        breaking a tie.
        """
        needle = normalize_text(quote)
        if not needle:
            return None
        cited_text = self._normalized.get(cited_page)
        if cited_text is not None and needle in cited_text:
            return QuoteMatch(page_number=cited_page, corrected=False)
        candidates = [
            number
            for number, text in self._normalized.items()
            if number != cited_page and needle in text
        ]
        if not candidates:
            return None
        best = min(candidates, key=lambda number: (abs(number - cited_page), number))
        return QuoteMatch(page_number=best, corrected=True)


@dataclass(frozen=True)
class CitationCheck:
    status: Status
    page_number: int
    note: str | None


def flagged_note(page_number: int) -> str:
    return f"Quote not confirmed on page {page_number}."


def corrected_note(cited_page: int, found_page: int) -> str:
    return f"Quote found on page {found_page}, not page {cited_page}; page corrected."


def check_quote(index: PageIndex, quote: str, cited_page: int) -> CitationCheck:
    """Deterministic check of one quote against the cited page (and the rest)."""
    match = index.locate(quote, cited_page)
    if match is None:
        return CitationCheck(FLAGGED, cited_page, flagged_note(cited_page))
    if match.corrected:
        return CitationCheck(
            CORRECTED, match.page_number, corrected_note(cited_page, match.page_number)
        )
    return CitationCheck(VERIFIED, match.page_number, None)


# --------------------------------------------------------------------------
# One retry for quotes the model got wrong
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class QuoteFix:
    quote: str
    page_number: int
    status: Status
    note: str | None


def request_quote_fixes(
    llm: LLMClient, index: PageIndex, items: list[dict[str, Any]]
) -> dict[int, QuoteFix]:
    """Ask the model once for verbatim quotes for the items that failed.

    ``items`` holds ``label``, ``quote`` and ``page_number`` for each failed
    item; its list position is the index the model uses. Only the text of the
    cited pages is sent. Returns the fixes that pass verification, keyed by
    item index. A failed or unusable reply yields an empty dict: the caller
    flags those items and keeps the generated content.
    """
    if not items:
        return {}
    cited_pages = sorted(
        {
            int(item["page_number"])
            for item in items
            if index.has_text(int(item["page_number"]))
        }
    )
    if not cited_pages:
        return {}
    pages = [(number, index.text(number)) for number in cited_pages]
    try:
        response = llm.generate(
            system=prompts.quote_fix_system_prompt(),
            user=prompts.quote_fix_user_prompt(items, pages),
            schema=prompts.QUOTE_FIX_JSON_SCHEMA,
            temperature=0.0,
        )
        payload = parse_json_object(response.text)
    except (LLMError, ValueError) as exc:
        logger.warning("Quote-fix request failed; leaving items flagged: %s", exc)
        return {}
    return _parse_quote_fixes(payload, index, items, set(cited_pages))


def _parse_quote_fixes(
    payload: dict[str, Any],
    index: PageIndex,
    items: list[dict[str, Any]],
    supplied_pages: set[int],
) -> dict[int, QuoteFix]:
    raw_fixes = payload.get("fixes")
    if not isinstance(raw_fixes, list):
        logger.warning("Quote-fix reply had no fixes list")
        return {}
    fixes: dict[int, QuoteFix] = {}
    for raw in raw_fixes:
        if not isinstance(raw, dict):
            continue
        item_index = _as_int(raw.get("index"))
        page_number = _as_int(raw.get("page_number"))
        quote = raw.get("quote")
        if item_index is None or not 0 <= item_index < len(items) or item_index in fixes:
            continue
        if page_number not in supplied_pages or not isinstance(quote, str):
            continue
        cleaned_quote = " ".join(quote.split())
        if not cleaned_quote:
            continue
        if (
            len(cleaned_quote) > prompts.MAX_QUOTE_CHARS
            or len(cleaned_quote.split()) > prompts.MAX_QUOTE_WORDS
        ):
            continue
        check = check_quote(index, cleaned_quote, int(items[item_index]["page_number"]))
        if check.status == FLAGGED:
            continue
        fixes[item_index] = QuoteFix(
            quote=cleaned_quote,
            page_number=check.page_number,
            status=check.status,
            note=check.note,
        )
    return fixes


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
