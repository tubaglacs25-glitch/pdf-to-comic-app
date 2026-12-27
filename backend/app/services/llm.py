"""LLM access layer.

All Gemini traffic goes through the small ``LLMClient`` protocol, so routes
never import the SDK and tests can swap in ``FakeClient``. Failures are raised
as ``ApiError`` subclasses with stable codes, which the app's existing error
handler turns into the standard envelope:

- 503 ``llm_not_configured``  key or model ID missing / rejected
- 429 ``quota_exhausted``     Gemini free-tier rate limit (carries retry_after_s)
- 503 ``model_unavailable``   Gemini is down, timed out, or the model ID is wrong
- 502 ``bad_model_output``    the reply was not usable JSON, even after one retry
"""

from __future__ import annotations

import json
import logging
import math
import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Protocol, TypeVar

from ..config import settings
from ..errors import ApiError

logger = logging.getLogger("comic_study.llm")

MAX_OUTPUT_ATTEMPTS = 2
DEFAULT_RETRY_AFTER_S = 30
MAX_RETRY_AFTER_S = 120
DEFAULT_TEMPERATURE = 0.3
# Gemini often answers "currently experiencing high demand" (503) within a
# second or two; one short retry rides those spikes out.
OVERLOAD_API_ATTEMPTS = 2
OVERLOAD_RETRY_PAUSE_S = 1.0

T = TypeVar("T")


class LLMError(ApiError):
    """Base class for LLM failures; subclasses set ``status_code`` and ``code``."""

    status_code = 503
    code = "llm_error"

    def __init__(
        self,
        message: str,
        *,
        retry_after_s: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            type(self).status_code,
            type(self).code,
            message,
            retry_after_s=retry_after_s,
            details=details,
        )


class LLMNotConfiguredError(LLMError):
    code = "llm_not_configured"

    def __init__(self) -> None:
        super().__init__(
            "Gemini isn't set up on the server yet. Add GEMINI_API_KEY and "
            "GEMINI_MODEL to the backend environment, then try again."
        )


class QuotaExhaustedError(LLMError):
    status_code = 429
    code = "quota_exhausted"

    def __init__(self, retry_after_s: int = DEFAULT_RETRY_AFTER_S) -> None:
        wait = max(1, min(int(retry_after_s), MAX_RETRY_AFTER_S))
        super().__init__(
            f"Gemini's free quota is cooling down. Try again in about {wait} seconds.",
            retry_after_s=wait,
        )


class ModelUnavailableError(LLMError):
    code = "model_unavailable"

    def __init__(
        self,
        message: str | None = None,
        *,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message or "Gemini didn't answer just now. Please try again in a moment.",
            details=details,
        )


class BadModelOutputError(LLMError):
    status_code = 502
    code = "bad_model_output"

    def __init__(self) -> None:
        super().__init__(
            "Gemini's answer wasn't in the shape we expected, even after a second try. "
            "Please try again."
        )


@dataclass(frozen=True)
class LLMCall:
    system: str
    user: str
    schema: dict[str, Any]
    temperature: float


@dataclass(frozen=True)
class LLMResponse:
    text: str
    model: str
    usage: dict[str, Any] | None = None


class LLMClient(Protocol):
    model: str

    def generate(
        self,
        *,
        system: str,
        user: str,
        schema: dict[str, Any],
        temperature: float = DEFAULT_TEMPERATURE,
    ) -> LLMResponse: ...


# --------------------------------------------------------------------------
# JSON helpers
# --------------------------------------------------------------------------

_CODE_FENCE_RE = re.compile(r"^```[A-Za-z0-9_-]*\s*\n?(.*?)\n?```\s*$", re.DOTALL)


def parse_json_object(text: str | None) -> dict[str, Any]:
    """Parse a JSON object out of model text; raises ``ValueError`` otherwise.

    Handles the two realistic failure shapes: a ```json fence around an
    otherwise valid object, and a short prose preamble before the object.
    """
    if not isinstance(text, str) or not text.strip():
        raise ValueError("empty response")
    cleaned = text.strip()
    fence = _CODE_FENCE_RE.match(cleaned)
    if fence:
        cleaned = fence.group(1).strip()
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("response was not JSON") from None
        value = json.loads(cleaned[start : end + 1])
    if not isinstance(value, dict):
        raise ValueError("JSON was not an object")
    return value


