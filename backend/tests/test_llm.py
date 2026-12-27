import json

import httpx2
import pytest
from google.genai import errors as genai_errors

from app.config import settings
from app.services import cache, prompts
from app.services.concepts import validate_model_concepts
from app.services.llm import (
    BadModelOutputError,
    FakeClient,
    GeminiClient,
    LLMNotConfiguredError,
    ModelUnavailableError,
    QuotaExhaustedError,
    api_error_to_llm_error,
    generate_checked,
    get_llm_client,
    parse_json_object,
)


# --------------------------------------------------------------------------
# parse_json_object
# --------------------------------------------------------------------------


def test_parse_plain_json_object():
    assert parse_json_object('{"a": 1}') == {"a": 1}


def test_parse_code_fenced_json():
    text = '```json\n{"title": "Leaves", "concepts": []}\n```'
    assert parse_json_object(text) == {"title": "Leaves", "concepts": []}


def test_parse_json_with_prose_around_it():
    text = 'Sure! Here is the JSON:\n{"ok": true}\nHope that helps.'
    assert parse_json_object(text) == {"ok": True}


@pytest.mark.parametrize("text", ["", "   ", None, "not json", "[1, 2, 3]", "{broken"])
def test_parse_rejects_non_objects_and_garbage(text):
    with pytest.raises(ValueError):
        parse_json_object(text)


# --------------------------------------------------------------------------
# generate_checked: one retry, then bad_model_output
# --------------------------------------------------------------------------


def _parse(payload):
    if payload.get("ok") is not True:
        raise ValueError("missing ok")
    return payload


def test_generate_checked_returns_first_valid_answer():
    fake = FakeClient([{"ok": True}])
    result = generate_checked(
        fake, system="s", user="u", schema={}, parse=_parse, retry_note="FIX IT"
    )
    assert result == {"ok": True}
    assert len(fake.calls) == 1


def test_generate_checked_retries_once_and_keeps_pages_last():
    fake = FakeClient(["not json", {"ok": True}])
    result = generate_checked(
        fake, system="s", user="[[PAGE 1]]\ntext", schema={}, parse=_parse, retry_note="FIX IT"
    )
    assert result == {"ok": True}
    assert len(fake.calls) == 2
    assert fake.calls[0].user == "[[PAGE 1]]\ntext"
    assert fake.calls[1].user.startswith("FIX IT")
    assert fake.calls[1].user.endswith("[[PAGE 1]]\ntext")


def test_generate_checked_gives_up_after_two_bad_answers():
    fake = FakeClient(["nope", '{"ok": false}'])
    with pytest.raises(BadModelOutputError) as caught:
        generate_checked(
            fake, system="s", user="u", schema={}, parse=_parse, retry_note="FIX IT"
        )
    assert len(fake.calls) == 2
    assert caught.value.status_code == 502
    assert caught.value.code == "bad_model_output"
    assert "error" in caught.value.to_dict()


def test_quota_error_is_not_retried():
    fake = FakeClient([QuotaExhaustedError(30), {"ok": True}])
    with pytest.raises(QuotaExhaustedError):
        generate_checked(
            fake, system="s", user="u", schema={}, parse=_parse, retry_note="FIX IT"
        )
    assert len(fake.calls) == 1


# --------------------------------------------------------------------------
# Error shapes
# --------------------------------------------------------------------------


def test_error_envelopes_have_stable_codes():
    quota = QuotaExhaustedError(37)
    assert quota.status_code == 429
    assert quota.to_dict() == {
        "error": {
            "code": "quota_exhausted",
            "message": "Gemini's free quota is cooling down. Try again in about 37 seconds.",
            "retry_after_s": 37,
        }
    }
    assert LLMNotConfiguredError().to_dict()["error"]["code"] == "llm_not_configured"
    assert LLMNotConfiguredError().status_code == 503
    assert ModelUnavailableError().to_dict()["error"]["code"] == "model_unavailable"
    assert ModelUnavailableError().status_code == 503
    assert BadModelOutputError().to_dict()["error"]["code"] == "bad_model_output"
    assert BadModelOutputError().status_code == 502


def _api_error(code, status, message="", details=None):
    error = {"code": code, "status": status, "message": message}
    if details is not None:
        error["details"] = details
    return genai_errors.APIError(code, {"error": error})


def test_maps_429_to_quota_error_with_retry_delay():
    exc = _api_error(
        429,
        "RESOURCE_EXHAUSTED",
        "Quota exceeded",
        [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "37.4s"}],
    )
    mapped = api_error_to_llm_error(exc, model="gemini-3.8-flash")
    assert isinstance(mapped, QuotaExhaustedError)
    assert mapped.retry_after_s == 38


