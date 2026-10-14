-- CRISP Version 1.0 — Database Schema
-- Realises the frozen v1.2 Integrated Design Update schema.
--
-- Embedding-first mapping (v1.3): the design's conceptual `facial_reference_data`
-- field ("image path + face encoding") is implemented physically as two columns —
--   reference_image_path : the stored image (enrollment / side-by-side display only)
--   face_embedding       : the 512-dim buffalo_l embedding, JSON-encoded float array
-- Recognition, verification and search operate on `face_embedding`; images are used
-- only at enrollment and for visual verification.

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------------
-- users
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    user_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT    NOT NULL,
    role          TEXT    NOT NULL CHECK (role IN ('Admin', 'Authority', 'Staff')),
    username      TEXT    NOT NULL UNIQUE,
    password_hash TEXT    NOT NULL,
    is_active     INTEGER NOT NULL DEFAULT 1,
    created_at    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- ---------------------------------------------------------------------------
-- monitoring_sessions  [v1.2]
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS monitoring_sessions (
    session_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    session_name   TEXT    NOT NULL,
    location_venue TEXT,
    session_type   TEXT,
    status         TEXT    NOT NULL DEFAULT 'Active' CHECK (status IN ('Active', 'Ended')),
    started_by     INTEGER NOT NULL REFERENCES users(user_id),
    started_at     TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ended_at       TIMESTAMP
);

-- ---------------------------------------------------------------------------
-- watchlist_records
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS watchlist_records (
    record_id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name                 TEXT    NOT NULL,
    basic_information    TEXT,
    reference_image_path TEXT,            -- part of facial_reference_data
    face_embedding       TEXT,            -- part of facial_reference_data (JSON 512-dim)
    registered_by        INTEGER REFERENCES users(user_id),
    created_at           TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- ---------------------------------------------------------------------------
-- missing_person_records
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS missing_person_records (
    search_id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name                 TEXT,
    reference_image_path TEXT,            -- uploaded reference image
    face_embedding       TEXT,            -- encoding derived from reference image (JSON 512-dim)
    search_status        TEXT    NOT NULL DEFAULT 'Active'
                                 CHECK (search_status IN ('Active', 'Resolved', 'Cancelled')),
    session_id           INTEGER REFERENCES monitoring_sessions(session_id),
    created_by           INTEGER REFERENCES users(user_id),
    created_at           TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    resolved_at          TIMESTAMP
);

-- ---------------------------------------------------------------------------
-- observation_watchlist_records
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS observation_watchlist_records (
    observation_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    label                TEXT,
    snapshot_image       TEXT,            -- face captured from live feed
    face_embedding       TEXT,            -- encoding from captured frame (JSON 512-dim)
    observation_reason   TEXT    NOT NULL,-- entered by operator (human observation)
    status               TEXT    NOT NULL DEFAULT 'Active'
                                 CHECK (status IN ('Active', 'Resolved', 'Cancelled')),
    session_id           INTEGER REFERENCES monitoring_sessions(session_id),
    created_by           INTEGER REFERENCES users(user_id),
    created_at           TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    resolved_at          TIMESTAMP
);

-- ---------------------------------------------------------------------------
-- snapshots  [v1.1]
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS snapshots (
    snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
    image_path  TEXT    NOT NULL,
    match_type  TEXT,
    captured_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- ---------------------------------------------------------------------------
-- alerts  [v1.1 expanded, v1.2 session stamp]
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS alerts (
    alert_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    match_type       TEXT    NOT NULL CHECK (match_type IN ('Watchlist', 'Missing Person', 'Observation Watchlist')),
    source_record_id INTEGER NOT NULL,        -- polymorphic by match_type
    confidence_score REAL    NOT NULL,        -- cosine similarity from the engine
    reference_image  TEXT,                    -- reference image path for side-by-side
    snapshot_id      INTEGER REFERENCES snapshots(snapshot_id),
    review_status    TEXT    NOT NULL DEFAULT 'Pending Review'
                             CHECK (review_status IN ('Pending Review', 'Confirmed', 'Dismissed')),
    reviewed_by      INTEGER REFERENCES users(user_id),
    reviewed_at      TIMESTAMP,
    acknowledged     INTEGER NOT NULL DEFAULT 0,
    acknowledged_at  TIMESTAMP,
    archived         INTEGER NOT NULL DEFAULT 0,
    session_id       INTEGER REFERENCES monitoring_sessions(session_id),
    created_at       TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- ---------------------------------------------------------------------------
-- session_handled_matches  [v1.2] — the suppression list (Watchlist only)
-- Uniqueness guarantees one Handled entry per individual per session.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS session_handled_matches (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id          INTEGER NOT NULL REFERENCES monitoring_sessions(session_id),
    watchlist_record_id INTEGER NOT NULL REFERENCES watchlist_records(record_id),
    alert_id            INTEGER REFERENCES alerts(alert_id),
    marked_handled_by   INTEGER REFERENCES users(user_id),
    handled_at          TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (session_id, watchlist_record_id)
);

-- ---------------------------------------------------------------------------
-- logs
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS logs (
    log_id           INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp        TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    user_id          INTEGER REFERENCES users(user_id),
    event_type       TEXT    NOT NULL, -- login / logout / search / match / alert / observation / session / handled / user_mgmt
    event_details    TEXT,             -- includes confidence score where relevant
    session_id       INTEGER REFERENCES monitoring_sessions(session_id),
    related_alert_id INTEGER REFERENCES alerts(alert_id)
);

-- ---------------------------------------------------------------------------
-- feed_status_log  (optional history; feed health is primarily a live indicator)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS feed_status_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    status     TEXT NOT NULL,
    session_id INTEGER REFERENCES monitoring_sessions(session_id),
    changed_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- ---------------------------------------------------------------------------
-- Indexes for common log / alert / session queries
-- ---------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_alerts_session   ON alerts(session_id);
CREATE INDEX IF NOT EXISTS idx_alerts_status    ON alerts(review_status, acknowledged, archived);
CREATE INDEX IF NOT EXISTS idx_logs_session     ON logs(session_id);
CREATE INDEX IF NOT EXISTS idx_logs_type        ON logs(event_type);
CREATE INDEX IF NOT EXISTS idx_handled_lookup   ON session_handled_matches(session_id, watchlist_record_id);
CREATE INDEX IF NOT EXISTS idx_missing_status   ON missing_person_records(search_status);
CREATE INDEX IF NOT EXISTS idx_observation_status ON observation_watchlist_records(status);
