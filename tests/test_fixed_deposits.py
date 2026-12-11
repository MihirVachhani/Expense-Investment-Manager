import secrets

from product_fixture import ProductCase

from backend import personal_reads
from backend.database import inspect_database
from backend.fd_models import FDCommand, FDTerms
from backend.fixed_deposits import fd_dashboard, open_fd, post_fd
from backend.journal import FinanceError
from backend.snapshots import copy_dataset


class FixedDepositTests(ProductCase):
    def open(self, **kw):
        v = FDTerms(
            **(
                dict(
                    currency="INR",
                    name="Deposit",
                    reference="FD-1",
                    bank="Issuer",
                    bank_id=1,
                    principal="10000",
                    start_date="2023-01-01",
                    maturity_date="2024-01-01",
                    rate="8",
                    interest_type="simple",
                    treatment="at_maturity",
                    day_count="ACT/365F",
                    anchor="unknown",
                    stub="unknown",
                    rounding="final",
                )
                | kw
            )
        )
        with self.tx() as db:
            return open_fd(db, v, "opening-" + v.reference)

    def post(self, action, day, ref, *, key=None, **kw):
        v = FDCommand(**(dict(action=action, currency="INR", date=day, reference=ref, tax_kind="none") | kw))
        with self.tx() as db:
            return post_fd(db, 1, v, key or secrets.token_hex(12))

    def view(self, day):
        with self.read() as db:
            return fd_dashboard(db, day)

    def test_open_mature_reversal_and_restore(self):
        original = self.open(quote="10850", quote_basis="gross")
        self.assertEqual(original, self.open(quote="10850", quote_basis="gross"))
        with self.read() as db:
            personal = personal_reads.dashboard(db, "2023-01-01", "2023-12-31")
            self.assertEqual((personal.expense, personal.book.accounts[0].balance), ("0.00", "90000.00"))
        d = self.view("2023-04-01").deposits[0]
        self.assertEqual(
            (d.estimated_accrued, d.estimated_maturity, d.quoted_maturity, d.days_remaining),
            ("197.26", "10800.00", "10850.00", 275),
        )
        self.post(
            "accrue", "2023-06-01", "A1", gross="200", period_start="2023-01-01", period_end="2023-06-01"
        )
        with self.assertRaises(FinanceError):
            self.post("mature", "2023-12-31", "early", cash="10800", gross="600")
        self.assertEqual(self.view("2024-01-02").deposits[0].status, "Due")
        event = self.post(
            "mature",
            "2024-01-02",
            "m1",
            cash="10790",
            withheld="10",
            tax_kind="recoverable",
            gross="600",
            key="maturity-1",
        )
        self.assertEqual(
            event,
            self.post(
                "mature",
                "2024-01-02",
                "m1",
                cash="10790",
                withheld="10",
                tax_kind="recoverable",
                gross="600",
                key="maturity-1",
            ),
        )
        with self.assertRaises(FinanceError):
            self.post("mature", "2024-01-02", "m2", cash="10790", gross="790")
        d = self.view("2024-01-03").deposits[0]
        self.assertEqual(
            (d.status, d.earned, d.actual_maturity, d.unpaid_interest, d.carrying_principal),
            ("Settled", "800.00", "10790.00", "0.00", "0.00"),
        )
        self.post("reverse", "2024-01-04", "fix", linked_id=event.event_id, description="Statement corrected")
        d = self.view("2024-01-05").deposits[0]
        self.assertEqual(
            (d.status, d.earned, d.unpaid_interest, d.carrying_principal),
            ("Due", "200.00", "200.00", "10000.00"),
        )
        copy_dataset(self.path, self.path.with_name("snap.db"), self.m)

    def test_month_end_stub_and_rounding(self):
        kw = dict(
            principal="100.50",
            rate="12",
            start_date="2024-01-31",
            maturity_date="2024-03-15",
            day_count="scheduled",
            interest_type="compound",
            treatment="reinvest",
            frequency=12,
            anchor="month_end",
            stub="proportional",
        )
        self.open(**kw, rounding="each_period")
        self.open(**kw, rounding="final", reference="FD-2")
        self.open(**(kw | {"stub": "unknown"}), reference="FD-3", quote="102", quote_basis="net")
        ds = self.view("2024-03-16")
        self.assertEqual([d.estimated_maturity for d in ds.deposits], ["101.99", "102.00", None])
        self.assertIsNone(ds.estimated_maturity)
        self.assertEqual(ds.unknown_estimates, 1)
        self.post(
            "accrue", "2024-02-29", "interest", gross="1", period_start="2024-01-31", period_end="2024-02-29"
        )
        self.post("capitalize", "2024-02-29", "capital", gross="1")
        d = self.view("2024-02-29").deposits[0]
        self.assertEqual((d.carrying_principal, d.earned, d.unpaid_interest), ("101.50", "1.00", "0.00"))
        inspect_database(self.path, self.m, full=True)

    def test_compound_final_balance_rounding_and_withheld_capitalization(self):
        terms = dict(
            principal="1.05",
            rate="10",
            interest_type="compound",
            day_count="scheduled",
            treatment="reinvest",
            frequency=1,
            anchor="same_day",
            stub="proportional",
        )
        self.open(**terms)
        self.open(**terms, reference="second", rounding="each_period")
        self.assertEqual([d.original_estimate for d in self.view("2024-01-01").deposits], ["1.16", "1.15"])
        self.post(
            "accrue", "2024-01-01", "earned", gross="0.11", period_start="2023-01-01", period_end="2024-01-01"
        )
        self.post(
            "capitalize", "2024-01-01", "capitalized", gross="0.11", withheld="0.01", tax_kind="recoverable"
        )
        d = self.view("2024-01-01").deposits[0]
        self.assertEqual((d.carrying_principal, d.earned, d.unpaid_interest), ("1.15", "0.11", "0.00"))
        self.post("mature", "2024-01-01", "actual", cash="1.15")
        self.assertEqual(self.view("2024-01-02").deposits[0].earned, "0.11")
        inspect_database(self.path, self.m, full=True)

    def test_simple_payout_and_withholding_clear_once(self):
        self.open(
            rate="3.65",
            treatment="periodic_payout",
            frequency=2,
            anchor="same_day",
            stub="proportional",
            rounding="each_period",
        )
        self.assertEqual(self.view("2023-02-01").deposits[0].estimated_maturity, "10184.00")
        self.post(
            "accrue",
            "2023-07-01",
            "interest",
            gross="100",
            period_start="2023-01-01",
            period_end="2023-07-01",
        )
        self.assertEqual(self.view("2023-07-01").deposits[0].estimated_maturity, "10284.00")
        self.post("payout", "2023-07-01", "coupon", gross="100", cash="90", withheld="10", tax_kind="expense")
        with self.assertRaises(FinanceError):
            self.post("payout", "2023-07-01", "again", gross="1", cash="1")
        d = self.view("2023-08-01").deposits[0]
        self.assertEqual((d.earned, d.unpaid_interest, d.carrying_principal), ("100.00", "0.00", "10000.00"))
        self.assertEqual(d.estimated_maturity, "10184.00")

    def test_leap_day_manual_quote_and_overdraft(self):
        self.open(principal="3650", rate="10.25", start_date="2024-02-28", maturity_date="2024-03-01")
        self.assertEqual(
            [self.view(d).deposits[0].estimated_accrued for d in ("2024-02-28", "2024-02-29", "2024-03-05")],
            ["0.00", "1.02", "2.05"],
        )
        self.open(
            reference="manual",
            interest_type="manual",
            rate=None,
            rounding="unknown",
            treatment="unknown",
            day_count="unknown",
            quote="10100",
            quote_basis="unknown",
        )
        manual = next(d for d in self.view("2024-03-05").deposits if d.terms.reference == "manual")
        self.assertIsNone(manual.estimated_interest)
        self.assertEqual(manual.quoted_maturity, "10100.00")
        with self.assertRaises(FinanceError):
            self.open(reference="too-large", principal="200000")
        self.assertEqual(len(self.view("2024-03-05").deposits), 2)

    def test_quote_does_not_block_earlier_cash_and_principal_cannot_be_tax(self):
        self.open(treatment="periodic_payout", frequency=2, anchor="same_day", stub="proportional")
        self.post("quote", "2023-10-01", "quote", quote="10820", quote_basis="gross")
        ac1 = self.post(
            "accrue", "2023-03-01", "jan", gross="40", period_start="2023-01-01", period_end="2023-02-01"
        )
        ac2 = self.post(
            "accrue", "2023-03-02", "feb", gross="60", period_start="2023-02-01", period_end="2023-03-01"
        )
        with self.assertRaises(FinanceError):
            self.post("payout", "2023-04-01", "ambiguous", gross="60", cash="60")
        self.post(
            "payout",
            "2023-04-01",
            "pay",
            gross="70",
            cash="70",
            new_interest="10",
            allocations=[dict(accrual_id=ac2.event_id, amount="60")],
        )
        d = self.view("2023-12-31").deposits[0]
        self.assertEqual(d.open_accruals, {str(ac1.event_id): "40.00"})
        self.assertEqual(d.earned, "110.00")
        self.post("evidence", "2024-01-01", "net-only", cash="10100")
        self.assertEqual(self.view("2024-01-02").deposits[0].status, "Due")
        with self.assertRaises(FinanceError):
            self.post(
                "mature", "2024-01-02", "bad-tax", gross="0", cash="0", withheld="10040", tax_kind="expense"
            )
        inspect_database(self.path, self.m, full=True)
