INSERT INTO journal_domains VALUES('ipo');
INSERT INTO ledger_roles VALUES('product_payable');
INSERT INTO ledger_accounts VALUES('ipo_friend_income','product_income');
-- @rebuild-begin
CREATE TABLE broker_actions(event_id INTEGER PRIMARY KEY REFERENCES events(id),broker_id INTEGER NOT NULL REFERENCES brokers(id),
 action TEXT NOT NULL CHECK(action IN ('opening_cash','opening_holding','deposit','withdrawal','ras','match','confirmation','adjustment','buy','sell','release','reverse','ipo_allotment')),
 bank_id INTEGER REFERENCES cash_accounts(id) CHECK(bank_id BETWEEN 1 AND 3),position_id INTEGER,
 units INTEGER NOT NULL DEFAULT 0 CHECK(units>=0),price INTEGER NOT NULL DEFAULT 0 CHECK(price>=0),gross INTEGER NOT NULL DEFAULT 0 CHECK(gross>=0),
 basis INTEGER NOT NULL DEFAULT 0 CHECK(basis>=0),net INTEGER NOT NULL DEFAULT 0,gain INTEGER NOT NULL DEFAULT 0,reference TEXT COLLATE NOCASE,
 FOREIGN KEY(position_id,broker_id) REFERENCES positions(id,broker_id)) STRICT;
-- @rebuild-end
CREATE TABLE ipo_offers(id INTEGER PRIMARY KEY,name TEXT NOT NULL,instrument_id INTEGER NOT NULL REFERENCES instruments(id),
 open_date TEXT NOT NULL,close_date TEXT NOT NULL,allotment_date TEXT,listing_date TEXT,band_low INTEGER NOT NULL CHECK(band_low>0),band_high INTEGER NOT NULL CHECK(band_high>=band_low),lot_size INTEGER NOT NULL CHECK(lot_size>0),
 currency TEXT NOT NULL,issue_details TEXT NOT NULL,description TEXT NOT NULL,UNIQUE(instrument_id,open_date)) STRICT;
CREATE TABLE ipo_friends(id INTEGER PRIMARY KEY,name TEXT NOT NULL UNIQUE COLLATE NOCASE) STRICT;
CREATE TABLE ipo_external_accounts(id INTEGER PRIMARY KEY,friend_id INTEGER NOT NULL REFERENCES ipo_friends(id),kind TEXT NOT NULL CHECK(kind IN ('custody','payment')),label TEXT NOT NULL,identity_key TEXT NOT NULL,UNIQUE(friend_id,kind,identity_key)) STRICT;
CREATE TABLE ipo_applications(id INTEGER PRIMARY KEY,offer_id INTEGER NOT NULL REFERENCES ipo_offers(id),opening_event INTEGER NOT NULL UNIQUE REFERENCES events(id),
 friend_id INTEGER REFERENCES ipo_friends(id),broker_id INTEGER REFERENCES brokers(id),apply_account TEXT NOT NULL,payment_account TEXT NOT NULL,
 bank_id INTEGER NOT NULL REFERENCES cash_accounts(id) CHECK(bank_id BETWEEN 1 AND 3),rail TEXT NOT NULL CHECK(rail IN ('lien','predebit')),
 application_date TEXT NOT NULL,applied_lots INTEGER NOT NULL CHECK(applied_lots>0),ipo_price INTEGER NOT NULL CHECK(ipo_price>0),original_value INTEGER,
 reference TEXT NOT NULL COLLATE NOCASE,description TEXT NOT NULL,replaces_id INTEGER UNIQUE REFERENCES ipo_applications(id),custody_id INTEGER REFERENCES ipo_external_accounts(id),payment_id INTEGER REFERENCES ipo_external_accounts(id),CHECK((friend_id IS NULL)<>(broker_id IS NULL)),CHECK((friend_id IS NULL)=(custody_id IS NULL) AND (friend_id IS NULL)=(payment_id IS NULL)),
 CHECK((friend_id IS NULL AND (original_value IS NULL OR original_value>=0)) OR (friend_id IS NOT NULL AND original_value>0))) STRICT;
CREATE INDEX ipo_by_friend ON ipo_applications(friend_id,offer_id);
CREATE INDEX ipo_by_offer ON ipo_applications(offer_id,reference);
CREATE TABLE ipo_lines(event_id INTEGER NOT NULL REFERENCES events(id),app_id INTEGER NOT NULL REFERENCES ipo_applications(id),
 action TEXT NOT NULL CHECK(action IN ('apply','advance','fund','outcome','pay','refund','listing','external_sale','entitle','receipt','reverse')),
 amount INTEGER NOT NULL DEFAULT 0 CHECK(amount>=0),principal INTEGER NOT NULL DEFAULT 0 CHECK(principal>=0),profit INTEGER NOT NULL DEFAULT 0 CHECK(profit>=0),
 entitlement INTEGER CHECK(entitlement>=0),final INTEGER NOT NULL DEFAULT 0 CHECK(final IN (0,1)),
 lots INTEGER NOT NULL DEFAULT 0 CHECK(lots>=0),units INTEGER NOT NULL DEFAULT 0 CHECK(units>=0),price INTEGER NOT NULL DEFAULT 0 CHECK(price>=0),fees INTEGER NOT NULL DEFAULT 0 CHECK(fees>=0),
 outcome TEXT CHECK(outcome IN ('Allotted','Not Allotted','Cancelled')),pay_later INTEGER NOT NULL DEFAULT 0 CHECK(pay_later IN (0,1)),
 reference TEXT NOT NULL COLLATE NOCASE,PRIMARY KEY(event_id,app_id)) STRICT;
