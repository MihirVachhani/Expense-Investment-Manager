import secrets
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pydantic import TypeAdapter

from backend import investment_reads as ir
from backend import investments as inv
from backend import personal
from backend import personal_reads as pr
from backend.contracts import OwnerSetup, PreferenceChanges
from backend.database import initialize, inspect_database, load_migrations, migrate
from backend.investment_models import BrokerInfo, BrokerSetup, InstrumentInput, InvestmentCommand
from backend.journal import FinanceError
from backend.owner import OwnerError, OwnerStore
from backend.personal_models import AccountSetup, FinancialCommand
from backend.snapshots import copy_dataset
from backend.storage import StorageError, connect

COMMAND = TypeAdapter(InvestmentCommand)
PERSONAL = TypeAdapter(FinancialCommand)


class InvestmentTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.path = Path(t.name) / "portfolio.db"
        self.m = load_migrations()
        self.identity = initialize(self.path, self.m[:3])
        old = OwnerStore(self.path, self.m[:3])
        self.store = old
        self.token, self.session = old.setup(
            OwnerSetup(
                username="portfolio.owner",
                password=secrets.token_urlsafe(24),
                setup_token=old.issue_proof()["setup_token"],
            )
        )
        self.account_setup = AccountSetup(
            currency="INR",
            opening_date="2024-01-01",
            wallet_opening="0",
            banks=[
                dict(
                    name=f"Account {i}", bank_name=f"Bank {i}", nickname=f"Bank {i}", opening_balance="10000"
                )
                for i in range(3)
            ],
        )
        with self.tx() as db:
            personal.setup_accounts(db, self.account_setup, "bank-opening")
        expense = self.personal(
            "expense", amount="1", source_id=1, category_id=1, mode="UPI", reference="historical"
        )
        self.personal("reversal", linked_id=expense, description="Historical correction")
        self.old_funding = self.personal("investment", amount="100", source_id=1, reference="old-bank-debit")
        with connect(self.path) as db:
            self.old_lines = db.execute("SELECT * FROM journal_lines ORDER BY event_id,code").fetchall()
            self.old_objects = {}
            for table in ("events", "cash_accounts", "source_occurrences", "command_receipts"):
                cur = db.execute(f"SELECT * FROM {table} ORDER BY 1")
                self.old_objects[table] = ([c[0] for c in cur.description], cur.fetchall())
        self.assertEqual(migrate(self.path, self.m).dataset_id, self.identity.dataset_id)
        self.store = OwnerStore(self.path, self.m)

    def tx(self):
        return self.store.access(self.token, write=True, csrf=self.session.csrf_token)

    def personal(self, kind, **kw):
        with self.tx() as db:
            return personal.post(
                db,
                PERSONAL.validate_python(dict(kind=kind, currency="INR", date="2024-01-02", **kw)),
                secrets.token_hex(10),
            ).event_id

    def setup(self, first="20000", second="1000", key="broker-opening"):
        v = BrokerSetup(
            currency="INR",
            date="2024-01-02",
            brokers=[
                dict(nickname=f"Demat {i}", broker_name=f"Broker {i}", bank_id=i, opening_balance=n)
                for i, n in enumerate((first, second), 1)
            ],
        )
        with self.tx() as db:
            return inv.setup_brokers(db, v, key).event_id

    def instrument(self, symbol="ST", kind="Stock", qs=0, ps=2, exchange="NSE"):
        with self.tx() as db:
            return inv.add_instrument(
                db,
                InstrumentInput(
                    name=symbol,
                    symbol=symbol,
                    kind=kind,
                    exchange=exchange,
                    quantity_scale=qs,
                    price_scale=ps,
                ),
            )

    def post(self, kind, *, broker=1, day="2024-02-01", key=None, **kw):
        v = COMMAND.validate_python(dict(kind=kind, broker_id=broker, date=day, currency="INR", **kw))
        with self.tx() as db:
            return inv.post(db, v, key or secrets.token_hex(10)).event_id

    def trade(self, kind, ins, q, p, charges=None, **kw):
        if kind == "sell":
            kw.setdefault("timing", "available")
        return self.post(kind, instrument_id=ins, quantity=q, price=p, charges=charges or {}, **kw)

    def view(self, end=None):
        with self.store.access(self.token) as db:
            return ir.dashboard(db, end)

    def personal_report(self):
        with self.store.access(self.token) as db:
            return pr.dashboard(db, "2024-01-01", "2024-12-31")

    def check(self):
        return inspect_database(self.path, self.m, full=True)

    def test_owned_v3_upgrade_preserves_ids_cash_links_and_receipts(self):
        with connect(self.path) as db:
            for table, (columns, records) in self.old_objects.items():
                self.assertEqual(
                    db.execute(f"SELECT {','.join(columns)} FROM {table} ORDER BY 1").fetchall(), records
                )
            self.assertEqual(
                db.execute("SELECT * FROM journal_lines ORDER BY event_id,code").fetchall(), self.old_lines
            )
        with self.tx() as db:
            self.assertEqual(personal.setup_accounts(db, self.account_setup, "bank-opening").event_id, 1)
        self.assertEqual(self.personal_report().book.investment_funding, "100.00")
        self.assertFalse(self.view().brokers)
        self.check()
        with self.assertRaises(FinanceError):
            self.setup(second="-1")
        self.assertFalse(self.view().brokers)
        first = self.setup()
        self.assertEqual(first, self.setup(first="20000.00"))
        with self.assertRaises(FinanceError):
            self.setup(key="duplicate-setup")
        self.assertEqual([b.available for b in self.view().brokers], ["20000.00", "1000.00"])
        self.check()

    def test_brief_two_sales_close_trade_and_recovery_reproduces_dashboard(self):
        self.setup()
        ins = self.instrument()
        buy = self.trade("buy", ins, "20", "500")
        s1 = self.trade("sell", ins, "10", "600")
        partial = self.view().positions[0]
        self.assertEqual(
            (partial.status, partial.remaining_quantity, partial.performance.realized),
            ("Partially Sold", "10", "1000.00"),
        )
        s2 = self.trade("sell", ins, "10", "650")
        view = self.view()
        p = view.positions[0]
        self.assertEqual(
            (
                p.status,
                p.remaining_quantity,
                p.remaining_cost,
                p.performance.realized,
                p.performance.return_percent,
            ),
            ("Closed", "0", "0.00", "2500.00", "25.00"),
        )
        self.assertEqual(
            (view.performance.gross_sales, view.performance.net_sales, view.brokers[0].available),
            ("12500.00", "12500.00", "22500.00"),
        )
        self.assertEqual((p.acquisitions[0].event_id, p.acquisitions[0].sale_ids), (buy, [s1, s2]))
        self.assertEqual(self.personal_report().income, "0.00")
        recovered = self.path.with_name("restored.db")
        copy_dataset(self.path, recovered, self.m)
        with connect(recovered) as db:
            db.row_factory = sqlite3.Row
            self.assertEqual(ir.dashboard(db), view)
        self.check()

    def test_multiple_buys_reaverage_and_all_five_charges(self):
        self.setup()
        ins = self.instrument()
        fees = {"brokerage": "4", "stt": "3", "gst": "1", "stamp": "1", "other": "1"}
        self.trade("buy", ins, "10", "100", fees)
        b = self.trade("buy", ins, "10", "200", fees)
        self.trade(
            "sell", ins, "5", "180", {"brokerage": "5"}, sources=[{"acquisition_id": b, "quantity": "5"}]
        )
        p = self.view().positions[0]
        self.assertEqual(
            (p.remaining_cost, p.average_cost, p.performance.released_basis, p.performance.realized),
            ("2265.00", "151.0000", "755.00", "140.00"),
        )
        self.assertEqual([lot.remaining for lot in p.acquisitions], ["10", "5"])
        self.trade("buy", ins, "5", "120")
        self.trade("sell", ins, "20", "150", fees)
        r = self.view().performance
        self.assertEqual(
            (r.purchase_cost, r.net_sales, r.realized, r.total_charges),
            ("3620.00", "3885.00", "265.00", "35.00"),
        )
        self.assertEqual(
            r.charges.model_dump(),
            dict(brokerage="17.00", stt="9.00", gst="3.00", stamp="3.00", other="3.00"),
        )
        self.assertEqual(self.personal_report().expense, "0.00")
        self.check()

    def test_acquisition_and_pool_isolation_and_manual_fractional_etf(self):
        self.setup()
        etf = self.instrument("ETF", "ETF", 3, 4)
        other = self.instrument("ST")
        a = self.post("opening_holding", instrument_id=etf, quantity="1.500", carrying_cost="3.00")
        b = self.trade("buy", etf, "2.000", "10.0000", broker=2)
        self.trade("buy", other, "1", "100")
        with self.assertRaises(FinanceError):
            self.trade("sell", etf, "1.501", "4")
        with self.assertRaises(FinanceError):
            self.trade("sell", etf, "1", "4", sources=[dict(acquisition_id=b, quantity="1")])
        with self.assertRaises(FinanceError):
            self.trade("sell", other, "1", "4", sources=[dict(acquisition_id=a, quantity="1")])
        self.trade("sell", etf, "0.500", "4.0100")
        p = self.view().positions[0]
        self.assertEqual(
            (p.remaining_quantity, p.remaining_cost, p.performance.net_sales), ("1.000", "2.00", "2.00")
        )  # 2.005 rounds to even
        self.assertEqual(self.view().brokers[1].available, "980.00")
        self.check()

    def test_rounding_reversal_restores_original_interval_and_reference(self):
        self.setup()
        ins = self.instrument()
        self.post("opening_holding", instrument_id=ins, quantity="3", carrying_cost="0.07")
        s1 = self.trade("sell", ins, "1", "1")
        s2 = self.trade("sell", ins, "1", "1", reference="fill-2", day="2024-02-02")
        with self.assertRaises(FinanceError):
            self.post("reverse", linked_id=s1, description="Wrong sequence", day="2024-02-03")
        with self.assertRaises(FinanceError):
            self.trade("buy", ins, "1", "1", day="2024-02-01")
        self.post("reverse", linked_id=s2, description="Statement correction", day="2024-02-03")
        new = self.trade("sell", ins, "1", "1", reference="FILL-2", day="2024-02-03")
        self.assertNotEqual(s2, new)
        with self.store.access(self.token) as db:
            self.assertEqual(ir.row_view(db, inv.fact(db, new)).basis, "0.03")
        self.assertEqual(self.view("2024-02-01").positions[0].remaining_cost, "0.05")
        self.assertEqual(self.view().positions[0].remaining_cost, "0.02")
        self.check()

    def test_last_paise_half_even_closed_and_reopened_cycle(self):
        self.setup()
        ins = self.instrument()
        self.post("opening_holding", instrument_id=ins, quantity="2", carrying_cost="0.05")
        a = self.trade("sell", ins, "1", "1")
        b = self.trade("sell", ins, "1", "1")
        with self.store.access(self.token) as db:
            self.assertEqual([inv.fact(db, e)["basis"] for e in (a, b)], [2, 3])
        self.trade("buy", ins, "1", "7")
        p = self.view().positions[0]
        self.assertEqual((p.status, p.remaining_cost, p.acquisitions[0].status), ("Open", "7.00", "Closed"))
        self.check()

    def test_funding_withdrawal_and_delayed_running_settlement(self):
        self.setup("1000")
        base = self.personal_report().book.accounts[0].balance
        self.post("deposit", bank_id=1, bank_reference="new-bank-debit", amount="500", timing="available")
        self.post("withdrawal", bank_id=1, amount="300", timing="available")
        ras = self.post("ras", bank_id=1, amount="100", fee="1", timing="pending", reference="statement-1")
        r = self.view()
        self.assertEqual(
            (r.brokers[0].available, r.performance.realized, r.performance.transfer_fees),
            ("1099.00", "0.00", "1.00"),
        )
        self.assertEqual(self.personal_report().book.transfer_in_transit, "100.00")
        before = self.personal_report().book.accounts[0].balance
        with self.tx() as db:
            inv.edit_broker(db, 1, BrokerInfo(nickname="New alias", broker_name="Broker 1", bank_id=3))
        self.post("confirmation", linked_id=ras, amount="40", day="2024-02-02")
        self.post("confirmation", linked_id=ras, amount="60", day="2024-02-03")
        p = self.personal_report()
        self.assertEqual(
            (base, before, p.book.accounts[0].balance, p.book.transfer_in_transit, p.income, p.expense),
            ("9900.00", "9700.00", "9800.00", "0.00", "0.00", "0.00"),
        )
        with self.assertRaises(FinanceError):
            self.post("reverse", linked_id=ras, day="2024-02-04", description="Still confirmed")
        with self.assertRaises(FinanceError):
            self.post("withdrawal", bank_id=1, amount="1", timing="available")
        self.check()

    def test_match_original_funding_no_second_debit_and_caps_by_source(self):
        self.setup("0", "0")
        before = self.personal_report().book.accounts[0].balance
        with self.assertRaises(FinanceError):
            self.post("match", broker=2, linked_id=self.old_funding, amount="10")
        with self.assertRaises(FinanceError):
            self.post("deposit", bank_id=1, bank_reference="old-bank-debit", amount="100", timing="available")
        first = self.post("match", linked_id=self.old_funding, amount="60", key="match-001")
        self.assertEqual(
            first, self.post("match", linked_id=self.old_funding, amount="60.00", key="match-001")
        )
        with self.assertRaises(FinanceError):
            self.post("match", linked_id=self.old_funding, amount="41")
        with self.assertRaises(FinanceError):
            self.personal("reversal", linked_id=self.old_funding, description="Matched")
        with self.assertRaises(FinanceError):
            self.personal("reversal", linked_id=first, description="Wrong domain")
        p = self.personal_report()
        self.assertEqual(
            (p.book.accounts[0].balance, p.book.investment_funding, self.view().brokers[0].available),
            (before, "40.00", "60.00"),
        )
        self.post("reverse", linked_id=first, description="Undo match")
        self.assertEqual(self.personal_report().book.investment_funding, "100.00")
        self.check()

    def test_pending_releases_are_allocated_per_sale_and_reversible(self):
        self.setup("0", "0")
        ins = self.instrument()
        self.post("opening_holding", instrument_id=ins, quantity="4", carrying_cost="20")
        s1 = self.trade("sell", ins, "1", "10", timing="pending")
        s2 = self.trade("sell", ins, "2", "10", timing="pending")
        with self.assertRaises(FinanceError):
            self.trade("buy", ins, "1", "1")
        with self.assertRaises(FinanceError):
            self.post("ras", bank_id=1, amount="1", timing="available")
        with self.assertRaises(FinanceError):
            self.post("release", amount="11", items=[dict(sale_id=s1, amount="11")])
        with self.assertRaises(FinanceError):
            self.post("release", broker=2, amount="1", items=[dict(sale_id=s1, amount="1")])
        items = [dict(sale_id=s1, amount="6"), dict(sale_id=s2, amount="12")]
        with self.assertRaises(FinanceError):
            self.post("release", amount="17", items=items)
        rel = self.post("release", amount="18", items=items, key="release-1")
        self.assertEqual(self.post("release", amount="18.00", items=items[::-1], key="release-1"), rel)
        r = self.view()
        self.assertEqual(
            (r.brokers[0].available, r.brokers[0].pending, r.performance.realized),
            ("18.00", "12.00", "15.00"),
        )
        with self.assertRaises(FinanceError):
            self.post("reverse", linked_id=s2, description="Funds released")
        self.post("reverse", linked_id=rel, description="Undo release")
        self.post("reverse", linked_id=s2, description="Undo sale")
        self.check()
        self.assertEqual(self.view().brokers[0].pending, "10.00")

    def test_stale_partial_settlement_precondition_and_statement_total(self):
        self.setup()
        move = self.post("ras", bank_id=1, amount="100", timing="pending")
        first = dict(linked_id=move, amount="40", expected_remaining="100")
        receipt = self.post("confirmation", **first, key="current-settlement")
        self.assertEqual(self.post("confirmation", **first, key="current-settlement"), receipt)
        with self.assertRaisesRegex(FinanceError, "changed"):
            self.post("confirmation", **first)
        self.post("confirmation", linked_id=move, amount="40", expected_remaining="60")
        ins = self.instrument()
        self.trade("buy", ins, "2", "1")
        sale = self.trade("sell", ins, "2", "50", timing="pending")
        item = dict(sale_id=sale, amount="40", expected_remaining="100")
        self.post("release", amount="40", items=[item])
        with self.assertRaisesRegex(FinanceError, "changed"):
            self.post("release", amount="40", items=[item])
        self.assertEqual(self.view().pending_proceeds, "60.00")
        self.check()

    def test_exact_source_splits_and_distinct_average_cost_measures(self):
        self.setup()
        ins = self.instrument()
        a = self.trade("buy", ins, "1", "0.01")
        b = self.trade("buy", ins, "1", "0.04")
        sale = self.trade(
            "sell",
            ins,
            "2",
            "0.03",
            {"gst": "0.01"},
            sources=[dict(acquisition_id=b, quantity="1"), dict(acquisition_id=a, quantity="1")],
        )
        p = self.view().positions[0]
        self.assertEqual(
            (p.average_purchase_cost, p.average_cost, p.remaining_cost), ("0.0250", None, "0.00")
        )
        with self.store.access(self.token) as db:
            row = ir.row_view(db, inv.fact(db, sale))
            self.assertEqual(
                [(i.event_id, i.net, i.basis) for i in row.allocations],
                [(a, "0.02", "0.02"), (b, "0.03", "0.03")],
            )
        self.check()

    def test_preview_reads_only_and_corrupted_fee_dimensions_fail_full_check(self):
        self.setup()
        ins = self.instrument()
        fill = COMMAND.validate_python(
            dict(
                kind="buy",
                broker_id=1,
                instrument_id=ins,
                currency="INR",
                date="2024-01-10",
                quantity="1",
                price="10",
                charges={"gst": "0.10"},
            )
        )
        before = self.view()
        with self.store.access(self.token) as db:
            self.assertEqual(inv.preview(db, fill).purchase_cost, "10.10")
        self.assertEqual(self.view(), before)
        dep = self.post(
            "deposit", bank_id=1, bank_reference="fee-check", amount="1", fee="2", timing="available"
        )
        with connect(self.path, writable=True) as db:
            db.execute("DROP TRIGGER posted_event_update")
            db.execute("UPDATE events SET category_label='Food',mode='UPI' WHERE id=?", (dep,))
        with self.assertRaises(StorageError):
            self.check()

    def test_competing_sales_and_failure_leave_no_partial_trade(self):
        self.setup()
        ins = self.instrument()
        self.trade("buy", ins, "1", "10")
        gate = threading.Barrier(2)

        def sell(_):
            gate.wait(timeout=5)
            try:
                self.trade("sell", ins, "1", "11")
                return True
            except FinanceError:
                return False

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(sell, range(2)), [True, False])
        before = self.view()
        with connect(self.path, writable=True) as db:
            db.execute(
                "CREATE TRIGGER fail_charge BEFORE INSERT ON trade_charges BEGIN SELECT RAISE(ABORT,'test failure'); END"
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.trade("buy", ins, "2", "5", key="retry-failed-fill")
        self.assertEqual(self.view(), before)
        with connect(self.path, writable=True) as db:
            self.assertIsNone(
                db.execute("SELECT 1 FROM command_receipts WHERE command_key='retry-failed-fill'").fetchone()
            )
            db.execute("DROP TRIGGER fail_charge")
        self.trade("buy", ins, "2", "5", key="retry-failed-fill")
        self.check()

    def test_corrupt_allocation_stops_check_and_backup(self):
        self.setup()
        ins = self.instrument()
        self.trade("buy", ins, "2", "10")
        self.trade("sell", ins, "1", "11")
        with connect(self.path, writable=True) as db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE sale_sources SET basis=basis+1")
            db.execute("DROP TRIGGER allocation_update")
            db.execute("UPDATE sale_sources SET basis=basis+1")
        target = self.path.with_name("invalid.db")
        with self.assertRaises(StorageError):
            copy_dataset(self.path, target, self.m)
        self.assertFalse(target.exists())

    def test_partial_match_pins_destination_through_bank_relink(self):
        self.setup("0", "0")
        with self.tx() as db:
            inv.edit_broker(db, 2, BrokerInfo(nickname="Two", broker_name="Broker 2", bank_id=1))
        self.post("match", linked_id=self.old_funding, amount="60")
        with self.tx() as db:
            inv.edit_broker(db, 1, BrokerInfo(nickname="One", broker_name="Broker 1", bank_id=2))
        with self.assertRaises(FinanceError):
            self.post("match", broker=2, linked_id=self.old_funding, amount="40")
        remaining = next(o for o in self.view().outstanding if o.event_id == self.old_funding)
        self.assertEqual((remaining.broker_id, remaining.bank_id, remaining.remaining), (1, 1, "40.00"))
        self.post("match", linked_id=self.old_funding, amount="40")
        self.check()
        self.assertEqual(self.personal_report().book.accounts[0].balance, "9900.00")

    def test_bank_and_broker_remittance_fees_stay_with_the_payer(self):
        self.setup()
        with self.assertRaises(FinanceError):
            self.post("deposit", bank_id=1, amount="100", timing="available")
        dep = self.post(
            "deposit", bank_id=1, bank_reference="other-debit", amount="100", fee="2", timing="pending"
        )
        self.assertEqual(self.view().brokers[0].available, "20000.00")
        self.assertEqual(self.personal_report().expense, "2.00")
        received = self.post("confirmation", linked_id=dep, amount="100", day="2024-02-03")
        withdrawal = self.post("ras", bank_id=1, amount="50", fee="1", timing="available", day="2024-02-04")
        p = self.view().performance
        self.assertEqual(
            (p.bank_fees, p.broker_fees, p.transfer_fees, p.realized), ("2.00", "1.00", "3.00", "0.00")
        )
        with self.store.access(self.token) as db:
            self.assertEqual(pr.detail(db, withdrawal).event.fee, "0.00")
        self.post("reverse", linked_id=received, description="Undo credit", day="2024-02-05")
        self.post("reverse", linked_id=dep, description="Replace debit", day="2024-02-06")
        self.assertEqual(self.personal_report().expense, "0.00")
        self.check()

    def test_loss_signed_history_zero_basis_and_pending_rules(self):
        self.setup("50", "0")
        ins = self.instrument()
        self.post("opening_holding", instrument_id=ins, quantity="3", carrying_cost="0")
        with self.assertRaises(FinanceError):
            self.trade("sell", ins, "1", "1", {"brokerage": "2"}, timing="pending")
        sale = self.trade("sell", ins, "1", "1", {"brokerage": "2"})
        p = self.view().performance
        self.assertEqual((p.net_sales, p.realized, p.return_percent), ("-1.00", "-1.00", None))
        self.assertEqual(self.view().brokers[0].available, "49.00")
        rev = self.post("reverse", linked_id=sale, description="Correct loss")
        self.check()
        with self.store.access(self.token) as db:
            rows = ir.history(db, trades_only=True).items
            self.assertEqual(
                [(r.event_id, r.quantity, r.net, r.realized, r.trade_charge_total) for r in rows],
                [(rev, "-1", "1.00", "1.00", "-2.00"), (sale, "1", "-1.00", "-1.00", "2.00")],
            )
        self.assertEqual(self.view().performance.realized, "0.00")

    def test_wide_lifetime_charges_and_concurrent_fill_retry(self):
        self.setup("92233720368547758.07", "0")
        ins = self.instrument()
        fee = {"brokerage": "92233720368547758.06"}
        gate = threading.Barrier(2)

        def retry(_):
            gate.wait(timeout=5)
            return self.trade("buy", ins, "1", "0.01", fee, key="concurrent-buy")

        with ThreadPoolExecutor(2) as pool:
            a, b = pool.map(retry, range(2))
        self.assertEqual(a, b)
        for i in range(12):
            if i:
                self.trade("buy", ins, "1", "0.01", fee)
            self.trade("sell", ins, "1", "92233720368547758.07")
        self.assertEqual(self.view().performance.charges.brokerage, "1106804644422573096.72")
        self.check()

    def test_negative_cash_wrong_precision_and_future_fills_fail_without_changes(self):
        self.setup("10", "0")
        ins = self.instrument(qs=2, ps=3)
        before = self.view()
        for q, p, fees in [
            ("1.001", "1", {}),
            ("1", "1.0001", {}),
            ("1", "11", {}),
            ("0", "1", {}),
            ("1", "1", {"gst": "-1"}),
        ]:
            with self.subTest(q=q, p=p, fees=fees), self.assertRaises(FinanceError):
                self.trade("buy", ins, q, p, fees)
        with self.assertRaises(FinanceError):
            self.trade("buy", ins, "1", "1", day="9999-12-31")
        self.assertEqual(self.view(), before)

    def test_unknown_external_fk_blocks_rebuild_without_losing_schema3(self):
        path = self.path.with_name("extension.db")
        before = initialize(path, self.m[:3])
        with connect(path, writable=True) as db:
            db.execute("CREATE TABLE local_extension(event_id INTEGER REFERENCES EVENTS ON DELETE CASCADE)")
        with self.assertRaisesRegex(StorageError, "additional table"):
            migrate(path, self.m)
        self.assertEqual(inspect_database(path, self.m[:3], full=True), before)

    def test_custom_index_rollback_preserves_old_graph(self):
        path = self.path.with_name("extra-index.db")
        before = initialize(path, self.m[:3])
        with connect(path, writable=True) as db:
            db.execute("CREATE INDEX custom_index ON events(recorded_at)")
        with self.assertRaisesRegex(StorageError, "Custom journal"):
            migrate(path, self.m)
        self.assertEqual(inspect_database(path, self.m[:3], full=True), before)
        with connect(path) as db:
            self.assertIsNotNone(
                db.execute("SELECT 1 FROM sqlite_schema WHERE name='custom_index'").fetchone()
            )

    def test_zero_cost_opening_locks_three_decimal_currency_and_preserves_half_even(self):
        path = self.path.with_name("three-decimals.db")
        initialize(path, self.m)
        owner = OwnerStore(path, self.m)
        token, session = owner.setup(
            OwnerSetup(
                username="second.owner",
                password=secrets.token_urlsafe(20),
                setup_token=owner.issue_proof()["setup_token"],
            )
        )
        zeros = self.account_setup.model_dump()
        zeros["wallet_opening"] = "0"
        for bank in zeros["banks"]:
            bank["opening_balance"] = "0"
        with owner.access(token, write=True, csrf=session.csrf_token) as db:
            personal.setup_accounts(db, AccountSetup(**zeros), "zero-opening")
            inv.setup_brokers(
                db,
                BrokerSetup(
                    currency="INR",
                    date="2024-01-01",
                    brokers=[
                        dict(nickname=f"Desk {i}", broker_name=f"Firm {i}", bank_id=i, opening_balance="0")
                        for i in (1, 2)
                    ],
                ),
                "zero-brokers",
            )
            iid = inv.add_instrument(
                db,
                InstrumentInput(
                    name="Fractional ETF", symbol="FRAC", kind="ETF", quantity_scale=3, price_scale=4
                ),
            )
        owner.save_preferences(token, session.csrf_token, PreferenceChanges(currency="KWD"))
        fields = dict(broker_id=1, instrument_id=iid, date="2024-02-01", currency="KWD", quantity="0.500")
        with owner.access(token, write=True, csrf=session.csrf_token) as db:
            inv.post(
                db,
                COMMAND.validate_python(fields | dict(kind="opening_holding", carrying_cost="0")),
                "known-zero-cost",
            )
        with self.assertRaises(OwnerError):
            owner.save_preferences(token, session.csrf_token, PreferenceChanges(currency="JPY"))
        with owner.access(token, write=True, csrf=session.csrf_token) as db:
            inv.post(
                db,
                COMMAND.validate_python(
                    fields | dict(kind="sell", price="1.0010", charges={}, timing="available")
                ),
                "sell-at-half",
            )
            view = ir.dashboard(db)
            self.assertEqual(
                (view.available_funds, view.performance.realized, view.performance.return_percent),
                ("0.500", "0.500", None),
            )
        inspect_database(path, self.m, full=True)
