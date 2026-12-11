# Using the personal book

The **Personal Expense** and **Bank Accounts & Cash** pages use the same journal. The Personal Dashboard reports personal earnings and spending; the bank/wallet page shows where the cash is. Neither page requires a broker, IPO or FD record.

## Start a book

1. Sign in, then select the currency and book time zone in Settings. INR is the default. Amounts are entered as plain decimal strings, without grouping commas or currency symbols. Precision is checked against the selected currency; entries are never silently rounded.
2. Open either personal-finance page. Enter the common effective opening date, three bank account names, institution names, distinct nicknames, status, and each opening balance. Enter the one **common wallet** opening balance. A blank field is not zero: enter `0` for a genuinely empty account.
3. Save once. Setup records all four opening facts together. Nonzero openings post against opening equity; zero openings have no fabricated money legs. Book currency locks when the first nonzero journal entry exists. With four explicit zero openings it remains selectable until then. If another device changes the currency while you are entering an opening or other amount, the stale currency is rejected; refreshing preserves the old draft for inspection until you explicitly clear it and use the new currency.

Bank names, nicknames and status can be updated on **Bank Accounts & Cash**. An inactive slot retains its identity, balance and history. Reactivate it to record a new movement; it cannot be deleted and reused as a different bank. To reconcile a count or statement, use **Balance adjustment**, enter a signed **difference** and a reason. An adjustment is not personal income or spending.

FD openings, IPO advances and subscriptions belong in their [FD](fixed-deposits.md) or [IPO](ipos.md) workspace. Their actual bank legs appear automatically; do not enter them again as expenses. **Total bank balance** includes owned lien-held cash; **available** is the portion that can be spent. A pre-debited subscription is in application transit, not in either bank balance. Confirming an owner allotment pending its bank debit does not change the statement balance.

## Record and inspect activity

| Action | Balance effect | Personal totals |
| --- | --- | --- |
| Income or expense | Increases or decreases the selected bank or wallet. Cash uses the wallet; UPI and Debit Card use a bank. | Counts once under the selected category, optional subcategory and payment mode. |
| Bank ↔ bank, bank → wallet withdrawal, wallet → bank deposit | One transfer event contains both sides. Choose “Confirmed on this date” for a completed movement. | Principal is excluded. Only a separately entered fee counts as spending. |
| Pending transfer | Source decreases; transfer-in-transit increases. Open the transaction in Daily Spend and **Confirm destination credit** on its actual date, in one or more installments. | Confirmation does not create income or spend principal again. |
| External cash received | Choose Income and the shared wallet if the receipt is earnings. For a bank withdrawal use Transfer instead. | Cash income is earnings; the withdrawal is not. |
| Investment funding reference | Record the **actual** bank debit with a statement reference. In [Demat & Investments](investments.md), use **Match funded debit** when the broker receives it. | Not an expense. Matching clears the original advance without a second bank debit. |
| Merchant refund | Select the original expense, then **Record refund** and its actual receiving account. Several partial refunds are allowed up to the unreversed purchase amount. | Reduces expense on the refund date under the original expense's account, category and payment mode. The receiving account gets the cash. |
| Correct a posted mistake | Open the event, choose **Reverse entry**, give a reason and effective date, then enter the replacement if needed. | A reversal contributes the opposite signed legs on its own date. No historical row is overwritten. |

Account balances cannot go negative, including at an intermediate effective date after a backdated entry. Same-day entries use their immutable sequence. Don't enter future cash movements. Linked refunds/confirmations/corrections must follow the latest activity for that original; undo outstanding dependent entries before reversing their parent. Opening errors use adjustments instead of rewriting opening facts.

## Daily Spend and dashboard

Daily Spend is a paginated, horizontally scrollable grid. Day, month and year come from the effective date. Each transfer is listed once with source, destination and separate fee. A later confirmation is a linked settlement event (**Other**), not a second transfer. Selecting an account produces its statement with an additional signed **Account change** column. Select a date/transaction number for debit-positive journal lines, original statement reference, recording time, linked events and available actions.

Manage categories and subcategories below the grid on Personal Expense. All ten requested categories are installed, with no sample transactions. You can add, rename, or archive labels. Posted rows keep their recorded labels; dashboard category totals group by stable category ID under its current name. A label called “Investment” does not alter the economics of a personal expense; use the funding action for a real investment cash movement.

The dashboard defaults to year-to-date. Filter by date range, calendar month/year, attributed account, category and transaction type. Income, net expenses, savings, daily and monthly activity, category/mode breakdowns and account cash movement use the selected inclusive period. Balance cards include **all** postings through the end date, regardless of spending filters. Net savings = personal income − net expenses; a period with refunds may have negative expenses. The comparison chart uses signed, server-scaled bars for income and expenses on the same scale; the table gives exact currency amounts, savings and comparable monthly expense changes. An account activity row opens that period's bank statement; **Inspect personal activity for this selection** carries the spending filters into [Reports & Analytics](reports.md).

For example, from a bank opening of `1000.00` and wallet opening of `100.00`, earn `500.00` in the bank, withdraw `200.00` to the wallet, spend `120.00` cash, then refund `20.00` to the wallet. The bank is `1300.00`, wallet `200.00`, income `500.00`, net expenses `100.00` and savings `400.00`.

## Safe retry and recovery

Opening and posting commands require an `Idempotency-Key`. The service compares a canonical payload (including currency, date, source/destination, exact minor units, fee, links and reference) **under the writer lock**. The same key and economics return the existing event ID, even after the original balance/remaining amount changes. Reusing a committed key for different details returns `409`. A statement reference is independently unique for an active booking within its source. Distinct legitimate same-day, same-amount purchases are allowed.

If a response is lost, retry the same form or use **Check submission receipt** before entering a different movement. Looking up a receipt does not discard unsent edits: inspect the earlier transaction, then explicitly acknowledge the receipt to clear the posting drafts. The tab retains only an opaque retry key in `sessionStorage`, not amounts or credentials. If the tab was closed, check the account statement before entering the payment again. The receipt survives restart and backup/restore along with the journal. `python -m backend check` and snapshot validation reconcile sealed events, balances, linked settlements, currency and receipts. See [operations](operations.md) for recovery and [the financial rules](../FINANCIAL_RULES.md) for the wider accounting contract.
