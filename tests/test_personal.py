import secrets
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from backend import personal
from backend import personal_reads as reads
from backend.contracts import OwnerSetup, PreferenceChanges
from backend.database import initialize, inspect_database, load_migrations, migrate
from backend.journal import FinanceError
from backend.owner import OwnerError, OwnerStore
from backend.personal_models import AccountSetup, BankInfo, CategoryEdit, FinancialCommand
from backend.snapshots import copy_dataset
from backend.storage import StorageError, connect

COMMAND = TypeAdapter(FinancialCommand)


def opening(values=("1000", "200", "0", "100"), currency="INR"):
    return AccountSetup(
        currency=currency,
        opening_date="2024-01-01",
        wallet_opening=values[3],
        banks=[
            {"name": f"Account {i}", "bank_name": f"Bank {i}", "nickname": f"Bank {i}", "opening_balance": v}
            for i, v in enumerate(values[:3], 1)
        ],
    )


class PersonalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "book.sqlite3"
        self.migrations = load_migrations()
        # Upgrade an owned Phase 1 book. No owner reset, financial seed entries or changed identity.
        self.identity = initialize(self.path, self.migrations[:2])
        old = OwnerStore(self.path, self.migrations[:2])
        self.token, self.session = old.setup(
            OwnerSetup(
                username="test.owner",
                password=secrets.token_urlsafe(24),
                setup_token=old.issue_proof()["setup_token"],
            )
        )
        self.assertEqual(migrate(self.path, self.migrations).dataset_id, self.identity.dataset_id)
        self.store = OwnerStore(self.path, self.migrations)

    def tx(self):
        return self.store.access(self.token, write=True, csrf=self.session.csrf_token)

    def onboard(self, values=("1000", "200", "0", "100"), key="opening-test", currency="INR"):
        with self.tx() as db:
            return personal.setup_accounts(db, opening(values, currency), key).event_id

    def post(self, kind, *, key=None, date="2024-02-01", currency="INR", **values):
        data = COMMAND.validate_python(dict(kind=kind, currency=currency, date=date, **values))
        with self.tx() as db:
            return personal.post(db, data, key or secrets.token_hex(12)).event_id

    def report(self, start="2024-01-01", end="2024-12-31"):
        with self.store.access(self.token) as db:
            return reads.dashboard(db, start, end)

    def test_opening_batch_is_atomic_explicit_and_idempotent(self):
        with self.assertRaises(ValidationError):
            AccountSetup.model_validate(opening().model_dump() | {"banks": []})
        with self.assertRaises(FinanceError):
            self.onboard(("1", "2", "3", "-1"))
        with connect(self.path) as db:
            for table in ("events", "cash_accounts", "journal_lines", "command_receipts"):
                self.assertEqual(db.execute(f"SELECT count(*) FROM {table}").fetchone(), (0,))
        first = self.onboard()
        self.assertEqual(self.onboard(("1000.00", "200.0", "0.00", "100")), first)
        with self.assertRaises(FinanceError):
            self.onboard(key="second-opening")
        with self.assertRaises(FinanceError):
            self.onboard(("1", "2", "3", "4"))
        r = self.report()
        self.assertEqual([a.balance for a in r.book.accounts], ["1000.00", "200.00", "0.00", "100.00"])
        self.assertEqual([a.kind for a in r.book.accounts], ["bank"] * 3 + ["wallet"])
        self.assertEqual((r.income, r.expense), ("0.00", "0.00"))

    def test_cash_receipt_withdrawal_spending_and_bank_balances(self):
        self.onboard()
        self.post("income", source_id=1, amount="500", mode="UPI", category_id=10)
        self.post("transfer", source_id=1, destination_id=4, amount="200")
        spend = self.post("expense", source_id=4, mode="Cash", amount="120", category_id=1)
        self.post("refund", linked_id=spend, source_id=4, amount="20")
        r = self.report()
        self.assertEqual((r.income, r.expense, r.net_savings), ("500.00", "100.00", "400.00"))
        self.assertEqual((r.book.accounts[0].balance, r.book.accounts[3].balance), ("1300.00", "200.00"))
        self.post("income", source_id=4, amount="12.30", mode="Cash", category_id=9)
        self.post("transfer", source_id=2, destination_id=4, amount="3.40")
        self.post("transfer", source_id=4, destination_id=3, amount="0.70")
        r = self.report()
        self.assertEqual((r.income, r.expense, r.book.accounts[3].balance), ("512.30", "100.00", "215.00"))
        with self.assertRaises(FinanceError):
            self.post("expense", source_id=4, mode="UPI", amount="1", category_id=1)
        with self.store.access(self.token) as db:
            page = reads.daily_spend(db, source_id=4, limit=2)
            more = reads.daily_spend(db, source_id=4, cursor=page.next_cursor, limit=2)
            self.assertTrue({x.id for x in page.items}.isdisjoint({x.id for x in more.items}))
            row = reads.detail(db, spend).event
            self.assertEqual(
                (row.day, row.month, row.year, row.category), ("Thursday", "February", 2024, "Food")
            )

    def test_duplicate_transfer_race_fees_and_replay_after_state_changes(self):
        self.onboard()
        gate = threading.Barrier(2)
        cmd = dict(source_id=1, destination_id=2, amount="100", fee="1", reference="stmt-123")

        def send(_):
            gate.wait(timeout=5)
            return self.post("transfer", key="payment-intent", **cmd)

        with ThreadPoolExecutor(2) as pool:
            first, second = pool.map(send, range(2))
        self.assertEqual(first, second)
        r = self.report()
        self.assertEqual((r.income, r.expense, r.net_savings), ("0.00", "1.00", "-1.00"))
        self.assertEqual([a.balance for a in r.book.accounts[:2]], ["899.00", "300.00"])
        with self.assertRaises(FinanceError):
            self.post("transfer", **cmd)
        with self.assertRaises(FinanceError):
            self.post("transfer", key="payment-intent", **(cmd | {"fee": "2"}))
        reversal = self.post("reversal", linked_id=first, description="Bank cancelled", key="undo-payment")
        self.assertEqual(
            self.post("reversal", linked_id=first, description="Bank cancelled", key="undo-payment"), reversal
        )
        self.assertEqual(self.post("transfer", key="payment-intent", **(cmd | {"amount": "100.00"})), first)
        self.assertEqual(self.report().expense, "0.00")
        self.post("transfer", **cmd)  # one new effective revision of the same statement occurrence
        self.post("transfer", source_id=2, destination_id=1, amount="100", reference="stmt-123")

    def test_refund_dimensions_and_linked_reversal_caps(self):
        self.onboard()
        with self.tx() as db:
            personal.edit_category(db, CategoryEdit(name="Lunch"), parent_id=1, sub=True)
        spend = self.post(
            "expense",
            source_id=1,
            mode="UPI",
            category_id=1,
            subcategory_id=1,
            amount="100",
            date="2024-01-02",
        )
        refund = self.post(
            "refund", source_id=4, linked_id=spend, amount="80", date="2024-02-01", key="refund-001"
        )
        with self.assertRaises(FinanceError):
            self.post("refund", source_id=4, linked_id=spend, amount="21")
        with self.assertRaises(FinanceError):
            self.post("reversal", linked_id=spend, description="Correction")
        r = self.report("2024-02-01", "2024-02-29")
        self.assertEqual(
            (r.expense, r.categories[0].label, r.payment_modes[0].label), ("-80.00", "Food", "UPI")
        )
        self.assertEqual((r.activity[0].expense, r.activity[3].received), ("-80.00", "80.00"))
        self.post("reversal", linked_id=refund, description="Refund void", date="2024-03-01")
        with self.assertRaises(FinanceError):
            self.post("refund", source_id=4, linked_id=spend, amount="50", date="2024-02-15")
        self.assertEqual(self.report("2024-03-01", "2024-03-31").expense, "80.00")
        with self.tx() as db:
            personal.edit_category(db, CategoryEdit(name="Dining", active=False), item_id=1)
            self.assertEqual(reads.detail(db, spend).event.category, "Food")
        with self.assertRaises(FinanceError):
            self.post("expense", source_id=1, mode="UPI", category_id=1, amount="1")
        self.post("refund", source_id=4, linked_id=spend, amount="100", date="2024-03-02")
        self.assertEqual(self.report().expense, "0.00")

    def test_pending_transfer_and_investment_funding_are_separate_assets(self):
        self.onboard()
        root = self.post("transfer", source_id=1, destination_id=2, amount="100", fee="1", delayed=True)
        self.post("investment", source_id=1, amount="75", reference="BR-12")
        self.post("confirmation", linked_id=root, amount="40", date="2024-02-02")
        final = self.post(
            "confirmation", linked_id=root, amount="60", date="2024-02-03", key="confirmation-final"
        )
        self.assertEqual(
            self.post(
                "confirmation", linked_id=root, amount="60.00", date="2024-02-03", key="confirmation-final"
            ),
            final,
        )
        with self.assertRaises(FinanceError):
            self.post("confirmation", linked_id=root, amount="1", date="2024-02-04")
        first = self.report(end="2024-02-02")
        last = self.report()
        self.assertEqual(
            (first.book.transfer_in_transit, first.book.accounts[1].balance), ("60.00", "240.00")
        )
        self.assertEqual((last.book.transfer_in_transit, last.book.accounts[1].balance), ("0.00", "300.00"))
        self.assertEqual(
            (last.book.accounts[0].balance, last.book.investment_funding, last.expense, last.income),
            ("824.00", "75.00", "1.00", "0.00"),
        )
        inspect_database(self.path, self.migrations, full=True)

    def test_receipt_reference_and_per_transfer_cap_survive_partial_reversal(self):
        self.onboard()
        root = self.post("transfer", source_id=1, destination_id=2, amount="100", delayed=True)
        self.post("transfer", source_id=1, destination_id=2, amount="100", delayed=True)
        args = dict(linked_id=root, amount="30", date="2024-02-02", reference="credit-01")
        credit = self.post("confirmation", **args)
        with self.assertRaises(FinanceError):
            self.post("confirmation", **args)
        self.post("reversal", linked_id=credit, description="Credit voided", date="2024-03-01")
        with self.assertRaises(FinanceError):
            self.post("confirmation", linked_id=root, amount="80", date="2024-02-03")
        self.post("confirmation", linked_id=root, amount="100", date="2024-03-02", reference="credit-01")
        with self.assertRaises(FinanceError):
            self.post("confirmation", linked_id=root, amount="1", date="2024-03-03")
        self.assertEqual(self.report().book.transfer_in_transit, "100.00")
        inspect_database(self.path, self.migrations, full=True)

    def test_currency_change_racing_first_post_cannot_reinterpret_the_amount(self):
        self.onboard(("0", "0", "0", "0"))
        gate = threading.Barrier(2)

        def compete(action):
            gate.wait(timeout=5)
            try:
                if action == "post":
                    self.post("income", source_id=4, mode="Cash", category_id=10, amount="10.01")
                else:
                    self.store.save_preferences(
                        self.token, self.session.csrf_token, PreferenceChanges(currency="JPY")
                    )
                return action
            except (OwnerError, FinanceError):
                return "conflict"

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(compete, ["post", "currency"]))
        self.assertEqual(results.count("conflict"), 1)
        r = self.report()
        self.assertEqual((r.book.currency, r.income), ("INR", "10.01") if "post" in results else ("JPY", "0"))
        inspect_database(self.path, self.migrations, full=True)

    def test_backdating_and_concurrent_spends_cannot_overdraw(self):
        self.onboard(("100", "0", "0", "0"))
        self.post("expense", source_id=1, mode="UPI", category_id=2, amount="90", date="2024-02-10")
        self.post("income", source_id=1, mode="UPI", category_id=10, amount="100", date="2024-03-01")
        with self.assertRaises(FinanceError):
            self.post("transfer", source_id=1, destination_id=2, amount="10", fee="1")
        gate = threading.Barrier(2)

        def spend(_):
            gate.wait(timeout=5)
            try:
                self.post(
                    "expense", source_id=1, mode="Debit Card", category_id=2, amount="110", date="2024-03-02"
                )
                return True
            except FinanceError:
                return False

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(spend, range(2)), [True, False])
        self.assertEqual(self.report().book.accounts[0].balance, "0.00")

    def test_currency_zero_openings_corrective_adjustments_archive_and_precision(self):
        self.onboard(("0", "0", "0", "0"))
        self.store.save_preferences(self.token, self.session.csrf_token, PreferenceChanges(currency="KWD"))
        self.post(
            "adjustment", source_id=1, amount="1.001", currency="KWD", description="Statement reconciliation"
        )
        self.assertTrue(self.store.session(self.token).currency_locked)
        with self.assertRaises(OwnerError):
            self.store.save_preferences(
                self.token, self.session.csrf_token, PreferenceChanges(currency="INR")
            )
        self.post("adjustment", source_id=1, amount="-0.001", currency="KWD", description="Count correction")
        with self.assertRaises(FinanceError):
            self.post("adjustment", source_id=1, amount="0.0001", currency="KWD", description="Too precise")
        with self.tx() as db:
            personal.edit_bank(
                db, 1, BankInfo(name="Former account", bank_name="Bank 1", nickname="Retired", active=False)
            )
        with self.assertRaises(FinanceError):
            self.post("transfer", source_id=1, destination_id=4, amount="1", currency="KWD")
        r = self.report()
        self.assertEqual((r.income, r.expense, r.book.accounts[0].balance), ("0.000", "0.000", "1.000"))

    def test_linked_failure_rolls_back_event_lines_occurrence_and_receipt(self):
        self.onboard()
        with connect(self.path, writable=True) as db:
            db.execute(
                "CREATE TRIGGER inject_failure BEFORE INSERT ON journal_lines WHEN NEW.code='bank:2' BEGIN SELECT RAISE(ABORT,'injected'); END"
            )
        cmd = dict(source_id=1, destination_id=2, amount="10", reference="retry-42")
        with self.assertRaises(sqlite3.IntegrityError):
            self.post("transfer", key="retry-same", **cmd)
        with connect(self.path, writable=True) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone(), (4,))
            self.assertEqual(db.execute("SELECT count(*) FROM source_occurrences").fetchone(), (0,))
            self.assertEqual(db.execute("SELECT count(*) FROM command_receipts").fetchone(), (1,))
            db.execute("DROP TRIGGER inject_failure")
        event = self.post("transfer", key="retry-same", **cmd)
        backup = self.path.with_name("saved.db")
        copy_dataset(self.path, backup, self.migrations)
        self.assertEqual(
            inspect_database(backup, self.migrations, full=True).dataset_id, self.identity.dataset_id
        )
        with connect(backup) as db:
            self.assertEqual(
                db.execute(
                    "SELECT sum(minor),count(*) FROM journal_lines WHERE event_id=?", (event,)
                ).fetchone(),
                (0, 2),
            )

    def test_wide_reports_and_signed_limits_do_not_round_or_overflow(self):
        self.onboard(("0", "0", "0", "0"))
        for slot in (1, 2):
            self.post("income", source_id=slot, mode="UPI", category_id=10, amount="92233720368547758.07")
        self.assertEqual(self.report().income, "184467440737095516.14")
        with self.assertRaises(FinanceError):
            self.post("income", source_id=1, mode="UPI", category_id=10, amount="0.01")
        with self.assertRaises(FinanceError):
            self.post("transfer", source_id=1, destination_id=3, amount="92233720368547758.07", fee="0.01")
        with self.assertRaises(FinanceError):
            self.post("adjustment", source_id=1, amount="-92233720368547758.08", description="Not reversible")

    def test_distinct_identical_expenses_are_valid_and_posted_history_is_immutable(self):
        self.onboard()
        entry = dict(source_id=1, mode="UPI", category_id=1, amount="2.50")
        one = self.post("expense", **entry)
        two = self.post("expense", **entry)
        self.assertNotEqual(one, two)
        with connect(self.path, writable=True) as db:
            for sql in (
                "UPDATE events SET amount_minor=1 WHERE id=?",
                "DELETE FROM events WHERE id=?",
                "INSERT OR REPLACE INTO events SELECT * FROM events WHERE id=?",
                "DELETE FROM journal_lines WHERE event_id=?",
                "INSERT OR REPLACE INTO journal_lines VALUES(?,'expense',1)",
                "DELETE FROM command_receipts WHERE event_id=?",
            ):
                with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                    db.execute(sql, (one,))
        self.assertEqual(self.report().expense, "5.00")
        inspect_database(self.path, self.migrations, full=True)

    def test_subcategory_parent_guard_and_preserved_history_after_renaming(self):
        self.onboard()
        entry = dict(kind="expense", source_id=4, mode="Cash", amount="1.20", subcategory_id=1)
        with self.tx() as db:
            personal.edit_category(db, CategoryEdit(name="Groceries"), parent_id=1, sub=True)
        with self.assertRaises(FinanceError):
            self.post(**entry, category_id=2)
        original = self.post(**entry, category_id=1)
        with self.tx() as db:
            personal.edit_category(db, CategoryEdit(name="Meals"), item_id=1)
            personal.edit_category(db, CategoryEdit(name="Market", active=False), item_id=1, sub=True)
            detail = reads.detail(db, original).event
            self.assertEqual((detail.category, detail.subcategory), ("Food", "Groceries"))
        with self.assertRaises(FinanceError):
            self.post(**entry, category_id=1)
        self.assertEqual(self.report().categories[0].label, "Meals")

    def test_concurrent_onboarding_creates_four_sources_once(self):
        gate = threading.Barrier(2)

        def setup(_):
            gate.wait(timeout=5)
            return self.onboard()

        with ThreadPoolExecutor(2) as pool:
            a, b = pool.map(setup, range(2))
        self.assertEqual(a, b)
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM cash_accounts").fetchone(), (4,))
            self.assertEqual(db.execute("SELECT count(*) FROM command_receipts").fetchone(), (1,))

    def test_full_check_rejects_balanced_but_wrong_journal_before_publishing_backup(self):
        self.onboard()
        evt = self.post("expense", source_id=1, mode="UPI", category_id=1, amount="10")
        with connect(self.path, writable=True) as db:
            # Simulate a damaged/mistakenly rebuilt header; the journal legs still sum to zero.
            db.execute("DROP TRIGGER posted_event_update")
            db.execute("UPDATE events SET amount_minor=2000 WHERE id=?", (evt,))
        out = self.path.with_name("broken-backup.db")
        with self.assertRaisesRegex(StorageError, "reconcile"):
            copy_dataset(self.path, out, self.migrations)
        self.assertFalse(out.exists())
