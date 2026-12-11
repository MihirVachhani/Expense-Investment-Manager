-- SQLite cannot widen a CHECK or relax NOT NULL in place. Rebuild the connected
-- journal tables inside the migration runner's transaction, preserving every ID.
CREATE TEMP TABLE keep_codes AS SELECT * FROM ledger_accounts;
CREATE TEMP TABLE keep_cash AS SELECT * FROM cash_accounts;
CREATE TEMP TABLE keep_refs AS SELECT * FROM source_occurrences;
CREATE TEMP TABLE keep_events AS SELECT * FROM events;
CREATE TEMP TABLE keep_lines AS SELECT * FROM journal_lines;
CREATE TEMP TABLE keep_receipts AS SELECT * FROM command_receipts;
DROP TRIGGER posted_currency_lock;
DROP TRIGGER posted_settings_delete;
DROP TRIGGER posted_settings_replace;
DROP TABLE command_receipts;
DROP TABLE journal_lines;
DROP TABLE events;
DROP TABLE source_occurrences;
DROP TABLE cash_accounts;
DROP TABLE ledger_accounts;

CREATE TABLE ledger_accounts(code TEXT PRIMARY KEY, role TEXT NOT NULL CHECK(role IN
 ('cash','personal_income','personal_expense','equity','clearing','broker_cash','broker_pending','position_cost','investment_income','investment_expense'))) STRICT;
CREATE TABLE cash_accounts(id INTEGER PRIMARY KEY CHECK(id BETWEEN 1 AND 4), name TEXT NOT NULL, bank_name TEXT NOT NULL,
 nickname TEXT NOT NULL UNIQUE COLLATE NOCASE, active INTEGER NOT NULL CHECK(active IN (0,1)), opening_date TEXT NOT NULL,
 ledger_code TEXT NOT NULL UNIQUE REFERENCES ledger_accounts(code), CHECK((id=4 AND bank_name='' AND active=1) OR (id<=3 AND length(bank_name)>0))) STRICT;
CREATE TABLE source_occurrences(id INTEGER PRIMARY KEY,source_id INTEGER NOT NULL REFERENCES cash_accounts(id),
 reference TEXT NOT NULL COLLATE NOCASE, UNIQUE(source_id,reference)) STRICT;
CREATE TABLE events(id INTEGER PRIMARY KEY, effective_date TEXT NOT NULL, recorded_at TEXT NOT NULL,actor_id INTEGER NOT NULL REFERENCES users(id),
 kind TEXT NOT NULL, currency TEXT NOT NULL,scale INTEGER NOT NULL CHECK(scale BETWEEN 0 AND 9),
 source_id INTEGER REFERENCES cash_accounts(id),destination_id INTEGER REFERENCES cash_accounts(id),report_source_id INTEGER REFERENCES cash_accounts(id),
 amount_minor INTEGER NOT NULL,fee_minor INTEGER NOT NULL DEFAULT 0 CHECK(fee_minor>=0),category_id INTEGER REFERENCES categories(id),subcategory_id INTEGER,
 category_label TEXT NOT NULL DEFAULT '',subcategory_label TEXT NOT NULL DEFAULT '',mode TEXT CHECK(mode IN ('Cash','UPI','Debit Card')),
 description TEXT NOT NULL,occurrence_id INTEGER REFERENCES source_occurrences(id),linked_id INTEGER REFERENCES events(id),
 delayed INTEGER NOT NULL DEFAULT 0 CHECK(delayed IN (0,1)),sealed INTEGER NOT NULL DEFAULT 0 CHECK(sealed IN (0,1)),
 domain TEXT NOT NULL DEFAULT 'personal', FOREIGN KEY(category_id,subcategory_id) REFERENCES subcategories(category_id,id),
 CHECK(subcategory_id IS NULL OR category_id IS NOT NULL),CHECK(destination_id IS NULL OR source_id IS NOT destination_id),
 CHECK((domain='personal' AND source_id IS NOT NULL AND report_source_id IS NOT NULL AND kind IN
 ('opening','income','expense','transfer','confirmation','investment','adjustment','refund','reversal')) OR
 (domain='broker' AND kind IN ('broker','reversal') AND destination_id IS NULL AND source_id IS report_source_id))) STRICT;