def test_maps_429_without_retry_info_to_default_wait():
    mapped = api_error_to_llm_error(_api_error(429, "RESOURCE_EXHAUSTED"), model="m")
    assert isinstance(mapped, QuotaExhaustedError)
    assert mapped.retry_after_s == 30


@pytest.mark.parametrize(
    ("code", "status", "message"),
    [
        (503, "UNAVAILABLE", "The model is overloaded"),
        (500, "INTERNAL", "Internal error"),
        (400, "INVALID_ARGUMENT", "Request contains an invalid argument."),
    ],
)
def test_maps_server_and_request_failures_to_model_unavailable(code, status, message):
    mapped = api_error_to_llm_error(_api_error(code, status, message), model="m")
    assert isinstance(mapped, ModelUnavailableError)
    assert mapped.status_code == 503


def test_maps_unknown_model_to_model_unavailable_with_model_name():
    mapped = api_error_to_llm_error(_api_error(404, "NOT_FOUND", "models/typo"), model="typo")
    assert isinstance(mapped, ModelUnavailableError)
    assert mapped.details == {"model": "typo"}


@pytest.mark.parametrize(
    ("code", "status", "message"),
    [
        (400, "INVALID_ARGUMENT", "API key not valid. Please pass a valid API key. API_KEY_INVALID"),
        (401, "UNAUTHENTICATED", "Request had invalid authentication credentials."),
        (403, "PERMISSION_DENIED", "Permission denied"),
    ],
)
def test_maps_key_problems_to_not_configured(code, status, message):
    mapped = api_error_to_llm_error(_api_error(code, status, message), model="m")
    assert isinstance(mapped, LLMNotConfiguredError)
    assert mapped.status_code == 503


# --------------------------------------------------------------------------
# GeminiClient wrapper (SDK stubbed out, no network)
# --------------------------------------------------------------------------


class _StubModels:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.kwargs = None

    def generate_content(self, **kwargs):
        self.kwargs = kwargs
        if self.error is not None:
            raise self.error
        return self.result


class _StubClient:
    def __init__(self, models):
        self.models = models


class _StubResponse:
    def __init__(self, text):
        self.text = text
        self.candidates = []
        self.usage_metadata = None


def _gemini_with(models):
    client = GeminiClient(api_key="test-key", model="gemini-3.8-flash", timeout_s=12)
    client._client = _StubClient(models)
    return client


def test_gemini_client_requests_structured_json():
    models = _StubModels(result=_StubResponse('{"concepts": []}'))
    client = _gemini_with(models)
    schema = {"type": "object", "properties": {"concepts": {"type": "array"}}}

    response = client.generate(system="be grounded", user="[[PAGE 1]]\nHello", schema=schema)

    assert response.text == '{"concepts": []}'
    assert response.model == "gemini-3.8-flash"
    assert models.kwargs["model"] == "gemini-3.8-flash"
    assert models.kwargs["contents"] == "[[PAGE 1]]\nHello"
    config = models.kwargs["config"]
    assert config.system_instruction == "be grounded"
    assert config.response_mime_type == "application/json"
    assert config.response_json_schema == schema
    assert config.temperature == pytest.approx(0.3)
    # The SDK coerces "low" to its ThinkingLevel enum, whose wire value is "LOW".
    assert config.thinking_config.thinking_level.value == "LOW"


def test_gemini_client_empty_answer_is_bad_output():
    client = _gemini_with(_StubModels(result=_StubResponse(None)))
    with pytest.raises(BadModelOutputError):
        client.generate(system="s", user="u", schema={})


def test_gemini_client_maps_sdk_errors():
    quota = _api_error(429, "RESOURCE_EXHAUSTED", "slow down")
    client = _gemini_with(_StubModels(error=quota))
    with pytest.raises(QuotaExhaustedError) as caught:
        client.generate(system="s", user="u", schema={})
    assert caught.value.retry_after_s == 30


class _SeqModels:
    def __init__(self, items):
        self.items = list(items)
        self.calls = 0

    def generate_content(self, **kwargs):
        item = self.items[min(self.calls, len(self.items) - 1)]
        self.calls += 1
        if isinstance(item, BaseException):
            raise item
        return item


