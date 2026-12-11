-- A restore must retain this identity; an independently initialized book must not.
CREATE TABLE dataset (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    dataset_id TEXT NOT NULL CHECK (length(dataset_id) = 32 AND dataset_id NOT GLOB '*[^0-9a-f]*'),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
) STRICT;

INSERT INTO dataset (singleton, dataset_id) VALUES (1, lower(hex(randomblob(16))));

CREATE TRIGGER dataset_no_insert BEFORE INSERT ON dataset BEGIN
    SELECT RAISE(ABORT, 'dataset identity is immutable');
END;

CREATE TRIGGER dataset_no_update BEFORE UPDATE ON dataset BEGIN
    SELECT RAISE(ABORT, 'dataset identity is immutable');
END;

CREATE TRIGGER dataset_no_delete BEFORE DELETE ON dataset BEGIN
    SELECT RAISE(ABORT, 'dataset identity is immutable');
END;
