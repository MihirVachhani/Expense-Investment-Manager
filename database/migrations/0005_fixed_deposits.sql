CREATE TABLE journal_domains(name TEXT PRIMARY KEY) STRICT;
INSERT INTO journal_domains VALUES('personal'),('broker'),('fd');
CREATE TABLE ledger_roles(name TEXT PRIMARY KEY) STRICT;
INSERT INTO ledger_roles VALUES ('cash'),('personal_income'),('personal_expense'),('equity'),('clearing'),('broker_cash'),('broker_pending'),('position_cost'),('investment_income'),('investment_expense'),('product_asset'),('product_income'),('product_tax');
-- @rebuild-begin
CREATE TABLE ledger_accounts(code TEXT PRIMARY KEY,role TEXT NOT NULL REFERENCES ledger_roles(name)) STRICT;
CREATE TABLE events(id INTEGER PRIMARY KEY,effective_date TEXT NOT NULL,recorded_at TEXT NOT NULL,actor_id INTEGER NOT NULL REFERENCES users(id),
 kind TEXT NOT NULL,currency TEXT NOT NULL,scale INTEGER NOT NULL CHECK(scale BETWEEN 0 AND 9),source_id INTEGER REFERENCES cash_accounts(id),
 destination_id INTEGER REFERENCES cash_accounts(id),report_source_id INTEGER REFERENCES cash_accounts(id),amount_minor INTEGER NOT NULL,
 fee_minor INTEGER NOT NULL DEFAULT 0 CHECK(fee_minor>=0),category_id INTEGER REFERENCES categories(id),subcategory_id INTEGER,
 category_label TEXT NOT NULL DEFAULT '',subcategory_label TEXT NOT NULL DEFAULT '',mode TEXT CHECK(mode IN ('Cash','UPI','Debit Card')),
 description TEXT NOT NULL,occurrence_id INTEGER REFERENCES source_occurrences(id),linked_id INTEGER REFERENCES events(id),
 delayed INTEGER NOT NULL DEFAULT 0 CHECK(delayed IN (0,1)),sealed INTEGER NOT NULL DEFAULT 0 CHECK(sealed IN (0,1)),
 domain TEXT NOT NULL DEFAULT 'personal' REFERENCES journal_domains(name),FOREIGN KEY(category_id,subcategory_id) REFERENCES subcategories(category_id,id),
 CHECK(subcategory_id IS NULL OR category_id IS NOT NULL),CHECK(destination_id IS NULL OR source_id IS NOT destination_id),
 CHECK((domain='personal' AND source_id IS NOT NULL AND report_source_id IS NOT NULL AND kind IN ('opening','income','expense','transfer','confirmation','investment','adjustment','refund','reversal')) OR
 (domain='broker' AND kind IN ('broker','reversal') AND destination_id IS NULL AND source_id IS report_source_id) OR
 (domain NOT IN ('personal','broker') AND kind IN ('product','reversal') AND destination_id IS NULL AND source_id IS report_source_id))) STRICT;
-- @rebuild-end
DROP TRIGGER seal_balanced_event;
CREATE TRIGGER seal_balanced_event BEFORE UPDATE OF sealed ON events WHEN NEW.sealed=1 BEGIN
 SELECT CASE WHEN (NEW.domain='broker')<>EXISTS(SELECT 1 FROM broker_actions WHERE event_id=NEW.id) THEN RAISE(ABORT,'missing or unexpected broker fact') END;
 SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM journal_lines WHERE event_id=NEW.id) AND NOT (NEW.amount_minor=0 AND (NEW.kind='opening' OR NEW.domain<>'personal')) THEN RAISE(ABORT,'missing journal lines') END;
 SELECT CASE WHEN (SELECT sum(minor) FROM journal_lines WHERE event_id=NEW.id)<>0 THEN RAISE(ABORT,'unbalanced journal') END;