CREATE TABLE journal_lines(event_id INTEGER NOT NULL REFERENCES events(id),code TEXT NOT NULL REFERENCES ledger_accounts(code),
 minor INTEGER NOT NULL CHECK(minor<>0 AND minor>=-9223372036854775807),PRIMARY KEY(event_id,code)) STRICT;
CREATE TABLE command_receipts(command_key TEXT PRIMARY KEY,payload_hash TEXT NOT NULL CHECK(length(payload_hash)=64),
 event_id INTEGER NOT NULL UNIQUE REFERENCES events(id)) STRICT;
INSERT INTO ledger_accounts SELECT * FROM keep_codes;
INSERT INTO cash_accounts SELECT * FROM keep_cash;
INSERT INTO source_occurrences SELECT * FROM keep_refs;
INSERT INTO events SELECT k.*,'personal' FROM keep_events k ORDER BY id;
INSERT INTO journal_lines SELECT * FROM keep_lines;
INSERT INTO command_receipts SELECT * FROM keep_receipts;
DROP TABLE keep_receipts;
DROP TABLE keep_lines;
DROP TABLE keep_events;
DROP TABLE keep_refs;
DROP TABLE keep_cash;
DROP TABLE keep_codes;
CREATE UNIQUE INDEX one_opening ON events(source_id) WHERE kind='opening';
CREATE UNIQUE INDEX one_reversal ON events(linked_id) WHERE kind='reversal';
CREATE INDEX events_date ON events(effective_date,id);
CREATE INDEX events_link ON events(linked_id,kind);
CREATE INDEX events_occurrence ON events(occurrence_id);
CREATE INDEX journal_by_account ON journal_lines(code,event_id);
INSERT INTO ledger_accounts VALUES('realized_gain','investment_income'),('broker_fees','investment_expense');

CREATE TABLE brokers(id INTEGER PRIMARY KEY CHECK(id IN (1,2)),nickname TEXT NOT NULL UNIQUE COLLATE NOCASE,broker_name TEXT NOT NULL,
 bank_id INTEGER NOT NULL REFERENCES cash_accounts(id) CHECK(bank_id BETWEEN 1 AND 3),opening_date TEXT NOT NULL,
 free_code TEXT NOT NULL UNIQUE REFERENCES ledger_accounts(code),pending_code TEXT NOT NULL UNIQUE REFERENCES ledger_accounts(code)) STRICT;
CREATE TABLE instruments(id INTEGER PRIMARY KEY,name TEXT NOT NULL,symbol TEXT NOT NULL COLLATE NOCASE,exchange TEXT NOT NULL COLLATE NOCASE,
 kind TEXT NOT NULL CHECK(kind IN ('Stock','ETF')),quantity_scale INTEGER NOT NULL CHECK(quantity_scale BETWEEN 0 AND 9),
 price_scale INTEGER NOT NULL CHECK(price_scale BETWEEN 0 AND 9),UNIQUE(symbol,exchange)) STRICT;
CREATE TABLE positions(id INTEGER PRIMARY KEY,broker_id INTEGER NOT NULL REFERENCES brokers(id),instrument_id INTEGER NOT NULL REFERENCES instruments(id),
 cost_code TEXT NOT NULL UNIQUE REFERENCES ledger_accounts(code),UNIQUE(broker_id,instrument_id),UNIQUE(id,broker_id)) STRICT;
