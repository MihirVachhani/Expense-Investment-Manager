-- One book currency. Source slots 1..3 are banks; slot 4 is the common wallet.
CREATE TABLE ledger_accounts (
    code TEXT PRIMARY KEY,
    role TEXT NOT NULL CHECK(role IN ('cash','personal_income','personal_expense','equity','clearing'))
) STRICT;
INSERT INTO ledger_accounts VALUES ('income','personal_income'), ('expense','personal_expense'),
    ('opening_equity','equity'), ('adjustment_equity','equity'),
    ('transfer_transit','clearing'), ('investment_funding','clearing');

CREATE TABLE cash_accounts (
    id INTEGER PRIMARY KEY CHECK(id BETWEEN 1 AND 4),
    name TEXT NOT NULL, bank_name TEXT NOT NULL, nickname TEXT NOT NULL UNIQUE COLLATE NOCASE,
    active INTEGER NOT NULL CHECK(active IN (0,1)), opening_date TEXT NOT NULL,
    ledger_code TEXT NOT NULL UNIQUE REFERENCES ledger_accounts(code),
    CHECK((id=4 AND bank_name='' AND active=1) OR (id<=3 AND length(bank_name)>0))
) STRICT;
CREATE TRIGGER cash_identity BEFORE UPDATE OF id,opening_date,ledger_code ON cash_accounts BEGIN
    SELECT RAISE(ABORT,'account identity and opening date are immutable');
END;
CREATE TRIGGER cash_no_delete BEFORE DELETE ON cash_accounts BEGIN
    SELECT RAISE(ABORT,'archive accounts instead');
END;
CREATE TABLE categories (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1))
) STRICT;
INSERT INTO categories(name) VALUES ('Food'),('Transport'),('Bills'),('Shopping'),('Medical'),
    ('Education'),('Entertainment'),('Investment'),('Personal'),('Other');
CREATE TABLE subcategories (
    id INTEGER PRIMARY KEY, category_id INTEGER NOT NULL REFERENCES categories(id),
    name TEXT NOT NULL COLLATE NOCASE, active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
    UNIQUE(category_id,name), UNIQUE(category_id,id)
) STRICT;
CREATE TABLE source_occurrences (
    id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL REFERENCES cash_accounts(id),
    reference TEXT NOT NULL COLLATE NOCASE, UNIQUE(source_id,reference)
) STRICT;

-- Event id is the tie-breaker within an effective date. The header carries the
-- Daily Spend projection; signed journal lines alone determine balances/reports.
CREATE TABLE events (
    id INTEGER PRIMARY KEY, effective_date TEXT NOT NULL, recorded_at TEXT NOT NULL,
    actor_id INTEGER NOT NULL REFERENCES users(id),
    kind TEXT NOT NULL CHECK(kind IN ('opening','income','expense','transfer','confirmation','investment','adjustment','refund','reversal')),
    currency TEXT NOT NULL, scale INTEGER NOT NULL CHECK(scale BETWEEN 0 AND 9),
    source_id INTEGER NOT NULL REFERENCES cash_accounts(id), destination_id INTEGER REFERENCES cash_accounts(id),
    report_source_id INTEGER NOT NULL REFERENCES cash_accounts(id),
    amount_minor INTEGER NOT NULL, fee_minor INTEGER NOT NULL DEFAULT 0 CHECK(fee_minor>=0),
    category_id INTEGER REFERENCES categories(id), subcategory_id INTEGER,
    category_label TEXT NOT NULL DEFAULT '', subcategory_label TEXT NOT NULL DEFAULT '',
    mode TEXT CHECK(mode IN ('Cash','UPI','Debit Card')), description TEXT NOT NULL,
    occurrence_id INTEGER REFERENCES source_occurrences(id), linked_id INTEGER REFERENCES events(id),
    delayed INTEGER NOT NULL DEFAULT 0 CHECK(delayed IN (0,1)),
    sealed INTEGER NOT NULL DEFAULT 0 CHECK(sealed IN (0,1)),
    FOREIGN KEY(category_id,subcategory_id) REFERENCES subcategories(category_id,id),
    CHECK(subcategory_id IS NULL OR category_id IS NOT NULL), CHECK(source_id IS NOT destination_id)
) STRICT;
CREATE UNIQUE INDEX one_opening ON events(source_id) WHERE kind='opening';
CREATE UNIQUE INDEX one_reversal ON events(linked_id) WHERE kind='reversal';
CREATE INDEX events_date ON events(effective_date,id);
CREATE INDEX events_link ON events(linked_id,kind);
CREATE INDEX events_occurrence ON events(occurrence_id);
CREATE TABLE journal_lines (
    event_id INTEGER NOT NULL REFERENCES events(id), code TEXT NOT NULL REFERENCES ledger_accounts(code),
    minor INTEGER NOT NULL CHECK(minor != 0 AND minor >= -9223372036854775807),
    PRIMARY KEY(event_id,code)
) STRICT;
CREATE INDEX journal_by_account ON journal_lines(code,event_id);
CREATE TABLE command_receipts (
    command_key TEXT PRIMARY KEY, payload_hash TEXT NOT NULL CHECK(length(payload_hash)=64), event_id INTEGER NOT NULL UNIQUE REFERENCES events(id)
) STRICT;
CREATE TRIGGER no_presealed_event BEFORE INSERT ON events WHEN NEW.sealed<>0 BEGIN
    SELECT RAISE(ABORT,'seal an event only after writing its lines');
