import pytest

from app.db import connect
from app.main import app
from app.services import citations
from app.services.citations import PageIndex, QuoteMatch, normalize_text
from app.services.llm import FakeClient, QuotaExhaustedError, get_llm_client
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

GOOD_QUOTE_ONE = "Chlorophyll absorbs light energy and transfers it to the reaction centre."
GOOD_QUOTE_TWO = "The light reactions take place in the thylakoid membranes of the chloroplast."
GOOD_QUOTE_THREE = "The Calvin cycle uses ATP and NADPH to turn carbon dioxide into sugar."
BAD_QUOTE_TWO = "The sunny first stage happens inside tiny green stacks."
BAD_QUOTE_ONE = "Plants turn sunshine into food using green leaves."
BAD_QUOTE_THREE = "The second stage turns air into sugar."

GOOD_CONCEPTS = {
    "title": "Photosynthesis: the leaf's kitchen",
    "concepts": [
        {
            "title": "Chlorophyll captures light",
            "simple_meaning": "The green stuff in leaves catches sunlight.",
            "literal_meaning": "Chlorophyll absorbs light energy to drive the light reactions.",
            "page_number": 1,
            "quote": GOOD_QUOTE_ONE,
            "importance": "core",
        },
        {
            "title": "The light reactions",
            "simple_meaning": "The sunny first stage happens inside stacks called thylakoids.",
            "literal_meaning": "Light reactions occur in the thylakoid membranes of the chloroplast.",
            "page_number": 1,
            "quote": GOOD_QUOTE_TWO,
            "importance": "supporting",
        },
        {
            "title": "The Calvin cycle",
            "simple_meaning": "The second stage turns carbon dioxide into sugar using ATP and NADPH.",
            "literal_meaning": "The Calvin cycle fixes carbon dioxide into sugar in the stroma.",
            "page_number": 2,
            "quote": GOOD_QUOTE_THREE,
            "importance": "core",
        },
    ],
}


def concept(index, **changes):
    return {**GOOD_CONCEPTS["concepts"][index], **changes}


def payload(*items):
    return {"title": GOOD_CONCEPTS["title"], "concepts": list(items)}


# --------------------------------------------------------------------------
# Unit tests: normalization, locating and status rules
# --------------------------------------------------------------------------


def test_normalize_unifies_quotes_dashes_whitespace_and_case():
    raw = '  The  \u201cCalvin\u00a0Cycle\u201d \u2014 it\u2019s\n  fast.  '
    assert normalize_text(raw) == 'the "calvin cycle" - it\'s fast.'


def test_normalize_joins_words_hyphenated_across_lines():
    assert normalize_text("An exam-\nple of  photo-\n synthesis.") == "an example of photosynthesis."


def test_normalize_handles_ligatures_soft_hyphens_and_zero_width_marks():
    assert normalize_text("e\u00adxam\u00ad\nple of \ufb01rst \ufb02owers") == "example of first flowers"
    assert normalize_text("chlo\u200bro\u200dphyll") == "chlorophyll"


def test_normalize_empty_text():
    assert normalize_text("") == ""
    assert normalize_text("  \n\t ") == ""


INDEX_PAGES = [
    (
        1,
        "Photosynthesis is the process plants use to turn light into chemical energy.\n"
        "Chlorophyll ab-\nsorbs light energy.",
    ),
    (2, "The Calvin cycle uses ATP and NADPH.\nThe light reactions take place in the thylakoid."),
    (3, "   \n  "),
]


def test_locate_verifies_quote_on_cited_page_despite_line_break_hyphen():
    index = PageIndex(INDEX_PAGES)
    assert index.locate("chlorophyll absorbs LIGHT energy", 1) == QuoteMatch(1, False)


def test_locate_finds_quote_on_another_page():
    index = PageIndex(INDEX_PAGES)
    assert index.locate("The Calvin cycle uses ATP and NADPH.", 1) == QuoteMatch(2, True)


