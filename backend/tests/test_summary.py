import pytest

from app.db import connect, init_db
from app.main import app
from app.services import prompts
from app.services.llm import (
    FakeClient,
    ModelUnavailableError,
    QuotaExhaustedError,
    get_llm_client,
)
from app.services.summaries import validate_model_takeaways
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

Q_MEANING = "Photosynthesis is the process plants use to turn light energy into chemical energy."
Q_LIGHT = "Chlorophyll absorbs light energy and transfers it to the reaction centre."
Q_SITE = "The light reactions take place in the thylakoid membranes of the chloroplast."
Q_CALVIN = "The Calvin cycle uses ATP and NADPH to turn carbon dioxide into sugar."
Q_STROMA = "This stage takes place in the stroma of the chloroplast."
Q_GLUCOSE = "Together the two stages make glucose for the plant."
BAD_QUOTE = "Plants are basically nature's solar panels."

REAL_QUOTES = [
    (1, Q_MEANING),
    (1, Q_LIGHT),
    (1, Q_SITE),
    (2, Q_CALVIN),
    (2, Q_STROMA),
    (2, Q_GLUCOSE),
]

GOOD_SUMMARY = {
    "takeaways": [
        {
            "text": "Photosynthesis turns light energy into chemical energy.",
            "page_number": 1,
            "quote": Q_MEANING,
        },
        {
            "text": "Chlorophyll absorbs the light energy.",
            "page_number": 1,
            "quote": Q_LIGHT,
        },
        {
            "text": "The light reactions happen in the thylakoid membranes.",
            "page_number": 1,
            "quote": Q_SITE,
        },
        {
            "text": "The Calvin cycle turns carbon dioxide into sugar using ATP and NADPH.",
            "page_number": 2,
            "quote": Q_CALVIN,
        },
        {
            "text": "Both stages together make glucose for the plant.",
            "page_number": 2,
            "quote": Q_GLUCOSE,
        },
    ]
}

GOOD_SUMMARY_REVISING = {
    "takeaways": [
        {
            "text": "Exam: photosynthesis converts light energy to chemical energy.",
            "page_number": 1,
            "quote": Q_MEANING,
        },
        {
            "text": "Exam: chlorophyll transfers absorbed light to the reaction centre.",
            "page_number": 1,
            "quote": Q_LIGHT,
        },
        {
            "text": "Exam: light reactions occur in the thylakoid membranes.",
            "page_number": 1,
            "quote": Q_SITE,
        },
        {
            "text": "Exam: the Calvin cycle fixes carbon dioxide into sugar.",
            "page_number": 2,
            "quote": Q_CALVIN,
        },
        {
            "text": "Exam: the stroma hosts the Calvin cycle.",
            "page_number": 2,
            "quote": Q_STROMA,
        },
    ]
}


def summary_payload(*items):
    return {"takeaways": list(items)}


def item(index, **changes):
    return {**GOOD_SUMMARY["takeaways"][index], **changes}


@pytest.fixture(autouse=True)
def clean_tables():
    init_db()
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


def make_comic(client, pages=None, filename="photosynthesis-notes.pdf"):
    document = upload(client, pages=pages, filename=filename)
    response = client.post("/api/comics", json={"document_id": document["document_id"]})
    assert response.status_code == 201, response.text
    return document, response.json()


def request_summary(client, comic_id, level="little"):
    return client.post(f"/api/comics/{comic_id}/summary", json={"level": level})


def query(sql, params=()):
    conn = connect()
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


# --------------------------------------------------------------------------
# Unit tests: validating takeaways
# --------------------------------------------------------------------------


def test_validate_takeaways_caps_at_the_maximum_and_clips_text():
    raw = {
        "takeaways": [
            {
                "text": f"Point {index} about the leaf.",
                "page_number": page,
                "quote": quote,
            }
            for index, (page, quote) in enumerate(REAL_QUOTES)
        ]
        + [
            {
                "text": f"Extra point {index} about the leaf.",
                "page_number": page,
                "quote": quote,
            }
            for index, (page, quote) in enumerate(REAL_QUOTES)
        ]
    }
    raw["takeaways"][0]["text"] = "t" * 400

    cleaned = validate_model_takeaways(raw, [(1, PAGE_ONE), (2, PAGE_TWO)])

    assert len(cleaned) == prompts.MAX_TAKEAWAYS
    assert len(cleaned[0]["text"]) == prompts.MAX_TAKEAWAY_CHARS
    assert cleaned[0]["text"].endswith("…")
    assert [entry["page_number"] for entry in cleaned[:4]] == [1, 1, 1, 2]


