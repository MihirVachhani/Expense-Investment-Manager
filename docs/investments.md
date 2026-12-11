# Using the Demat and investment ledger

Open **Demat & Investments** after completing the three-bank/common-wallet setup. This ledger records actual stock and ETF fills, cash movements and realized returns. It needs no external service or price feed.

## Set up the accounts and instruments

1. Enter the opening date, two distinct nicknames, broker names, linked banks and **available** opening funds. Enter zero explicitly. Use the start of your bookkeeping period; don't include an advance both in opening funds and as a later funding match.
2. In **Configuration**, add each instrument's name, symbol, stock/ETF type and optional exchange. Symbol + exchange identifies the instrument. Select the number of decimals used for units and execution prices independently (0–9). These scales are immutable. Use a different exchange to distinguish genuinely different listings, not a second instrument for a second broker.
3. For an existing position enter the broker, instrument, effective date, units and **known total historical carrying cost**, including acquisition charges already in the cost. One effective opening holding per position precedes its trades. This records an asset against opening equity, without withdrawing trading cash. An explicit known zero cost is supported; a missing cost is not treated as zero. Units with a zero basis also lock the book currency.

You may update the nickname, broker name and linked bank in Configuration. Keep each slot attached to the same real brokerage account. Transfers retain their original bank endpoint if you later change the link. Opening cash is preserved; a verified statement discrepancy can be recorded as a signed cash correction with a reason.

## Funding and manual settlement

| Actual event | What to enter |
| --- | --- |
| New bank debit for funding | **Bank to Demat**: confirm the linked bank, principal, separate source fee and unique bank statement reference. Select immediate credit or transfer-in-transit according to the actual statement. A direct deposit is one event, not a separate bank withdrawal and broker receipt. |
| Bank already debited in Personal Expense | **Match funded debit**: select the original outstanding funding event. This moves money from investment-funding clearing to broker available funds, with **no second bank debit**. Partial matches are capped by the original. Its first effective match pins the destination broker even if two brokers use the same bank; a relink does not redirect the remainder. |
| Withdrawal / Running Account Settlement | Select the corresponding cash operation, its broker and linked bank. Debit the receiving bank and credit broker cash, or use transit if the cash has not yet arrived. RAS principal is a transfer: neither personal income nor investment profit. An explicit bank-paid deposit fee is personal fee expense; a broker-paid remittance fee is separate investment expense, not a trading loss or bank-paid fee. |
| Arrival after the source debit | **Transfer confirmation**: select the original movement, actual receipt date and amount. Partial receipts cannot exceed that movement. The destination is the original bank or broker, regardless of a later metadata edit. |
| Broker releases held sale proceeds | **Release sale proceeds**: enter the actual statement total and allocate it to one or more outstanding sales from this broker. Allocations must sum exactly to that total. Only then does pending cash become spendable. No second sale or gain is recorded. |

**Available funds** are the running balance of the broker's free-cash account: opening + confirmed deposits/matches − withdrawals/RAS − broker-paid transfer fees − all-in purchases + immediately available net sales + confirmed releases ± explicit corrections/reversals. Pending proceeds and in-transit principal are displayed separately. A withdrawal or buy cannot use another broker's balance, future cash or pending proceeds. A settlement draft retains the reviewed source amounts; if another device changes the outstanding balance, review it again before submitting.

## Purchases, sales and the two averages

In **Buy & sell**, choose broker, instrument, date, quantity and actual execution price. Enter brokerage, STT, GST, stamp duty and other charges **as amounts**, not rates. Blank charge inputs are zero; no tax rate is inferred. **Preview fill** calculates gross, total charges and purchase cost or sale result without posting. Recording recomputes the amounts and checks cash/quantity under the database writer lock.

- **Gross** = quantity × price, rounded once to book currency at the fill boundary (nearest minor unit, ties to even). Sub-minor-unit fills that would book zero gross are rejected.
- **Purchase cost** = gross + all buy charges. It immediately consumes broker available funds and increases position cost. **Net sale proceeds** = gross − all sale charges. Choose **available at execution** or **pending broker release** explicitly. A fee-heavy sale with negative net proceeds consumes available funds; only positive proceeds can be held for later release.
- **Moving weighted average** is per broker and instrument. On acquisition, merge remaining units/cost with the new units/cost. For this interval, cumulative released basis after selling `s` units of the initial `Q` is `round_half_even(B × s / Q)`. Each sale takes the difference from the previous target. Full disposal releases the final residual exactly. No calculation uses a rounded display price.
- **Realized P&L** = net proceeds − released pooled basis. **Return %** = 100 × total realized P&L / total released basis, displayed to two decimals. A zero denominator is shown as unavailable. A sale receipt or withdrawal is never personal income.
- **Average purchase cost / unit** uses all effective buy costs divided by purchased units; opening holdings are not purchases. **Remaining cost / unit** uses remaining basis divided by remaining units and is unavailable after closure. Both are display averages. The separate Stocks and ETFs tables keep units distinct; the application never adds quantities of unrelated instruments.

For a 20-unit purchase at ₹500, sales of 10 at ₹600 and 10 at ₹650 with zero charges release ₹5,000 basis each. The first leaves 10 units and ₹1,000 gain; the second closes the position at zero remaining basis. Cumulative gross/net sales are ₹12,500, realized profit ₹2,500, realized return 25%.

**Purchase links are quantity provenance.** Let the ledger consume oldest available quantities, or expand the acquisition selector and specify quantities from one or several original purchases/openings. They must belong to the same broker/instrument and add up to the sale. Net proceeds and released pooled basis are apportioned by cumulative exact quantity share in stable acquisition-ID order. Selecting a different source does not change the pool's gain. A stale manual selection is never silently replaced by automatic allocation.

## Dashboard, history and corrections

The investment dashboard defaults to inception-to-date. Its range, month/year, Demat and instrument filters scope actual purchase outlay, gross/net sales, trade charges and realized results. Available/pending funds remain account-wide balances at the end date. Holdings retain their lifetime basis and can be filtered by Open, Partially Sold or Closed. Separate stock and ETF transaction lists link to [filtered reports and source events](reports.md). Amounts are book currency and carrying cost; there are no market valuations or unrealized gains.

Each position and acquisition shows **Open**, **Partially Sold** or **Closed**. Reopening a closed position starts a new active cycle; earlier purchases and their sales remain inspectable. Select a symbol, broker, acquisition or sale to see its history. **History → Consolidated trade view** combines stock/ETF fills across brokers, with broker, instrument, date and pagination filters. **All broker activity** also includes openings, funding, settlements and corrections. An event's detail shows its signed journal lines, statement references, charges and allocated sources or releases.

Correct an erroneous entry by appending a dated reversal with a reason. First reverse any dependent cash releases/confirmations and unwind later active movements in that position in reverse order. A sale reversal restores the previous rounding interval and original quantities; it is not a purchase at a new average. History keeps original and compensating measures with opposite signs. A corrected fill may reuse its original statement reference once the prior revision has been reversed. A backdated trade cannot silently change a later recorded cost basis. There is no margin, short selling, live pricing or automatic broker execution.

After a lost reply, retry the unchanged original form or check the **broker receipt**. A new form must resolve its inherited retry key before claiming an identical fill as new. Lookup leaves unsent edits visible. Acknowledge a committed receipt to start a new intent; if no receipt is visible yet, use **Resume original submission** to retry the reviewed original details with the retained key. Amounts, prices, credentials and holdings are not stored in browser persistence. The ledger, receipts, source allocations and settlement links are included in [backup and recovery](operations.md).
