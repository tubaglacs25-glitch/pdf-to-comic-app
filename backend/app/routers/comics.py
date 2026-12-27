import sqlite3

from fastapi import APIRouter, Depends, Response
from fastapi import status as http_status

from ..db import get_db
from ..schemas import (
    ComicCreateRequest,
    ComicInfo,
    ConceptCreateRequest,
    ConceptOut,
    ConceptUpdateRequest,
    ConceptsGenerateResponse,
    GenerateConceptsRequest,
    Level,
    PanelNextRequest,
    PanelsListOut,
    PanelsNextResponse,
    SummaryOut,
    SummaryRequest,
    WorkspaceOut,
)
from ..services import concepts, panels, summaries, workspace
from ..services.llm import LLMClient, get_llm_client

router = APIRouter(tags=["comics"])


@router.post("/comics", response_model=ComicInfo, status_code=201)
def create_comic(
    payload: ComicCreateRequest, db: sqlite3.Connection = Depends(get_db)
) -> ComicInfo:
    return ComicInfo(**concepts.create_comic(db, payload.document_id))


@router.get("/comics/{comic_id}", response_model=WorkspaceOut)
def get_comic(
    comic_id: str,
    level: Level = "little",
    db: sqlite3.Connection = Depends(get_db),
) -> WorkspaceOut:
    return WorkspaceOut(**workspace.get_workspace(db, comic_id, level))


@router.post(
    "/comics/{comic_id}/concepts/generate",
    response_model=ConceptsGenerateResponse,
    tags=["concepts"],
)
def generate_concepts(
    comic_id: str,
    payload: GenerateConceptsRequest,
    db: sqlite3.Connection = Depends(get_db),
    llm: LLMClient = Depends(get_llm_client),
) -> ConceptsGenerateResponse:
    return ConceptsGenerateResponse(
        **concepts.generate_concepts(db, comic_id, payload.level, llm)
    )


@router.post(
    "/comics/{comic_id}/concepts",
    response_model=ConceptOut,
    status_code=201,
    tags=["concepts"],
)
def add_concept(
    comic_id: str,
    payload: ConceptCreateRequest,
    db: sqlite3.Connection = Depends(get_db),
) -> ConceptOut:
    return ConceptOut(**concepts.add_concept(db, comic_id, payload))


@router.patch("/concepts/{concept_id}", response_model=ConceptOut, tags=["concepts"])
def update_concept(
    concept_id: str,
    payload: ConceptUpdateRequest,
    db: sqlite3.Connection = Depends(get_db),
) -> ConceptOut:
    return ConceptOut(**concepts.update_concept(db, concept_id, payload))


@router.delete(
    "/concepts/{concept_id}",
    status_code=http_status.HTTP_204_NO_CONTENT,
    response_class=Response,
    tags=["concepts"],
)
def delete_concept(
    concept_id: str, db: sqlite3.Connection = Depends(get_db)
) -> Response:
    concepts.delete_concept(db, concept_id)
    return Response(status_code=http_status.HTTP_204_NO_CONTENT)


@router.post(
    "/comics/{comic_id}/panels/next",
    response_model=PanelsNextResponse,
    tags=["panels"],
)
def generate_next_panels(
    comic_id: str,
    payload: PanelNextRequest,
    db: sqlite3.Connection = Depends(get_db),
    llm: LLMClient = Depends(get_llm_client),
) -> PanelsNextResponse:
    return PanelsNextResponse(
        **panels.generate_next_panels(db, comic_id, payload.level, llm, payload.count)
    )


@router.get(
    "/comics/{comic_id}/panels",
    response_model=PanelsListOut,
    tags=["panels"],
)
def get_panels(
    comic_id: str,
    level: Level = "little",
    db: sqlite3.Connection = Depends(get_db),
) -> PanelsListOut:
    return PanelsListOut(**panels.get_panels(db, comic_id, level))


@router.post(
    "/comics/{comic_id}/summary",
    response_model=SummaryOut,
    tags=["summary"],
)
def create_summary(
    comic_id: str,
    payload: SummaryRequest,
    db: sqlite3.Connection = Depends(get_db),
    llm: LLMClient = Depends(get_llm_client),
) -> SummaryOut:
    return SummaryOut(**summaries.generate_summary(db, comic_id, payload.level, llm))