def generate_checked(
    client: LLMClient,
    *,
    system: str,
    user: str,
    schema: dict[str, Any],
    parse: Callable[[dict[str, Any]], T],
    retry_note: str,
    temperature: float = DEFAULT_TEMPERATURE,
    attempts: int = MAX_OUTPUT_ATTEMPTS,
) -> T:
    """Ask for JSON, parse and validate it, and retry once on unusable output.

    Quota and availability errors are not retried here: they bubble straight
    up so the caller can tell the user to wait. On the second attempt the
    ``retry_note`` is put before the prompt, keeping the page blocks last.
    """
    last_error: Exception | None = None
    for attempt in range(attempts):
        prompt = user if attempt == 0 else f"{retry_note}\n\n{user}"
        response = client.generate(
            system=system, user=prompt, schema=schema, temperature=temperature
        )
        try:
            return parse(parse_json_object(response.text))
        except ValueError as exc:
            last_error = exc
            logger.warning(
                "Rejected model output on attempt %s/%s: %s", attempt + 1, attempts, exc
            )
    raise BadModelOutputError() from last_error


# --------------------------------------------------------------------------
# Gemini
# --------------------------------------------------------------------------


class GeminiClient:
    """Structured-output Gemini client using the official ``google-genai`` SDK."""

    def __init__(self, *, api_key: str, model: str, timeout_s: float = 45.0) -> None:
        from google import genai
        from google.genai import types

        self.model = model
        self._genai = genai
        self._types = types
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=int(timeout_s * 1000)),
        )

    def generate(
        self,
        *,
        system: str,
        user: str,
        schema: dict[str, Any],
        temperature: float = DEFAULT_TEMPERATURE,
    ) -> LLMResponse:
        from google.genai import errors as genai_errors

        types = self._types
        config = types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            response_json_schema=schema,
            temperature=temperature,
            # Low thinking: the default reasoning budget made a 3-page
            # structured request run past Gemini's own ~45 s deadline (HTTP 504).
            thinking_config=types.ThinkingConfig(thinking_level="low"),
        )
        response = None
        for attempt in range(OVERLOAD_API_ATTEMPTS):
            try:
                response = self._client.models.generate_content(
                    model=self.model, contents=user, config=config
                )
                break
            except genai_errors.APIError as exc:
                mapped = api_error_to_llm_error(exc, model=self.model)
                overloaded = int(getattr(exc, "code", 0) or 0) == 503 or str(
                    getattr(exc, "status", "")
                ).upper() == "UNAVAILABLE"
                if (
                    overloaded
                    and isinstance(mapped, ModelUnavailableError)
                    and attempt + 1 < OVERLOAD_API_ATTEMPTS
                ):
                    # 504 deadline errors are not retried: they already cost ~45 s.
                    time.sleep(OVERLOAD_RETRY_PAUSE_S)
                    continue
                raise mapped from exc
            except Exception as exc:
                if _is_transport_error(exc):
                    logger.warning("Gemini transport failure: %s", exc)
                    raise ModelUnavailableError() from exc
                raise
        assert response is not None  # the loop either returns a response or raises

        try:
            text = response.text
        except Exception as exc:
            logger.warning("Gemini response had no readable text: %s", exc)
            text = None
        if not text:
            logger.warning(
                "Gemini returned no text (finish_reason=%s)", _finish_reason(response)
            )
            raise BadModelOutputError()
        return LLMResponse(text=text, model=self.model, usage=_usage(response))


def _finish_reason(response: Any) -> str | None:
    try:
        return str(response.candidates[0].finish_reason)
    except Exception:
        return None


def _usage(response: Any) -> dict[str, Any] | None:
    meta = getattr(response, "usage_metadata", None)
    if meta is None:
        return None
    usage: dict[str, Any] = {}
    for field in ("prompt_token_count", "candidates_token_count", "total_token_count"):
        value = getattr(meta, field, None)
        if isinstance(value, int):
            usage[field] = value
    return usage or None


def _is_transport_error(exc: Exception) -> bool:
    """Timeouts and dropped connections surface as httpx/httpx2 classes."""
    if isinstance(exc, (TimeoutError, ConnectionError, OSError)):
        return True
    names = {cls.__name__ for cls in type(exc).__mro__}
    return bool(
        names
        & {
            "TimeoutException",
            "ConnectError",
            "TransportError",
            "NetworkError",
            "HTTPError",
            "UnknownApiResponseError",
        }
    )