def test_gemini_client_retries_once_on_high_demand_503(monkeypatch):
    import app.services.llm as llm_module

    sleeps: list[float] = []
    monkeypatch.setattr(llm_module.time, "sleep", lambda s: sleeps.append(s))
    models = _SeqModels(
        [_api_error(503, "UNAVAILABLE", "high demand"), _StubResponse('{"ok": true}')]
    )
    client = _gemini_with(models)

    response = client.generate(system="s", user="u", schema={})

    assert response.text == '{"ok": true}'
    assert models.calls == 2
    assert sleeps == [llm_module.OVERLOAD_RETRY_PAUSE_S]


def test_gemini_client_gives_up_after_two_high_demand_503s(monkeypatch):
    import app.services.llm as llm_module

    monkeypatch.setattr(llm_module.time, "sleep", lambda s: None)
    busy = _api_error(503, "UNAVAILABLE", "high demand")
    models = _SeqModels([busy, busy])
    client = _gemini_with(models)

    with pytest.raises(ModelUnavailableError):
        client.generate(system="s", user="u", schema={})
    assert models.calls == 2


def test_gemini_client_does_not_retry_quota_or_deadline(monkeypatch):
    import app.services.llm as llm_module

    sleeps: list[float] = []
    monkeypatch.setattr(llm_module.time, "sleep", lambda s: sleeps.append(s))

    quota_models = _SeqModels([_api_error(429, "RESOURCE_EXHAUSTED", "slow down"), _StubResponse("{}")])
    with pytest.raises(QuotaExhaustedError):
        _gemini_with(quota_models).generate(system="s", user="u", schema={})
    assert quota_models.calls == 1

    deadline_models = _SeqModels([_api_error(504, "DEADLINE_EXCEEDED", "took too long"), _StubResponse("{}")])
    with pytest.raises(ModelUnavailableError):
        _gemini_with(deadline_models).generate(system="s", user="u", schema={})
    assert deadline_models.calls == 1
    assert sleeps == []


@pytest.mark.parametrize(
    "error",
    [httpx2.ConnectError("connection refused"), httpx2.ReadTimeout("timed out")],
)
def test_gemini_client_maps_transport_errors_to_unavailable(error):
    client = _gemini_with(_StubModels(error=error))
    with pytest.raises(ModelUnavailableError):
        client.generate(system="s", user="u", schema={})


def test_gemini_client_reraises_programming_errors():
    client = _gemini_with(_StubModels(error=KeyError("bug")))
    with pytest.raises(KeyError):
        client.generate(system="s", user="u", schema={})


# --------------------------------------------------------------------------
# get_llm_client (dependency)
# --------------------------------------------------------------------------


def test_dependency_is_not_configured_without_key(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "gemini_model", "gemini-3.8-flash")
    with pytest.raises(LLMNotConfiguredError):
        get_llm_client()


