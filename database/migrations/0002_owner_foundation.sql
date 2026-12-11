CREATE TABLE users (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    credential_version INTEGER NOT NULL DEFAULT 1,
    created_at INTEGER NOT NULL
) STRICT;

CREATE TABLE setup_proof (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    verifier TEXT NOT NULL,
    expires_at INTEGER NOT NULL
) STRICT;

CREATE TABLE sessions (
    verifier TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    credential_version INTEGER NOT NULL,
    issued_at INTEGER NOT NULL,
    last_seen_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    revoked_at INTEGER
) STRICT;
CREATE INDEX sessions_owner_expiry ON sessions(user_id, expires_at);

CREATE TABLE login_window (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    started_at INTEGER NOT NULL,
    failures INTEGER NOT NULL CHECK (failures >= 0)
) STRICT;

CREATE TABLE book_settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    currency TEXT NOT NULL CHECK (currency IN ('INR','USD','EUR','GBP','JPY','KWD')),
    minor_scale INTEGER NOT NULL CHECK (minor_scale = CASE currency WHEN 'JPY' THEN 0 WHEN 'KWD' THEN 3 ELSE 2 END),
    date_format TEXT NOT NULL CHECK (date_format IN ('DD/MM/YYYY','MM/DD/YYYY','YYYY-MM-DD')),
    timezone TEXT NOT NULL,
    theme TEXT NOT NULL CHECK (theme IN ('light','dark'))
) STRICT;
INSERT INTO book_settings VALUES (1, 'INR', 2, 'DD/MM/YYYY', 'Asia/Kolkata', 'light');

CREATE TABLE audit_events (
    id INTEGER PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    action TEXT NOT NULL,
    recorded_at INTEGER NOT NULL
) STRICT;
