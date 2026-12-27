import json
import uuid

import pytest

from app.db import connect
from app.main import app
from app.services.llm import (
    FakeClient,
    LLMNotConfiguredError,
    ModelUnavailableError,
    QuotaExhaustedError,
    get_llm_client,
)
from app.timeutil import utc_now
from scripts.pdf_factory import make_text_pdf

PAGE_ONE = (
    "Photosynthesis: Study Notes\n\n"
    "Photosynthesis is the process plants use to turn light energy into chemical energy. "
    "Chlorophyll absorbs light energy and transfers it to the reaction centre. "
    "The light reactions take place in the thylakoid membranes of the chloroplast."
)
PAGE_TWO = (
    "The Calvin Cycle\n\n"
    "The Calvin cycle uses ATP and NADPH to turn carbon dioxide into sugar. "
    "This stage takes place in the stroma of the chloroplast. "
    "Together the two stages make glucose for the plant."
)
PAGES = [PAGE_ONE, PAGE_TWO]

GOOD_CONCEPTS = {
    "title": "Photosynthesis: the leaf's kitchen",
    "concepts": [
        {
            "title": "Chlorophyll captures light",
            "simple_meaning": "The green stuff in leaves catches sunlight.",
            "literal_meaning": "Chlorophyll absorbs light energy to drive the light reactions.",
            "page_number": 1,
            "quote": "Chlorophyll absorbs light energy and transfers it to the reaction centre.",
            "importance": "core",
        },
        {
            "title": "The light reactions",
            "simple_meaning": "The sunny first stage happens inside stacks called thylakoids.",
            "literal_meaning": "Light reactions occur in the thylakoid membranes of the chloroplast.",
            "page_number": 1,
            "quote": "The light reactions take place in the thylakoid membranes of the chloroplast.",
            "importance": "supporting",
        },
        {
            "title": "The Calvin cycle",
            "simple_meaning": "The second stage turns carbon dioxide into sugar using ATP and NADPH.",
            "literal_meaning": "The Calvin cycle fixes carbon dioxide into sugar in the stroma.",
            "page_number": 2,
            "quote": "The Calvin cycle uses ATP and NADPH to turn carbon dioxide into sugar.",
            "importance": "core",
        },
    ],
}

GOOD_REVISING = {
    "title": "Photosynthesis: exam edition",
    "concepts": [
        {
            "title": "Light reactions site",
            "simple_meaning": "Expect a question on where the light reactions happen.",
            "literal_meaning": "The light reactions occur in the thylakoid membranes.",
            "page_number": 1,
            "quote": "The light reactions take place in the thylakoid membranes of the chloroplast.",
            "importance": "core",
        },
        {
            "title": "Stroma",
            "simple_meaning": "The Calvin cycle runs in the stroma.",
            "literal_meaning": "The Calvin cycle takes place in the stroma of the chloroplast.",
            "page_number": 2,
            "quote": "This stage takes place in the stroma of the chloroplast.",
            "importance": "core",
        },
        {
            "title": "Products",
            "simple_meaning": "The two stages together produce glucose.",
            "literal_meaning": "The two stages make glucose for the plant.",
            "page_number": 2,
            "quote": "Together the two stages make glucose for the plant.",
            "importance": "detail",
        },
    ],
}


@pytest.fixture(autouse=True)
def clean_tables():
    """Every test starts with an empty database so cache hits are predictable."""
    conn = connect()
    with conn:
        for table in (
            "panels",
            "concepts",
            "comics",
            "summaries",
            "shares",
            "videos",
            "llm_cache",
            "pages",
            "documents",
        ):
            conn.execute(f"DELETE FROM {table}")
    conn.close()
    yield


@pytest.fixture
def use_llm():
    """Install a fake LLM client for one test, then remove the override."""

    def install(client: object) -> object:
        app.dependency_overrides[get_llm_client] = lambda: client
        return client

    yield install
    app.dependency_overrides.pop(get_llm_client, None)


def upload(client, pages=None, filename="photosynthesis-notes.pdf"):
    pdf = make_text_pdf(pages if pages is not None else PAGES, title="Photosynthesis notes")
    response = client.post(
        "/api/documents", files={"file": (filename, pdf, "application/pdf")}
    )
    assert response.status_code == 201, response.text
    return response.json()


