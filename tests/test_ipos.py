import secrets
import threading
from concurrent.futures import ThreadPoolExecutor

from product_fixture import ProductCase

from backend import investment_reads, investments, ipo_reads, ipos, personal_reads
from backend.database import inspect_database
from backend.investment_models import BrokerReverse, BrokerSetup, Buy, Charges, Sell
from backend.ipo_models import ApplicationInput, ExternalFill, FriendReceipt, IPOCommand, OfferInput
from backend.journal import FinanceError
from backend.snapshots import copy_dataset
from backend.storage import connect


class IPOTests(ProductCase):
    def setUp(self):
        super().setUp()
        with self.tx() as db:
            investments.setup_brokers(
                db,
                BrokerSetup(
                    currency="INR",
                    date="2020-01-01",
                    brokers=[
                        dict(
                            nickname=f"Demat {i}",
                            broker_name=f"Broker {i}",
                            bank_id=i,
                            opening_balance="1000",
                        )
                        for i in (1, 2)
                    ],
                ),
                "broker-opening",
            )
            self.offer = ipos.create_offer(
                db,
                OfferInput(
                    name="Issue One",
                    currency="INR",
                    instrument=dict(
                        name="Issue One", symbol="ONE", kind="Stock", quantity_scale=0, price_scale=2
                    ),
                    open_date="2024-01-01",
                    close_date="2024-01-03",
                    allotment_date="2024-01-04",
                    listing_date="2024-01-08",
                    band_low="190",
                    band_high="197",
                    lot_size=38,
                ),
            )

    def apply(self, friend=None, ref="APP1", broker=1, rail="lien", **overrides):
        v = ApplicationInput(
            **(
                dict(
                    currency="INR",
                    offer_id=self.offer,
                    ownership="friend_receivable" if friend else "self",
                    friend=friend,
                    broker_id=None if friend else broker,
                    apply_account="External desk" if friend else None,
                    external_payment_account="External bank" if friend else None,
                    bank_id=1,
                    rail=rail,
                    date="2024-01-02",
                    applied_lots=2,
                    ipo_price="14972",
                    value="15000" if friend else None,
                    reference=ref,
                )
                | overrides
            )
        )
        with self.tx() as db:
            eid = ipos.create_application(db, v, secrets.token_hex(10)).event_id
            return db.execute("SELECT id FROM ipo_applications WHERE opening_event=?", (eid,)).fetchone()[0]

    def post(self, aid, k, day="2024-01-04", key=None, ref=None, **kw):
        v = IPOCommand(action=k, currency="INR", date=day, reference=ref or secrets.token_hex(8), **kw)
        with self.tx() as db:
            return ipos.post(db, aid, v, key or secrets.token_hex(12)).event_id

    def receipt(self, splits, total, ref, day="2024-01-10", key=None):
        v = FriendReceipt(currency="INR", date=day, bank_id=2, reference=ref, amount=total, splits=splits)
        with self.tx() as db:
            return ipos.receipt(db, v, key or secrets.token_hex(12)).event_id

    def view(self, aid, end=None):
        with self.read() as db:
            return next(a for a in ipo_reads.dashboard(db, end).applications if a.id == aid)

    def bank(self, day=None):
        with self.read() as db:
            return personal_reads.accounts(db, day).accounts[0]

    def check(self):
        inspect_database(self.path, self.m, full=True)

    def test_one_friend_two_ipos_separate_advances_and_split_components(self):
        with self.tx() as db:
            other = ipos.create_offer(
                db,
                OfferInput(
                    name="Another issue",
                    currency="INR",
                    instrument=dict(
                        name="Another stock", symbol="TWO", kind="Stock", quantity_scale=0, price_scale=2
                    ),
                    open_date="2024-01-01",
                    close_date="2024-01-05",
                    band_low="90",
                    band_high="100",
                    lot_size=100,
                ),
            )
        a = self.apply("Repeat applicant")
        b = self.apply("repeat applicant", offer_id=other, ref="next-issue", ipo_price="10000", value="10000")
        self.post(a, "advance", amount="15000")
        self.post(b, "advance", amount="10000")
        self.receipt(
            [dict(app_id=a, principal="15000", profit="3000", entitlement="3000", final=True)],
            "18000",
            "full-statement",
        )
        v = self.view(a)
        self.assertEqual(
            (v.allotment_status, v.settlement_status, v.value, v.ipo_price),
            ("Pending", "Completed", "15000.00", "14972.00"),
        )
        last = v.history[-1]
        self.assertEqual(
            (
                last.settlement_components["Principal returned"],
                last.settlement_components["Profit received"],
                last.principal_due_after,
                last.profit_due_after,
            ),
            ("15000.00", "3000.00", "0.00", "0.00"),
        )
        with self.read() as db:
            report = ipo_reads.dashboard(db)
            self.assertEqual(
                (report.counts["applications"], report.by_friend), (2, {"Repeat applicant": "10000.00"})
            )
            self.assertEqual(len(report.issue_summaries), 2)
        self.check()

    def test_reference_ownership_outcome_chronology_and_stale_owner_sale(self):
        aid = self.apply(ipo_price="200", applied_lots=1)
        self.post(aid, "fund", amount="200", day="2024-01-02")
        attrs = dict(
            outcome="Allotted",
            lots=1,
            quantity="2",
            unit_price="100",
            payment_timing="confirmed",
            broker_reference="custody-unique",
        )
        with self.assertRaises(FinanceError):
            self.post(aid, "outcome", day="2024-01-02", **attrs)
        acq = self.post(aid, "outcome", ref="bank-movement", **attrs)
        with self.assertRaises(FinanceError), self.tx() as db:
            investments.post(
                db,
                Buy(
                    kind="buy",
                    broker_id=1,
                    instrument_id=1,
                    currency="INR",
                    date="2024-01-05",
                    quantity="2",
                    price="100",
                    charges=Charges(),
                    reference="CUSTODY-UNIQUE",
                ),
                "duplicate-acquisition",
            )
        sale = dict(
            linked_id=acq, quantity="1", unit_price="105", sale_timing="available", expected_revision=acq
        )
        eid = self.post(aid, "sale", day="2024-01-08", key="sale-original", ref="actual-fill", **sale)
        self.assertEqual(
            self.post(aid, "sale", day="2024-01-08", key="sale-original", ref="actual-fill", **sale), eid
        )
        with self.assertRaises(FinanceError):
            self.post(aid, "sale", day="2024-01-09", **sale)
        with self.assertRaises(FinanceError):
            self.post(aid, "listing", day="2024-01-09", unit_price="199")
        with self.tx() as db:
            investments.post(
                db,
                BrokerReverse(
                    kind="reverse",
                    broker_id=1,
                    linked_id=eid,
                    date="2024-01-09",
                    currency="INR",
                    description="Wrong fill",
                ),
                "reverse-sale",
            )
        self.assertEqual((self.view(aid).total_profit, self.view(aid).remaining_quantity), ("0.00", "2"))
        self.post(aid, "reverse", day="2024-01-10", linked_id=acq, description="Correct allotment")
        self.assertEqual(self.view(aid).allotment_status, "Pending")
        self.check()

    def test_correct_original_after_close_without_rewriting_earlier_reports(self):
        aid = self.apply("Friend A", ref="unchanged-ref")
        opening = self.view(aid).history[0].event_id
        sent = self.post(aid, "advance", day="2024-01-05", amount="1000")
        self.post(aid, "reverse", day="2024-01-06", linked_id=sent, description="Wrong source")
        self.post(aid, "reverse", day="2024-01-06", linked_id=opening, description="Correct original amount")
        changed = self.apply(
            "Friend A", ref="unchanged-ref", replaces_id=aid, correction_date="2024-01-07", value="15100"
        )
        self.assertEqual(self.view(changed).replaces_id, aid)
        with self.read() as db:
            old = ipo_reads.dashboard(db, "2024-01-05")
            self.assertEqual((old.counts["applications"], old.applications[0].value), (1, "15000.00"))
            self.assertEqual(ipo_reads.dashboard(db, "2024-01-06").counts["applications"], 0)
            now = ipo_reads.dashboard(db)
            self.assertEqual(now.counts["applications"], 1)
        self.check()

    def test_external_occurrences_across_applications_and_asof_rebooking(self):
        a = self.apply("Friend A", ref="one")
        b = self.apply(
            "friend a", ref="two", apply_account="EXTERNAL DESK", external_payment_account="external bank"
        )
        for aid in (a, b):
            self.post(aid, "advance", amount="15000")
        self.post(a, "fund", amount="14972", ref="payment-1")
        with self.assertRaises(FinanceError):
            self.post(b, "fund", amount="14972", ref="PAYMENT-1")
        self.post(b, "fund", amount="14972", ref="payment-2")
        for aid in (a, b):
            self.post(
                aid,
                "outcome",
                outcome="Allotted",
                lots=2,
                quantity="76",
                unit_price="197",
                payment_timing="confirmed",
            )
        fill = self.post(a, "sale", day="2024-01-08", ref="external-fill", quantity="1", unit_price="210")
        self.post(a, "reverse", day="2024-01-15", linked_id=fill, description="Wrong application")
        with self.assertRaises(FinanceError):
            self.post(b, "sale", day="2024-01-10", ref="EXTERNAL-FILL", quantity="1", unit_price="210")
        self.post(b, "sale", day="2024-01-15", ref="EXTERNAL-FILL", quantity="1", unit_price="210")
        self.check()
        with self.read() as db:
            self.assertEqual(ipo_reads.dashboard(db, "2024-01-10").totals["realized_deal_profit"], "13.00")

    def test_completed_requires_originals_and_profit_reconciliation(self):
        aid = self.apply("Friend A")
        self.post(aid, "advance", amount="10000")
        self.post(aid, "outcome", outcome="Cancelled")
        self.receipt(
            [dict(app_id=aid, principal="10000", profit="0", entitlement="500", final=True)], "10000", "r1"
        )
        with self.read() as db:
            self.assertEqual(ipo_reads.dashboard(db).friend_profit_due, {"Friend A": "500.00"})
        self.receipt([dict(app_id=aid, principal="0", profit="500")], "500", "r2")
        v = self.view(aid)
        self.assertEqual((v.value_difference, v.settlement_status), ("5000.00", "Reconcile original Value"))
        self.check()

    def test_backup_detects_corrupt_external_fill_even_without_cash_legs(self):
        aid = self.apply("Friend A")
        self.post(aid, "advance", amount="15000")
        self.post(aid, "fund", amount="14972")
        self.post(
            aid,
            "outcome",
            outcome="Allotted",
            lots=2,
            quantity="76",
            unit_price="197",
            payment_timing="confirmed",
        )
        eid = self.post(aid, "sale", day="2024-01-08", quantity="1", unit_price="210")
        with connect(self.path, writable=True) as db:
            db.execute("DROP TRIGGER ipo_line_update")
            db.execute("UPDATE ipo_lines SET amount=amount*10 WHERE event_id=?", (eid,))
        from backend.storage import StorageError

        out = self.path.with_name("bad.db")
        with self.assertRaises(StorageError):
            copy_dataset(self.path, out, self.m)
        self.assertFalse(out.exists())

    def test_lien_partial_allotment_payable_and_release(self):
        a = self.apply(broker=2)
        self.post(a, "fund", day="2024-01-02", amount="14972")
        b = self.bank()
        self.assertEqual((b.balance, b.available, b.blocked), ("100000.00", "85028.00", "14972.00"))
        acquisition = self.post(
            a,
            "outcome",
            outcome="Allotted",
            lots=1,
            quantity="38",
            unit_price="197",
            payment_timing="awaiting_debit",
        )
        self.assertEqual(self.view(a).unpaid_allotment, "7486.00")
        self.assertEqual(self.bank().balance, "100000.00")
        with self.assertRaises(FinanceError):
            self.post(a, "refund", amount="7486.01")
        self.post(a, "refund", amount="7486")
        self.post(a, "pay", day="2024-01-05", amount="7486")
        v = self.view(a)
        self.assertEqual((v.blocked, v.refund_amount, v.settlement_status), ("0.00", "7486.00", "Completed"))
        self.assertEqual(self.bank().available, "92514.00")
        self.assertEqual(self.bank("2024-01-04").balance, "100000.00")
        with self.read() as db:
            report = investment_reads.dashboard(db)
            p = report.positions[0]
            self.assertEqual(
                (p.broker_id, p.ipo_quantity, p.remaining_cost, p.acquisitions[0].event_id),
                (2, "38", "7486.00", acquisition),
            )
            self.assertEqual(report.available_funds, "2000.00")
            p = personal_reads.dashboard(db, "2024-01-01", "2024-01-31")
            self.assertEqual((p.income, p.expense, p.activity[0].paid), ("0.00", "0.00", "7486.00"))
        self.check()

    def test_predebit_nonallotment_actual_refund_and_cancel(self):
        a = self.apply(rail="predebit")
        b = self.apply(ref="APP2", broker=2)
        self.post(a, "fund", amount="14972")
        self.post(a, "outcome", outcome="Not Allotted")
        self.assertEqual(self.bank().balance, "85028.00")
        with self.assertRaises(FinanceError):
            self.post(
                a,
                "outcome",
                outcome="Allotted",
                lots=1,
                quantity="38",
                unit_price="197",
                payment_timing="confirmed",
            )
        self.post(a, "refund", amount="5000")
        self.post(a, "refund", amount="9972")
        self.post(b, "outcome", outcome="Cancelled")
        self.assertEqual(self.bank().balance, "100000.00")
        self.assertEqual(self.view(b).allotment_status, "Cancelled")
        self.check()

    def test_friend_originals_partial_repayments_final_and_duplicate_race(self):
        a = self.apply("Friend A")
        self.post(a, "advance", amount="10000")
        self.post(a, "advance", amount="5000")
        self.post(a, "fund", amount="14972")
        self.post(a, "outcome", outcome="Not Allotted")
        self.post(a, "refund", amount="14972")
        self.assertEqual(self.bank().balance, "85000.00")
        self.post(a, "entitle", entitlement="3000", final=True)
        split = [dict(app_id=a, principal="6000", profit="500")]
        gate = threading.Barrier(2)

        def pay(_):
            gate.wait(timeout=5)
            return self.receipt(split, "6500", "receipt-1", key="receipt-command-1")

        with ThreadPoolExecutor(2) as pool:
            first, again = pool.map(pay, range(2))
        self.assertEqual(first, again)
        v = self.view(a)
        self.assertEqual(
            (v.outstanding_principal, v.outstanding_profit, v.settlement_status),
            ("9000.00", "2500.00", "Partially settled"),
        )
        with self.assertRaises(FinanceError):
            self.receipt(split, "6500", "receipt-1")
        with self.assertRaises(FinanceError):
            self.receipt([dict(app_id=a, principal="9000.01", profit="2500")], "11500.01", "bad")
        self.receipt(
            [dict(app_id=a, principal="9000", profit="2500", entitlement="3000", final=True)],
            "11500",
            "receipt-2",
        )
        v = self.view(a)
        self.assertEqual(
            (
                v.ipo_price,
                v.value,
                v.advanced,
                v.outstanding_principal,
                v.profit_received,
                v.outstanding_profit,
                v.settlement_status,
            ),
            ("14972.00", "15000.00", "15000.00", "0.00", "3000.00", "0.00", "Completed"),
        )
        with self.read() as db:
            self.assertFalse(investment_reads.dashboard(db).positions)
            r = personal_reads.dashboard(db, "2024-01-01", "2024-02-01")
            self.assertEqual((r.book.accounts[1].balance, r.income, r.expense), ("118000.00", "0.00", "0.00"))
        self.check()
        copy_dataset(self.path, self.path.with_name("ipo-backup.db"), self.m)

    def test_owned_ipo_sales_share_one_fill_but_not_two_cost_methods(self):
        a = self.apply(ipo_price="200", applied_lots=1)
        with self.tx() as db:
            investments.post(
                db,
                Buy(
                    kind="buy",
                    broker_id=1,
                    currency="INR",
                    date="2024-01-02",
                    instrument_id=1,
                    quantity="2",
                    price="50",
                    charges=Charges(),
                ),
                "regular-fill",
            )
        self.post(a, "fund", amount="200")
        acq = self.post(
            a,
            "outcome",
            outcome="Allotted",
            lots=1,
            quantity="2",
            unit_price="100",
            payment_timing="confirmed",
        )
        self.post(a, "listing", day="2024-01-08", unit_price="150")
        self.assertIsNone(self.view(a).selling_price)
        self.assertEqual(self.view(a).total_profit, "0.00")
        self.post(
            a,
            "sale",
            day="2024-01-09",
            quantity="1",
            unit_price="120",
            fees="0.10",
            sale_timing="available",
            linked_id=acq,
        )
        with self.tx() as db:
            investments.post(
                db,
                Sell(
                    kind="sell",
                    broker_id=1,
                    currency="INR",
                    date="2024-01-10",
                    instrument_id=1,
                    quantity="1",
                    price="120",
                    charges=Charges(other="0.10"),
                    timing="available",
                    sources=[dict(acquisition_id=acq, quantity="1")],
                ),
                "broker-final-sale",
            )
        v = self.view(a)
        self.assertEqual(
            (
                v.remaining_quantity,
                v.listing_price,
                v.selling_price,
                v.profit,
                v.total_profit,
                v.portfolio_profit,
            ),
            ("0", "150.00", "120.00", "19.90", "39.80", "89.80"),
        )
        with self.read() as db:
            self.assertEqual(investment_reads.dashboard(db).performance.realized, "89.80")
        self.check()
        self.assertEqual(self.view(a, "2024-01-09").remaining_quantity, "1")
        with self.assertRaises(FinanceError):
            self.post(a, "reverse", day="2024-01-11", linked_id=acq, description="Already sold")

    def test_friend_external_fills_multi_application_receipt_and_multiple_friends(self):
        a, b, c = self.apply("Friend A"), self.apply("Friend A", ref="app-2"), self.apply("Friend B")
        for aid in (a, b, c):
            self.post(aid, "advance", amount="15000")
            self.post(aid, "fund", amount="14972")
            self.post(
                aid,
                "outcome",
                outcome="Allotted",
                lots=2,
                quantity="76",
                unit_price="197",
                payment_timing="confirmed",
            )

        def sell(ids, ref):
            v = ExternalFill(
                currency="INR",
                date="2024-01-08",
                reference=ref,
                unit_price="210",
                quantity="20",
                fees="1",
                allocations=[dict(app_id=i, quantity="10") for i in ids],
            )
            with self.tx() as db:
                return ipos.external_sale(db, v, secrets.token_hex(12)).event_id

        with self.assertRaises(FinanceError):
            sell((a, c), "wrong")
        sell((a, b), "external-1")
        self.assertEqual(self.view(b).profit, "129.50")
        self.assertEqual(self.view(a).remaining_quantity, "66")
        self.post(a, "sale", day="2024-01-09", quantity="66", unit_price="190", fees="8")
        self.assertEqual(self.view(a).total_profit, "-340.50")
        self.assertEqual(self.view(a).outstanding_principal, "15000.00")
        with self.assertRaises(FinanceError):
            self.receipt(
                [dict(app_id=a, principal="50", profit="0"), dict(app_id=c, principal="50", profit="0")],
                "100",
                "different-friends",
            )
        eid = self.receipt(
            [dict(app_id=a, principal="100", profit="0"), dict(app_id=b, principal="200", profit="0")],
            "300",
            "combined",
        )
        with self.read() as db:
            self.assertEqual(
                ipo_reads.dashboard(db).by_friend, {"Friend A": "29700.00", "Friend B": "15000.00"}
            )
            self.assertEqual(
                dict(db.execute("SELECT code,minor FROM journal_lines WHERE event_id=?", (eid,)))["bank:2"],
                30000,
            )
            self.assertFalse(investment_reads.dashboard(db).positions)
        self.post(b, "reverse", day="2024-01-11", linked_id=eid, description="Correct receipt allocation")
        self.assertEqual(self.view(a).outstanding_principal, "15000.00")
        self.check()

    def test_originals_immutable_and_oversale_rollback(self):
        a = self.apply("Friend A")
        self.post(a, "advance", amount="15000")
        self.post(a, "fund", amount="14972")
        self.post(
            a,
            "outcome",
            outcome="Allotted",
            lots=1,
            quantity="38",
            unit_price="197",
            payment_timing="confirmed",
        )
        with self.assertRaises(FinanceError):
            self.post(a, "sale", day="2024-01-05", quantity="1", unit_price="220")
        with self.assertRaises(FinanceError):
            self.post(a, "sale", day="2024-01-09", quantity="39", unit_price="220")
        with connect(self.path, writable=True) as db:
            import sqlite3

            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE ipo_applications SET original_value=0")
        self.assertEqual(self.view(a).remaining_quantity, "38")
        self.check()