CREATE INDEX ipo_line_history ON ipo_lines(app_id,event_id);
CREATE TABLE ipo_batches(event_id INTEGER PRIMARY KEY REFERENCES events(id),units INTEGER NOT NULL,price INTEGER NOT NULL,gross INTEGER NOT NULL,fees INTEGER NOT NULL,receipt_total INTEGER NOT NULL) STRICT;
CREATE TABLE ipo_occurrences(event_id INTEGER NOT NULL REFERENCES events(id),scope TEXT NOT NULL,ref_key TEXT NOT NULL,PRIMARY KEY(event_id,scope)) STRICT;
CREATE INDEX ipo_occurrence_lookup ON ipo_occurrences(scope,ref_key);
CREATE TRIGGER ipo_batch_insert BEFORE INSERT ON ipo_batches WHEN (SELECT sealed FROM events WHERE id=NEW.event_id) BEGIN SELECT RAISE(ABORT,'sealed IPO batch'); END;
CREATE TRIGGER ipo_batch_update BEFORE UPDATE ON ipo_batches BEGIN SELECT RAISE(ABORT,'immutable IPO batch'); END;
CREATE TRIGGER ipo_batch_delete BEFORE DELETE ON ipo_batches BEGIN SELECT RAISE(ABORT,'immutable IPO batch'); END;
CREATE TRIGGER ipo_ref_insert BEFORE INSERT ON ipo_occurrences WHEN (SELECT sealed FROM events WHERE id=NEW.event_id) BEGIN SELECT RAISE(ABORT,'sealed IPO occurrence'); END;
CREATE TRIGGER ipo_ref_update BEFORE UPDATE ON ipo_occurrences BEGIN SELECT RAISE(ABORT,'immutable IPO occurrence'); END;
CREATE TRIGGER ipo_ref_delete BEFORE DELETE ON ipo_occurrences BEGIN SELECT RAISE(ABORT,'immutable IPO occurrence'); END;
DROP VIEW denomination_locked;
CREATE VIEW denomination_locked AS SELECT 1 AS locked FROM journal_lines UNION ALL SELECT 1 FROM broker_actions WHERE units>0 UNION ALL SELECT 1 FROM ipo_offers;
CREATE TRIGGER ipo_offer_update BEFORE UPDATE ON ipo_offers BEGIN SELECT RAISE(ABORT,'immutable issue terms'); END;
CREATE TRIGGER ipo_offer_delete BEFORE DELETE ON ipo_offers BEGIN SELECT RAISE(ABORT,'preserve issue terms'); END;
CREATE TRIGGER ipo_offer_replace BEFORE INSERT ON ipo_offers WHEN EXISTS(SELECT 1 FROM ipo_offers WHERE id=NEW.id OR (instrument_id=NEW.instrument_id AND open_date=NEW.open_date)) BEGIN SELECT RAISE(ABORT,'issue already recorded'); END;
CREATE TRIGGER ipo_app_insert BEFORE INSERT ON ipo_applications WHEN (SELECT sealed FROM events WHERE id=NEW.opening_event) OR EXISTS(SELECT 1 FROM ipo_applications WHERE id=NEW.id OR opening_event=NEW.opening_event) BEGIN SELECT RAISE(ABORT,'immutable IPO application'); END;
CREATE TRIGGER ipo_app_update BEFORE UPDATE ON ipo_applications BEGIN SELECT RAISE(ABORT,'immutable IPO application'); END;
CREATE TRIGGER ipo_app_delete BEFORE DELETE ON ipo_applications BEGIN SELECT RAISE(ABORT,'preserve IPO application'); END;
CREATE TRIGGER ipo_line_insert BEFORE INSERT ON ipo_lines WHEN (SELECT sealed FROM events WHERE id=NEW.event_id) BEGIN SELECT RAISE(ABORT,'sealed IPO fact'); END;
CREATE TRIGGER ipo_line_update BEFORE UPDATE ON ipo_lines BEGIN SELECT RAISE(ABORT,'immutable IPO settlement'); END;
CREATE TRIGGER ipo_line_delete BEFORE DELETE ON ipo_lines BEGIN SELECT RAISE(ABORT,'immutable IPO settlement'); END;
CREATE TRIGGER ipo_seal BEFORE UPDATE OF sealed ON events WHEN NEW.sealed=1 AND (NEW.domain='ipo' OR EXISTS(SELECT 1 FROM broker_actions a LEFT JOIN broker_actions orig ON orig.event_id=NEW.linked_id WHERE a.event_id=NEW.id AND (a.action='ipo_allotment' OR (a.action='reverse' AND orig.action='ipo_allotment'))))<>EXISTS(SELECT 1 FROM ipo_lines WHERE event_id=NEW.id) BEGIN SELECT RAISE(ABORT,'missing or unexpected IPO facts'); END;
CREATE VIEW bank_components AS SELECT id AS bank_id,ledger_code AS code FROM cash_accounts UNION ALL SELECT bank_id,'ipo:'||id||':held' FROM ipo_applications WHERE friend_id IS NULL AND rail='lien';
