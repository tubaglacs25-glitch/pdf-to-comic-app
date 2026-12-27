import json
import re

import pytest

from app.config import settings
from app.db import connect, init_db
from app.main import app
from app.services.llm import FakeClient, get_llm_client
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

Q_LIGHT = "Chlorophyll absorbs light energy and transfers it to the reaction centre."
Q_SITE = "The light reactions take place in the thylakoid membranes of the chloroplast."
Q_CALVIN = "The Calvin cycle uses ATP and NADPH to turn carbon dioxide into sugar."
Q_STROMA = "This stage takes place in the stroma of the chloroplast."
Q_GLUCOSE = "Together the two stages make glucose for the plant."

LITTLE_CONCEPTS = {
    "title": "Photosynthesis: the leaf's kitchen",
    "concepts": [
        {
            "title": "Chlorophyll captures light",
            "simple_meaning": "The green stuff in leaves catches sunlight.",
            "literal_meaning": "Chlorophyll absorbs light energy to drive the light reactions.",
            "page_number": 1,
            "quote": Q_LIGHT,
            "importance": "core",
        },
        {
            "title": "The light reactions",
            "simple_meaning": "The sunny first stage happens inside stacks called thylakoids.",
            "literal_meaning": "Light reactions occur in the thylakoid membranes of the chloroplast.",
            "page_number": 1,
            "quote": Q_SITE,
            "importance": "supporting",
        },
        {
            "title": "The Calvin cycle",
            "simple_meaning": "The second stage turns carbon dioxide into sugar using ATP and NADPH.",
            "literal_meaning": "The Calvin cycle fixes carbon dioxide into sugar in the stroma.",
            "page_number": 2,
            "quote": Q_CALVIN,
            "importance": "core",
        },
    ],
}

REVISING_CONCEPTS = {
    "title": "Photosynthesis: exam edition",
    "concepts": [
        {
            "title": "Light reactions site",
            "simple_meaning": "Expect a question on where the light reactions happen.",
            "literal_meaning": "The light reactions occur in the thylakoid membranes.",
            "page_number": 1,
            "quote": Q_SITE,
            "importance": "core",
        },
        {
            "title": "Stroma",
            "simple_meaning": "The Calvin cycle runs in the stroma.",
            "literal_meaning": "The Calvin cycle takes place in the stroma of the chloroplast.",
            "page_number": 2,
            "quote": Q_STROMA,
            "importance": "core",
        },
        {
            "title": "Products",
            "simple_meaning": "The two stages together produce glucose.",
            "literal_meaning": "The two stages make glucose for the plant.",
            "page_number": 2,
            "quote": Q_GLUCOSE,
            "importance": "detail",
        },
    ],
}

SHARED_PANEL_FIELDS = {
    "position",
    "kind",
    "caption",
    "dialogue",
    "narration",
    "what_it_really_means",
    "page_number",
    "quote",
    "citation_status",
    "citation_note",
    "assets",
    "diagram",
}

FORBIDDEN_PANEL_FIELDS = {"id", "comic_id", "concept_id", "level", "created_at"}


def raw_panels(concepts_payload, caption_prefix="Narration for"):
    return {
        "panels": [
            {
                "concept_title": concept["title"],
                "kind": "scene",
                "caption": f"{caption_prefix} {concept['title']}",
                "narration": f"Plain sentence about {concept['title']}",
                "dialogue": [{"speaker": "mira", "text": "Look at the leaf!"}],
                "what_it_really_means": f"Exam sentence about {concept['title']}",
                "page_number": concept["page_number"],
                "quote": concept["quote"],
                "assets": {
                    "characters": [{"id": "mira", "pose": "explain", "expression": "happy"}],
                    "background": "lab",
                    "prop": "bulb",
                    "layout": "wide_single",
                    "bubble_style": "speech",
                },
            }
            for concept in concepts_payload["concepts"]
        ]
    }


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


def generate_concepts(client, comic_id, level="little"):
    return client.post(
        f"/api/comics/{comic_id}/concepts/generate", json={"level": level}
    )


def fill_panels(client, comic_id, level="little"):
    collected = []
    for _ in range(6):
        response = client.post(
            f"/api/comics/{comic_id}/panels/next", json={"level": level}
        )
        assert response.status_code == 200, response.text
        collected.extend(response.json()["panels"])
        if response.json()["done"]:
            return collected
    raise AssertionError("panels never finished")