def make_comic(client, document_id=None, pages=None, filename="photosynthesis-notes.pdf"):
    document = upload(client, pages=pages, filename=filename)
    response = client.post("/api/comics", json={"document_id": document["document_id"]})
    assert response.status_code == 201, response.text
    return document, response.json()


def generate(client, comic_id, level="little"):
    return client.post(
        f"/api/comics/{comic_id}/concepts/generate", json={"level": level}
    )


def query(sql, params=()):
    conn = connect()
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


# --------------------------------------------------------------------------
# Comics
# --------------------------------------------------------------------------


def test_create_comic_uses_filename_as_title(client):
    document = upload(client, filename="photosynthesis-notes.pdf")
    response = client.post("/api/comics", json={"document_id": document["document_id"]})

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["title"] == "Photosynthesis notes"
    assert body["page_count"] == 2
    assert body["document_id"] == document["document_id"]
    uuid.UUID(body["id"])


def test_create_comic_unknown_document_is_404(client):
    response = client.post("/api/comics", json={"document_id": "does-not-exist"})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_create_comic_requires_document_id(client):
    response = client.post("/api/comics", json={})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_workspace_starts_empty_with_video_available(client):
    _, comic = make_comic(client)
    response = client.get(f"/api/comics/{comic['id']}")

    assert response.status_code == 200
    body = response.json()
    assert body["level"] == "little"
    assert body["comic"]["id"] == comic["id"]
    assert body["concepts"] == []
    assert body["panels"] == []
    assert body["progress"] == {"generated": 0, "total": 0}
    assert body["summary"] is None and body["video"] is None
    assert body["share"] == {"exists": False, "url": None, "created_at": None}
    assert body["video_available"] is True


def test_video_is_not_available_for_longer_pdfs(client):
    _, comic = make_comic(client, pages=[PAGE_ONE, PAGE_TWO] * 3 + [PAGE_ONE])
    response = client.get(f"/api/comics/{comic['id']}")
    assert response.json()["comic"]["page_count"] == 7
    assert response.json()["video_available"] is False


def test_workspace_rejects_unknown_level_and_comic(client):
    _, comic = make_comic(client)
    bad_level = client.get(f"/api/comics/{comic['id']}", params={"level": "expert"})
    assert bad_level.status_code == 422
    assert bad_level.json()["error"]["code"] == "validation_error"

    missing = client.get("/api/comics/nope")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"


# --------------------------------------------------------------------------
# Concept generation: happy path and both cache layers
# --------------------------------------------------------------------------


def test_generate_concepts_stores_rows_and_second_call_is_cached(client, use_llm):
    _, comic = make_comic(client)
    fake = use_llm(FakeClient([GOOD_CONCEPTS]))

    first = generate(client, comic["id"])
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["cached"] is False
    assert body["title"] == "Photosynthesis: the leaf's kitchen"
    assert [c["title"] for c in body["concepts"]] == [
        "Chlorophyll captures light",
        "The light reactions",
        "The Calvin cycle",
    ]
    assert [c["position"] for c in body["concepts"]] == [0, 1, 2]
    assert [c["importance"] for c in body["concepts"]] == ["core", "supporting", "core"]
    assert [c["page_number"] for c in body["concepts"]] == [1, 1, 2]
    assert all(c["source"] == "ai" for c in body["concepts"])
    assert all(c["level"] == "little" for c in body["concepts"])
    assert all(c["citation_status"] == "verified" for c in body["concepts"])
    assert all(c["citation_note"] is None for c in body["concepts"])
    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert "Photosynthesis is the process plants use" in call.user
    assert "[[PAGE 1]]" in call.user and "[[PAGE 2]]" in call.user
    assert "word-for-word" in call.system
    assert call.schema["properties"]["concepts"]["type"] == "array"

    second = generate(client, comic["id"])
    assert second.status_code == 200
    assert second.json()["cached"] is True
    assert [c["id"] for c in second.json()["concepts"]] == [c["id"] for c in body["concepts"]]
    assert len(fake.calls) == 1

    cache_rows = query("SELECT * FROM llm_cache WHERE mode = 'concepts'")
    assert len(cache_rows) == 1
    assert cache_rows[0]["level"] == "little"
    assert cache_rows[0]["page_range"] == "1-2"
    assert cache_rows[0]["model"] == "fake-gemini"
    # The second call was served by the stored (comic, level) rows, so the
    # llm_cache hit counter stays at 0 until rows are gone (see the next test).
    assert cache_rows[0]["hits"] == 0

    workspace = client.get(f"/api/comics/{comic['id']}").json()
    assert workspace["comic"]["title"] == "Photosynthesis: the leaf's kitchen"
    assert workspace["progress"] == {"generated": 0, "total": 3}
    assert [c["title"] for c in workspace["concepts"]] == [c["title"] for c in body["concepts"]]