CREATE TABLE broker_actions(event_id INTEGER PRIMARY KEY REFERENCES events(id),broker_id INTEGER NOT NULL REFERENCES brokers(id),
 action TEXT NOT NULL CHECK(action IN ('opening_cash','opening_holding','deposit','withdrawal','ras','match','confirmation','adjustment','buy','sell','release','reverse')),
 bank_id INTEGER REFERENCES cash_accounts(id) CHECK(bank_id BETWEEN 1 AND 3),position_id INTEGER,
 units INTEGER NOT NULL DEFAULT 0 CHECK(units>=0), price INTEGER NOT NULL DEFAULT 0 CHECK(price>=0),
 gross INTEGER NOT NULL DEFAULT 0 CHECK(gross>=0), basis INTEGER NOT NULL DEFAULT 0 CHECK(basis>=0),
 net INTEGER NOT NULL DEFAULT 0, gain INTEGER NOT NULL DEFAULT 0, reference TEXT COLLATE NOCASE,
 FOREIGN KEY(position_id,broker_id) REFERENCES positions(id,broker_id)) STRICT;
CREATE UNIQUE INDEX broker_opening ON broker_actions(broker_id) WHERE action='opening_cash';
CREATE INDEX broker_history ON broker_actions(broker_id,event_id);
CREATE INDEX position_history ON broker_actions(position_id,event_id);
CREATE INDEX broker_reference ON broker_actions(broker_id,reference);
CREATE TABLE trade_charges(event_id INTEGER PRIMARY KEY REFERENCES broker_actions(event_id),
 brokerage INTEGER NOT NULL CHECK(brokerage>=0), stt INTEGER NOT NULL CHECK(stt>=0), gst INTEGER NOT NULL CHECK(gst>=0),
 stamp INTEGER NOT NULL CHECK(stamp>=0), other INTEGER NOT NULL CHECK(other>=0)) STRICT;
CREATE TABLE sale_sources(sale_id INTEGER NOT NULL REFERENCES broker_actions(event_id), acquisition_id INTEGER NOT NULL REFERENCES broker_actions(event_id),
 units INTEGER NOT NULL CHECK(units>0),net INTEGER NOT NULL,basis INTEGER NOT NULL CHECK(basis>=0),PRIMARY KEY(sale_id,acquisition_id)) STRICT;
CREATE INDEX attributed_source ON sale_sources(acquisition_id,sale_id);
CREATE TABLE settlement_items(release_id INTEGER NOT NULL REFERENCES broker_actions(event_id),sale_id INTEGER NOT NULL REFERENCES broker_actions(event_id),
 minor INTEGER NOT NULL CHECK(minor>0),PRIMARY KEY(release_id,sale_id)) STRICT;
CREATE INDEX pending_sale ON settlement_items(sale_id,release_id);

CREATE TRIGGER cash_identity BEFORE UPDATE OF id,opening_date,ledger_code ON cash_accounts BEGIN SELECT RAISE(ABORT,'immutable cash identity'); END;
CREATE TRIGGER cash_no_delete BEFORE DELETE ON cash_accounts BEGIN SELECT RAISE(ABORT,'archive accounts instead'); END;
CREATE TRIGGER source_replace BEFORE INSERT ON cash_accounts WHEN EXISTS(SELECT 1 FROM cash_accounts WHERE id=NEW.id OR nickname=NEW.nickname OR ledger_code=NEW.ledger_code) BEGIN SELECT RAISE(ABORT,'preserve account identity'); END;
CREATE TRIGGER ledger_update BEFORE UPDATE ON ledger_accounts BEGIN SELECT RAISE(ABORT,'preserve ledger roles'); END;
CREATE TRIGGER ledger_delete BEFORE DELETE ON ledger_accounts BEGIN SELECT RAISE(ABORT,'preserve ledger roles'); END;
CREATE TRIGGER ledger_replace BEFORE INSERT ON ledger_accounts WHEN EXISTS(SELECT 1 FROM ledger_accounts WHERE code=NEW.code) BEGIN SELECT RAISE(ABORT,'preserve ledger roles'); END;
CREATE TRIGGER occurrence_update BEFORE UPDATE ON source_occurrences BEGIN SELECT RAISE(ABORT,'preserve statement references'); END;
CREATE TRIGGER occurrence_delete BEFORE DELETE ON source_occurrences BEGIN SELECT RAISE(ABORT,'preserve statement references'); END;
CREATE TRIGGER occurrence_replace BEFORE INSERT ON source_occurrences WHEN EXISTS(SELECT 1 FROM source_occurrences WHERE id=NEW.id OR (source_id=NEW.source_id AND reference=NEW.reference)) BEGIN SELECT RAISE(ABORT,'preserve statement references'); END;
CREATE TRIGGER no_presealed_event BEFORE INSERT ON events WHEN NEW.sealed<>0 BEGIN SELECT RAISE(ABORT,'seal only after writing lines'); END;
CREATE TRIGGER no_event_replacement BEFORE INSERT ON events WHEN EXISTS(SELECT 1 FROM events e WHERE e.id=NEW.id OR
 (NEW.kind='opening' AND e.kind='opening' AND e.source_id=NEW.source_id) OR (NEW.kind='reversal' AND e.kind='reversal' AND e.linked_id=NEW.linked_id)) BEGIN SELECT RAISE(ABORT,'preserve event history'); END;