END;
CREATE TRIGGER no_event_replacement BEFORE INSERT ON events WHEN EXISTS(SELECT 1 FROM events e WHERE
    e.id=NEW.id OR (NEW.kind='opening' AND e.kind='opening' AND e.source_id=NEW.source_id) OR
    (NEW.kind='reversal' AND e.kind='reversal' AND e.linked_id=NEW.linked_id)) BEGIN
    SELECT RAISE(ABORT,'append a new event; do not replace history'); END;
CREATE TRIGGER seal_balanced_event BEFORE UPDATE OF sealed ON events WHEN NEW.sealed=1 BEGIN
    SELECT CASE WHEN (SELECT count(*) FROM journal_lines WHERE event_id=NEW.id)=0
        AND NOT (NEW.kind='opening' AND NEW.amount_minor=0) THEN RAISE(ABORT,'missing journal lines') END;
    SELECT CASE WHEN (SELECT sum(minor) FROM journal_lines WHERE event_id=NEW.id)<>0
        THEN RAISE(ABORT,'unbalanced journal') END;
END;
CREATE TRIGGER posted_event_update BEFORE UPDATE ON events WHEN OLD.sealed=1 BEGIN
    SELECT RAISE(ABORT,'posted events are immutable');
END;
CREATE TRIGGER posted_event_delete BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT,'preserve event history'); END;
CREATE TRIGGER posted_line_insert BEFORE INSERT ON journal_lines WHEN (SELECT sealed FROM events WHERE id=NEW.event_id)=1 BEGIN
    SELECT RAISE(ABORT,'posted journal is immutable'); END;
CREATE TRIGGER posted_line_update BEFORE UPDATE ON journal_lines BEGIN SELECT RAISE(ABORT,'journal lines are immutable'); END;
CREATE TRIGGER posted_line_delete BEFORE DELETE ON journal_lines BEGIN SELECT RAISE(ABORT,'journal lines are immutable'); END;
CREATE TRIGGER receipt_update BEFORE UPDATE ON command_receipts BEGIN SELECT RAISE(ABORT,'preserve command receipts'); END;
CREATE TRIGGER receipt_delete BEFORE DELETE ON command_receipts BEGIN SELECT RAISE(ABORT,'preserve command receipts'); END;
CREATE TRIGGER receipt_replace BEFORE INSERT ON command_receipts WHEN EXISTS(SELECT 1 FROM command_receipts
    WHERE command_key=NEW.command_key OR event_id=NEW.event_id) BEGIN SELECT RAISE(ABORT,'preserve command receipts'); END;
CREATE TRIGGER ledger_update BEFORE UPDATE ON ledger_accounts BEGIN SELECT RAISE(ABORT,'preserve ledger roles'); END;
CREATE TRIGGER ledger_delete BEFORE DELETE ON ledger_accounts BEGIN SELECT RAISE(ABORT,'preserve ledger roles'); END;
CREATE TRIGGER ledger_replace BEFORE INSERT ON ledger_accounts WHEN EXISTS(SELECT 1 FROM ledger_accounts WHERE code=NEW.code)
    BEGIN SELECT RAISE(ABORT,'preserve ledger roles'); END;
CREATE TRIGGER source_replace BEFORE INSERT ON cash_accounts WHEN EXISTS(SELECT 1 FROM cash_accounts
    WHERE id=NEW.id OR nickname=NEW.nickname OR ledger_code=NEW.ledger_code) BEGIN SELECT RAISE(ABORT,'preserve account identity'); END;
CREATE TRIGGER occurrence_update BEFORE UPDATE ON source_occurrences BEGIN SELECT RAISE(ABORT,'preserve statement references'); END;
CREATE TRIGGER occurrence_delete BEFORE DELETE ON source_occurrences BEGIN SELECT RAISE(ABORT,'preserve statement references'); END;
CREATE TRIGGER occurrence_replace BEFORE INSERT ON source_occurrences WHEN EXISTS(SELECT 1 FROM source_occurrences
    WHERE id=NEW.id OR (source_id=NEW.source_id AND reference=NEW.reference)) BEGIN SELECT RAISE(ABORT,'preserve statement references'); END;
CREATE TRIGGER posted_currency_lock BEFORE UPDATE OF currency,minor_scale ON book_settings
WHEN (NEW.currency<>OLD.currency OR NEW.minor_scale<>OLD.minor_scale) AND EXISTS(SELECT 1 FROM journal_lines)
BEGIN SELECT RAISE(ABORT,'book currency is locked by postings'); END;
CREATE TRIGGER posted_settings_delete BEFORE DELETE ON book_settings WHEN EXISTS(SELECT 1 FROM journal_lines)
BEGIN SELECT RAISE(ABORT,'preserve posted book settings'); END;
CREATE TRIGGER posted_settings_replace BEFORE INSERT ON book_settings WHEN EXISTS(SELECT 1 FROM journal_lines)
BEGIN SELECT RAISE(ABORT,'preserve posted book settings'); END;
