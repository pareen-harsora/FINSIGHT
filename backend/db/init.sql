CREATE TABLE IF NOT EXISTS documents (
    id              SERIAL PRIMARY KEY,
    filename        TEXT NOT NULL,
    file_hash       TEXT UNIQUE,
    chunk_count     INTEGER DEFAULT 0,
    file_size_bytes BIGINT DEFAULT 0,
    file_path       TEXT,
    status          TEXT DEFAULT 'uploaded',
    error_message   TEXT,
    uploaded_at     TIMESTAMP DEFAULT NOW(),
    indexed_at      TIMESTAMP
);

CREATE TABLE IF NOT EXISTS watchlist (
    id          SERIAL PRIMARY KEY,
    item_name   TEXT NOT NULL,
    item_type   TEXT DEFAULT 'fund',
    notes       TEXT,
    added_at    TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS query_history (
    id               SERIAL PRIMARY KEY,
    query            TEXT NOT NULL,
    response         TEXT,
    tools_used       JSONB DEFAULT '[]',
    sources_cited    JSONB DEFAULT '[]',
    confidence_score FLOAT DEFAULT 0.0,
    latency_ms       INTEGER DEFAULT 0,
    retry_count      INTEGER DEFAULT 0,
    status           TEXT DEFAULT 'success',
    created_at       TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS agent_states (
    session_id  TEXT PRIMARY KEY,
    state       JSONB NOT NULL,
    updated_at  TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS metrics_summary (
    id                  SERIAL PRIMARY KEY,
    date                DATE DEFAULT CURRENT_DATE,
    total_queries       INTEGER DEFAULT 0,
    successful_queries  INTEGER DEFAULT 0,
    failed_queries      INTEGER DEFAULT 0,
    avg_latency_ms      FLOAT DEFAULT 0.0,
    avg_confidence      FLOAT DEFAULT 0.0,
    documents_indexed   INTEGER DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_query_history_created
    ON query_history(created_at DESC);

CREATE INDEX IF NOT EXISTS idx_documents_status
    ON documents(status);

CREATE INDEX IF NOT EXISTS idx_agent_states_updated
    ON agent_states(updated_at DESC);