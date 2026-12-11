"""Phase 6 acceptance: real posted facts and independent expected money across one owner's book."""

import secrets

from product_fixture import ProductCase
from pydantic import TypeAdapter

from backend import (
    fixed_deposits as fd,
)
from backend import (
    investment_reads,
    ipo_reads,
    ipos,
    personal,
    personal_reads,
    report_book,
    reports,
)
from backend import (
    investments as inv,
)
from backend.fd_models import FDCommand, FDTerms
from backend.investment_models import BrokerSetup, InstrumentInput, InvestmentCommand
from backend.ipo_models import ApplicationInput, FriendReceipt, IPOCommand, OfferInput
from backend.journal import FinanceError
from backend.personal_models import FinancialCommand
from backend.report_models import ReportQuery

P = TypeAdapter(FinancialCommand)
B = TypeAdapter(InvestmentCommand)


def key():
    return secrets.token_hex(12)


def metrics(page):
    return {m.key: m.value for m in page.metrics}


class ReportTests(ProductCase):
    def test_external_deal_result_excluded_and_actual_owned_sales_count_once(self):
        self.mixed()

        def net(day):
            with self.read() as db:
                return report_book.overview(db, day).net_worth

        baseline = net("2024-02-02")
        self.ipo(1, "fund", "2024-02-03", amount="200")
        self.ipo(
            1,
            "outcome",
            "2024-02-04",
            outcome="Allotted",
            lots=1,
            quantity="2",
            unit_price="100",
            payment_timing="confirmed",
        )
        self.ipo(1, "listing", "2024-02-05", unit_price="3000")
        self.ipo(1, "sale", "2024-02-06", quantity="1", unit_price="150", fees="2")
        external = metrics(
            self.query("ipo", month="2024-02", applicant="friend:1", transaction_type="external_sale")
        )
        self.assertEqual((external["deal_profit"], external["portfolio_profit"]), ("48.00", "0.00"))
        self.assertEqual(net("2024-02-06"), baseline)
        with self.read() as db:
            acq = next(
                a.acquisition_id for a in ipo_reads.dashboard(db, "2024-02-06").applications if a.id == 2
            )
        self.ipo(
            2,
            "sale",
            "2024-02-07",
            quantity="1",
            unit_price="130",
            fees="0",
            sale_timing="available",
            linked_id=acq,
        )
        owned = metrics(self.query("ipo", month="2024-02", applicant="owner", transaction_type="owner_sale"))
        self.assertEqual((owned["deal_profit"], owned["portfolio_profit"]), ("30.00", "30.00"))
        from decimal import Decimal

        self.assertEqual(Decimal(net("2024-02-07")) - Decimal(baseline), Decimal("30.00"))
        self.ipo(2, "pay", "2024-02-08", amount="200")
        self.assertEqual(net("2024-02-08"), net("2024-02-07"))
        self.assertEqual(
            metrics(self.query("balances", component="liabilities", start="2024-02-08", end="2024-02-08")),
            {"opening": "200.00", "movement": "-200.00", "closing": "0.00"},
        )
        bank = metrics(
            self.query("balances", component="banks", account="cash:3", start="2024-02-08", end="2024-02-08")
        )
        self.assertEqual(bank["movement"], "-200.00")
        self.trade(
            "sell",
            "2024-02-09",
            instrument_id=self.stock,
            quantity="6",
            price="20",
            charges={},
            timing="available",
        )
        closed = self.query(
            "positions", month="2024-02", account="demat:1", asset_class="ETF", position_status="Closed"
        )
        self.assertEqual((closed.total_rows, metrics(closed)["basis"]), (1, "0.00"))

    def test_totals_wider_than_one_sqlite_integer_are_exact(self):
        self.cash(
            "income", "2024-02-01", source_id=1, category_id=1, amount="90000000000000000.01", mode="UPI"
        )
        self.cash(
            "income", "2024-02-02", source_id=2, category_id=2, amount="90000000000000000.02", mode="UPI"
        )
        self.assertEqual(metrics(self.query("personal", month="2024-02"))["income"], "180000000000000000.03")
        with self.read() as db:
            v = report_book.overview(db, "2024-02-02")
            self.assertEqual(v.net_worth, "180000000000300000.03")
            self.assertEqual(v.outstanding_liabilities, "0.00")
            self.assertEqual(v.equity_bridge["Personal savings"], "180000000000000000.03")

    def test_multi_application_receipt_uses_allocated_amount_while_source_shows_whole_credit(self):
        self.mixed()
        with self.tx() as db:
            offer = ipos.create_offer(
                db,
                OfferInput(
                    currency="INR",
                    name="Another issue",
                    instrument_id=self.stock + 1,
                    open_date="2024-02-01",
                    close_date="2024-02-03",
                    band_low="100",
                    band_high="101",
                    lot_size=1,
                ),
            )
            ipos.create_application(
                db,
                ApplicationInput(
                    offer_id=offer,
                    currency="INR",
                    date="2024-02-01",
                    ownership="friend_receivable",
                    friend="Friend",
                    apply_account="External demat",
                    external_payment_account="Other bank",
                    bank_id=2,
                    rail="lien",
                    ipo_price="100",
                    value="125",
                    applied_lots=1,
                    reference="Next subscription",
                ),
                key(),
            )
        self.ipo(4, "advance", "2024-02-02", amount="125")
        with self.tx() as db:
            eid = ipos.receipt(
                db,
                FriendReceipt(
                    currency="INR",
                    date="2024-03-03",
                    bank_id=2,
                    amount="300",
                    reference="Cross-app receipt",
                    splits=[
                        dict(app_id=1, principal="200", profit="0"),
                        dict(app_id=4, principal="100", profit="0"),
                    ],
                ),
                key(),
            ).event_id
        f = dict(month="2024-03", applicant="friend:1", transaction_type="receipt", limit=1)
        first = self.query("ipo", **f)
        second = self.query("ipo", cursor=first.next_cursor, **f)
        self.assertEqual((first.total_rows, second.offset), (2, 1))
        self.assertEqual(
            {first.rows[0].cells[1], second.rows[0].cells[1]}, {"Another issue · #4", "Issue · #1"}
        )
        self.assertEqual(metrics(first)["principal_returned"], "300.00")
        self.assertEqual(metrics(self.query("ipo", offer_id=offer, **f))["principal_returned"], "100.00")
        with self.read() as db:
            source = report_book.event_detail(db, eid, "2024-03-03")
            self.assertEqual(len(source.subjects), 2)
            self.assertEqual(
                next(line.signed_amount for line in source.lines if line.code == "bank:2"), "300.00"
            )

    def cash(self, kind, date, **v):
        with self.tx() as db:
            return personal.post(
                db, P.validate_python(dict(kind=kind, date=date, currency="INR", **v)), key()
            ).event_id

    def trade(self, kind, date, **v):
        with self.tx() as db:
            return inv.post(
                db, B.validate_python(dict(kind=kind, date=date, currency="INR", broker_id=1, **v)), key()
            ).event_id

    def ipo(self, aid, action, date, **v):
        with self.tx() as db:
            return ipos.post(
                db, aid, IPOCommand(action=action, currency="INR", date=date, reference=key(), **v), key()
            ).event_id

    def query(self, section, **fields):
        with self.read() as db:
            return reports.report(db, ReportQuery(section=section, **fields))

    def mixed(self):
        self.cash("income", "2024-01-02", source_id=1, category_id=1, mode="UPI", amount="1000")
        self.cash("expense", "2024-01-03", source_id=1, category_id=2, mode="Debit Card", amount="200")
        self.cash("transfer", "2024-01-05", source_id=1, destination_id=4, amount="100", fee="2")
        with self.tx() as db:
            inv.setup_brokers(
                db,
                BrokerSetup(
                    currency="INR",
                    date="2024-01-01",
                    brokers=[
                        dict(nickname=f"Desk {i}", broker_name=f"Broker {i}", bank_id=i, opening_balance=n)
                        for i, n in [(1, "1000"), (2, "500")]
                    ],
                ),
                key(),
            )
            self.stock = inv.add_instrument(
                db, InstrumentInput(name="Test ETF", symbol="E", kind="ETF", quantity_scale=0, price_scale=2)
            )
            fd.open_fd(
                db,
                FDTerms(
                    currency="INR",
                    name="Term deposit",
                    reference="FD#1",
                    bank="Issuer",
                    bank_id=1,
                    principal="10000",
                    start_date="2024-01-01",
                    maturity_date="2025-01-01",
                    rate="8",
                    interest_type="simple",
                    treatment="at_maturity",
                    day_count="ACT/365F",
                    anchor="unknown",
                    stub="unknown",
                    rounding="final",
                ),
                key(),
            )
            for act, ref, kw in [
                ("accrue", "A", dict(gross="100", period_start="2024-01-01", period_end="2025-01-01")),
                ("payout", "B", dict(gross="50", cash="45", withheld="5", tax_kind="recoverable")),
            ]:
                fd.post_fd(
                    db,
                    1,
                    FDCommand(
                        **(
                            dict(
                                action=act, reference=ref, currency="INR", date="2025-01-01", tax_kind="none"
                            )
                            | kw
                        )
                    ),
                    key(),
                )
            offer = ipos.create_offer(
                db,
                OfferInput(
                    currency="INR",
                    name="Issue",
                    instrument=dict(
                        name="Issue stock", symbol="S", kind="Stock", quantity_scale=0, price_scale=2
                    ),
                    open_date="2024-01-01",
                    close_date="2024-01-04",
                    allotment_date="2024-01-06",
                    listing_date="2024-01-10",
                    lot_size=2,
                    band_low="90",
                    band_high="100",
                ),
            )
            for i, (ownership, rail, bank, attrs) in enumerate(
                [
                    (
                        "friend_receivable",
                        "lien",
                        2,
                        dict(
                            friend="Friend",
                            apply_account="External demat",
                            external_payment_account="Other bank",
                            ipo_price="14972",
                            value="15000",
                        ),
                    ),
                    ("self", "lien", 3, dict(broker_id=2, ipo_price="400")),
                    ("self", "predebit", 1, dict(broker_id=1, ipo_price="100")),
                ],
                1,
            ):
                ipos.create_application(
                    db,
                    ApplicationInput(
                        offer_id=offer,
                        ownership=ownership,
                        rail=rail,
                        bank_id=bank,
                        date="2024-01-03",
                        currency="INR",
                        reference=f"App{i}",
                        applied_lots=2,
                        **attrs,
                    ),
                    key(),
                )
        self.trade(
            "buy",
            "2024-01-05",
            instrument_id=self.stock,
            quantity="10",
            price="20",
            charges={"brokerage": "2"},
        )
        self.sale = self.trade(
            "sell",
            "2024-02-01",
            instrument_id=self.stock,
            quantity="4",
            price="30",
            charges={"gst": "1"},
            timing="pending",
        )
        self.ipo(1, "advance", "2024-01-03", amount="15000")
        self.ipo(2, "fund", "2024-01-03", amount="400")
        self.ipo(
            2,
            "outcome",
            "2024-01-06",
            outcome="Allotted",
            quantity="2",
            lots=1,
            unit_price="100",
            payment_timing="awaiting_debit",
        )
        self.ipo(2, "refund", "2024-01-06", amount="200")
        self.ipo(3, "fund", "2024-01-04", amount="100")
        with self.tx() as db:
            self.receipt = ipos.receipt(
                db,
                FriendReceipt(
                    currency="INR",
                    date="2024-02-02",
                    bank_id=3,
                    amount="6250",
                    reference="actual-receipt",
                    splits=[dict(app_id=1, principal="6000", profit="250", entitlement="1000")],
                ),
                key(),
            ).event_id
        self.cash("transfer", "2024-01-15", source_id=3, destination_id=2, amount="50", delayed=True)
        self.cash("investment", "2024-01-16", source_id=2, amount="50", reference="unmatched")

    def test_mixed_book_owner_position_and_component_bridge(self):
        self.mixed()
        with self.read() as db:
            v = report_book.overview(db, "2025-01-02")
            early = report_book.overview(db, "2023-12-31")
            self.assertEqual(early.net_worth, "300000.00")
        self.assertEqual(
            {c.key: c.amount for c in v.components},
            {
                "banks": "281793.00",
                "wallet": "100.00",
                "demat_available": "1298.00",
                "demat_pending": "119.00",
                "investments": "321.20",
                "fd": "10050.00",
                "ipo_receivables": "9750.00",
                "ipo_transit": "100.00",
                "transfers": "100.00",
                "withholding": "5.00",
                "liabilities": "200.00",
            },
        )
        self.assertEqual(
            (v.financial_assets, v.outstanding_liabilities, v.net_worth), ("303636.20", "200.00", "303436.20")
        )
        self.assertEqual(v.banks[2].blocked, "200.00")
        self.assertEqual(v.equity_bridge["Personal savings"], "798.00")
        for c in v.components:
            page = self.query("balances", component=c.key, start="2025-01-01", end="2025-01-02")
            self.assertEqual(metrics(page)["closing"], c.amount)
        self.assertEqual(
            metrics(self.query("deposits", year=2025, transaction_type="payout")),
            {
                "opened": "0.00",
                "redeemed": "0.00",
                "interest": "0.00",
                "cash": "45.00",
                "tax": "5.00",
                "carrying": "10000.00",
                "unpaid": "50.00",
            },
        )

    def test_period_filters_and_corrections_after_original_window(self):
        self.mixed()
        self.trade("reverse", "2024-03-01", linked_id=self.sale, description="Statement corrected")
        feb = metrics(
            self.query(
                "investments",
                month="2024-02",
                account="demat:1",
                instrument_id=self.stock,
                asset_class="ETF",
                transaction_type="sell",
            )
        )
        self.assertEqual(
            (feb["purchase"], feb["net"], feb["realized"], feb["charges"]),
            ("0.00", "119.00", "38.20", "1.00"),
        )
        mar = metrics(self.query("investments", month="2024-03", transaction_type="sell"))
        self.assertEqual((mar["net"], mar["realized"], mar["charges"]), ("-119.00", "-38.20", "-1.00"))
        with self.read() as db:
            self.assertIsNone(report_book.event_detail(db, self.sale, "2024-02-29").reversed_by)
            self.assertTrue(report_book.event_detail(db, self.sale, "2024-03-01").reversed_by)
            invdash = investment_reads.dashboard(
                db, "2024-03-01", start="2024-03-01", instrument_id=self.stock
            )
            self.assertEqual(invdash.performance.realized, mar["realized"])
            self.assertEqual(invdash.positions[0].remaining_cost, "202.00")
        self.assertEqual(
            self.query(
                "positions", month="2024-02", position_status="Partially Sold", asset_class="ETF"
            ).total_rows,
            1,
        )
        self.assertEqual(
            self.query("positions", month="2024-03", position_status="Partially Sold").total_rows, 0
        )
        personal_report = self.query(
            "personal", year=2024, account="cash:1", category_id=2, transaction_type="expense"
        )
        self.assertEqual((personal_report.total_rows, metrics(personal_report)["expense"]), (1, "200.00"))
        ipo = self.query("ipo", month="2024-02", applicant="friend:1", offer_id=1, transaction_type="receipt")
        self.assertEqual(ipo.total_rows, 1)
        m = metrics(ipo)
        self.assertEqual(
            (
                m["advanced"],
                m["principal_returned"],
                m["profit_received"],
                m["principal_due"],
                m["profit_due"],
            ),
            ("0.00", "6000.00", "250.00", "9000.00", "750.00"),
        )
        with self.read() as db:
            scoped = ipo_reads.dashboard(
                db, "2024-02-29", start="2024-02-01", offer_id=1, applicant="friend:1"
            )
            self.assertEqual(
                (
                    scoped.people[0].applications,
                    scoped.period_activity["profit_received"],
                    scoped.totals["principal_due"],
                ),
                (1, "250.00", "9000.00"),
            )

    def test_refund_attribution_and_legitimate_negative_chart_month(self):
        eid = self.cash("expense", "2024-01-30", source_id=1, category_id=2, mode="Debit Card", amount="90")
        self.cash("refund", "2024-02-01", linked_id=eid, source_id=2, amount="30")
        with self.read() as db:
            d = personal_reads.dashboard(db, "2024-01-01", "2024-02-29", source_id=1, category_id=2)
            self.assertEqual(
                (d.expense, d.monthly[-1].expense_change, d.monthly[-1].savings),
                ("60.00", "-120.00", "30.00"),
            )
            self.assertLess(d.monthly[-1].plot_expense, 0)
        self.assertEqual(
            metrics(self.query("personal", month="2024-02", account="cash:1"))["expense"], "-30.00"
        )
        self.assertEqual(
            metrics(self.query("balances", month="2024-02", component="banks", ledger_code="bank:2"))[
                "movement"
            ],
            "30.00",
        )

    def test_keyset_full_totals_snapshot_and_filter_validation(self):
        for i in range(6):
            self.cash(
                "income", f"2024-02-{1 + i % 2:02d}", source_id=1, category_id=1, amount="1.25", mode="UPI"
            )
        first = self.query("personal", month="2024-02", limit=2)
        next_page = self.query("personal", month="2024-02", limit=2, cursor=first.next_cursor)
        last = self.query("personal", month="2024-02", limit=2, cursor=next_page.next_cursor)
        self.assertEqual((first.total_rows, next_page.offset, last.offset, last.next_cursor), (6, 2, 4, None))
        self.assertEqual(len({r.event_id for p in (first, next_page, last) for r in p.rows}), 6)
        self.assertEqual(metrics(last)["income"], "7.50")
        for changes in [
            dict(category_id=2, cursor=first.next_cursor),
            dict(offer_id=1),
            dict(month="2024-02", year=2024),
            dict(month="2024-02", end="2024-02-29"),
            dict(start="2024-03-01", end="2024-02-29"),
        ]:
            with self.assertRaises(FinanceError):
                self.query("personal", **changes)
        self.cash("expense", "2024-02-02", source_id=2, amount="1", category_id=1, mode="UPI")
        with self.assertRaises(FinanceError) as err:
            self.query("personal", month="2024-02", cursor=first.next_cursor)
        self.assertEqual(err.exception.code, "stale_report")
        self.assertEqual(self.query("personal", month="2024-02").total_rows, 7)