def test_generate_uses_llm_cache_when_level_rows_were_removed(client, use_llm):
    _, comic = make_comic(client)
    fake = use_llm(FakeClient([GOOD_CONCEPTS]))
    first = generate(client, comic["id"]).json()

    conn = connect()
    with conn:
        conn.execute(
            "DELETE FROM concepts WHERE comic_id = ? AND level = 'little'",
            (comic["id"],),
        )
    conn.close()

    second = generate(client, comic["id"])
    assert second.status_code == 200
    body = second.json()
    assert body["cached"] is True
    assert len(fake.calls) == 1
    assert [c["title"] for c in body["concepts"]] == [c["title"] for c in first["concepts"]]
    assert body["title"] == "Photosynthesis: the leaf's kitchen"
    hit = query("SELECT hits FROM llm_cache WHERE mode = 'concepts'")[0]
    assert hit["hits"] == 1


def test_levels_have_their_own_concepts_and_cache(client, use_llm):
    _, comic = make_comic(client)
    fake = use_llm(FakeClient([GOOD_CONCEPTS, GOOD_REVISING]))

    little = generate(client, comic["id"], "little").json()
    revising = generate(client, comic["id"], "revising")
    assert revising.status_code == 200
    revising = revising.json()
    assert revising["cached"] is False
    assert revising["title"] == "Photosynthesis: exam edition"
    assert revising["concepts"][0]["title"] == "Light reactions site"
    assert all(c["level"] == "revising" for c in revising["concepts"])
    assert len(fake.calls) == 2
    assert "I'm revising" in fake.calls[1].system

    again = generate(client, comic["id"], "little").json()
    assert again["cached"] is True
    assert [c["id"] for c in again["concepts"]] == [c["id"] for c in little["concepts"]]
    assert len(fake.calls) == 2
    assert len(query("SELECT * FROM llm_cache WHERE mode = 'concepts'")) == 2