def create_share(client, comic_id, body=None):
    if body is None:
        return client.post(f"/api/comics/{comic_id}/share", json={"level": "little"})
    return client.post(f"/api/comics/{comic_id}/share", json=body)


def query(sql, params=()):
    conn = connect()
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


# --------------------------------------------------------------------------
# Creating and reusing the link
# --------------------------------------------------------------------------


def test_create_share_returns_a_random_link_and_reuses_it(client):
    _, comic = make_comic(client)

    response = create_share(client, comic["id"])
    assert response.status_code == 201, response.text
    body = response.json()
    assert set(body) == {"token", "url", "level", "created_at"}
    assert body["level"] == "little"
    assert body["created_at"]
    token = body["token"]
    assert len(token) >= 20
    assert re.fullmatch(r"[A-Za-z0-9_-]+", token)
    assert token not in comic["id"] and comic["id"] not in token
    assert body["url"] == f"{settings.frontend_base_url}/s/{token}"

    workspace = client.get(f"/api/comics/{comic['id']}").json()
    assert workspace["share"] == {
        "exists": True,
        "url": body["url"],
        "created_at": body["created_at"],
    }

    again = create_share(client, comic["id"])
    assert again.status_code == 200
    assert again.json() == body
    assert len(query("SELECT * FROM shares WHERE comic_id = ?", (comic["id"],))) == 1

    # A body-less POST also returns the existing link.
    bare = client.post(f"/api/comics/{comic['id']}/share")
    assert bare.status_code == 200
    assert bare.json()["token"] == token

    # Asking for another level moves the same link to that level.
    moved = create_share(client, comic["id"], {"level": "revising"})
    assert moved.status_code == 200
    assert moved.json()["token"] == token
    assert moved.json()["url"] == body["url"]
    assert moved.json()["level"] == "revising"
    shared = client.get(f"/api/share/{token}")
    assert shared.status_code == 200
    assert shared.json()["level"] == "revising"
    assert shared.json()["panels"] == []

    row = query("SELECT level FROM shares WHERE comic_id = ?", (comic["id"],))[0]
    assert row["level"] == "revising"


def test_create_share_validates_comic_and_level(client):
    missing = create_share(client, "missing-comic")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"

    _, comic = make_comic(client)
    bad_level = create_share(client, comic["id"], {"level": "professor"})
    assert bad_level.status_code == 422
    assert bad_level.json()["error"]["code"] == "validation_error"

    unknown_field = create_share(client, comic["id"], {"level": "little", "token": "abc"})
    assert unknown_field.status_code == 422
    assert unknown_field.json()["error"]["code"] == "validation_error"
    assert query("SELECT * FROM shares") == []


# --------------------------------------------------------------------------
# The public view
# --------------------------------------------------------------------------