def test_dependency_is_not_configured_without_model(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")
    monkeypatch.setattr(settings, "gemini_model", "")
    with pytest.raises(LLMNotConfiguredError):
        get_llm_client()


def test_dependency_builds_gemini_client(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")
    monkeypatch.setattr(settings, "gemini_model", "gemini-3.8-flash")
    client = get_llm_client()
    assert isinstance(client, GeminiClient)
    assert client.model == "gemini-3.8-flash"


def test_dependency_fake_mode_needs_no_key(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "fake")
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "gemini_model", "")
    client = get_llm_client()
    assert isinstance(client, FakeClient)


# --------------------------------------------------------------------------
# Cache keys
# --------------------------------------------------------------------------


def test_cache_key_is_stable_and_sensitive_to_every_input():
    base = dict(
        pdf_hash="a" * 64,
        page_range="1-6",
        mode="concepts",
        level="little",
        prompt_version="v1:gemini-3.8-flash",
        input_fingerprint="",
    )
    key = cache.cache_key(**base)
    assert len(key) == 64
    assert key == cache.cache_key(**base)
    for field, value in (
        ("pdf_hash", "b" * 64),
        ("page_range", "2-6"),
        ("mode", "summary"),
        ("level", "eli2"),
        ("prompt_version", "v1:other-model"),
        ("input_fingerprint", "chunk-2"),
    ):
        assert cache.cache_key(**{**base, field: value}) != key, field


# --------------------------------------------------------------------------
# FakeClient heuristic
# --------------------------------------------------------------------------

PAGES = [
    (
        1,
        "Photosynthesis: Study Notes\n\n"
        "Photosynthesis is the process plants use to turn light energy into chemical energy. "
        "Chlorophyll absorbs light energy and transfers it to the reaction centre. "
        "The light reactions take place in the thylakoid membranes of the chloroplast.",
    ),
    (
        2,
        "The Calvin Cycle\n\n"
        "The Calvin cycle uses ATP and NADPH to turn carbon dioxide into sugar. "
        "This stage takes place in the stroma of the chloroplast. "
        "Together the two stages make glucose for the plant.",
    ),
]


def test_fake_client_heuristic_is_grounded_and_valid():
    fake = FakeClient()
    user = prompts.concepts_user_prompt("photosynthesis-notes.pdf", PAGES)
    response = fake.generate(
        system=prompts.concepts_system_prompt("little"),
        user=user,
        schema=prompts.CONCEPTS_JSON_SCHEMA,
    )
    payload = json.loads(response.text)
    title, concepts = validate_model_concepts(payload, PAGES, 12)

    assert title == "Photosynthesis: Study Notes"
    assert 3 <= len(concepts) <= 5
    page_text = {number: " ".join(text.split()) for number, text in PAGES}
    for concept in concepts:
        assert concept["quote"] in page_text[concept["page_number"]]
        assert concept["importance"] in prompts.IMPORTANCE_VALUES
        assert len(concept["simple_meaning"]) <= prompts.MAX_SIMPLE_CHARS
        assert len(concept["literal_meaning"]) <= prompts.MAX_LITERAL_CHARS
    assert {concept["page_number"] for concept in concepts} == {1, 2}


def test_fake_client_consumes_script_before_heuristic():
    fake = FakeClient([{"title": "T", "concepts": []}, "raw text"])
    schema = prompts.CONCEPTS_JSON_SCHEMA
    first = fake.generate(system="s", user="u", schema=schema)
    second = fake.generate(system="s", user="u", schema=schema)
    third = fake.generate(system="s", user=prompts.concepts_user_prompt("f.pdf", PAGES), schema=schema)
    assert json.loads(first.text) == {"title": "T", "concepts": []}
    assert second.text == "raw text"
    assert "concepts" in json.loads(third.text)
    assert len(fake.calls) == 3


def test_prompts_include_pages_level_and_grounding():
    user = prompts.concepts_user_prompt("photosynthesis-notes.pdf", PAGES)
    assert "[[PAGE 1]]" in user and "[[PAGE 2]]" in user
    assert PAGES[1][1] in user

    eli2 = prompts.concepts_system_prompt("eli2")
    revising = prompts.concepts_system_prompt("revising")
    assert "Explain like I'm 2" in eli2
    assert "I'm revising" in revising
    assert eli2 != revising
    for system in (eli2, revising, prompts.concepts_system_prompt("little")):
        assert "word-for-word" in system
        assert "Never add outside facts" in system


def test_panels_schema_only_offers_manifest_names():
    from app.services.assets import get_manifest

    manifest = get_manifest()
    item_schema = prompts.PANELS_JSON_SCHEMA["properties"]["panels"]["items"]
    asset_props = item_schema["properties"]["assets"]["properties"]
    assert asset_props["background"]["enum"] == list(manifest["backgrounds"])
    assert asset_props["prop"]["enum"] == list(manifest["props"])
    assert asset_props["layout"]["enum"] == list(manifest["layouts"])
    assert asset_props["bubble_style"]["enum"] == list(manifest["bubble_styles"])
    character_props = asset_props["characters"]["items"]["properties"]
    assert character_props["id"]["enum"] == list(manifest["characters"])
    assert character_props["pose"]["enum"] == list(manifest["poses"])
    assert character_props["expression"]["enum"] == list(manifest["expressions"])
    speaker_enum = item_schema["properties"]["dialogue"]["items"]["properties"]["speaker"]["enum"]
    assert speaker_enum == list(manifest["characters"])

    system = prompts.panels_system_prompt("little")
    assert "word-for-word" in system
    assert "Never add outside facts" in system
    assert "I know a little bit" in system
    assert "diagram_full" in system
    for name in manifest["backgrounds"]:
        assert name in system


def test_summary_prompts_carry_grounding_and_level_tone():
    eli2 = prompts.summary_system_prompt("eli2")
    revising = prompts.summary_system_prompt("revising")
    assert "Explain like I'm 2" in eli2
    assert "I'm revising" in revising
    assert eli2 != revising
    for system in (eli2, revising, prompts.summary_system_prompt("little")):
        assert "word-for-word" in system
        assert "Never add outside facts" in system

    user = prompts.summary_user_prompt("photosynthesis-notes.pdf", PAGES)
    assert "[[PAGE 1]]" in user and "[[PAGE 2]]" in user
    assert PAGES[1][1] in user