def api_error_to_llm_error(exc: Any, *, model: str) -> LLMError:
    """Map a ``google.genai.errors.APIError`` onto our error envelope."""
    code = int(getattr(exc, "code", 0) or 0)
    status = str(getattr(exc, "status", "") or "").upper()
    message = str(getattr(exc, "message", "") or "")
    logger.warning("Gemini API error %s %s: %s", code, status, message)

    if code == 429 or status == "RESOURCE_EXHAUSTED":
        return QuotaExhaustedError(_retry_after_seconds(exc))
    if code in (401, 403) or status in {"UNAUTHENTICATED", "PERMISSION_DENIED"}:
        return LLMNotConfiguredError()
    if code == 400 and ("API_KEY_INVALID" in message.upper() or "API KEY" in message.upper()):
        return LLMNotConfiguredError()
    if code == 404 or status == "NOT_FOUND":
        return ModelUnavailableError(
            "The Gemini model named in GEMINI_MODEL isn't available with this API key. "
            "Check the model ID and try again.",
            details={"model": model},
        )
    return ModelUnavailableError()


def _retry_after_seconds(exc: Any) -> int:
    """Read Google's ``RetryInfo.retryDelay`` (e.g. ``"37s"``) when present."""
    delay = _find_retry_delay(getattr(exc, "details", None))
    if delay is None:
        return DEFAULT_RETRY_AFTER_S
    return max(1, min(int(math.ceil(delay)), MAX_RETRY_AFTER_S))


def _find_retry_delay(value: Any) -> float | None:
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "retryDelay" and isinstance(item, str):
                match = re.match(r"\s*([0-9]+(?:\.[0-9]+)?)s\s*$", item)
                if match:
                    return float(match.group(1))
            found = _find_retry_delay(item)
            if found is not None:
                return found
    elif isinstance(value, list):
        for item in value:
            found = _find_retry_delay(item)
            if found is not None:
                return found
    return None


def get_llm_client() -> LLMClient:
    """FastAPI dependency: the configured client, or a clear 503 error."""
    provider = settings.llm_provider
    if provider == "fake":
        return FakeClient()
    if provider != "gemini":
        logger.warning("Unknown LLM_PROVIDER=%r; using Gemini.", provider)
    if not (settings.gemini_api_key and settings.gemini_model):
        raise LLMNotConfiguredError()
    return GeminiClient(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
        timeout_s=settings.gemini_timeout_s,
    )


# --------------------------------------------------------------------------
# Fake client (tests, offline demo, eval)
# --------------------------------------------------------------------------


class FakeClient:
    """Offline stand-in for ``GeminiClient``.

    ``script`` items are consumed one per call: a dict (returned as JSON), a
    raw string (parsed like real model text), an exception instance (raised),
    or a callable ``(system, user, schema) -> dict | str``. When the script is
    empty, a deterministic heuristic answers from the ``[[PAGE n]]`` blocks in
    the prompt using only real sentences from those pages.
    """

    def __init__(self, script: list[Any] | None = None, *, model: str = "fake-gemini") -> None:
        self.model = model
        self._script: list[Any] = list(script or [])
        self.calls: list[LLMCall] = []

    def generate(
        self,
        *,
        system: str,
        user: str,
        schema: dict[str, Any],
        temperature: float = DEFAULT_TEMPERATURE,
    ) -> LLMResponse:
        self.calls.append(
            LLMCall(system=system, user=user, schema=schema, temperature=temperature)
        )
        if self._script:
            item = self._script.pop(0)
            if isinstance(item, BaseException):
                raise item
            if callable(item):
                item = item(system=system, user=user, schema=schema)
            if isinstance(item, dict):
                item = json.dumps(item)
            return LLMResponse(text=str(item), model=self.model)
        return LLMResponse(text=json.dumps(_heuristic_answer(schema, user)), model=self.model)


def _heuristic_answer(schema: dict[str, Any], user: str) -> dict[str, Any]:
    properties = schema.get("properties", {})
    if "concepts" in properties:
        return _heuristic_concepts(user)
    if "panels" in properties:
        return _heuristic_panels(user)
    if "takeaways" in properties:
        return _heuristic_takeaways(user)
    raise BadModelOutputError()


_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_CONCEPT_LINE_RE = re.compile(r"^\d+\.\s*Concept:\s*(.+)$")
_PROMPT_CONCEPT_FIELDS = (
    ("Page:", "page_number"),
    ("Quote:", "quote"),
    ("Means:", "simple_meaning"),
    ("Literal:", "literal_meaning"),
)