END;
INSERT INTO ledger_accounts VALUES('fd_interest','product_income'),('fd_tax_recoverable','product_asset'),('fd_tax_expense','product_tax');
CREATE TABLE fixed_deposits(id INTEGER PRIMARY KEY,opening_event INTEGER NOT NULL UNIQUE REFERENCES events(id),bank_id INTEGER NOT NULL REFERENCES cash_accounts(id) CHECK(bank_id BETWEEN 1 AND 3),
 name TEXT NOT NULL,reference TEXT NOT NULL COLLATE NOCASE,bank TEXT NOT NULL,description TEXT NOT NULL,principal INTEGER NOT NULL CHECK(principal>0),
 start_date TEXT NOT NULL,maturity_date TEXT NOT NULL,rate INTEGER,interest_type TEXT NOT NULL,treatment TEXT NOT NULL,frequency INTEGER,
 day_count TEXT NOT NULL,anchor TEXT NOT NULL,stub TEXT NOT NULL,rounding TEXT NOT NULL,calc_version INTEGER NOT NULL CHECK(calc_version=1),
 original_estimate INTEGER,principal_code TEXT NOT NULL UNIQUE REFERENCES ledger_accounts(code),interest_code TEXT NOT NULL UNIQUE REFERENCES ledger_accounts(code)) STRICT;
CREATE INDEX fd_by_bank_ref ON fixed_deposits(bank_id,reference);
CREATE INDEX fd_maturities ON fixed_deposits(maturity_date);
CREATE TABLE fd_actions(event_id INTEGER PRIMARY KEY REFERENCES events(id),fd_id INTEGER NOT NULL REFERENCES fixed_deposits(id),
 action TEXT NOT NULL CHECK(action IN ('open','quote','evidence','accrue','payout','capitalize','mature','reverse')),gross INTEGER NOT NULL CHECK(gross>=0),new_interest INTEGER NOT NULL CHECK(new_interest>=0),
 cash INTEGER NOT NULL CHECK(cash>=0),tax INTEGER NOT NULL CHECK(tax>=0),tax_kind TEXT NOT NULL CHECK(tax_kind IN ('none','recoverable','expense')),
 quote INTEGER,quote_basis TEXT,period_start TEXT,period_end TEXT,reference TEXT NOT NULL COLLATE NOCASE) STRICT;
CREATE INDEX fd_history ON fd_actions(fd_id,event_id);
CREATE TABLE fd_allocations(event_id INTEGER NOT NULL REFERENCES fd_actions(event_id),accrual_id INTEGER NOT NULL REFERENCES fd_actions(event_id),minor INTEGER NOT NULL CHECK(minor>0),PRIMARY KEY(event_id,accrual_id)) STRICT;
CREATE TRIGGER fd_seal BEFORE UPDATE OF sealed ON events WHEN NEW.sealed=1 AND (NEW.domain='fd')<>EXISTS(SELECT 1 FROM fd_actions WHERE event_id=NEW.id) BEGIN SELECT RAISE(ABORT,'missing or unexpected FD fact'); END;
CREATE TRIGGER fd_contract_insert BEFORE INSERT ON fixed_deposits WHEN (SELECT sealed FROM events WHERE id=NEW.opening_event) OR EXISTS(SELECT 1 FROM fixed_deposits WHERE id=NEW.id OR opening_event=NEW.opening_event OR principal_code=NEW.principal_code OR interest_code=NEW.interest_code) BEGIN SELECT RAISE(ABORT,'preserve FD contract'); END;
CREATE TRIGGER fd_contract_update BEFORE UPDATE ON fixed_deposits BEGIN SELECT RAISE(ABORT,'immutable FD terms'); END;
CREATE TRIGGER fd_contract_delete BEFORE DELETE ON fixed_deposits BEGIN SELECT RAISE(ABORT,'immutable FD terms'); END;
CREATE TRIGGER fd_action_insert BEFORE INSERT ON fd_actions WHEN (SELECT sealed FROM events WHERE id=NEW.event_id) BEGIN SELECT RAISE(ABORT,'sealed FD event'); END;
CREATE TRIGGER fd_action_update BEFORE UPDATE ON fd_actions BEGIN SELECT RAISE(ABORT,'immutable FD event'); END;
CREATE TRIGGER fd_action_delete BEFORE DELETE ON fd_actions BEGIN SELECT RAISE(ABORT,'immutable FD event'); END;
CREATE TRIGGER fd_allocation_insert BEFORE INSERT ON fd_allocations WHEN (SELECT sealed FROM events WHERE id=NEW.event_id) BEGIN SELECT RAISE(ABORT,'sealed FD allocation'); END;
CREATE TRIGGER fd_allocation_update BEFORE UPDATE ON fd_allocations BEGIN SELECT RAISE(ABORT,'immutable FD allocation'); END;
CREATE TRIGGER fd_allocation_delete BEFORE DELETE ON fd_allocations BEGIN SELECT RAISE(ABORT,'immutable FD allocation'); END;