@pytest.mark.parametrize(
    "bad",
    [
        {"text": "   ", "page_number": 1, "quote": Q_LIGHT},
        {"text": "Bad page", "page_number": 9, "quote": Q_LIGHT},
        {"text": "Blank page", "page_number": 3, "quote": Q_LIGHT},
        {"text": "Empty quote", "page_number": 1, "quote": "  "},
        {"text": "Too long", "page_number": 1, "quote": " ".join(["word"] * 31)},
        "not a dict",
        {"text": "Missing quote"},
    ],
)
def test_validate_takeaways_drops_unusable_items(bad):
    payload = summary_payload(
        item(0),
        item(1),
        bad,
        item(1),  # duplicate text
        item(2),
    )
    cleaned = validate_model_takeaways(
        payload, [(1, PAGE_ONE), (2, PAGE_TWO), (3, "")]
    )
    assert [entry["text"] for entry in cleaned] == [
        GOOD_SUMMARY["takeaways"][0]["text"],
        GOOD_SUMMARY["takeaways"][1]["text"],
        GOOD_SUMMARY["takeaways"][2]["text"],
    ]


@pytest.mark.parametrize(
    "payload",
    [{}, {"takeaways": "nope"}, {"takeaways": [item(0), item(1)]}],
)
def test_validate_takeaways_needs_at_least_three_usable_items(payload):
    with pytest.raises(ValueError):
        validate_model_takeaways(payload, [(1, PAGE_ONE), (2, PAGE_TWO)])


# --------------------------------------------------------------------------
# API: generating and caching the summary
# --------------------------------------------------------------------------