def test_locate_picks_nearest_page_when_quote_repeats():
    index = PageIndex(
        [(1, "Intro"), (2, "Shared line here."), (4, "Shared line here."), (6, "Shared line here.")]
    )
    assert index.locate("Shared line here.", 1) == QuoteMatch(2, True)
    # Pages 4 and 6 are equally near page 5; the lower page number wins.
    assert index.locate("Shared line here.", 5) == QuoteMatch(4, True)


def test_locate_returns_none_for_unconfirmed_or_empty_quote():
    index = PageIndex(INDEX_PAGES)
    assert index.locate("Plants make sugar from sunlight.", 1) is None
    assert index.locate("   ", 1) is None
    assert index.locate("xyzzy", 1) is None


def test_blank_page_is_never_a_match():
    index = PageIndex(INDEX_PAGES)
    assert index.has_text(3) is False
    # A quote cited on a blank page is re-pointed at the page that has it.
    assert index.locate("Chlorophyll absorbs light energy", 3) == QuoteMatch(1, True)


def test_check_quote_returns_status_page_and_note():
    index = PageIndex(INDEX_PAGES)

    verified = citations.check_quote(index, "Chlorophyll absorbs light energy", 1)
    assert (verified.status, verified.page_number, verified.note) == ("verified", 1, None)

    corrected = citations.check_quote(index, "The Calvin cycle uses ATP and NADPH.", 1)
    assert corrected.status == "corrected_page"
    assert corrected.page_number == 2
    assert corrected.note == "Quote found on page 2, not page 1; page corrected."

    flagged = citations.check_quote(index, "Plants make sugar from sunlight.", 1)
    assert flagged.status == "flagged"
    assert flagged.page_number == 1
    assert flagged.note == "Quote not confirmed on page 1."


# --------------------------------------------------------------------------
# API test helpers
# --------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def clean_tables():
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


def generate(client, comic_id, level="little"):
    return client.post(f"/api/comics/{comic_id}/concepts/generate", json={"level": level})


def query(sql, params=()):
    conn = connect()
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


# --------------------------------------------------------------------------
# Concept generation: deterministic verification and auto page-fix
# --------------------------------------------------------------------------


def test_generate_verifies_every_good_quote_without_retry(client, use_llm):
    _, comic = make_comic(client)
    fake = use_llm(FakeClient([GOOD_CONCEPTS]))

    response = generate(client, comic["id"])
    assert response.status_code == 200, response.text
    body = response.json()

    assert [c["citation_status"] for c in body["concepts"]] == ["verified"] * 3
    assert all(c["citation_note"] is None for c in body["concepts"])
    assert len(fake.calls) == 1

    rows = query(
        "SELECT citation_status, citation_note FROM concepts WHERE comic_id = ? ORDER BY position",
        (comic["id"],),
    )
    assert [row["citation_status"] for row in rows] == ["verified"] * 3
    assert all(row["citation_note"] is None for row in rows)


def test_generate_corrects_wrong_page_numbers_without_calling_the_model_again(client, use_llm):
    model_output = payload(
        concept(0, page_number=2),  # the quote is really on page 1
        concept(1),
        concept(2, page_number=1),  # the quote is really on page 2
    )
    _, comic = make_comic(client)
    fake = use_llm(FakeClient([model_output]))

    response = generate(client, comic["id"])
    assert response.status_code == 200, response.text
    first, second, third = response.json()["concepts"]

    assert (first["citation_status"], first["page_number"]) == ("corrected_page", 1)
    assert first["citation_note"] == "Quote found on page 1, not page 2; page corrected."
    assert first["quote"] == GOOD_QUOTE_ONE

    assert (second["citation_status"], second["page_number"]) == ("verified", 1)
    assert second["citation_note"] is None

    assert (third["citation_status"], third["page_number"]) == ("corrected_page", 2)
    assert third["citation_note"] == "Quote found on page 2, not page 1; page corrected."
    assert third["quote"] == GOOD_QUOTE_THREE
    assert len(fake.calls) == 1

    workspace = client.get(f"/api/comics/{comic['id']}").json()
    assert [c["page_number"] for c in workspace["concepts"]] == [1, 1, 2]
    assert [c["citation_status"] for c in workspace["concepts"]] == [
        "corrected_page",
        "verified",
        "corrected_page",
    ]


