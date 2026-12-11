"""Executable accounting specification; financial posting commands are a later phase."""

import json
import unittest
from collections import defaultdict
from fractions import Fraction

from backend.config import ROOT
from backend.money import MAX_MINOR, parse_minor

EXAMPLES = json.loads((ROOT / 'docs' / 'financial-examples.json').read_text(encoding='utf-8'))


def minor(value):
    return parse_minor(value, EXAMPLES['scale'])


class FinancialExamplesTests(unittest.TestCase):
    def test_every_entry_balances_and_reports_reconcile(self):
        required = {'transfer_with_fee', 'lot_lifecycle', 'lot_half_even_tie', 'partial_refunds',
                    'partial_repayment_lender', 'partial_repayment_borrower', 'ipo_no_allotment',
                    'ipo_partial_allotment', 'ipo_full_allotment'}
        self.assertLessEqual(required, set(EXAMPLES['cases']))
        for name, case in EXAMPLES['cases'].items():
            with self.subTest(case=name):
                changes = defaultdict(int)
                for entry in case['entries']:
                    legs = {k: minor(v) for k, v in entry['postings'].items()}
                    self.assertGreaterEqual(len(legs), 2)
                    self.assertTrue(all(0 < abs(v) <= MAX_MINOR for v in legs.values()))
                    self.assertEqual(sum(legs.values()), 0, entry['event'])
                    for account, value in legs.items():
                        changes[account] += value
                self.assertEqual(changes, {k: minor(v) for k, v in case['changes'].items()})
                expense = sum(v for k, v in changes.items() if k.startswith('expense.'))
                income = -sum(v for k, v in changes.items() if k.startswith('income.'))
                self.assertEqual((expense, income), (minor(case['net_expense']), minor(case['net_income'])))

    def test_purchase_and_partial_sales_allocate_the_exact_lot_cost(self):
        for name in ['lot_lifecycle', 'lot_half_even_tie']:
            with self.subTest(case=name):
                self.check_lot(EXAMPLES['cases'][name]['entries'])

    def check_lot(self, entries):
        buy, *sales = entries
        units = buy['units']
        cost = units * minor(buy['unit_price']) + minor(buy['fee'])
        self.assertEqual(minor(buy['postings']['asset.lot_cost']), cost)
        sold = allocated = 0
        for sale in sales:
            sold += sale['units']
            self.assertLessEqual(sold, units)
            cumulative = round(Fraction(cost * sold, units))  # Half to even, exact ratio.
            basis = cumulative - allocated
            net_proceeds = sale['units'] * minor(sale['unit_price']) - minor(sale['fee'])
            self.assertEqual(minor(sale['postings']['asset.lot_cost']), -basis)
            self.assertEqual(minor(sale['postings']['asset.cash']), net_proceeds)
            self.assertEqual(minor(sale['postings']['income.realized']), -(net_proceeds - basis))
            allocated = cumulative
        self.assertEqual((sold, allocated), (units, cost))

    def test_ipo_settlements_exhaust_each_hold_exactly_once(self):
        for suffix, split in [('no_allotment', (0, 10000)), ('partial_allotment', (6000, 4000)),
                              ('full_allotment', (10000, 0))]:
            with self.subTest(suffix=suffix):
                reserve, settle = EXAMPLES['cases'][f'ipo_{suffix}']['entries']
                held = minor(reserve['postings']['asset.reserved'])
                used = minor(settle['postings'].get('asset.lot_cost', '0'))
                released = minor(settle['postings'].get('asset.cash', '0'))
                self.assertEqual((used, released), split)
                self.assertEqual(held, used + released)
                self.assertEqual(held + minor(settle['postings']['asset.reserved']), 0)

    def test_partial_refunds_reduce_the_remaining_original_expense(self):
        purchase, *refunds = EXAMPLES['cases']['partial_refunds']['entries']
        remaining = minor(purchase['postings']['expense.goods'])
        checkpoints = []
        for refund in refunds:
            amount = minor(refund['postings']['asset.cash'])
            self.assertLessEqual(amount, remaining)
            remaining -= amount
            checkpoints.append(remaining)
        self.assertEqual(checkpoints, [5500, 4000])

    def test_repayment_splits_principal_and_interest_on_both_books(self):
        lender = EXAMPLES['cases']['partial_repayment_lender']
        borrower = EXAMPLES['cases']['partial_repayment_borrower']
        paid = borrower['entries'][1]['postings']
        received = lender['entries'][1]['postings']
        for debit, credit, expected in [('asset.cash', 'asset.cash', 5200), ('liability.loan', 'asset.receivable', -5000),
                                        ('expense.interest', 'income.interest', -200)]:
            self.assertEqual(minor(received[credit]), expected)
            self.assertEqual(minor(paid[debit]), -expected)
        self.assertEqual(minor(lender['changes']['asset.receivable']), 7000)
        self.assertEqual(minor(borrower['changes']['liability.loan']), -7000)
