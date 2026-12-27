from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Level = Literal["eli2", "little", "revising"]
Importance = Literal["core", "supporting", "detail"]
ConceptSource = Literal["ai", "user"]
CitationStatus = Literal["verified", "corrected_page", "flagged", "unverified"]
PanelKind = Literal["scene", "diagram"]
SummaryCitationStatus = Literal["verified", "corrected_page", "unverified"]

TitleText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
SimpleText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
LiteralText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=280)]
QuoteText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=400)]


class HealthInfo(BaseModel):
    status: Literal["ok"] = "ok"
    llm_configured: bool
    llm_provider: str = "gemini"
    llm_model: str | None = None


class DocumentInfo(BaseModel):
    model_config = ConfigDict(extra="ignore")

    document_id: str
    filename: str
    pdf_hash: str
    page_count: int
    status: Literal["ok"]
    pages_without_text: int
    created_at: str


class ComicCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str = Field(min_length=1, max_length=64)


class ComicInfo(BaseModel):
    id: str
    document_id: str
    title: str
    page_count: int
    created_at: str


class ConceptOut(BaseModel):
    id: str
    comic_id: str
    level: Level
    position: int
    title: str
    simple_meaning: str
    literal_meaning: str
    page_number: int
    quote: str
    importance: Importance
    source: ConceptSource
    citation_status: CitationStatus
    citation_note: str | None = None
    created_at: str


class GenerateConceptsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    level: Level = "little"


class ConceptCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    level: Level = "little"
    title: TitleText
    simple_meaning: SimpleText
    literal_meaning: LiteralText
    page_number: int = Field(ge=1)
    quote: QuoteText
    importance: Importance = "supporting"


class ConceptUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: TitleText | None = None
    simple_meaning: SimpleText | None = None
    literal_meaning: LiteralText | None = None
    page_number: int | None = Field(default=None, ge=1)
    quote: QuoteText | None = None
    importance: Importance | None = None


class ConceptsGenerateResponse(BaseModel):
    comic_id: str
    level: Level
    title: str
    concepts: list[ConceptOut]
    cached: bool


class ProgressOut(BaseModel):
    generated: int
    total: int


class DialogueLine(BaseModel):
    speaker: str
    text: str


class PanelOut(BaseModel):
    id: str
    comic_id: str
    concept_id: str
    level: Level
    position: int
    kind: PanelKind
    caption: str
    dialogue: list[DialogueLine]
    narration: str
    what_it_really_means: str
    page_number: int
    quote: str
    citation_status: CitationStatus
    citation_note: str | None = None
    assets: dict[str, Any]
    diagram: dict[str, Any] | None = None
    created_at: str


class PanelNextRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    level: Level = "little"
    count: int | None = Field(default=None, ge=1, le=12)


class PanelsNextResponse(BaseModel):
    comic_id: str
    level: Level
    panels: list[PanelOut]
    progress: ProgressOut
    done: bool


class PanelsListOut(BaseModel):
    comic_id: str
    level: Level
    panels: list[PanelOut]
    progress: ProgressOut


class SummaryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    level: Level = "little"


class TakeawayOut(BaseModel):
    text: str
    page_number: int
    quote: str | None = None
    citation_status: SummaryCitationStatus
    citation_note: str | None = None


class SummaryPayload(BaseModel):
    takeaways: list[TakeawayOut]
    created_at: str


class SummaryOut(SummaryPayload):
    comic_id: str
    level: Level
    cached: bool


class ShareInfo(BaseModel):
    exists: bool
    url: str | None = None
    created_at: str | None = None


class ShareCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    level: Level = "little"


class ShareOut(BaseModel):
    token: str
    url: str
    level: Level
    created_at: str


class SharedPanelOut(BaseModel):
    position: int
    kind: PanelKind
    caption: str
    dialogue: list[DialogueLine]
    narration: str
    what_it_really_means: str
    page_number: int
    quote: str
    citation_status: CitationStatus
    citation_note: str | None = None
    assets: dict[str, Any]
    diagram: dict[str, Any] | None = None


class ShareViewOut(BaseModel):
    title: str
    level: Level
    page_count: int
    panels: list[SharedPanelOut]
    summary: SummaryPayload | None = None


class WorkspaceOut(BaseModel):
    comic: ComicInfo
    level: Level
    concepts: list[ConceptOut]
    panels: list[PanelOut] = Field(default_factory=list)
    progress: ProgressOut
    summary: SummaryPayload | None = None
    video: dict[str, Any] | None = None
    share: ShareInfo
    video_available: bool