# --------------------------------------------------------------------------
# Concept generation: one retry for unconfirmed quotes
# --------------------------------------------------------------------------


def test_generate_retries_once_with_only_failed_items_and_cited_pages(client, use_llm):
    model_output = payload(concept(0), concept(1, quote=BAD_QUOTE_TWO), concept(2))
    retry_output = {"fixes": [{"index": 0, "page_number": 1, "quote": GOOD_QUOTE_TWO}]}
    _, comic = make_comic(client)
    fake = use_llm(FakeClient([model_output, retry_output]))

    response = generate(client, comic["id"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["cached"] is False
    assert len(fake.calls) == 2

    fixed = body["concepts"][1]
    assert fixed["title"] == "The light reactions"
    assert fixed["quote"] == GOOD_QUOTE_TWO
    assert fixed["citation_status"] == "verified"
    assert fixed["citation_note"] is None
    assert fixed["simple_meaning"] == GOOD_CONCEPTS["concepts"][1]["simple_meaning"]
    assert fixed["literal_meaning"] == GOOD_CONCEPTS["concepts"][1]["literal_meaning"]
    assert [c["citation_status"] for c in body["concepts"]] == ["verified"] * 3

    retry_call = fake.calls[1]
    assert retry_call.user.startswith("Items that need a verbatim quote:")
    assert '0. Concept "The light reactions" (cited page 1)' in retry_call.user
    assert BAD_QUOTE_TWO in retry_call.user
    assert "[[PAGE 1]]" in retry_call.user
    assert "[[PAGE 2]]" not in retry_call.user
    assert 'Concept "Chlorophyll captures light"' not in retry_call.user
    assert 'Concept "The Calvin cycle"' not in retry_call.user
    assert "word-for-word" in retry_call.system
    assert retry_call.schema["properties"]["fixes"]["type"] == "array"

    stored = query(
        "SELECT quote, page_number, citation_status FROM concepts WHERE id = ?",
        (fixed["id"],),
    )[0]
    assert (stored["quote"], stored["page_number"], stored["citation_status"]) == (
        GOOD_QUOTE_TWO,
        1,
        "verified",
    )


def test_retry_fixes_multiple_items_in_one_call(client, use_llm):
    model_output = payload(
        concept(0, quote=BAD_QUOTE_ONE),
        concept(1),
        concept(2, quote=BAD_QUOTE_THREE),
    )
    retry_output = {
        "fixes": [
            {"index": 0, "page_number": 1, "quote": GOOD_QUOTE_ONE},
            {"index": 1, "page_number": 2, "quote": "This stage takes place in the stroma of the chloroplast."},
        ]
    }
    _, comic = make_comic(client)
    fake = use_llm(FakeClient([model_output, retry_output]))

    body = generate(client, comic["id"]).json()
    assert len(fake.calls) == 2
    first, second, third = body["concepts"]
    assert (first["citation_status"], first["quote"]) == ("verified", GOOD_QUOTE_ONE)
    assert (second["citation_status"], second["quote"]) == ("verified", GOOD_QUOTE_TWO)
    assert (third["citation_status"], third["quote"]) == (
        "verified",
        "This stage takes place in the stroma of the chloroplast.",
    )

    retry_call = fake.calls[1]
    assert '0. Concept "Chlorophyll captures light" (cited page 1)' in retry_call.user
    assert '1. Concept "The Calvin cycle" (cited page 2)' in retry_call.user
    assert 'Concept "The light reactions"' not in retry_call.user
    assert BAD_QUOTE_ONE in retry_call.user and BAD_QUOTE_THREE in retry_call.user
    assert "[[PAGE 1]]" in retry_call.user and "[[PAGE 2]]" in retry_call.user


def test_retry_quote_found_on_another_page_is_corrected(client, use_llm):
    model_output = payload(concept(0), concept(1, quote=BAD_QUOTE_TWO), concept(2))
    # The model returns a real page-2 sentence for a page-1 item; the verifier
    # locates it and fixes the page number instead of trusting the reply.
    retry_output = {
        "fixes": [
            {
                "index": 0,
                "page_number": 1,
                "quote": "The Calvin cycle uses ATP and NADPH to turn carbon dioxide into sugar.",
            }
        ]
    }
    _, comic = make_comic(client)
    use_llm(FakeClient([model_output, retry_output]))

    fixed = generate(client, comic["id"]).json()["concepts"][1]
    assert fixed["citation_status"] == "corrected_page"
    assert fixed["page_number"] == 2
    assert fixed["quote"] == GOOD_QUOTE_THREE
    assert fixed["citation_note"] == "Quote found on page 2, not page 1; page corrected."


@pytest.mark.parametrize(
    "retry_reply",
    [
        {"fixes": []},
        {"fixes": [{"index": 0, "page_number": 1, "quote": "An invented quote that appears nowhere."}]},
        {"fixes": [{"index": 7, "page_number": 1, "quote": GOOD_QUOTE_TWO}]},
        {"fixes": [{"index": 0, "page_number": 9, "quote": GOOD_QUOTE_TWO}]},
        {"fixes": [{"index": 0, "page_number": 1, "quote": " ".join(["word"] * 31)}]},
        {"fixes": "not a list"},
        "this is not json",
    ],
)
def test_generate_flags_quote_when_retry_does_not_yield_a_verified_quote(
    client, use_llm, retry_reply
):
    model_output = payload(concept(0), concept(1, quote=BAD_QUOTE_TWO), concept(2))
    _, comic = make_comic(client)
    fake = use_llm(FakeClient([model_output, retry_reply]))

    response = generate(client, comic["id"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(fake.calls) == 2

    good, flagged, other = body["concepts"]
    assert good["citation_status"] == "verified" and other["citation_status"] == "verified"
    assert flagged["citation_status"] == "flagged"
    assert flagged["citation_note"] == "Quote not confirmed on page 1."
    # The content is kept exactly as the model wrote it.
    assert flagged["quote"] == BAD_QUOTE_TWO
    assert flagged["title"] == "The light reactions"
    assert flagged["simple_meaning"] == GOOD_CONCEPTS["concepts"][1]["simple_meaning"]
    assert flagged["literal_meaning"] == GOOD_CONCEPTS["concepts"][1]["literal_meaning"]
    assert flagged["page_number"] == 1

    stored = query(
        "SELECT citation_status, citation_note, quote FROM concepts WHERE id = ?",
        (flagged["id"],),
    )[0]
    assert stored["citation_status"] == "flagged"
    assert stored["citation_note"] == "Quote not confirmed on page 1."
    assert stored["quote"] == BAD_QUOTE_TWO


def test_generate_flags_quote_when_retry_call_is_rate_limited(client, use_llm):
    model_output = payload(concept(0), concept(1, quote=BAD_QUOTE_TWO), concept(2))
    _, comic = make_comic(client)
    fake = use_llm(FakeClient([model_output, QuotaExhaustedError(30)]))

    response = generate(client, comic["id"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(fake.calls) == 2
    assert [c["citation_status"] for c in body["concepts"]] == [
        "verified",
        "flagged",
        "verified",
    ]
    assert body["concepts"][1]["citation_note"] == "Quote not confirmed on page 1."


def test_cached_generate_repairs_rows_left_unverified(client, use_llm):
    _, comic = make_comic(client)
    use_llm(FakeClient([GOOD_CONCEPTS]))
    first = generate(client, comic["id"]).json()
    bad_id = first["concepts"][1]["id"]

    conn = connect()
    with conn:
        conn.execute(
            "UPDATE concepts SET quote = ?, citation_status = 'unverified', citation_note = NULL WHERE id = ?",
            (BAD_QUOTE_TWO, bad_id),
        )
    conn.close()

    fixer = use_llm(
        FakeClient([{"fixes": [{"index": 0, "page_number": 1, "quote": GOOD_QUOTE_TWO}]}])
    )
    response = generate(client, comic["id"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["cached"] is True
    assert len(fixer.calls) == 1

    repaired = next(c for c in body["concepts"] if c["id"] == bad_id)
    assert repaired["citation_status"] == "verified"
    assert repaired["quote"] == GOOD_QUOTE_TWO
    assert repaired["citation_note"] is None


def test_cached_generate_does_not_call_the_model_when_all_quotes_are_verified(client, use_llm):
    _, comic = make_comic(client)
    use_llm(FakeClient([GOOD_CONCEPTS]))
    generate(client, comic["id"])

    second_client = use_llm(FakeClient())
    response = generate(client, comic["id"])
    assert response.status_code == 200
    assert response.json()["cached"] is True
    assert second_client.calls == []
    assert [c["citation_status"] for c in response.json()["concepts"]] == ["verified"] * 3


# --------------------------------------------------------------------------
# User-added and edited concepts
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


def test_add_concept_verifies_quote_on_cited_page(client):
    _, comic = make_comic(client)
    response = client.post(f"/api/comics/{comic['id']}/concepts", json=NEW_CONCEPT)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["citation_status"] == "verified"
    assert body["citation_note"] is None
    assert body["page_number"] == 2


def test_add_concept_verifies_quote_despite_different_spacing_and_case(client):
    _, comic = make_comic(client)
    typed_quote = "  chlorophyll   ABSORBS light energy and transfers it to the reaction centre "
    response = client.post(
        f"/api/comics/{comic['id']}/concepts",
        json={**NEW_CONCEPT, "page_number": 1, "quote": typed_quote},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["citation_status"] == "verified"
    # Verification never rewrites what the user typed.
    assert body["quote"] == typed_quote.strip()


def test_add_concept_auto_corrects_wrong_page(client):
    _, comic = make_comic(client)
    response = client.post(
        f"/api/comics/{comic['id']}/concepts",
        json={**NEW_CONCEPT, "page_number": 1},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["citation_status"] == "corrected_page"
    assert body["page_number"] == 2
    assert body["citation_note"] == "Quote found on page 2, not page 1; page corrected."


def test_add_concept_flags_unconfirmed_quote_but_still_saves(client):
    _, comic = make_comic(client)
    response = client.post(
        f"/api/comics/{comic['id']}/concepts",
        json={**NEW_CONCEPT, "page_number": 1, "quote": "Plants love sunlight and make food."},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["citation_status"] == "flagged"
    assert body["citation_note"] == "Quote not confirmed on page 1."
    assert body["quote"] == "Plants love sunlight and make food."
    assert len(query("SELECT * FROM concepts WHERE id = ?", (body["id"],))) == 1

    workspace = client.get(f"/api/comics/{comic['id']}").json()
    assert workspace["concepts"][0]["citation_status"] == "flagged"


def test_patch_concept_reverifies_quote_and_page(client):
    _, comic = make_comic(client)
    created = client.post(
        f"/api/comics/{comic['id']}/concepts",
        json={**NEW_CONCEPT, "quote": "Plants love sunlight and make food."},
    ).json()
    assert created["citation_status"] == "flagged"

    fixed = client.patch(
        f"/api/concepts/{created['id']}",
        json={"quote": GOOD_QUOTE_THREE},
    )
    assert fixed.status_code == 200, fixed.text
    fixed_body = fixed.json()
    assert fixed_body["citation_status"] == "verified"
    assert fixed_body["citation_note"] is None

    retitled = client.patch(
        f"/api/concepts/{created['id']}", json={"title": "The Calvin cycle"}
    ).json()
    assert retitled["citation_status"] == "verified"
    assert retitled["title"] == "The Calvin cycle"

    wrong_page = client.patch(
        f"/api/concepts/{created['id']}", json={"page_number": 1}
    ).json()
    assert wrong_page["citation_status"] == "corrected_page"
    assert wrong_page["page_number"] == 2
    assert wrong_page["citation_note"] == "Quote found on page 2, not page 1; page corrected."

    flagged = client.patch(
        f"/api/concepts/{created['id']}",
        json={"quote": "Calvin found a way to make sugar from air."},
    ).json()
    assert flagged["citation_status"] == "flagged"
    assert flagged["citation_note"] == "Quote not confirmed on page 2."
    assert flagged["page_number"] == 2
    assert flagged["quote"] == "Calvin found a way to make sugar from air."