CREATE TRIGGER seal_balanced_event BEFORE UPDATE OF sealed ON events WHEN NEW.sealed=1 BEGIN
 SELECT CASE WHEN (NEW.domain='broker')<>EXISTS(SELECT 1 FROM broker_actions WHERE event_id=NEW.id) THEN RAISE(ABORT,'missing or unexpected broker fact') END;
 SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM journal_lines WHERE event_id=NEW.id) AND NOT (NEW.amount_minor=0 AND (NEW.kind='opening' OR NEW.domain='broker')) THEN RAISE(ABORT,'missing journal lines') END;
 SELECT CASE WHEN (SELECT sum(minor) FROM journal_lines WHERE event_id=NEW.id)<>0 THEN RAISE(ABORT,'unbalanced journal') END;
END;
CREATE TRIGGER posted_event_update BEFORE UPDATE ON events WHEN OLD.sealed=1 BEGIN SELECT RAISE(ABORT,'posted events are immutable'); END;
CREATE TRIGGER posted_event_delete BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT,'preserve event history'); END;
CREATE TRIGGER posted_line_insert BEFORE INSERT ON journal_lines WHEN (SELECT sealed FROM events WHERE id=NEW.event_id)=1 BEGIN SELECT RAISE(ABORT,'posted journal is immutable'); END;
CREATE TRIGGER posted_line_update BEFORE UPDATE ON journal_lines BEGIN SELECT RAISE(ABORT,'journal lines are immutable'); END;
CREATE TRIGGER posted_line_delete BEFORE DELETE ON journal_lines BEGIN SELECT RAISE(ABORT,'journal lines are immutable'); END;
CREATE TRIGGER receipt_update BEFORE UPDATE ON command_receipts BEGIN SELECT RAISE(ABORT,'preserve command receipts'); END;
CREATE TRIGGER receipt_delete BEFORE DELETE ON command_receipts BEGIN SELECT RAISE(ABORT,'preserve command receipts'); END;
CREATE TRIGGER receipt_replace BEFORE INSERT ON command_receipts WHEN EXISTS(SELECT 1 FROM command_receipts WHERE command_key=NEW.command_key OR event_id=NEW.event_id) BEGIN SELECT RAISE(ABORT,'preserve command receipts'); END;

CREATE VIEW denomination_locked AS SELECT 1 AS locked FROM journal_lines UNION ALL SELECT 1 FROM broker_actions WHERE units>0;
CREATE TRIGGER posted_currency_lock BEFORE UPDATE OF currency,minor_scale ON book_settings WHEN
 (NEW.currency<>OLD.currency OR NEW.minor_scale<>OLD.minor_scale) AND EXISTS(SELECT 1 FROM denomination_locked) BEGIN SELECT RAISE(ABORT,'book currency is locked'); END;
CREATE TRIGGER posted_settings_delete BEFORE DELETE ON book_settings WHEN EXISTS(SELECT 1 FROM denomination_locked) BEGIN SELECT RAISE(ABORT,'preserve posted book settings'); END;
CREATE TRIGGER posted_settings_replace BEFORE INSERT ON book_settings WHEN EXISTS(SELECT 1 FROM denomination_locked) BEGIN SELECT RAISE(ABORT,'preserve posted book settings'); END;

