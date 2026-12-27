-- Comic Study schema. Applied on every startup; every statement is idempotent.

CREATE TABLE IF NOT EXISTS documents (
    id                 TEXT PRIMARY KEY,
    pdf_hash           TEXT NOT NULL,
    filename           TEXT NOT NULL,
    page_count         INTEGER NOT NULL,
    status             TEXT NOT NULL,
    pages_without_text INTEGER NOT NULL DEFAULT 0,
    created_at         TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_documents_pdf_hash ON documents (pdf_hash);

CREATE TABLE IF NOT EXISTS pages (
    document_id TEXT NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    page_number INTEGER NOT NULL,
    text        TEXT NOT NULL,
    PRIMARY KEY (document_id, page_number)
);

CREATE TABLE IF NOT EXISTS comics (
    id          TEXT PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    title       TEXT NOT NULL,
    page_count  INTEGER NOT NULL,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS concepts (
    id               TEXT PRIMARY KEY,
    comic_id         TEXT NOT NULL REFERENCES comics (id) ON DELETE CASCADE,
    level            TEXT NOT NULL,
    position         INTEGER NOT NULL,
    title            TEXT NOT NULL,
    simple_meaning   TEXT NOT NULL,
    literal_meaning  TEXT NOT NULL,
    page_number      INTEGER NOT NULL,
    quote            TEXT NOT NULL,
    importance       TEXT NOT NULL,
    source           TEXT NOT NULL DEFAULT 'ai',
    citation_status  TEXT NOT NULL DEFAULT 'unverified',
    citation_note    TEXT,
    created_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_concepts_comic_level ON concepts (comic_id, level, position);

CREATE TABLE IF NOT EXISTS panels (
    id                  TEXT PRIMARY KEY,
    comic_id            TEXT NOT NULL REFERENCES comics (id) ON DELETE CASCADE,
    concept_id          TEXT NOT NULL UNIQUE REFERENCES concepts (id) ON DELETE CASCADE,
    level               TEXT NOT NULL,
    position            INTEGER NOT NULL,
    kind                TEXT NOT NULL,
    caption             TEXT NOT NULL,
    dialogue_json       TEXT NOT NULL,
    narration           TEXT NOT NULL,
    whats_really_means  TEXT NOT NULL,
    page_number         INTEGER NOT NULL,
    quote               TEXT NOT NULL,
    citation_status     TEXT NOT NULL,
    citation_note       TEXT,
    assets_json         TEXT NOT NULL,
    diagram_json        TEXT,
    created_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_panels_comic_level ON panels (comic_id, level, position);

CREATE TABLE IF NOT EXISTS summaries (
    comic_id       TEXT NOT NULL REFERENCES comics (id) ON DELETE CASCADE,
    level          TEXT NOT NULL,
    takeaways_json TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    PRIMARY KEY (comic_id, level)
);

-- One active share link per comic; deleting the row kills the link.
CREATE TABLE IF NOT EXISTS shares (
    token      TEXT PRIMARY KEY,
    comic_id   TEXT NOT NULL UNIQUE REFERENCES comics (id) ON DELETE CASCADE,
    level      TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS videos (
    id         TEXT PRIMARY KEY,
    comic_id   TEXT NOT NULL REFERENCES comics (id) ON DELETE CASCADE,
    level      TEXT NOT NULL,
    status     TEXT NOT NULL,
    stage      TEXT,
    progress   REAL NOT NULL DEFAULT 0,
    file_path  TEXT,
    duration_s REAL,
    audio      INTEGER NOT NULL DEFAULT 1,
    error      TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS llm_cache (
    cache_key     TEXT PRIMARY KEY,
    mode          TEXT NOT NULL,
    level         TEXT NOT NULL,
    page_range    TEXT NOT NULL,
    response_json TEXT NOT NULL,
    model         TEXT NOT NULL,
    hits          INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL
);
