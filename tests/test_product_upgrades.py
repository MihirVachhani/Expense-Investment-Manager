"""Upgrade a live historical book in order, retaining financial evidence through both table rebuilds."""

from product_fixture import ProductCase

from backend import fixed_deposits, investment_reads, investments
from backend.database import inspect_database, migrate
from backend.fd_models import FDCommand, FDTerms
from backend.investment_models import BrokerSetup, Buy, Charges, InstrumentInput, Sell
from backend.owner import OwnerStore
from backend.snapshots import copy_dataset
from backend.storage import StorageError, connect


class ProductUpgradeTests(ProductCase):
    start_at_schema_four = True

    def test_populated_four_to_five_to_six(self):
        def evidence(db, tables):
            return {
                table: list(map(tuple, db.execute(f"SELECT * FROM {table} ORDER BY rowid")))
                for table in tables
            }

        tables = (
            "events",
            "broker_actions",
            "journal_lines",
            "sale_sources",
            "trade_charges",
            "command_receipts",
            "positions",
            "cash_accounts",
        )
        with self.tx() as db:
            investments.setup_brokers(
                db,
                BrokerSetup(
                    currency="INR",
                    date="2021-01-01",
                    brokers=[
                        dict(
                            nickname=f"Desk {i}", broker_name=f"Broker {i}", bank_id=i, opening_balance="1000"
                        )
                        for i in (1, 2)
                    ],
                ),
                "historical-brokers",
            )
            iid = investments.add_instrument(
                db,
                InstrumentInput(
                    name="Historical stock", symbol="HISTORY", kind="Stock", quantity_scale=0, price_scale=2
                ),
            )
            common = dict(
                currency="INR", date="2021-01-02", instrument_id=iid, broker_id=1, charges=Charges(gst="0.10")
            )
            investments.post(db, Buy(kind="buy", quantity="10", price="10", **common), "historic-buy")
            investments.post(
                db, Sell(kind="sell", quantity="3", price="12", timing="pending", **common), "historic-sell"
            )
            db.execute("CREATE INDEX custom_broker_units ON broker_actions(units)")
            four = evidence(db, tables)
            portfolio = investment_reads.dashboard(db, "2021-01-31")
        five = migrate(self.path, self.m[:5])
        self.assertEqual((five.dataset_id, five.schema_version), (self.identity.dataset_id, 5))
        self.store = OwnerStore(self.path, self.m[:5])
        with self.tx() as db:
            self.assertEqual(evidence(db, tables), four)
            fixed_deposits.open_fd(
                db,
                FDTerms(
                    currency="INR",
                    name="Historical FD",
                    reference="FD5",
                    bank="Issuer",
                    bank_id=2,
                    principal="1000",
                    start_date="2021-02-01",
                    maturity_date="2022-02-01",
                    rate="8",
                    interest_type="simple",
                    treatment="at_maturity",
                    day_count="ACT/365F",
                    anchor="unknown",
                    stub="unknown",
                    rounding="final",
                ),
                "historic-deposit",
            )
            fixed_deposits.post_fd(
                db,
                1,
                FDCommand(
                    action="accrue",
                    date="2021-03-01",
                    currency="INR",
                    reference="interest-1",
                    tax_kind="none",
                    gross="6.14",
                    period_start="2021-02-01",
                    period_end="2021-03-01",
                ),
                "historic-interest",
            )
            financial = tables + ("fixed_deposits", "fd_actions", "fd_allocations")
            preserved = evidence(db, financial)
            deposits = fixed_deposits.fd_dashboard(db, "2021-06-01")
        backup = self.path.with_name("schema5-backup.db")
        self.assertEqual(copy_dataset(self.path, backup, self.m), five)
        six = migrate(self.path, self.m)
        self.assertEqual((six.dataset_id, six.schema_version), (five.dataset_id, 6))
        self.store = OwnerStore(self.path, self.m)
        with self.read() as db:
            self.assertEqual(evidence(db, financial), preserved)
            self.assertEqual(investment_reads.dashboard(db, "2021-01-31"), portfolio)
            self.assertEqual(fixed_deposits.fd_dashboard(db, "2021-06-01"), deposits)
            self.assertTrue(
                db.execute("SELECT 1 FROM sqlite_schema WHERE name='custom_broker_units'").fetchone()
            )
        self.assertEqual(inspect_database(self.path, self.m, full=True), six)
        self.assertEqual(inspect_database(backup, self.m, full=True, current=False), five)

    def test_unknown_cascading_extension_rolls_back_entire_upgrade(self):
        with connect(self.path, writable=True) as db:
            db.execute(
                "CREATE TABLE custom_extension(event_id INTEGER REFERENCES events(id) ON DELETE CASCADE)"
            )
            db.execute("INSERT INTO custom_extension VALUES(1)")
        with self.assertRaises(StorageError):
            migrate(self.path, self.m)
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT event_id FROM custom_extension").fetchall(), [(1,)])
            self.assertIsNone(
                db.execute("SELECT 1 FROM sqlite_schema WHERE name='journal_domains'").fetchone()
            )
        self.assertEqual(inspect_database(self.path, self.m[:4], full=True), self.identity)