CREATE TRIGGER broker_identity BEFORE UPDATE OF id,opening_date,free_code,pending_code ON brokers BEGIN SELECT RAISE(ABORT,'immutable broker identity'); END;
CREATE TRIGGER broker_replace BEFORE INSERT ON brokers WHEN EXISTS(SELECT 1 FROM brokers WHERE id=NEW.id OR nickname=NEW.nickname OR free_code=NEW.free_code OR pending_code=NEW.pending_code) BEGIN SELECT RAISE(ABORT,'preserve broker identity'); END;
CREATE TRIGGER broker_delete BEFORE DELETE ON brokers BEGIN SELECT RAISE(ABORT,'preserve broker history'); END;
CREATE TRIGGER instrument_update BEFORE UPDATE ON instruments BEGIN SELECT RAISE(ABORT,'immutable instrument precision and identity'); END;
CREATE TRIGGER instrument_replace BEFORE INSERT ON instruments WHEN EXISTS(SELECT 1 FROM instruments WHERE id=NEW.id OR (symbol=NEW.symbol AND exchange=NEW.exchange)) BEGIN SELECT RAISE(ABORT,'preserve instrument identity'); END;
CREATE TRIGGER position_update BEFORE UPDATE ON positions BEGIN SELECT RAISE(ABORT,'immutable position'); END;
CREATE TRIGGER position_replace BEFORE INSERT ON positions WHEN EXISTS(SELECT 1 FROM positions WHERE id=NEW.id OR cost_code=NEW.cost_code OR (broker_id=NEW.broker_id AND instrument_id=NEW.instrument_id)) BEGIN SELECT RAISE(ABORT,'preserve position'); END;
CREATE TRIGGER action_insert BEFORE INSERT ON broker_actions WHEN (SELECT sealed FROM events WHERE id=NEW.event_id)=1 OR (NEW.action='opening_cash' AND EXISTS(SELECT 1 FROM broker_actions WHERE action='opening_cash' AND broker_id=NEW.broker_id)) BEGIN SELECT RAISE(ABORT,'preserve broker fact'); END;
CREATE TRIGGER action_update BEFORE UPDATE ON broker_actions BEGIN SELECT RAISE(ABORT,'immutable broker fact'); END;
CREATE TRIGGER action_delete BEFORE DELETE ON broker_actions BEGIN SELECT RAISE(ABORT,'immutable broker fact'); END;
CREATE TRIGGER charges_insert BEFORE INSERT ON trade_charges WHEN (SELECT sealed FROM events WHERE id=NEW.event_id)=1 BEGIN SELECT RAISE(ABORT,'sealed fill'); END;
CREATE TRIGGER charges_update BEFORE UPDATE ON trade_charges BEGIN SELECT RAISE(ABORT,'immutable charges'); END;
CREATE TRIGGER charges_delete BEFORE DELETE ON trade_charges BEGIN SELECT RAISE(ABORT,'immutable charges'); END;
CREATE TRIGGER allocation_insert BEFORE INSERT ON sale_sources WHEN (SELECT sealed FROM events WHERE id=NEW.sale_id)=1 BEGIN SELECT RAISE(ABORT,'sealed sale'); END;
CREATE TRIGGER allocation_update BEFORE UPDATE ON sale_sources BEGIN SELECT RAISE(ABORT,'immutable allocation'); END;
CREATE TRIGGER allocation_delete BEFORE DELETE ON sale_sources BEGIN SELECT RAISE(ABORT,'immutable allocation'); END;
CREATE TRIGGER settlement_insert BEFORE INSERT ON settlement_items WHEN (SELECT sealed FROM events WHERE id=NEW.release_id)=1 BEGIN SELECT RAISE(ABORT,'sealed release'); END;
CREATE TRIGGER settlement_update BEFORE UPDATE ON settlement_items BEGIN SELECT RAISE(ABORT,'immutable release'); END;
CREATE TRIGGER settlement_delete BEFORE DELETE ON settlement_items BEGIN SELECT RAISE(ABORT,'immutable release'); END;
