# Baseline arithmetic fixtures

The existing baseline supplies exact money parsing/formatting, atomic database transactions, and checks on the [worked examples](financial-examples.json). These fixtures exercise general accounting arithmetic, including a single-acquisition case. The full brief's [financial rules](../FINANCIAL_RULES.md) govern the product: **moving weighted-average cost**, INR default, and separate personal/investment/IPO reports. No transaction-entry, investment or tax-reporting engine is present in the baseline.

## Amounts, quantities and rounding

- At a money boundary, pass a **decimal string and an explicit scale**. At scale 2, `"12.30"` is `1230` integer minor units, `"-0.01"` is `-1`, and `"0.1"` is `10`. Scale is never inferred from text or locale. Inputs with excess decimals, including `"1.000"` at scale 2, are rejected rather than rounded.
- `backend/money.py` supports scales 0–9 and the inclusive signed 64-bit SQLite `INTEGER` range. It rejects floats, booleans, grouping separators, exponents and ambiguous leading zeroes. Output is fixed-scale text. Use strings in financial JSON even when a number happens to fit JavaScript's safe integer range.
- A posted amount must retain its currency and scale; they cannot change retroactively. `USD` at scale 2 in these older fixtures is illustrative; the product default is INR. Never sum unlike currencies. Cross-currency trades and transfers need a separately approved FX model with historical rates and both currency legs.
- Instrument quantities and quoted unit prices are **not money amounts**. Preserve their own fixed scales. Use integer products/ratios or exact decimals with explicit precision; round a derived cash amount once at the booking boundary. Check the final persisted amount and balance ranges. Do not use SQLite `REAL`, `total()`, binary floats, or per-unit rounded costs for balances.
- Proposed allocation rule: round exact ratios to the nearest minor unit, ties to even. If splitting an amount across lots, allocate differences of rounded **cumulative** targets in a stable documented order; the final piece takes the exact residual. Never modify a stored source amount to make an allocation fit.

## One event, one balanced journal

Use **debits positive, credits negative**. Every posted entry has at least two legs, each nonzero, and sums to zero separately in its currency. Although the parser covers all SQLite integers, each reversible leg must lie in the symmetric range `[-(2^63−1), 2^63−1]`; the negation of `−2^63` cannot be stored. Validate aggregate balances separately. Asset and expense increases are debits; liability, equity and income increases are credits. Opening balances require an explicit equity counterpart. Balances are sums of posted legs. Summaries and subledgers are derived, not independent streams to add to those sums.

- The fixture-level all-income total includes investment gains. The product's **personal** income and expense totals filter by personal ledger role and exclude investment performance. A gain must never be added twice.
- **Available cash:** unrestricted cash asset balances. **Total cash:** available plus restricted cash. **Net worth at cost:** asset balances plus signed liability balances. The product excludes market valuations and unrealized gains.
- Future posting must insert the command receipt, journal header/legs, and linked lots, holds or principal allocations under **one `BEGIN IMMEDIATE`**. Validate limits under that same lock. On any failure, roll everything back. Expose no partially posted entry to readers.
- Give each logical command a stable idempotency key, unique in its book. Store the canonical financial payload or its digest with the resulting entry ID. Same key + same payload returns the original result; same key + changed payload is a conflict. Distinct legitimate purchases can share an amount and date. Imported provider IDs, when available, are unique within their source/account; amount/date similarity alone is not an identity.
- Corrections append a linked reversal with opposite postings and compensating subledger changes, then a replacement if needed. Never delete the original or silently edit historical lots. Preserve effective date, recorded-at UTC, links and source references. A refund is an economic event at its own effective date, not an edit to the purchase period.

## Worked cases

The [machine-readable cases](financial-examples.json) contain **changes** relative to any opening balances, not balances of fictitious user accounts. The tests check each event independently and reconcile cumulative account, expense and income changes. Figures below are in the example currency's major units.

| Event | Worked result | Reporting consequence |
| --- | --- | --- |
| Transfer with a fee | Send `100.00` from checking to savings; checking falls `101.00`, savings rises `100.00`. | Only the `1.00` fee is an expense. The two cash legs are one transfer. |
| Investment purchase | Buy 3 units at `10.00`, acquisition fee `1.00`. Cash `−31.00`, lot cost `+31.00`, units `+3`. | Proposed policy capitalizes the acquisition fee; no spending or gain is recorded. |
| Investment sales | Sell the three units one at a time. Net proceeds are `12.40`, `12.40`, `9.40` after fees. Assigned bases are `10.33`, `10.34`, `10.33`. | Gains `2.07`, `2.06`, then a loss `0.93`; realized net `3.20`. Ending units and basis both zero. Gross sale proceeds are not earnings. |
| IPO settlement | Reserve `100.00` by moving available cash to restricted cash. For 6 units at `10.00`, consume `60.00` of the hold for basis and return `40.00` to available cash. | Reserved closes at zero. Neither the hold nor its release is income/expense. Zero and full allotments release `100.00` and `0.00`, respectively. |
| Refunds | An `80.00` purchase is refunded `25.00` and then `15.00`. Each refund links to the original expense. | Net expense is `40.00`; refundable remainder is `40.00`. Cash received on refund is not income. |
| Partial repayment | Lend `120.00`, then receive `52.00` explicitly split as `50.00` principal and `2.00` interest. | Receivable remaining `70.00`; income `2.00`. For the borrower's book, outstanding liability is `70.00` and only `2.00` is expense. |

### Investment basis and settlement details

The original FIFO proposal was superseded by the full brief. Management reporting uses a moving weighted-average pool per owned Demat and instrument. Short sales, FX and jurisdiction-specific tax adjustments are outside these examples.

For the single acquisition in these fixtures, starting quantity `Q` and integer cost `B` give a cumulative basis released after selling `q` units of `round_half_even(B × q / Q)`. A sale releases the new cumulative target less the basis already released. At `q = Q` the target is exactly `B`. With additional acquisitions, reset the weighted-average interval on the combined remaining cost and units as specified in the root rules. Realized gain is **net proceeds minus released pooled basis**. Sale fees reduce proceeds and must not also be recorded as spending.

The tie case in the examples distributes a five-cent lot over two units. The first sale releases two cents (nearest even integer to `2.5`), and the final sale releases the remaining three cents.

IPO applications link their individual hold to a terminal settlement or cancellation. For that hold, `reserved = consumed + released + still_held`. The terminal event must leave `still_held = 0`. A repeated settlement cannot release cash or create another lot. If prices/fees would exceed the reservation, require an explicit funding policy before posting.

Refunds must match the original currency/category. Each new refund is limited to the original refundable amount **minus prior linked refunds**, so cumulative refunds cannot exceed the original. In the `80.00` example a final `40.00` refund is valid and closes the remaining balance. Principal repayments must link to the obligation and cannot exceed outstanding principal. Require an explicit interest/fee split instead of guessing that all cash received is earnings. Model an owed reimbursement as a receivable when incurred; collecting that principal is not new income.

## Acceptance gates for the financial phases

For **each** workflow above, test the actual posting service and persisted reports against the examples. Also race duplicate commands on two connections, retry after a lost response, roll back an injected failure between linked writes, and reverse a posted operation. Confirm the original history, balances, quantities and allocations on a freshly reopened database. Include independent same-date/same-amount purchases, conflicting idempotency payloads, oversales, over-refunds, over-repayments, duplicate IPO settlements, fractional units and the final minor-unit remainder. The Phase 0 example checks establish expected answers; they do not substitute for those integration tests.
