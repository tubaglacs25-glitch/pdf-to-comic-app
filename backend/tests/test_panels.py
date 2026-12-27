import json
import threading

import pytest

from app.db import connect, init_db
from app.errors import ApiError
from app.main import app
from app.services import panels as panels_service
from app.services import prompts
from app.services.llm import (
    FakeClient,
    ModelUnavailableError,
    QuotaExhaustedError,
    get_llm_client,
)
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
Q_MEANING = "Photosynthesis is the process plants use to turn light energy into chemical energy."
BAD_QUOTE = "Leaves are like tiny solar factories that never sleep."

GOOD_CONCEPTS = {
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

FIVE_CONCEPTS = {
    "title": "Photosynthesis: the leaf's kitchen",
    "concepts": [
        *GOOD_CONCEPTS["concepts"],
        {
            "title": "Inside the stroma",
            "simple_meaning": "The second stage runs in the fluid around the stacks.",
            "literal_meaning": "The Calvin cycle takes place in the stroma of the chloroplast.",
            "page_number": 2,
            "quote": Q_STROMA,
            "importance": "supporting",
        },
        {
            "title": "Making glucose",
            "simple_meaning": "Both stages together build sugar for the plant.",
            "literal_meaning": "The two stages together make glucose for the plant.",
            "page_number": 2,
            "quote": Q_GLUCOSE,
            "importance": "detail",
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

DIAGRAM_CYCLE = {
    "type": "cycle",
    "title": "Two stages of photosynthesis",
    "nodes": [
        {"id": "n1", "label": "Light reactions", "detail": "in the thylakoid"},
        {"id": "n2", "label": "Calvin cycle", "detail": "in the stroma"},
    ],
    "edges": [
        {"from": "n1", "to": "n2", "label": "supplies ATP"},
        {"from": "n2", "to": "n1", "label": "returns ADP"},
    ],
}

DIAGRAM_FLOW = {
    "type": "flow",
    "title": "From light to sugar",
    "nodes": [
        {"id": "n1", "label": "Light reactions", "detail": ""},
        {"id": "n2", "label": "Calvin cycle", "detail": ""},
    ],
    "edges": [{"from": "n1", "to": "n2", "label": "then"}],
}


def raw_panel(
    title,
    *,
    page=1,
    quote=Q_LIGHT,
    kind="scene",
    background="classroom",
    layout="wide_single",
    prop="bulb",
    diagram=None,
    **overrides,
):
    panel = {
        "concept_title": title,
        "kind": kind,
        "caption": f"Narration for {title}",
        "narration": f"Plain sentence about {title}",
        "dialogue": [
            {"speaker": "mira", "text": "Light! Right here!"},
            {"speaker": "dev", "text": "So chlorophyll catches it?"},
        ],
        "what_it_really_means": f"Exam sentence about {title}",
        "page_number": page,
        "quote": quote,
        "assets": {
            "characters": [
                {"id": "mira", "pose": "point", "expression": "happy"},
                {"id": "dev", "pose": "rest", "expression": "confused"},
            ],
            "background": background,
            "prop": prop,
            "layout": layout,
            "bubble_style": "speech",
        },
    }
    if diagram is not None:
        panel["diagram"] = diagram
    panel.update(overrides)
    return panel


def panels_for(concepts_payload, **picks):
    return {
        "panels": [
            raw_panel(c["title"], page=c["page_number"], quote=c["quote"], **picks)
            for c in concepts_payload["concepts"]
        ]
    }


@pytest.fixture(autouse=True)
def clean_tables():
    init_db()  # unit tests may run before the TestClient has started the app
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
    return client.post(
        f"/api/comics/{comic_id}/concepts/generate", json={"level": level}
    )


def next_panels(client, comic_id, body=None):
    return client.post(
        f"/api/comics/{comic_id}/panels/next", json=body or {"level": "little"}
    )


def query(sql, params=()):
    conn = connect()
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


# --------------------------------------------------------------------------
# Unit tests: validating and resolving panel picks
# --------------------------------------------------------------------------


def concept_rows(indexes):
    rows = []
    for index in indexes:
        concept = FIVE_CONCEPTS["concepts"][index]
        rows.append({"id": f"c{index}", **concept})
    return rows


def test_validate_matches_titles_case_insensitively_and_ignores_extras():
    title_one = FIVE_CONCEPTS["concepts"][0]["title"]
    title_two = FIVE_CONCEPTS["concepts"][1]["title"]
    payload = {
        "panels": [
            raw_panel(title_two.upper(), page=1, quote=Q_SITE),
            raw_panel("A concept the PDF never had", page=1, quote=Q_LIGHT),
            raw_panel(f"  {title_one.lower()}  ", page=1, quote=Q_LIGHT),
            raw_panel(title_one, page=1, quote=Q_LIGHT),  # duplicate: ignored
        ]
    }

    result = panels_service.validate_model_panels(payload, concept_rows([0, 1, 2]), [(1, PAGE_ONE), (2, PAGE_TWO)])

    # Concept order wins, not the order the model wrote them in.
    assert [panel["concept_id"] for panel in result] == ["c0", "c1"]
    assert result[0]["caption"].lower() == f"Narration for {title_one}".lower()
    assert result[1]["quote"] == Q_SITE


def test_validate_clips_fields_and_limits_dialogue():
    title = GOOD_CONCEPTS["concepts"][0]["title"]
    raw = raw_panel(
        title,
        page=1,
        quote=Q_LIGHT,
        kind="cinematic",
        caption="c" * 500,
        narration="n" * 500,
        what_it_really_means="m" * 500,
        dialogue=[
            {"speaker": "Mira", "text": "x" * 400},
            {"speaker": "dev", "text": "second line"},
            {"speaker": "mira", "text": "third line"},
            {"speaker": "dev", "text": "fourth line"},
        ],
    )

    [panel] = panels_service.validate_model_panels(
        {"panels": [raw]}, concept_rows([0]), [(1, PAGE_ONE)]
    )

    assert panel["kind"] == "scene"
    assert len(panel["caption"]) == prompts.MAX_CAPTION_CHARS
    assert panel["caption"].endswith("…")
    assert len(panel["narration"]) == prompts.MAX_NARRATION_CHARS
    assert len(panel["what_it_really_means"]) == prompts.MAX_WHAT_IT_MEANS_CHARS
    assert len(panel["dialogue"]) == prompts.MAX_DIALOGUE_LINES
    assert len(panel["dialogue"][0]["text"]) == prompts.MAX_DIALOGUE_CHARS
    assert panel["dialogue"][0]["speaker"] == "mira"


def test_validate_fills_missing_text_from_what_is_available():
    title = GOOD_CONCEPTS["concepts"][0]["title"]
    raw = raw_panel(
        title,
        page=1,
        quote=Q_LIGHT,
        caption="",
        narration="Only the narration is here.",
        what_it_really_means="",
    )
    [panel] = panels_service.validate_model_panels(
        {"panels": [raw]}, concept_rows([0]), [(1, PAGE_ONE)]
    )
    assert panel["caption"] == "Only the narration is here."
    assert panel["narration"] == "Only the narration is here."
    assert panel["what_it_really_means"] == GOOD_CONCEPTS["concepts"][0]["literal_meaning"]


@pytest.mark.parametrize(
    "changes",
    [
        {"page_number": 9},  # page does not exist
        {"page_number": 3},  # blank or out of range in this two-page PDF
        {"quote": ""},
        {"quote": BAD_QUOTE, "page_number": 3},
        {"quote": " ".join(["word"] * 31)},  # too long
        {"caption": "", "narration": ""},
    ],
)
def test_validate_drops_unusable_panels(changes):
    title = GOOD_CONCEPTS["concepts"][0]["title"]
    bad = raw_panel(title, page=1, quote=Q_LIGHT)
    bad.update(changes)
    with pytest.raises(ValueError):
        panels_service.validate_model_panels(
            {"panels": [bad]}, concept_rows([0]), [(1, PAGE_ONE), (2, PAGE_TWO)]
        )

    good = raw_panel(title, page=1, quote=Q_LIGHT)
    result = panels_service.validate_model_panels(
        {"panels": [bad, good]}, concept_rows([0]), [(1, PAGE_ONE), (2, PAGE_TWO)]
    )
    assert [panel["concept_id"] for panel in result] == ["c0"]


@pytest.mark.parametrize("payload", [{}, {"panels": "nope"}, {"panels": [1, 2]}])
def test_validate_rejects_bad_shapes(payload):
    with pytest.raises(ValueError):
        panels_service.validate_model_panels(payload, concept_rows([0]), [(1, PAGE_ONE)])


def test_validate_diagram_cleans_nodes_edges_and_type():
    title = GOOD_CONCEPTS["concepts"][0]["title"]
    raw = raw_panel(
        title,
        page=1,
        quote=Q_LIGHT,
        kind="diagram",
        diagram={
            "type": "venn",
            "title": "T" * 200,
            "nodes": [
                {"id": "a", "label": "First node", "detail": "d" * 200},
                {"id": "a", "label": "Second node", "detail": ""},
                {"id": "b", "label": "   ", "detail": "blank label is dropped"},
            ],
            "edges": [
                {"from": "a", "to": "a_2", "label": "next"},
                {"from": "a", "to": "a", "label": "self loop"},
                {"from": "a", "to": "missing", "label": "dangling"},
                {"from": "a_2", "to": "a", "label": "l" * 200},
            ],
        },
    )

    [panel] = panels_service.validate_model_panels(
        {"panels": [raw]}, concept_rows([0]), [(1, PAGE_ONE)]
    )

    assert panel["kind"] == "diagram"
    diagram = panel["diagram"]
    assert diagram["type"] == "flow"
    assert len(diagram["title"]) == prompts.MAX_DIAGRAM_TITLE_CHARS
    assert [node["id"] for node in diagram["nodes"]] == ["a", "a_2"]
    assert len(diagram["nodes"][0]["detail"]) == prompts.MAX_DIAGRAM_DETAIL_CHARS
    assert [(edge["from"], edge["to"]) for edge in diagram["edges"]] == [
        ("a", "a_2"),
        ("a_2", "a"),
    ]
    assert len(diagram["edges"][1]["label"]) == prompts.MAX_DIAGRAM_EDGE_LABEL_CHARS


def test_validate_diagram_caps_nodes_and_edges_and_downgrades_empty_charts():
    title = GOOD_CONCEPTS["concepts"][0]["title"]
    big = raw_panel(
        title,
        page=1,
        quote=Q_LIGHT,
        kind="diagram",
        diagram={
            "type": "flow",
            "title": "Big chart",
            "nodes": [{"id": f"n{i}", "label": f"Node {i}", "detail": ""} for i in range(10)],
            "edges": [
                {"from": f"n{i % 6}", "to": f"n{(i + 1) % 6}", "label": ""} for i in range(12)
            ],
        },
    )
    [panel] = panels_service.validate_model_panels(
        {"panels": [big]}, concept_rows([0]), [(1, PAGE_ONE)]
    )
    assert len(panel["diagram"]["nodes"]) == prompts.MAX_DIAGRAM_NODES
    assert len(panel["diagram"]["edges"]) == prompts.MAX_DIAGRAM_EDGES

    no_chart = raw_panel(
        title,
        page=1,
        quote=Q_LIGHT,
        kind="diagram",
        diagram={"type": "flow", "title": "Too small", "nodes": [{"id": "only", "label": "One"}], "edges": []},
    )
    [panel] = panels_service.validate_model_panels(
        {"panels": [no_chart]}, concept_rows([0]), [(1, PAGE_ONE)]
    )
    assert panel["kind"] == "scene"
    assert panel["diagram"] is None


def test_resolve_panel_forces_diagram_layout_and_fits_speakers():
    base = {
        "caption": "c",
        "narration": "n",
        "what_it_really_means": "m",
        "page_number": 1,
        "quote": Q_LIGHT,
        "diagram": None,
    }
    scene = {
        **base,
        "kind": "scene",
        "dialogue": [
            {"speaker": "ghost", "text": "one"},
            {"speaker": "mira", "text": "two"},
        ],
        "assets": {
            "characters": [{"id": "dev", "pose": "rest", "expression": "neutral"}],
            "background": "classroom",
            "prop": "none",
            "layout": "diagram_full",
            "bubble_style": "speech",
        },
    }
    resolved = panels_service._resolve_panel(scene, None)
    assert resolved["assets"]["layout"]["id"] == "wide_single"
    assert resolved["assets"]["layout"]["kind"] == "scene"
    assert [line["speaker"] for line in resolved["dialogue"]] == ["dev", "dev"]

    diagram = {
        **base,
        "kind": "diagram",
        "dialogue": [],
        "diagram": DIAGRAM_CYCLE,
        "assets": {
            "characters": [{"id": "mira", "pose": "explain", "expression": "happy"}],
            "background": "classroom",
            "prop": "none",
            "layout": "wide_single",
            "bubble_style": "speech",
        },
    }
    resolved = panels_service._resolve_panel(diagram, None)
    assert resolved["assets"]["layout"]["id"] == "diagram_full"
    assert resolved["assets"]["layout"]["kind"] == "diagram"


# --------------------------------------------------------------------------
# API: lazy chunks
# --------------------------------------------------------------------------


def test_panels_next_draws_a_chunk_and_verifies_every_quote(client, use_llm):
    _, comic = make_comic(client)
    use_llm(FakeClient([GOOD_CONCEPTS]))
    concepts = generate(client, comic["id"]).json()["concepts"]

    fake = use_llm(FakeClient([panels_for(GOOD_CONCEPTS)]))
    response = next_panels(client, comic["id"])

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["comic_id"] == comic["id"]
    assert body["level"] == "little"
    assert body["progress"] == {"generated": 3, "total": 3}
    assert body["done"] is True
    assert len(body["panels"]) == 3

    for position, (panel, concept) in enumerate(zip(body["panels"], concepts)):
        assert panel["position"] == position
        assert panel["concept_id"] == concept["id"]
        assert panel["comic_id"] == comic["id"]
        assert panel["level"] == "little"
        assert panel["kind"] == "scene"
        assert panel["caption"] == f"Narration for {concept['title']}"
        assert panel["narration"] == f"Plain sentence about {concept['title']}"
        assert panel["what_it_really_means"] == f"Exam sentence about {concept['title']}"
        assert panel["dialogue"] == [
            {"speaker": "mira", "text": "Light! Right here!"},
            {"speaker": "dev", "text": "So chlorophyll catches it?"},
        ]
        assert panel["page_number"] == concept["page_number"]
        assert panel["quote"] == concept["quote"]
        assert panel["citation_status"] == "verified"
        assert panel["citation_note"] is None
        assert panel["diagram"] is None
        assert [c["id"] for c in panel["assets"]["characters"]] == ["mira", "dev"]
        assert panel["assets"]["characters"][0]["png"].endswith(".png")
        # The model asked for "classroom" every time; consecutive panels rotate.
        assert panel["assets"]["background"]["id"] in {"classroom", "lab", "library"}
        assert panel["assets"]["layout"]["id"] in {"wide_single", "two_shot_left", "two_shot_right"}
        assert panel["assets"]["bubble_style"] == "speech"

    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert "Concept: Chlorophyll captures light" in call.user
    assert "[[PAGE 1]]" in call.user and "[[PAGE 2]]" in call.user
    assert "[[PAGE 3]]" not in call.user
    assert "word-for-word" in call.system
    assert "I know a little bit" in call.system
    assert '"diagram"' in json.dumps(call.schema)

    stored = query("SELECT * FROM panels WHERE comic_id = ?", (comic["id"],))
    assert len(stored) == 3
    cache_rows = query("SELECT * FROM llm_cache WHERE mode = 'panels'")
    assert len(cache_rows) == 1
    assert cache_rows[0]["level"] == "little"
    assert cache_rows[0]["page_range"] == "1-2"

    workspace = client.get(f"/api/comics/{comic['id']}").json()
    assert workspace["progress"] == {"generated": 3, "total": 3}
    assert [panel["id"] for panel in workspace["panels"]] == [p["id"] for p in body["panels"]]

    listed = client.get(f"/api/comics/{comic['id']}/panels", params={"level": "little"})
    assert listed.status_code == 200
    assert listed.json()["progress"] == {"generated": 3, "total": 3}
    assert [p["id"] for p in listed.json()["panels"]] == [p["id"] for p in body["panels"]]

    again = next_panels(client, comic["id"])
    assert again.status_code == 200
    assert again.json()["panels"] == []
    assert again.json()["done"] is True
    assert again.json()["progress"] == {"generated": 3, "total": 3}
    assert len(fake.calls) == 1


def test_panels_are_generated_in_lazy_chunks_without_repeating_assets(client, use_llm):
    _, comic = make_comic(client)
    use_llm(FakeClient([FIVE_CONCEPTS]))
    assert generate(client, comic["id"]).json()["cached"] is False

    repeated_picks = panels_for(FIVE_CONCEPTS, background="classroom", layout="wide_single")
    fake = use_llm(FakeClient([repeated_picks, repeated_picks]))

    first = next_panels(client, comic["id"])
    assert first.status_code == 200, first.text
    assert len(first.json()["panels"]) == 3
    assert first.json()["progress"] == {"generated": 3, "total": 5}
    assert first.json()["done"] is False

    second = next_panels(client, comic["id"])
    assert second.status_code == 200, second.text
    assert len(second.json()["panels"]) == 2
    assert second.json()["progress"] == {"generated": 5, "total": 5}
    assert second.json()["done"] is True
    assert len(fake.calls) == 2
    # The second call asked only for the two concepts that had no panel yet.
    assert "Concept: Chlorophyll captures light" not in fake.calls[1].user
    assert "Concept: Inside the stroma" in fake.calls[1].user
    assert "Concept: Making glucose" in fake.calls[1].user

    panels = client.get(f"/api/comics/{comic['id']}/panels").json()["panels"]
    assert [panel["position"] for panel in panels] == [0, 1, 2, 3, 4]

    # The model repeated the same picks every time; the resolver rotated them,
    # including across the chunk boundary between panel 2 and panel 3.
    for previous, current in zip(panels, panels[1:]):
        assert current["assets"]["background"]["id"] != previous["assets"]["background"]["id"]
        assert current["assets"]["layout"]["id"] != previous["assets"]["layout"]["id"]

    assert [panel["assets"]["background"]["id"] for panel in panels] == [
        "classroom",
        "lab",
        "classroom",
        "lab",
        "classroom",
    ]
    assert [panel["assets"]["layout"]["id"] for panel in panels] == [
        "wide_single",
        "two_shot_left",
        "wide_single",
        "two_shot_left",
        "wide_single",
    ]
    assert panels[1]["assets"]["adjusted"] == ["background", "layout"]
    assert panels[3]["assets"]["adjusted"] == ["background", "layout"]
    assert panels[0]["assets"]["adjusted"] == []

    third = next_panels(client, comic["id"])
    assert third.status_code == 200
    assert third.json() == {
        "comic_id": comic["id"],
        "level": "little",
        "panels": [],
        "progress": {"generated": 5, "total": 5},
        "done": True,
    }
    assert len(fake.calls) == 2


def test_count_limits_a_chunk_but_never_past_the_chunk_size(client, use_llm):
    _, comic = make_comic(client)
    use_llm(FakeClient([FIVE_CONCEPTS]))
    generate(client, comic["id"])

    fake = use_llm(FakeClient([panels_for(FIVE_CONCEPTS)] * 5))
    one = next_panels(client, comic["id"], {"level": "little", "count": 1})
    assert len(one.json()["panels"]) == 1
    assert one.json()["progress"] == {"generated": 1, "total": 5}

    # Asking for more than the chunk size still draws one small chunk.
    big = next_panels(client, comic["id"], {"level": "little", "count": 12})
    assert len(big.json()["panels"]) == 3
    assert big.json()["progress"] == {"generated": 4, "total": 5}
    assert len(fake.calls) == 2


def test_diagram_panels_keep_their_chart_and_use_the_diagram_layout(client, use_llm):
    _, comic = make_comic(client)
    use_llm(FakeClient([GOOD_CONCEPTS]))
    generate(client, comic["id"])

    titles = [c["title"] for c in GOOD_CONCEPTS["concepts"]]
    script = {
        "panels": [
            raw_panel(titles[0], page=1, quote=Q_LIGHT, background="classroom", layout="wide_single"),
            raw_panel(
                titles[1],
                page=1,
                quote=Q_SITE,
                kind="diagram",
                background="lab",
                layout="wide_single",
                diagram=DIAGRAM_CYCLE,
            ),
            raw_panel(
                titles[2],
                page=2,
                quote=Q_CALVIN,
                kind="diagram",
                background="lab",
                layout="two_shot_left",
                diagram=DIAGRAM_FLOW,
            ),
        ]
    }
    use_llm(FakeClient([script]))
    body = next_panels(client, comic["id"]).json()

    scene, first_diagram, second_diagram = body["panels"]
    assert scene["kind"] == "scene"
    assert first_diagram["kind"] == "diagram"
    assert first_diagram["assets"]["layout"]["id"] == "diagram_full"
    assert first_diagram["assets"]["layout"]["kind"] == "diagram"
    assert first_diagram["diagram"] == DIAGRAM_CYCLE
    assert second_diagram["kind"] == "diagram"
    # Diagram layouts are structural and may repeat back to back.
    assert second_diagram["assets"]["layout"]["id"] == "diagram_full"
    assert second_diagram["diagram"] == DIAGRAM_FLOW

    backgrounds = [p["assets"]["background"]["id"] for p in body["panels"]]
    assert backgrounds == ["classroom", "lab", "library"]
    assert all(p["citation_status"] == "verified" for p in body["panels"])


def test_panels_use_the_llm_cache_when_rows_were_removed(client, use_llm):
    _, comic = make_comic(client)
    use_llm(FakeClient([GOOD_CONCEPTS]))
    generate(client, comic["id"])
    use_llm(FakeClient([panels_for(GOOD_CONCEPTS)]))
    assert next_panels(client, comic["id"]).status_code == 200

    conn = connect()
    with conn:
        conn.execute("DELETE FROM panels WHERE comic_id = ?", (comic["id"],))
    conn.close()

    fresh = use_llm(FakeClient())
    response = next_panels(client, comic["id"])
    assert response.status_code == 200, response.text
    assert len(response.json()["panels"]) == 3
    assert fresh.calls == []
    hit = query("SELECT hits FROM llm_cache WHERE mode = 'panels'")[0]
    assert hit["hits"] == 1


# --------------------------------------------------------------------------
# Missing panels: one retry, then a flagged panel from the concept card
# --------------------------------------------------------------------------


def test_missing_panel_is_requested_once_more(client, use_llm):
    _, comic = make_comic(client)
    use_llm(FakeClient([GOOD_CONCEPTS]))
    generate(client, comic["id"])

    concepts = GOOD_CONCEPTS["concepts"]
    partial = {"panels": [raw_panel(concepts[0]["title"], quote=Q_LIGHT, page=1)]}
    missing_one = {
        "panels": [
            raw_panel(concepts[1]["title"], quote=Q_SITE, page=1),
            raw_panel(concepts[2]["title"], quote=Q_CALVIN, page=2),
        ]
    }
    fake = use_llm(FakeClient([partial, missing_one]))
    body = next_panels(client, comic["id"]).json()

    assert len(fake.calls) == 2
    assert fake.calls[1].user.startswith(prompts.PANELS_MISSING_NOTE)
    assert "Concept: Chlorophyll captures light" not in fake.calls[1].user
    assert "Concept: The light reactions" in fake.calls[1].user
    assert "Concept: The Calvin cycle" in fake.calls[1].user

    assert [p["concept_id"] for p in body["panels"]] == [
        c["id"] for c in client.get(f"/api/comics/{comic['id']}").json()["concepts"]
    ]
    assert [p["caption"] for p in body["panels"]] == [
        f"Narration for {c['title']}" for c in concepts
    ]
    assert all(p["citation_status"] == "verified" for p in body["panels"])
    assert all(panel["citation_note"] is None for panel in body["panels"])


def test_panel_still_missing_after_retry_is_filled_from_the_concept_card(client, use_llm):
    _, comic = make_comic(client)
    use_llm(FakeClient([GOOD_CONCEPTS]))
    concepts = generate(client, comic["id"]).json()["concepts"]

    partial = {
        "panels": [
            raw_panel(concepts[0]["title"], quote=Q_LIGHT, page=1),
            raw_panel(concepts[1]["title"], quote=Q_SITE, page=1),
        ]
    }
    fake = use_llm(FakeClient([partial, "not json at all"]))
    response = next_panels(client, comic["id"])

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["done"] is True
    assert len(fake.calls) == 2

    auto = body["panels"][2]
    assert auto["concept_id"] == concepts[2]["id"]
    assert auto["kind"] == "scene"
    assert auto["caption"] == concepts[2]["title"]
    assert auto["narration"] == concepts[2]["simple_meaning"]
    assert auto["what_it_really_means"] == concepts[2]["literal_meaning"]
    assert auto["quote"] == concepts[2]["quote"]
    assert auto["page_number"] == concepts[2]["page_number"]
    assert auto["dialogue"] == []
    assert auto["citation_status"] == "flagged"
    assert auto["citation_note"] == panels_service.AUTO_FILLED_NOTE
    # Its background still differs from the panel before it.
    assert auto["assets"]["background"]["id"] != body["panels"][1]["assets"]["background"]["id"]


# --------------------------------------------------------------------------
# Quote checks on panels
# --------------------------------------------------------------------------


def test_panel_quote_on_another_page_is_corrected(client, use_llm):
    _, comic = make_comic(client)
    use_llm(FakeClient([GOOD_CONCEPTS]))
    generate(client, comic["id"])

    titles = [c["title"] for c in GOOD_CONCEPTS["concepts"]]
    script = {
        "panels": [
            raw_panel(titles[0], page=1, quote=Q_CALVIN),  # really on page 2
            raw_panel(titles[1], page=1, quote=Q_SITE),
            raw_panel(titles[2], page=2, quote=Q_CALVIN),
        ]
    }
    use_llm(FakeClient([script]))
    panels = next_panels(client, comic["id"]).json()["panels"]

    fixed = panels[0]
    assert fixed["page_number"] == 2
    assert fixed["citation_status"] == "corrected_page"
    assert fixed["citation_note"] == "Quote found on page 2, not page 1; page corrected."
    assert panels[1]["citation_status"] == "verified"


def test_panel_with_unconfirmed_quote_gets_one_retry(client, use_llm):
    _, comic = make_comic(client)
    use_llm(FakeClient([GOOD_CONCEPTS]))
    generate(client, comic["id"])

    titles = [c["title"] for c in GOOD_CONCEPTS["concepts"]]
    script = {
        "panels": [
            raw_panel(titles[0], page=1, quote=Q_LIGHT),
            raw_panel(titles[1], page=1, quote=BAD_QUOTE),
            raw_panel(titles[2], page=2, quote=Q_CALVIN),
        ]
    }
    fix = {"fixes": [{"index": 0, "page_number": 1, "quote": Q_SITE}]}
    fake = use_llm(FakeClient([script, fix]))
    panels = next_panels(client, comic["id"]).json()["panels"]

    assert len(fake.calls) == 2
    assert 'Panel "The light reactions"' in fake.calls[1].user
    assert panels[1]["quote"] == Q_SITE
    assert panels[1]["citation_status"] == "verified"
    assert panels[1]["citation_note"] is None
    assert [p["citation_status"] for p in panels] == ["verified", "verified", "verified"]


@pytest.mark.parametrize(
    "retry_reply",
    [
        {"fixes": []},
        {"fixes": [{"index": 0, "page_number": 1, "quote": BAD_QUOTE}]},
        "not json",
        QuotaExhaustedError(30),
    ],
)
def test_panel_with_unconfirmed_quote_is_flagged_but_kept(client, use_llm, retry_reply):
    _, comic = make_comic(client)
    use_llm(FakeClient([GOOD_CONCEPTS]))
    generate(client, comic["id"])

    titles = [c["title"] for c in GOOD_CONCEPTS["concepts"]]
    script = {
        "panels": [
            raw_panel(titles[0], page=1, quote=Q_LIGHT),
            raw_panel(titles[1], page=1, quote=BAD_QUOTE),
            raw_panel(titles[2], page=2, quote=Q_CALVIN),
        ]
    }
    fake = use_llm(FakeClient([script, retry_reply]))
    response = next_panels(client, comic["id"])

    assert response.status_code == 200, response.text
    assert len(fake.calls) == 2
    panels = response.json()["panels"]
    assert panels[1]["citation_status"] == "flagged"
    assert panels[1]["citation_note"] == "Quote not confirmed on page 1."
    assert panels[1]["quote"] == BAD_QUOTE
    assert panels[1]["caption"] == f"Narration for {titles[1]}"
    assert panels[0]["citation_status"] == "verified"
    assert panels[2]["citation_status"] == "verified"


# --------------------------------------------------------------------------
# Concept edits reopening the queue
# --------------------------------------------------------------------------


def test_deleting_a_concept_removes_its_panel_and_adding_one_queues_a_panel(client, use_llm):
    _, comic = make_comic(client)
    use_llm(FakeClient([GOOD_CONCEPTS]))
    concepts = generate(client, comic["id"]).json()["concepts"]
    use_llm(FakeClient([panels_for(GOOD_CONCEPTS)]))
    next_panels(client, comic["id"])

    removed = client.delete(f"/api/concepts/{concepts[1]['id']}")
    assert removed.status_code == 204
    workspace = client.get(f"/api/comics/{comic['id']}").json()
    assert workspace["progress"] == {"generated": 2, "total": 2}
    assert [p["concept_id"] for p in workspace["panels"]] == [
        concepts[0]["id"],
        concepts[2]["id"],
    ]

    previous_panel = workspace["panels"][-1]
    added = client.post(
        f"/api/comics/{comic['id']}/concepts",
        json={
            "level": "little",
            "title": "My own note",
            "simple_meaning": "I want to remember glucose.",
            "literal_meaning": "The two stages make glucose for the plant.",
            "page_number": 2,
            "quote": Q_GLUCOSE,
            "importance": "detail",
        },
    )
    assert added.status_code == 201, added.text
    new_concept = added.json()

    script = {
        "panels": [
            raw_panel(
                new_concept["title"],
                page=2,
                quote=Q_GLUCOSE,
                background=previous_panel["assets"]["background"]["id"],
                layout=previous_panel["assets"]["layout"]["id"],
            )
        ]
    }
    fake = use_llm(FakeClient([script]))
    body = next_panels(client, comic["id"]).json()

    assert len(fake.calls) == 1
    assert [p["concept_id"] for p in body["panels"]] == [new_concept["id"]]
    assert body["progress"] == {"generated": 3, "total": 3}
    assert body["done"] is True
    panel = body["panels"][0]
    assert panel["position"] == new_concept["position"]
    # No repeat against the panel before the gap in positions.
    assert panel["assets"]["background"]["id"] != previous_panel["assets"]["background"]["id"]
    assert panel["assets"]["layout"]["id"] != previous_panel["assets"]["layout"]["id"]


# --------------------------------------------------------------------------
# Levels
# --------------------------------------------------------------------------


def test_levels_have_their_own_panels(client, use_llm):
    _, comic = make_comic(client)
    use_llm(FakeClient([GOOD_CONCEPTS, GOOD_REVISING]))
    generate(client, comic["id"], "little")
    generate(client, comic["id"], "revising")

    little_script = panels_for(GOOD_CONCEPTS)
    revising_script = panels_for(GOOD_REVISING)
    fake = use_llm(FakeClient([little_script, revising_script]))
    little = next_panels(client, comic["id"], {"level": "little"}).json()
    revising = next_panels(client, comic["id"], {"level": "revising"}).json()

    assert len(fake.calls) == 2
    assert "I'm revising" in fake.calls[1].system
    assert all(p["level"] == "little" for p in little["panels"])
    assert all(p["level"] == "revising" for p in revising["panels"])
    assert {p["id"] for p in little["panels"]}.isdisjoint({p["id"] for p in revising["panels"]})

    revising_list = client.get(
        f"/api/comics/{comic['id']}/panels", params={"level": "revising"}
    ).json()
    assert [p["id"] for p in revising_list["panels"]] == [p["id"] for p in revising["panels"]]
    assert revising_list["progress"] == {"generated": 3, "total": 3}
    assert client.get(f"/api/comics/{comic['id']}/panels").json()["progress"] == {
        "generated": 3,
        "total": 3,
    }


# --------------------------------------------------------------------------
# Graceful failures and the busy lock
# --------------------------------------------------------------------------


def test_panels_next_with_no_concepts_is_done_without_calling_the_model(client, use_llm):
    _, comic = make_comic(client)
    fake = use_llm(FakeClient())
    response = next_panels(client, comic["id"], {"level": "revising"})

    assert response.status_code == 200
    assert response.json() == {
        "comic_id": comic["id"],
        "level": "revising",
        "panels": [],
        "progress": {"generated": 0, "total": 0},
        "done": True,
    }
    assert fake.calls == []


def test_panels_next_quota_error_returns_429_and_stores_nothing(client, use_llm):
    _, comic = make_comic(client)
    use_llm(FakeClient([GOOD_CONCEPTS]))
    generate(client, comic["id"])

    fake = use_llm(FakeClient([QuotaExhaustedError(30)]))
    response = next_panels(client, comic["id"])

    assert response.status_code == 429
    assert response.headers["retry-after"] == "30"
    assert response.json()["error"]["code"] == "quota_exhausted"
    assert fake.calls[0].schema == prompts.PANELS_JSON_SCHEMA
    assert query("SELECT * FROM panels WHERE comic_id = ?", (comic["id"],)) == []
    assert query("SELECT * FROM llm_cache WHERE mode = 'panels'") == []


def test_panels_next_bad_output_is_retried_once_then_502(client, use_llm):
    _, comic = make_comic(client)
    use_llm(FakeClient([GOOD_CONCEPTS]))
    generate(client, comic["id"])

    fake = use_llm(FakeClient(["not json", {"panels": []}]))
    response = next_panels(client, comic["id"])

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "bad_model_output"
    assert len(fake.calls) == 2
    assert fake.calls[1].user.startswith(prompts.PANELS_RETRY_NOTE)
    assert query("SELECT * FROM panels WHERE comic_id = ?", (comic["id"],)) == []
    assert query("SELECT * FROM llm_cache WHERE mode = 'panels'") == []


def test_panels_next_model_unavailable_returns_503(client, use_llm):
    _, comic = make_comic(client)
    use_llm(FakeClient([GOOD_CONCEPTS]))
    generate(client, comic["id"])
    use_llm(FakeClient([ModelUnavailableError()]))

    response = next_panels(client, comic["id"])
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "model_unavailable"


@pytest.mark.parametrize(
    "body",
    [
        {"level": "professor"},
        {"level": "little", "count": 0},
        {"level": "little", "count": 13},
        {"level": "little", "extra": True},
    ],
)
def test_panels_next_validates_its_body(client, use_llm, body):
    _, comic = make_comic(client)
    use_llm(FakeClient())
    response = client.post(f"/api/comics/{comic['id']}/panels/next", json=body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_panels_routes_404_for_unknown_comic(client, use_llm):
    use_llm(FakeClient())
    assert next_panels(client, "missing-comic").status_code == 404
    listed = client.get("/api/comics/missing-comic/panels")
    assert listed.status_code == 404
    assert listed.json()["error"]["code"] == "not_found"
    bad_level = client.get(f"/api/comics/missing-comic/panels", params={"level": "expert"})
    assert bad_level.status_code == 422


def test_panels_next_returns_409_busy_while_a_chunk_is_running(client, use_llm):
    _, comic = make_comic(client)
    use_llm(FakeClient([GOOD_CONCEPTS]))
    generate(client, comic["id"])

    started = threading.Event()
    release = threading.Event()

    def slow_model(**_kwargs):
        started.set()
        assert release.wait(10)
        return panels_for(GOOD_CONCEPTS)

    slow = FakeClient([slow_model])
    outcome: dict[str, object] = {}

    def run_first():
        conn = connect()
        try:
            outcome["first"] = panels_service.generate_next_panels(
                conn, comic["id"], "little", slow
            )
        except BaseException as exc:  # noqa: BLE001 - surfaced through the assertion below
            outcome["error"] = exc
        finally:
            conn.close()

    worker = threading.Thread(target=run_first)
    worker.start()
    try:
        assert started.wait(10)
        conn = connect()
        try:
            with pytest.raises(ApiError) as caught:
                panels_service.generate_next_panels(
                    conn, comic["id"], "little", FakeClient()
                )
        finally:
            conn.close()
        assert caught.value.status_code == 409
        assert caught.value.code == "busy"
    finally:
        release.set()
        worker.join(10)

    assert "error" not in outcome, outcome.get("error")
    first = outcome["first"]
    assert len(first["panels"]) == 3
    assert first["done"] is True
    assert len(query("SELECT * FROM panels WHERE comic_id = ?", (comic["id"],))) == 3

    # Once the lock is released the queue is simply done.
    conn = connect()
    try:
        after = panels_service.generate_next_panels(
            conn, comic["id"], "little", FakeClient()
        )
    finally:
        conn.close()
    assert after["panels"] == [] and after["done"] is True


# --------------------------------------------------------------------------
# Offline (fake) mode end to end
# --------------------------------------------------------------------------


def test_fake_heuristic_draws_valid_panels_end_to_end(client, use_llm):
    _, comic = make_comic(client)
    fake = use_llm(FakeClient())

    concepts = generate(client, comic["id"]).json()["concepts"]
    assert 3 <= len(concepts) <= 5

    first = next_panels(client, comic["id"]).json()
    second = next_panels(client, comic["id"]).json()
    panels = first["panels"] + second["panels"]

    assert len(panels) == len(concepts)
    assert second["done"] is True
    assert len(fake.calls) == 3  # concepts + two panel chunks

    page_text = {1: " ".join(PAGE_ONE.split()), 2: " ".join(PAGE_TWO.split())}
    kinds = {panel["kind"] for panel in panels}
    assert "scene" in kinds and "diagram" in kinds
    for panel in panels:
        assert panel["citation_status"] == "verified"
        assert panel["quote"] in page_text[panel["page_number"]]
        assert panel["what_it_really_means"]
        assert panel["assets"]["layout"]["slots"]
        if panel["kind"] == "diagram":
            assert panel["assets"]["layout"]["id"] == "diagram_full"
            assert len(panel["diagram"]["nodes"]) >= 2
            assert panel["diagram"]["edges"]
        else:
            assert panel["assets"]["layout"]["kind"] == "scene"
            assert 1 <= len(panel["dialogue"]) <= 2

    for previous, current in zip(panels, panels[1:]):
        assert current["assets"]["background"]["id"] != previous["assets"]["background"]["id"]