def test_generate_with_fake_heuristic_works_end_to_end(client, use_llm):
    _, comic = make_comic(client)
    fake = use_llm(FakeClient())

    response = generate(client, comic["id"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["cached"] is False
    assert 3 <= len(body["concepts"]) <= 5
    page_text = {1: " ".join(PAGE_ONE.split()), 2: " ".join(PAGE_TWO.split())}
    for concept in body["concepts"]:
        assert concept["quote"] in page_text[concept["page_number"]]
        assert concept["source"] == "ai"


def test_generation_keeps_user_concepts_after_ai_ones(client, use_llm):
    _, comic = make_comic(client)
    user_concept = client.post(
        f"/api/comics/{comic['id']}/concepts",
        json={
            "level": "little",
            "title": "My own note",
            "simple_meaning": "I want to remember this bit.",
            "literal_meaning": "Plants make glucose.",
            "page_number": 2,
            "quote": "Together the two stages make glucose for the plant.",
            "importance": "detail",
        },
    )
    assert user_concept.status_code == 201, user_concept.text

    use_llm(FakeClient([GOOD_CONCEPTS]))
    body = generate(client, comic["id"]).json()
    assert [c["source"] for c in body["concepts"]] == ["ai", "ai", "ai", "user"]
    assert [c["position"] for c in body["concepts"]] == [0, 1, 2, 3]
    assert body["concepts"][-1]["title"] == "My own note"
    assert body["concepts"][-1]["id"] == user_concept.json()["id"]


def test_generate_drops_unusable_items_but_keeps_enough(client, use_llm):
    payload = {
        "title": "Leaves",
        "concepts": [
            GOOD_CONCEPTS["concepts"][0],
            {**GOOD_CONCEPTS["concepts"][1], "page_number": 9},  # page does not exist
            {**GOOD_CONCEPTS["concepts"][1], "page_number": 3},  # blank page
            {**GOOD_CONCEPTS["concepts"][1], "quote": ""},  # empty quote
            {**GOOD_CONCEPTS["concepts"][0], "title": "chlorophyll CAPTURES light"},  # dup title
            {**GOOD_CONCEPTS["concepts"][1], "quote": " ".join(["word"] * 31)},  # too long
            GOOD_CONCEPTS["concepts"][1],
            GOOD_CONCEPTS["concepts"][2],
            {**GOOD_CONCEPTS["concepts"][2], "importance": "nice to know", "title": "Sugar"},
        ],
    }
    _, comic = make_comic(client, pages=[PAGE_ONE, PAGE_TWO, ""])
    use_llm(FakeClient([payload]))

    response = generate(client, comic["id"])
    assert response.status_code == 200, response.text
    concepts = response.json()["concepts"]
    assert len(concepts) == 4
    assert all(c["page_number"] in (1, 2) for c in concepts)
    assert concepts[-1]["importance"] == "detail"


def test_generate_clips_long_paraphrase_fields(client, use_llm):
    payload = {
        "title": "T" * 200,
        "concepts": [
            {
                **GOOD_CONCEPTS["concepts"][0],
                "simple_meaning": "s" * 500,
                "literal_meaning": "l" * 500,
                "importance": "CORE",
            },
            GOOD_CONCEPTS["concepts"][1],
            GOOD_CONCEPTS["concepts"][2],
        ],
    }
    _, comic = make_comic(client)
    use_llm(FakeClient([payload]))
    body = generate(client, comic["id"]).json()
    assert len(body["title"]) == 80 and body["title"].endswith("…")
    first = body["concepts"][0]
    assert len(first["simple_meaning"]) == 240 and first["simple_meaning"].endswith("…")
    assert len(first["literal_meaning"]) == 280 and first["literal_meaning"].endswith("…")
    assert first["importance"] == "core"


# --------------------------------------------------------------------------
# Concept generation: graceful failures
# --------------------------------------------------------------------------


def test_quota_error_returns_429_envelope_and_plants_nothing(client, use_llm):
    _, comic = make_comic(client)
    fake = use_llm(FakeClient([QuotaExhaustedError(30), GOOD_CONCEPTS]))

    response = generate(client, comic["id"])
    assert response.status_code == 429
    assert response.headers["retry-after"] == "30"
    assert response.json() == {
        "error": {
            "code": "quota_exhausted",
            "message": "Gemini's free quota is cooling down. Try again in about 30 seconds.",
            "retry_after_s": 30,
        }
    }
    assert len(fake.calls) == 1
    assert query("SELECT * FROM concepts WHERE comic_id = ?", (comic["id"],)) == []
    assert query("SELECT * FROM llm_cache WHERE mode = 'concepts'") == []
    assert client.get(f"/api/comics/{comic['id']}").json()["comic"]["title"] == "Photosynthesis notes"

    # The cached/previous state is untouched, so retrying later works.
    retry = generate(client, comic["id"])
    assert retry.status_code == 200
    assert retry.json()["cached"] is False
    assert len(fake.calls) == 2


def test_bad_json_is_retried_once_then_502(client, use_llm):
    _, comic = make_comic(client)
    fake = use_llm(FakeClient(["this is not json", "{still broken"]))

    response = generate(client, comic["id"])
    assert response.status_code == 502
    error = response.json()["error"]
    assert error["code"] == "bad_model_output"
    assert error["message"]
    assert len(fake.calls) == 2
    assert fake.calls[1].user.startswith("Your previous answer could not be used.")
    assert query("SELECT * FROM concepts WHERE comic_id = ?", (comic["id"],)) == []
    assert query("SELECT * FROM llm_cache WHERE mode = 'concepts'") == []


def test_bad_json_then_valid_answer_succeeds(client, use_llm):
    _, comic = make_comic(client)
    fake = use_llm(FakeClient(["```json\n{ broken fence", GOOD_CONCEPTS]))

    response = generate(client, comic["id"])
    assert response.status_code == 200, response.text
    assert response.json()["cached"] is False
    assert len(fake.calls) == 2


def test_code_fenced_json_is_accepted_without_retry(client, use_llm):
    _, comic = make_comic(client)
    fenced = "```json\n" + json.dumps(GOOD_CONCEPTS) + "\n```"
    fake = use_llm(FakeClient([fenced]))

    response = generate(client, comic["id"])
    assert response.status_code == 200, response.text
    assert len(fake.calls) == 1
    assert len(response.json()["concepts"]) == 3


def test_too_few_usable_concepts_is_bad_model_output(client, use_llm):
    thin = {
        "title": "Leaves",
        "concepts": [
            GOOD_CONCEPTS["concepts"][0],
            {**GOOD_CONCEPTS["concepts"][1], "page_number": 42},
        ],
    }
    _, comic = make_comic(client)
    fake = use_llm(FakeClient([thin, thin]))

    response = generate(client, comic["id"])
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "bad_model_output"
    assert len(fake.calls) == 2


def test_wrong_shape_answer_is_bad_model_output(client, use_llm):
    _, comic = make_comic(client)
    fake = use_llm(FakeClient([{"title": "No concepts key"}, ["a", "list"]]))

    response = generate(client, comic["id"])
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "bad_model_output"
    assert len(fake.calls) == 2


def test_model_unavailable_returns_503_envelope(client, use_llm):
    _, comic = make_comic(client)
    fake = use_llm(FakeClient([ModelUnavailableError(), GOOD_CONCEPTS]))

    response = generate(client, comic["id"])
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "model_unavailable"
    assert len(fake.calls) == 1


def test_llm_not_configured_returns_503_envelope(client, use_llm):
    _, comic = make_comic(client)
    use_llm(FakeClient([LLMNotConfiguredError()]))

    response = generate(client, comic["id"])
    assert response.status_code == 503
    error = response.json()["error"]
    assert error["code"] == "llm_not_configured"
    assert "GEMINI_API_KEY" in error["message"]


def test_generate_unknown_comic_is_404(client, use_llm):
    use_llm(FakeClient([GOOD_CONCEPTS]))
    response = generate(client, "missing-comic")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_generate_rejects_unknown_level(client, use_llm):
    _, comic = make_comic(client)
    use_llm(FakeClient([GOOD_CONCEPTS]))
    response = generate(client, comic["id"], level="professor")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


# --------------------------------------------------------------------------
# Adding, editing and removing concepts
# --------------------------------------------------------------------------

NEW_CONCEPT = {
    "level": "little",
    "title": "My own note",
    "simple_meaning": "I want to remember this bit.",
    "literal_meaning": "Plants make glucose.",
    "page_number": 2,
    "quote": "Together the two stages make glucose for the plant.",
    "importance": "detail",
}


def test_add_concept_saves_user_row(client):
    _, comic = make_comic(client)
    response = client.post(f"/api/comics/{comic['id']}/concepts", json=NEW_CONCEPT)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["source"] == "user"
    assert body["citation_status"] == "verified"
    assert body["citation_note"] is None
    assert body["position"] == 0
    assert body["level"] == "little"
    assert body["title"] == "My own note"
    uuid.UUID(body["id"])
    assert len(query("SELECT * FROM concepts WHERE comic_id = ?", (comic["id"],))) == 1


def test_add_concept_defaults(client):
    _, comic = make_comic(client)
    minimal = {
        "title": "  Padded title  ",
        "simple_meaning": "Plain words.",
        "literal_meaning": "Precise words.",
        "page_number": 1,
        "quote": "Chlorophyll absorbs light energy and transfers it to the reaction centre.",
    }
    response = client.post(f"/api/comics/{comic['id']}/concepts", json=minimal)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["title"] == "Padded title"
    assert body["level"] == "little"
    assert body["importance"] == "supporting"


@pytest.mark.parametrize(
    "patch",
    [
        {"page_number": 0},
        {"page_number": 3},  # the PDF has 2 pages
        {"title": "   "},
        {"quote": "x"},
        {"importance": "critical"},
        {"level": "professor"},
    ],
)
def test_add_concept_validation(client, patch):
    _, comic = make_comic(client)
    payload = {**NEW_CONCEPT, **patch}
    response = client.post(f"/api/comics/{comic['id']}/concepts", json=payload)
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] in {"validation_error", "page_out_of_range"}


def test_add_concept_can_target_another_level(client):
    _, comic = make_comic(client)
    response = client.post(
        f"/api/comics/{comic['id']}/concepts", json={**NEW_CONCEPT, "level": "revising"}
    )
    assert response.status_code == 201, response.text
    assert response.json()["level"] == "revising"
    assert client.get(f"/api/comics/{comic['id']}").json()["concepts"] == []
    revising = client.get(f"/api/comics/{comic['id']}", params={"level": "revising"})
    assert [c["title"] for c in revising.json()["concepts"]] == ["My own note"]


def test_add_concept_for_unknown_comic_is_404(client):
    response = client.post("/api/comics/missing/concepts", json=NEW_CONCEPT)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_add_concept_rejects_unknown_fields(client):
    _, comic = make_comic(client)
    response = client.post(
        f"/api/comics/{comic['id']}/concepts",
        json={**NEW_CONCEPT, "source": "ai", "citation_status": "verified"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_patch_concept_edits_allowed_fields_only(client, use_llm):
    _, comic = make_comic(client)
    use_llm(FakeClient([GOOD_CONCEPTS]))
    concepts = generate(client, comic["id"]).json()["concepts"]
    concept_id = concepts[0]["id"]

    response = client.patch(
        f"/api/concepts/{concept_id}",
        json={"title": "Chlorophyll catches light", "importance": "supporting"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["title"] == "Chlorophyll catches light"
    assert body["importance"] == "supporting"
    assert body["quote"] == concepts[0]["quote"]
    assert body["citation_status"] == "verified"

    forbidden = client.patch(f"/api/concepts/{concept_id}", json={"source": "user"})
    assert forbidden.status_code == 422

    out_of_range = client.patch(f"/api/concepts/{concept_id}", json={"page_number": 99})
    assert out_of_range.status_code == 422
    assert out_of_range.json()["error"]["code"] == "page_out_of_range"

    missing = client.patch("/api/concepts/nope", json={"title": "x"})
    assert missing.status_code == 404


def test_patch_with_no_fields_returns_concept_unchanged(client):
    _, comic = make_comic(client)
    created = client.post(f"/api/comics/{comic['id']}/concepts", json=NEW_CONCEPT).json()
    response = client.patch(f"/api/concepts/{created['id']}", json={})
    assert response.status_code == 200
    assert response.json() == created


def test_delete_concept_removes_its_panel(client, use_llm):
    _, comic = make_comic(client)
    use_llm(FakeClient([GOOD_CONCEPTS]))
    concepts = generate(client, comic["id"]).json()["concepts"]
    concept_id = concepts[0]["id"]

    conn = connect()
    with conn:
        conn.execute(
            """
            INSERT INTO panels
                (id, comic_id, concept_id, level, position, kind, caption, dialogue_json,
                 narration, whats_really_means, page_number, quote, citation_status,
                 citation_note, assets_json, diagram_json, created_at)
            VALUES (?, ?, ?, 'little', 0, 'scene', 'cap', '[]', 'nar', 'means', 1,
                    'quote', 'unverified', NULL, '{}', NULL, ?)
            """,
            (str(uuid.uuid4()), comic["id"], concept_id, utc_now()),
        )
    conn.close()
    assert len(query("SELECT * FROM panels WHERE concept_id = ?", (concept_id,))) == 1

    response = client.delete(f"/api/concepts/{concept_id}")
    assert response.status_code == 204
    assert response.content == b""
    assert query("SELECT * FROM concepts WHERE id = ?", (concept_id,)) == []
    assert query("SELECT * FROM panels WHERE concept_id = ?", (concept_id,)) == []

    again = client.delete(f"/api/concepts/{concept_id}")
    assert again.status_code == 404
    workspace = client.get(f"/api/comics/{comic['id']}").json()
    assert [c["id"] for c in workspace["concepts"]] == [
        c["id"] for c in concepts[1:]
    ]


def test_health_reports_provider_without_exposing_key(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["llm_provider"] in {"gemini", "fake"}
    assert "api_key" not in json.dumps(body).lower()