def test_summary_returns_verified_takeaways_and_is_cached(client, use_llm):
    _, comic = make_comic(client)
    fake = use_llm(FakeClient([GOOD_SUMMARY]))

    response = request_summary(client, comic["id"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["comic_id"] == comic["id"]
    assert body["level"] == "little"
    assert body["cached"] is False
    assert body["created_at"]
    assert len(body["takeaways"]) == 5
    for takeaway in body["takeaways"]:
        assert set(takeaway) == {
            "text",
            "page_number",
            "quote",
            "citation_status",
            "citation_note",
        }
        assert takeaway["citation_status"] == "verified"
        assert takeaway["citation_note"] is None
        assert takeaway["page_number"] in (1, 2)
    page_text = {1: " ".join(PAGE_ONE.split()), 2: " ".join(PAGE_TWO.split())}
    assert all(
        takeaway["quote"] in page_text[takeaway["page_number"]]
        for takeaway in body["takeaways"]
    )

    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert "[[PAGE 1]]" in call.user and "[[PAGE 2]]" in call.user
    assert "Never add outside facts" in call.system
    assert "I know a little bit" in call.system
    assert call.schema == prompts.SUMMARY_JSON_SCHEMA

    assert len(query("SELECT * FROM summaries WHERE comic_id = ?", (comic["id"],))) == 1
    cache_rows = query("SELECT * FROM llm_cache WHERE mode = 'summary'")
    assert len(cache_rows) == 1
    assert cache_rows[0]["page_range"] == "1-2"
    assert cache_rows[0]["level"] == "little"

    second = request_summary(client, comic["id"])
    assert second.status_code == 200
    assert second.json()["cached"] is True
    assert second.json()["created_at"] == body["created_at"]
    assert second.json()["takeaways"] == body["takeaways"]
    assert len(fake.calls) == 1

    workspace = client.get(f"/api/comics/{comic['id']}").json()
    assert workspace["summary"] == {
        "takeaways": body["takeaways"],
        "created_at": body["created_at"],
    }
    revising_workspace = client.get(
        f"/api/comics/{comic['id']}", params={"level": "revising"}
    ).json()
    assert revising_workspace["summary"] is None


def test_summary_uses_the_llm_cache_when_its_row_is_removed(client, use_llm):
    _, comic = make_comic(client)
    use_llm(FakeClient([GOOD_SUMMARY]))
    first = request_summary(client, comic["id"]).json()

    conn = connect()
    with conn:
        conn.execute("DELETE FROM summaries WHERE comic_id = ?", (comic["id"],))
    conn.close()

    fresh = use_llm(FakeClient())
    response = request_summary(client, comic["id"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["cached"] is True
    assert fresh.calls == []
    assert [t["text"] for t in body["takeaways"]] == [t["text"] for t in first["takeaways"]]
    hit = query("SELECT hits FROM llm_cache WHERE mode = 'summary'")[0]
    assert hit["hits"] == 1


def test_summary_levels_are_separate_and_change_the_tone(client, use_llm):
    _, comic = make_comic(client)
    fake = use_llm(FakeClient([GOOD_SUMMARY, GOOD_SUMMARY_REVISING]))

    little = request_summary(client, comic["id"], "little")
    revising = request_summary(client, comic["id"], "revising")
    assert little.status_code == 200, little.text
    assert revising.status_code == 200, revising.text
    assert revising.json()["cached"] is False
    assert revising.json()["level"] == "revising"
    assert revising.json()["takeaways"][0]["text"].startswith("Exam:")
    assert len(fake.calls) == 2
    assert "I'm revising" in fake.calls[1].system
    assert "I know a little bit" in fake.calls[0].system

    again = request_summary(client, comic["id"], "little").json()
    assert again["cached"] is True
    assert again["takeaways"][0]["text"] == GOOD_SUMMARY["takeaways"][0]["text"]
    assert len(fake.calls) == 2
    assert len(query("SELECT * FROM summaries")) == 2
    assert len(query("SELECT * FROM llm_cache WHERE mode = 'summary'")) == 2


def test_fake_heuristic_summary_is_grounded(client, use_llm):
    _, comic = make_comic(client)
    fake = use_llm(FakeClient())

    response = request_summary(client, comic["id"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert 3 <= len(body["takeaways"]) <= prompts.MAX_TAKEAWAYS
    page_text = {1: " ".join(PAGE_ONE.split()), 2: " ".join(PAGE_TWO.split())}
    for takeaway in body["takeaways"]:
        assert takeaway["citation_status"] == "verified"
        assert takeaway["quote"] in page_text[takeaway["page_number"]]
        assert takeaway["text"]
    assert len(fake.calls) == 1

    second = request_summary(client, comic["id"]).json()
    assert second["cached"] is True
    assert len(fake.calls) == 1


# --------------------------------------------------------------------------
# Citation checks on takeaways
# --------------------------------------------------------------------------


def test_summary_corrects_a_wrong_page(client, use_llm):
    _, comic = make_comic(client)
    script = summary_payload(item(0, page_number=1, quote=Q_CALVIN), *[item(i) for i in range(1, 5)])
    use_llm(FakeClient([script]))

    body = request_summary(client, comic["id"]).json()
    first = body["takeaways"][0]
    assert first["page_number"] == 2
    assert first["citation_status"] == "corrected_page"
    assert first["citation_note"] == "Quote found on page 2, not page 1; page corrected."
    assert first["quote"] == Q_CALVIN
    assert all(t["citation_status"] == "verified" for t in body["takeaways"][1:])


def test_summary_retries_an_unconfirmed_quote_once(client, use_llm):
    _, comic = make_comic(client)
    script = summary_payload(item(0), item(1, quote=BAD_QUOTE), *[item(i) for i in range(2, 5)])
    fix = {"fixes": [{"index": 0, "page_number": 1, "quote": Q_LIGHT}]}
    fake = use_llm(FakeClient([script, fix]))

    body = request_summary(client, comic["id"]).json()

    assert len(fake.calls) == 2
    assert "Quote that failed" in fake.calls[1].user
    assert BAD_QUOTE in fake.calls[1].user
    repaired = body["takeaways"][1]
    assert repaired["quote"] == Q_LIGHT
    assert repaired["citation_status"] == "verified"
    assert repaired["citation_note"] is None
    assert "Plants are basically" not in repaired["text"]


@pytest.mark.parametrize(
    "retry_reply",
    [
        {"fixes": []},
        {"fixes": [{"index": 0, "page_number": 1, "quote": BAD_QUOTE}]},
        {"fixes": [{"index": 5, "page_number": 1, "quote": Q_LIGHT}]},
        "this is not json",
        QuotaExhaustedError(30),
    ],
)
def test_summary_drops_an_unconfirmed_quote_and_marks_it_unverified(
    client, use_llm, retry_reply
):
    _, comic = make_comic(client)
    script = summary_payload(item(0), item(1, quote=BAD_QUOTE), *[item(i) for i in range(2, 5)])
    fake = use_llm(FakeClient([script, retry_reply]))

    response = request_summary(client, comic["id"])
    assert response.status_code == 200, response.text
    assert len(fake.calls) == 2
    body = response.json()

    unverified = body["takeaways"][1]
    assert unverified["text"] == GOOD_SUMMARY["takeaways"][1]["text"]
    assert unverified["quote"] is None
    assert unverified["page_number"] == 1
    assert unverified["citation_status"] == "unverified"
    assert unverified["citation_note"] == "Quote not confirmed on page 1, so it was removed."
    assert [t["citation_status"] for t in body["takeaways"]] == [
        "verified",
        "unverified",
        "verified",
        "verified",
        "verified",
    ]

    # It was saved like that too.
    workspace = client.get(f"/api/comics/{comic['id']}").json()
    assert workspace["summary"]["takeaways"][1] == unverified


# --------------------------------------------------------------------------
# Shape checks and graceful failures
# --------------------------------------------------------------------------


def test_summary_drops_unusable_items_but_keeps_enough(client, use_llm):
    valid = [
        {
            "text": f"Revision point {index} about the leaf.",
            "page_number": page,
            "quote": quote,
        }
        for index, (page, quote) in enumerate(REAL_QUOTES)
    ]
    payload = summary_payload(
        *valid,
        {"text": "Wrong page", "page_number": 9, "quote": Q_LIGHT},
        {"text": "  ", "page_number": 1, "quote": Q_LIGHT},
        {"text": "Too long quote", "page_number": 1, "quote": " ".join(["word"] * 31)},
        {"text": valid[0]["text"], "page_number": 1, "quote": Q_LIGHT},
    )
    _, comic = make_comic(client)
    fake = use_llm(FakeClient([payload]))

    response = request_summary(client, comic["id"])
    assert response.status_code == 200, response.text
    assert len(fake.calls) == 1
    takeaways = response.json()["takeaways"]
    assert len(takeaways) == 6
    assert all(t["citation_status"] == "verified" for t in takeaways)


def test_summary_bad_output_is_retried_once_then_502(client, use_llm):
    _, comic = make_comic(client)
    fake = use_llm(FakeClient(["not json", summary_payload(item(0), item(1))]))

    response = request_summary(client, comic["id"])
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "bad_model_output"
    assert len(fake.calls) == 2
    assert fake.calls[1].user.startswith(prompts.SUMMARY_RETRY_NOTE)
    assert query("SELECT * FROM summaries") == []
    assert query("SELECT * FROM llm_cache WHERE mode = 'summary'") == []


def test_summary_quota_error_returns_429_and_stores_nothing(client, use_llm):
    _, comic = make_comic(client)
    fake = use_llm(FakeClient([QuotaExhaustedError(45)]))

    response = request_summary(client, comic["id"])
    assert response.status_code == 429
    assert response.headers["retry-after"] == "45"
    error = response.json()["error"]
    assert error["code"] == "quota_exhausted"
    assert error["retry_after_s"] == 45
    assert len(fake.calls) == 1
    assert query("SELECT * FROM summaries") == []
    assert query("SELECT * FROM llm_cache WHERE mode = 'summary'") == []

    retry = use_llm(FakeClient([GOOD_SUMMARY]))
    again = request_summary(client, comic["id"])
    assert again.status_code == 200, again.text
    assert again.json()["cached"] is False
    assert len(retry.calls) == 1


def test_summary_model_unavailable_returns_503(client, use_llm):
    _, comic = make_comic(client)
    use_llm(FakeClient([ModelUnavailableError()]))
    response = request_summary(client, comic["id"])
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "model_unavailable"


def test_summary_request_validation_and_unknown_comic(client, use_llm):
    use_llm(FakeClient())
    missing = request_summary(client, "missing-comic")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"

    unknown_field = client.post(
        "/api/comics/missing-comic/summary", json={"level": "little", "extra": 1}
    )
    assert unknown_field.status_code == 422
    assert unknown_field.json()["error"]["code"] == "validation_error"

    _, comic = make_comic(client)
    bad_level = request_summary(client, comic["id"], "professor")
    assert bad_level.status_code == 422
    assert bad_level.json()["error"]["code"] == "validation_error"