def _clip_text(text: str, limit: int) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def _page_sentences(text: str) -> list[str]:
    """Real sentences from one page, without its heading line."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    flat = " ".join(text.split())
    # Drop the page's heading line so the first "sentence" is real prose.
    heading = lines[0] if lines else ""
    if (
        heading
        and len(heading.split()) <= 8
        and not heading.endswith((".", "!", "?", ",", ";"))
        and flat.startswith(heading)
    ):
        flat = flat[len(heading) :].strip()
    return [sentence.strip() for sentence in _SENTENCE_SPLIT_RE.split(flat) if sentence.strip()]


def _grounded_sentences(
    pages: list[tuple[int, str]], limit: int = 5
) -> list[tuple[int, str]]:
    """Pick real 6-to-30-word sentences, spread across the pages."""
    candidates: list[tuple[int, str]] = []
    seen: set[str] = set()
    for page_number, text in pages:
        for sentence in _page_sentences(text):
            words = sentence.split()
            key = sentence.casefold()
            if 6 <= len(words) <= 30 and key not in seen:
                seen.add(key)
                candidates.append((page_number, sentence))

    # Spread the pick across pages: first sentence of each page, then seconds.
    per_page: dict[int, list[tuple[int, str]]] = {}
    for page_number, sentence in candidates:
        per_page.setdefault(page_number, []).append((page_number, sentence))
    picked: list[tuple[int, str]] = []
    depth = 0
    while len(picked) < limit and any(len(items) > depth for items in per_page.values()):
        for items in per_page.values():
            if len(items) > depth and len(picked) < limit:
                picked.append(items[depth])
        depth += 1
    return picked


def _heuristic_concepts(user: str) -> dict[str, Any]:
    """Pick real sentences from the pages so quotes always match the PDF."""
    from .prompts import MAX_SIMPLE_CHARS, MAX_TITLE_CHARS, page_blocks

    pages = page_blocks(user)
    lines = [line.strip() for _, text in pages for line in text.splitlines() if line.strip()]
    title = " ".join((lines[0] if lines else "Study notes").split())
    if len(title) > MAX_TITLE_CHARS:
        title = " ".join(title.split()[:8])[: MAX_TITLE_CHARS - 1].rstrip() + "…"

    picked = _grounded_sentences(pages, limit=5)
    if len(picked) < 3:
        raise BadModelOutputError()

    importances = ("core", "supporting", "supporting", "detail", "detail")
    concepts = []
    for index, (page_number, sentence) in enumerate(picked):
        short = " ".join(sentence.split()[:7]).rstrip(",;:.") + "…"
        simple = sentence if len(sentence) <= MAX_SIMPLE_CHARS - 20 else sentence[: MAX_SIMPLE_CHARS - 21].rstrip() + "…"
        concepts.append(
            {
                "title": short[:79] + "…" if len(short) > 79 else short,
                "simple_meaning": f"In simple words: {simple}",
                "literal_meaning": f"The page says it like this: {sentence}",
                "page_number": page_number,
                "quote": sentence,
                "importance": importances[min(index, len(importances) - 1)],
            }
        )
    return {"title": title, "concepts": concepts}


def _heuristic_prompt_concepts(user: str) -> list[dict[str, Any]]:
    """Read the numbered concept list back out of a panels prompt."""
    concepts: list[dict[str, Any]] = []
    for raw_line in user.splitlines():
        line = raw_line.strip()
        match = _CONCEPT_LINE_RE.match(line)
        if match:
            concepts.append({"title": match.group(1).strip()})
            continue
        if not concepts:
            continue
        for prefix, field in _PROMPT_CONCEPT_FIELDS:
            if line.startswith(prefix):
                value = line[len(prefix) :].strip()
                if field == "page_number":
                    value = int(value) if value.isdigit() else 1
                elif field == "quote":
                    value = value.strip('"')
                concepts[-1][field] = value
                break
    return concepts


def _heuristic_panels(user: str) -> dict[str, Any]:
    """One grounded panel per listed concept, rotating assets and adding diagrams."""
    from .assets import get_manifest
    from .prompts import (
        MAX_CAPTION_CHARS,
        MAX_DIAGRAM_LABEL_CHARS,
        MAX_DIALOGUE_CHARS,
        MAX_NARRATION_CHARS,
        MAX_WHAT_IT_MEANS_CHARS,
        page_blocks,
    )

    concepts = _heuristic_prompt_concepts(user)
    if not concepts:
        raise BadModelOutputError()
    pages = dict(page_blocks(user))

    manifest = get_manifest()
    backgrounds = list(manifest["backgrounds"])
    scene_layouts = [
        key for key, spec in manifest["layouts"].items() if spec["kind"] == "scene"
    ]
    props = [key for key in manifest["props"] if key != "none"]
    characters = list(manifest["characters"])
    diagram_words = ("cycle", "stage", "process", "steps", "step", "flow", "layer", "compare")

    panels: list[dict[str, Any]] = []
    for index, concept in enumerate(concepts):
        title = concept.get("title") or "Study point"
        page_number = concept.get("page_number", 1)
        sentences = _page_sentences(pages.get(page_number, ""))
        short_sentences = [s for s in sentences if 4 <= len(s.split()) <= 30]
        quote = concept.get("quote") or (short_sentences[0] if short_sentences else "")
        if not quote:
            continue

        blob = f"{title} {concept.get('simple_meaning', '')}".lower()
        is_diagram = any(word in blob for word in diagram_words)
        first = characters[0]
        second = characters[min(1, len(characters) - 1)]

        dialogue = [{"speaker": first, "text": _clip_text(quote, MAX_DIALOGUE_CHARS)}]
        other = next((s for s in short_sentences if s != quote), "")
        if other:
            dialogue.append({"speaker": second, "text": _clip_text(other, MAX_DIALOGUE_CHARS)})

        panel: dict[str, Any] = {
            "concept_title": title,
            "kind": "scene",
            "caption": _clip_text(f"Next up: {title}.", MAX_CAPTION_CHARS),
            "narration": _clip_text(concept.get("simple_meaning") or title, MAX_NARRATION_CHARS),
            "dialogue": dialogue,
            "what_it_really_means": _clip_text(
                concept.get("literal_meaning") or quote, MAX_WHAT_IT_MEANS_CHARS
            ),
            "page_number": page_number,
            "quote": quote,
            "assets": {
                "characters": [
                    {
                        "id": first,
                        "pose": "explain" if index % 2 == 0 else "notes",
                        "expression": "happy" if index % 2 == 0 else "neutral",
                    },
                    {
                        "id": second,
                        "pose": "rest",
                        "expression": "confused" if index % 3 == 0 else "neutral",
                    },
                ],
                "background": backgrounds[index % len(backgrounds)],
                "prop": props[index % len(props)] if props else "none",
                "layout": scene_layouts[index % len(scene_layouts)]
                if scene_layouts
                else "wide_single",
                "bubble_style": "speech" if index % 2 == 0 else "thought",
            },
        }
        if is_diagram:
            labels = [_clip_text(title, MAX_DIAGRAM_LABEL_CHARS)]
            for sentence in short_sentences[:2]:
                labels.append(_clip_text(sentence, MAX_DIAGRAM_LABEL_CHARS))
                if len(labels) >= 3:
                    break
            if len(labels) < 2:
                labels.append(
                    _clip_text(concept.get("simple_meaning") or title, MAX_DIAGRAM_LABEL_CHARS)
                )
            nodes = [
                {"id": f"n{position + 1}", "label": label, "detail": ""}
                for position, label in enumerate(labels)
            ]
            edges = [
                {"from": nodes[i]["id"], "to": nodes[i + 1]["id"], "label": ""}
                for i in range(len(nodes) - 1)
            ]
            diagram_type = "cycle" if "cycle" in blob else "flow"
            if diagram_type == "cycle" and len(nodes) > 1:
                edges.append({"from": nodes[-1]["id"], "to": nodes[0]["id"], "label": ""})
            panel["kind"] = "diagram"
            panel["assets"]["layout"] = "diagram_full"
            panel["diagram"] = {
                "type": diagram_type,
                "title": _clip_text(title, 80),
                "nodes": nodes,
                "edges": edges,
            }
        panels.append(panel)

    if not panels:
        raise BadModelOutputError()
    return {"panels": panels}


def _heuristic_takeaways(user: str) -> dict[str, Any]:
    """Real sentences from the pages, each citing where it came from."""
    from .prompts import MAX_TAKEAWAY_CHARS, page_blocks

    picked = _grounded_sentences(page_blocks(user), limit=5)
    if len(picked) < 3:
        raise BadModelOutputError()
    return {
        "takeaways": [
            {
                "text": _clip_text(sentence, MAX_TAKEAWAY_CHARS),
                "page_number": page_number,
                "quote": sentence,
            }
            for page_number, sentence in picked
        ]
    }