def test_public_share_view_is_allowlisted_and_tracks_the_comic(client, use_llm):
    document, comic = make_comic(client)
    use_llm(FakeClient([LITTLE_CONCEPTS]))
    concepts = generate_concepts(client, comic["id"]).json()["concepts"]

    share = create_share(client, comic["id"]).json()
    token = share["token"]

    empty = client.get(f"/api/share/{token}")
    assert empty.status_code == 200
    assert set(empty.json()) == {"title", "level", "page_count", "panels", "summary"}
    assert empty.json() == {
        "title": "Photosynthesis: the leaf's kitchen",
        "level": "little",
        "page_count": 2,
        "panels": [],
        "summary": None,
    }

    use_llm(FakeClient([raw_panels(LITTLE_CONCEPTS)]))
    fill_panels(client, comic["id"])
    use_llm(FakeClient())
    summary = client.post(
        f"/api/comics/{comic['id']}/summary", json={"level": "little"}
    ).json()
    assert summary["takeaways"]

    response = client.get(f"/api/share/{token}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"title", "level", "page_count", "panels", "summary"}
    assert body["title"] == "Photosynthesis: the leaf's kitchen"
    assert body["level"] == "little"
    assert body["page_count"] == 2
    assert len(body["panels"]) == len(concepts) == 3
    assert [panel["position"] for panel in body["panels"]] == [0, 1, 2]

    for panel in body["panels"]:
        assert set(panel) == SHARED_PANEL_FIELDS
        assert FORBIDDEN_PANEL_FIELDS.isdisjoint(panel)
        assert panel["caption"] == f"Narration for {LITTLE_CONCEPTS['concepts'][panel['position']]['title']}"
        assert panel["what_it_really_means"]
        assert panel["quote"]
        assert panel["page_number"] in (1, 2)
        assert panel["citation_status"] == "verified"
        assert panel["assets"]["layout"]["slots"]

    assert body["summary"] == {
        "takeaways": summary["takeaways"],
        "created_at": summary["created_at"],
    }
    assert body["summary"]["takeaways"] == summary["takeaways"]

    # Nothing from the editor side or the uploaded PDF leaks through.
    text = json.dumps(body)
    assert "document_id" not in text
    assert "concept_id" not in text
    assert "comic_id" not in text
    assert "concepts" not in body
    assert "video" not in body
    assert document["document_id"] not in text
    assert document["pdf_hash"] not in text
    assert ".pdf" not in text.lower()
    assert all(concept["id"] not in text for concept in concepts)


def test_share_shows_only_the_level_it_was_created_for(client, use_llm):
    _, comic = make_comic(client)
    use_llm(FakeClient([LITTLE_CONCEPTS, REVISING_CONCEPTS]))
    generate_concepts(client, comic["id"], "little")
    generate_concepts(client, comic["id"], "revising")

    use_llm(FakeClient([raw_panels(LITTLE_CONCEPTS), raw_panels(REVISING_CONCEPTS)]))
    little_panels = fill_panels(client, comic["id"], "little")
    revising_panels = fill_panels(client, comic["id"], "revising")

    share = create_share(client, comic["id"], {"level": "revising"}).json()
    revising_view = client.get(f"/api/share/{share['token']}").json()
    assert revising_view["level"] == "revising"
    assert revising_view["title"] == "Photosynthesis: exam edition"
    assert [p["caption"] for p in revising_view["panels"]] == [
        p["caption"] for p in revising_panels
    ]
    assert [p["caption"] for p in revising_view["panels"]] == [
        f"Narration for {c['title']}" for c in REVISING_CONCEPTS["concepts"]
    ]

    moved = create_share(client, comic["id"], {"level": "little"}).json()
    assert moved["token"] == share["token"]
    little_view = client.get(f"/api/share/{share['token']}").json()
    assert little_view["level"] == "little"
    assert little_view["title"] == revising_view["title"]  # one title per comic
    assert [p["caption"] for p in little_view["panels"]] == [
        p["caption"] for p in little_panels
    ]


def test_unknown_or_oversized_share_tokens_are_404(client, use_llm):
    use_llm(FakeClient())
    missing = client.get("/api/share/does-not-exist")
    assert missing.status_code == 404
    error = missing.json()["error"]
    assert error["code"] == "share_not_found"
    assert "removed" in error["message"]

    oversized = client.get("/api/share/" + "a" * 200)
    assert oversized.status_code == 404
    assert oversized.json()["error"]["code"] == "share_not_found"


# --------------------------------------------------------------------------
# Deleting the link
# --------------------------------------------------------------------------


def test_delete_share_kills_the_token_and_a_new_link_gets_a_new_token(client):
    _, comic = make_comic(client)
    first = create_share(client, comic["id"]).json()

    deleted = client.delete(f"/api/comics/{comic['id']}/share")
    assert deleted.status_code == 204
    assert deleted.content == b""
    assert query("SELECT * FROM shares WHERE comic_id = ?", (comic["id"],)) == []

    dead = client.get(f"/api/share/{first['token']}")
    assert dead.status_code == 404
    assert dead.json()["error"]["code"] == "share_not_found"
    workspace = client.get(f"/api/comics/{comic['id']}").json()
    assert workspace["share"] == {"exists": False, "url": None, "created_at": None}

    again = client.delete(f"/api/comics/{comic['id']}/share")
    assert again.status_code == 404
    assert again.json()["error"]["code"] == "share_not_found"

    second = create_share(client, comic["id"])
    assert second.status_code == 201
    assert second.json()["token"] != first["token"]
    assert client.get(f"/api/share/{first['token']}").status_code == 404
    assert client.get(f"/api/share/{second.json()['token']}").status_code == 200


def test_delete_share_for_unknown_comic_is_404(client):
    response = client.delete("/api/comics/missing-comic/share")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
