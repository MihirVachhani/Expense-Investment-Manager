# Financial rules and reconciliation examples

**Posting contract for v1.** Phases 2–5 implement personal banking, broker investments, [fixed deposits](docs/fixed-deposits.md) and [IPOs](docs/ipos.md). The default is INR; there is no unrealized P&L. Synthetic arithmetic examples run with `python -m doctest -v FINANCIAL_RULES.md`. `tests/test_personal.py`, `tests/test_investments.py`, `tests/test_fixed_deposits.py`, `tests/test_ipos.py` and the service/browser checks exercise the actual journal and reports.

## One book, one source of balances

Use debit-positive, credit-negative signed legs; each financial event balances to zero in book currency. An asset or expense increases by debit; a liability, equity or income increases by credit. A single-currency book is proposed; select currency at setup (INR, scale 2 by default) and lock it once posted. No FX conversion. All currency inputs/outputs are decimal strings; store integer minor units. Preserve independent scales for prices, quantities and annual rates. Use exact integer/rational intermediate calculations, rounding to the currency unit **once at the specified boundary** (nearest, ties to even unless a recorded bank convention says otherwise). Reject silently lossy inputs and out-of-range results; reversible legs must also fit when negated.

`balance(account, t) = sum(all posted signed legs to that account effective on or before t)`, including opening and reversal legs. Opening is a real equity-backed entry, never an extra amount added to this sum. Use effective date plus stable sequence; recorded-at UTC answers *when entered*. Period flows use only effective dates in the requested inclusive interval. Preserve original event, amount, links and recorded time; corrections append compensating postings/subledger movements. Never recalculate later posted gains silently after backdating a trade.

| Economic event | Debit → credit (simplified) | Personal Dashboard treatment |
| --- | --- | --- |
| Earn or spend | Bank/wallet → personal income; or personal expense → bank/wallet | Income or expense exactly once. A merchant refund debits receiving cash and credits the linked expense; cap against original less prior refunds. |
| Bank transfer or cash withdrawal | Destination cash → source cash; any explicit bank fee debits expense separately | Principal is a transfer. A transfer of 100 with a fee of 1 reduces source by 101; expense is 1. |
| Deposit/withdraw at broker; Running Account Settlement | Broker free → bank free for deposit; bank free → broker free for payout | Transfer, never spending, income or realized profit. No second bank entry for the same statement movement. |
| Stock/ETF buy / sell | Buy: cost asset → broker free. Sale: debit net cash/pending, credit released basis, balance to investment gain (debit for loss) | Investment. Neither purchase outlay nor gross/net sale proceeds enter personal income/expense. |
| FD creation / maturity | Move bank → FD asset; redeem principal back to bank and recognize only confirmed interest not already earned | Investment principal is never personal expense. FD interest is investment income, separate from personal earnings. |
| Own IPO hold/refund | Reclassify available cash into held/transit; release unused funds or book actual refund once | Transfer/asset movement, never income. |
| Friend advance / collection | Receivable → owner bank; receipt reverses principal receivable, with any profit explicitly split | Advance is a receivable, not spending. No personal income from principal or from a broker sale. |
| Opening, adjustment, liability | Named asset/liability against opening equity or an explicit adjustment counterpart | `Other`: neither unexplained income nor spending. A category or payment mode cannot change the economic role. |

Personal income = negated sum of **personal-income** legs; net expense = sum of **personal-expense** legs including refunds; net savings = personal income − net expense. For spending charts group these same legs by original category, payment mode and account. A transfer/investment may appear once in Daily Spend for traceability with zero effect on these KPIs. Distinguish refund on its actual date from a correction of a mistaken historical posting. Contra-expenses may make a particular period negative; do not clip to zero.

## Bank, wallet and broker funds

**Phase 2 booking boundary:** four explicit opening facts, no overdrafts or inferred liabilities, bank-local statement references, one book currency. A completed bank investment funding movement debits the investment-funding clearing asset and credits that bank; matching broker cash later must clear that asset. The bank-held bucket is zero until an actual hold feature is authorized. All-zero openings allow a currency change until the first nonzero journal line; subsequent reversals do not unlock it. The [personal guide](docs/personal-finance.md) describes adjustments, refund limits, pending transfers, as-of reports and retries.

- **Bank statement balance** = available bucket + still-owned lien/held bucket for that bank. **Available** excludes holds. A confirmed actual subscription debit leaves bank balance and goes to IPO transit; it is not also a lien. Reject an overdraft by default; approval needed for a real credit facility.
- **Cash** = opening + external cash receipts + bank withdrawals into wallet − cash spending − deposits back into a bank ± linked refunds/adjustments. All three banks reference one wallet. Cash corresponds to wallet; UPI/debit card to a selected bank. An internal transfer may have no retail payment mode; it should not appear as spending in a payment-mode chart.
- **Demat available funds** = opening + confirmed deposits − withdrawals − Running Account Settlements − separately charged source transfer fees − all-in buys + net **immediately available** sale proceeds + releases of pending proceeds ± explicit adjustments. If a broker holds sale proceeds, debit `broker_pending` at sale; on confirmation Dr free / Cr pending. Release allocations must sum to the transfer and cannot exceed the same broker's outstanding amounts per fill. A ₹100 payout with a ₹1 source fee reduces available by ₹101; tag the separate service-fee expense to that source, not the ₹100 principal. Trade charges already included in cost/proceeds are not transfer fees. Proposed: buys consume free funds at execution; no margin, shorting or assumed settlement delay.
- **Different statement dates:** a same-day confirmed internal transfer can post both endpoints in one entry. If only the source debit is confirmed, Dr transfer-in-transit / Cr source (plus any explicit fee). On the actual destination date Dr destination / Cr transfer-in-transit; link both events to the same transfer, cap confirmations at principal and never count it as two transfers in activity. This applies to bank↔broker and delayed bank↔bank payments. Do not make tomorrow's funds available today.

Example in paise: opening bank ₹1,000 and wallet ₹100; earn ₹500, withdraw ₹200 into the wallet, spend ₹120 in cash and receive a ₹20 cash refund. The withdrawal changes the account mix, not savings.

```pycon
>>> from fractions import Fraction as F
>>> bank, wallet = 100000 + 50000 - 20000, 10000 + 20000 - 12000 + 2000
>>> expense = 12000 - 2000
>>> bank, wallet, expense, 50000 - expense, bank + wallet - 110000
(130000, 20000, 10000, 40000, 40000)
>>> payout, fee, broker_open = 10000, 100, 100000  # delayed RAS, paise
>>> broker_after = broker_open-payout-fee
>>> (broker_after, payout, 0), (broker_after, 0, payout)  # broker / transit / receiving bank
((89900, 10000, 0), (89900, 0, 10000))

```

## Stock and ETF cost, holdings and realized return

**Phase 3 implementation:** choose immutable quantity and quote scales (0–9) per instrument and actual cash timing per fill. Unknown opening cost is not accepted; an explicitly known zero is distinct. Direct deposits require a unique bank-debit reference. Previously funded Phase 2 advances are matched in clearing, without a new bank leg, and partial matches retain their effective destination broker. Multi-sale cash releases require an independently entered statement total equal to the per-sale allocations. Bank-paid transfer fees and broker-paid remittance fees are displayed separately from trade charges. Signed reversal history reconciles to the as-of report. The [investment guide](docs/investments.md) describes posting, source selection and correction steps.

One pool per **owned Demat × instrument** (and book currency). `gross = round(quantity × execution unit price)` at the fill boundary. Reconcile to the broker's actual consideration; any discrepancy must be explained explicitly. `all-in buy cost = gross + brokerage + STT + GST + stamp duty + other buy charges`. Capitalize once. `net sale proceeds = gross − all sell charges`. No double expense for a capitalized/deducted fee. Missing cost for an opening holding is not zero: obtain the historical carrying value before allowing a realized calculation.

**Moving weighted average, not FIFO.** On each acquisition combine the previous remaining integer basis and units with the new all-in cost and units. Start a new allocation interval `(B, Q)` from these totals. Until the next acquisition, for cumulative units sold `s`, cumulative basis released is `round_even(B × s / Q)` in minor units. Each sale releases the new target minus the amount released previously. This is weighted-average allocation with cumulative rounding: splitting a sale cannot lose a paise; a full close releases exactly `B`. A new purchase resets the interval using only the remaining basis/units. Store audited inputs/outputs; no division by a rounded display unit cost.

To correct a fill, first unwind dependent releases/sales in reverse dependency order. A reversal restores the **prior allocation interval, sold counter, released basis and source allocations**. It is not a new purchase at the residual average. Keep the broker occurrence/reference through the reversal and replacement and allow only one effective revision. Example: an interval with 7 paise over 3 units releases 2, then 3. Undo and replace that second sale: it must release 3 again, not 2 from treating the remaining 5/2 as a fresh interval.

- Purchased units/cost are the sums of buy fills in scope. Opening and owner IPO acquisitions are separately labelled additions. Remaining units = all owned acquisitions − disposals; remaining basis = all acquisition costs − released basis. Display average remaining cost = remaining basis / remaining units (unavailable on zero). Oversales or cross-account attribution fail. Position or individual acquisition: **Open** (units acquired, none sold), **Partially Sold**, **Closed** (none left). Pool lifecycle restarts on reopening; historical closed cycles remain visible.
- Sale P&L = net proceeds − released pooled basis; realized P&L = signed sum of those gains/losses. Realized return % = `100 × sum(realized P&L) / sum(released basis)` for the disposals being reported; undefined for zero basis. Do not average percentages. Total sales should expose gross, charges and net; total purchase outlay is a flow, remaining basis an asset.
- Link each sale to acquisition quantities from the **same** position. Propose explicit owner selection for IPO tags, stable oldest-available order for otherwise unselected quantities. These links explain which units were sold, not which prices determine cost. Split a fill's net proceeds and pooled released basis by assigned units, using differences of rounded cumulative shares in stable source-ID order, final residual exact. The attributed sums must equal the one booked sale.

**Brief example:** buy 20 @ ₹500; sell 10 @ ₹600 then 10 @ ₹650, zero charges: gains ₹1,000 and ₹1,500, no remaining unit, 25% total realized return. **Discriminating example:** in one Demat buy 10 @ ₹100 plus ₹10 charges and 10 @ ₹200 plus ₹10 charges. Average ₹151, not the first buy's ₹101. Sell 5 @ ₹180 less ₹5 fees, then add 5 @ ₹120. A final sale of 20 @ ₹150 less ₹10 exactly clears the recomputed pool. The broker below starts with ₹6,000, receives ₹1,000, returns ₹300 and pays ₹200 in Running Account Settlement.

```pycon
>>> gains = (10*(600-500), 10*(650-500))  # rupees in this first illustration
>>> gains, sum(gains), F(100*sum(gains), 20*500)
((1000, 1500), 2500, Fraction(25, 1))
>>> B, Q = (10*10000+1000) + (10*20000+1000), 20  # paise thereafter
>>> basis1, net1 = round(F(B*5, Q)), 5*18000-500
>>> B//Q, basis1, net1, net1-basis1, (Q-5, B-basis1)
(15100, 75500, 89500, 14000, (15, 226500))
>>> new_B, new_Q = B-basis1 + 5*12000, Q-5+5
>>> net2 = 20*15000-1000
>>> new_Q, new_B, net2-new_B, net1-basis1+net2-new_B
(20, 286500, 12500, 26500)
>>> free_after_buys = 600000+100000-30000-20000-B
>>> free_after_buys, net1, free_after_buys+net1  # prior free, pending, free after release
(348000, 89500, 437500)
>>> first_half = round(F(5, 2))  # two units with five paise of basis
>>> first_half, 5-first_half
(2, 3)
>>> release1 = round(F(7,3)); restored_second = round(F(7*2,3))-release1
>>> release1, restored_second, round(F(7-release1,2))  # last number is the incorrect reset result
(2, 3, 2)

```

## IPO applications and settlements

**Originals:** IPO Price is the actual **total application amount**, never the price per share. Value is the **rounded amount advanced**. Preserve both. Record per-share issue price, lot size, allotted units, listing quote and actual sale fills separately. Do not multiply the application total by lots again. A friend advance funded by the owner and the actual subscription payment account can be different accounts. Original Value is not an editable outstanding balance. A self-application without an advance can leave Value blank or preserve a supplied historical literal as reference; neither generates a receivable.

### Owned application: cash and custody

1. **Lien rail:** on confirmed block Dr bank-held / Cr bank-free. **Pre-debit rail:** on actual debit Dr IPO-transit / Cr bank-free. A request alone is memo-only. Track amounts per application, custody and rail. Do not book both rails for the same rupees.
2. At confirmed entitlement to shares, recognize actual units/cost in the applying owner's Demat **once**. If cash is already debited into transit, credit transit. If the ASBA debit occurs the same day, credit held. If shares are confirmed **before** the statement debit, Dr position cost / Cr IPO allotment payable; on the actual bank debit Dr that payable / Cr held. An unchanged bank statement must still reconcile on the intervening date. A notice without confirmed entitlement is memo evidence only. Explicit extra fees require a named funding leg; never fabricate quantity from the listing quote. A genuine partial result is `Allotted`; Pending, Not Allotted and Cancelled have no owned shares.
3. Unused lien: Dr free / Cr held; actual cash refund after pre-debit: Dr destination bank / Cr transit. Per application/rail, **confirmed funding** = actually consumed funding + confirmed release/refund + still held/in transit; an application request for ₹14,972 can have **zero** confirmed funding. An unpaid allotment payable is not a consumption of the bank hold. Full allotment can consume all; non-allotment/cancellation releases/refunds only on confirmation. A broker notice and a bank receipt for the same release are two pieces of evidence, not two credits. Separate expected refund from confirmed amount and label release vs cash credit.

Example: bank ₹20,000; block ₹14,972 (2 lots of 38 at ₹197); allotted 1 lot. Neither applying nor releasing the unused ₹7,486 affects personal earnings. With pre-debit, the same unused ₹7,486 stays in transit until the cash credit arrives.

```pycon
>>> start, application, allotted_cost = 20000*100, 14972*100, 38*197*100
>>> held_after_allot = application-allotted_cost
>>> free_at_block, free_final = start-application, start-application+held_after_allot
>>> free_at_block, allotted_cost, held_after_allot, free_final, free_final+allotted_cost
(502800, 748600, 748600, 1251400, 2000000)
>>> free_at_block+application+allotted_cost-allotted_cost  # bank incl. hold + shares - unpaid allotment
2000000

```

### Friend-funded-by-owner application: principal, profit and settlement

Proposed **receivable model** for the brief's “money advanced to friends”: owner bank pays the friend → Dr that application's principal receivable / Cr bank for the actual money sent. Tag original funding installments as one group. Confirm original Value against their sum; an advance of ₹10,000 then ₹5,000 substantiates ₹15,000, not ₹10,000. Keep an incomplete group's target or a supplied original literal intact and flag any difference; neither is an unsent cash posting. Further supplemental disbursements, if authorized, are separate events. Friend applies/blocks/unblocks/receives refund in their own account: record timeline evidence and external custody, not additional owner cash, stock or receivables. The ₹28 difference between ₹15,000 advanced and ₹14,972 applied is already in principal outstanding.

- `outstanding principal = actual advances − principal returned` (minus only a separately agreed, evidenced principal write-down **if** a loss policy is approved). Never assume a disappointing sale reduces the debt or that a return includes profit. Allocate a receipt by application and component; the split sum must equal actual owner cash, and neither component may exceed outstanding. A receipt can cover several applications, but only one bank credit is recorded.
- Proposed profit recognition: record **agreed owner entitlement** separately from the friend's gross deal result: Dr friend-profit receivable / Cr IPO investment income for the **increment** in confirmed entitlement. A final statement restating the same amount adds zero. Receiving that profit Dr bank / Cr profit receivable, **no second income**. Agreement and collection may occur in one atomic command. `profit due = cumulative confirmed entitlement − profit received`; estimates are neither assets nor income. Record installments and a final agreement even if profit is zero. Preserve originals and reverse/rebook an erroneous agreement explicitly. A friend's refund becomes owner cash only upon documented receipt and allocation.
- Settlement status is derived: pending before payments, partial while obligations remain, awaiting final statement when amounts are clear but entitlement is not final, completed when principal and agreed-profit due are zero and application cash movements/final agreement reconcile. Keep allotment status, settlement status and open-share status independent. For self, cash settlement completes when the actual allotment/refund reconciles, even if shares are retained.
- **Implemented ownership choice:** each application explicitly selects owner-beneficial shares in the named owner Demat or a friend-held application with an owner receivable. No nominee conversion, principal write-down or inferred profit split. The owner enters confirmed cumulative entitlement and its finality. An otherwise reconciled friend repayment does not require inventing an external allotment or sale to close the owner's cash obligation.

Example: Value ₹15,000, IPO Price ₹14,972. An agreed ₹3,000 owner profit is paid in two receipts: ₹6,500 = ₹6,000 principal + ₹500 profit; ₹11,500 = ₹9,000 + ₹2,500. Cash returned totals ₹18,000, principal and profit due both close, and the original fields remain ₹14,972 and ₹15,000.

```pycon
>>> value, entitled = 15000*100, 3000*100
>>> first, last = (6000*100, 500*100), (9000*100, 2500*100)
>>> value-application, value-first[0], entitled-first[1]
(2800, 900000, 250000)
>>> value-first[0]-last[0], entitled-first[1]-last[1], first[1]+last[1], sum(first)+sum(last)
(0, 0, 300000, 1800000)

```

### Share sales, Profit and Total Profit

Maintain actual per-fill quantity, price, date and selling charges. Holding or listing creates **no profit**. Proposed worksheet mapping: **Profit** per sale = allocated net actual proceeds − proportionate **issue acquisition cost** of the IPO units sold; **Total Profit** = sum of those realized deal results per application, not Profit multiplied by lots. Allocate issue cost by cumulative quantity with last-unit residual, as above. Display sell fills; for a single summary price use quantity-weighted actual execution price, not net proceeds per unit or a listing quote. Unsold shares have no realized result. External friend sale evidence follows the same deal arithmetic but does not post owner Demat gain. Actual owner's entitlement and profit received remain separate columns/metrics.

For owner holdings, legally owned shares enter the same weighted-average pool as the owner's other shares of that instrument. **IPO deal performance** (issue basis) and **posted portfolio P&L** (pooled basis) can differ. Show both with labels/drill-downs; never add the deal result to investment earnings or Overview. E.g. two existing shares @ ₹50 plus two IPO shares @ ₹100; the two tagged IPO shares sell @ ₹120 without fees. The portfolio posts ₹90; the IPO deal analysis shows ₹40. Neither is the listing-day gain.

```pycon
>>> net = 2*120; pooled_release = round(F((2*50+2*100)*2, 4))  # rupees
>>> net-pooled_release, net-2*100
(90, 40)
>>> fills = [(10, 21000, 600), (28, 19000, 800)]  # units, execution paise/unit, fee paise
>>> deal_results = [q*px-fee-q*19700 for q,px,fee in fills]  # 38 IPO units at issue cost of INR 197
>>> deal_results, sum(deal_results), sum(q for q,_,_ in fills)
([12400, -20400], -8000, 38)

```

### Reference mapping and evidence boundary

`Managment.xlsx` was not available in the project at planning or implementation time. The mapping uses the **supplied labels and worked examples**. Workbook-specific cells and formulas have not been verified. Only `IPO Managment` may be consulted; `Sheet1` is excluded. There is no workbook importer or PAN field.

| Supplied labels | Application mapping; private workbook formula semantics remain unverified |
| --- | --- |
| IPO Name, Application/Allotment/Listing Date, Allotment Status, lots and quantity | Issue + dated application/outcome + custody, with issue-level defaults and actual application events. |
| IPO Price, Value, Apply Account, Payment Account | Immutable actual subscription total, original rounded advance, applying custody account, actual subscription source. Owner funding source is a separate link. |
| Refund Amount, Listing Price, Selling Price, Profit, Total Profit, Settlement Status | Confirmed rail-specific release/refund; reference quote; real fill(s); per-fill and cumulative deal profit (proposed); derived settlement. A historical recorded number is evidence, not an instruction to post it twice. |
| Account, Total Balance, Blocked Amount, Available Balance | Classify account ownership first; distinguish bank statement, owned holds and spendable cash vs external memo balances. Recompute from verified events, not imported dashboard totals. |
| Name, PAN, Collect | Reusable applicant alias only; PAN excluded. Confirm whether `Collect` meant cash received, amount still due or a reminder before mapping to any settlement. |
| IPO Name summary, Total Money Apply, Total Lots | Aggregate original application amounts and applied lots by issue. Show actual cash advanced/blocked separately. Never import a summary as another application. |

## Fixed deposits: principal, interest and maturity

Creation Dr FD principal / Cr linked bank. Keep original terms, changing bank quotes and posted results separately. `P` is original principal, `r` the exact nominal annual rate as a fraction (8% = 0.08). Record payout vs reinvest, day count, frequency, schedule and rounding convention. Do **not** silently choose a frequency, tax rate or tax treatment.

- **Simple, explicitly ACT/365 Fixed:** elapsed days = actual calendar days `[start, min(as_of,maturity))`, floored at zero; estimated gross interest `P × r × days / 365`. A leap day counts once; denominator is 365 only for this selected convention. No earnings before start or projected beyond maturity. Days remaining = `max(maturity_date − as_of_date, 0)` in calendar days.
- **Cumulative compound example:** explicit nominal rate, `m` reinvestments/year, anchored contractual schedule, `n` completed periods. Full-period balance `P(1+r/m)^n`. If the contract permits proportional simple stub interest, multiply by `1+(r/m)u`, where `u = actual elapsed days / actual days in that scheduled period`. An initial/final stub needs its contractual reference dates. Record month-end/leap scheduling and whether to round each capitalization or final value only; for per-period rounding, iterate rounded capitalizations. Do not apply this formula to a payout FD that does not reinvest.
- **Periodic payout:** model paid coupons as cash, not capitalized principal. Estimate each contractual coupon on outstanding principal; show lifetime interest, coupons already paid and expected **cash at maturity** separately. Expected final cash = projected principal plus unpaid interest due at maturity, not principal plus all previously paid coupons. For unusual/unknown conventions, show “estimate unavailable” and a separately labelled bank quote if supplied.
- **Book vs estimate:** retain the dated estimate, inputs and calculation version. Projected accrual is not automatically posted income. Confirmed accrual Dr FD-interest receivable / Cr FD interest income. Allocate each later payout/capitalization to specific accruals it clears; recognize only previously unbooked confirmed interest. Capitalized interest moves from receivable to carrying principal (not a second income). Earned = cumulative confirmed interest income; distinguish paid, capitalized and still receivable. Show original principal and current carrying principal separately.
- **Actual maturity:** retain original estimate and bank quote; actual settlement posts actual cash and clears remaining principal/confirmed interest. If ₹100 interest was already accrued, ₹90 cash plus ₹10 documented withholding clears ₹100 with zero additional income. Record an explicit withholding counterpart (recoverable tax asset only if confirmed recoverable; otherwise an approved tax-expense role). Do not assume tax treatment. Net-only receipts with an unknown split are retained as unreconciled evidence; do not mark the bank/FD reconciled or invent gross income. Maturity date alone doesn't redeem the FD. No renewal or premature withdrawal in v1.

Example (paise): ₹10,000, 8%, 365 days ACT/365F gives ₹800 gross; at day 90 projected accrual is ₹197.26. The same principal at a stated quarterly nominal rate compounded for two full periods gives ₹10,404. On actual maturity of the simple case, if ₹200 interest was already booked but unpaid, only ₹600 additional interest is income at redemption (no withholding in this example).

```pycon
>>> P, r = 10000*100, F(8,100)
>>> i90, i365 = round(P*r*F(90,365)), round(P*r*F(365,365))
>>> i90, i365, P+i365, round(P*(1+r/4)**2)
(19726, 80000, 1080000, 1040400)
>>> round(P*(1+r/4)*(1+(r/4)*F(1,2)))  # one full quarter and a contractually pro-rated half-quarter
1030200
>>> accrued_before, final_bank = 20000, P+i365
>>> final_interest = final_bank-P-accrued_before
>>> final_interest, sum((final_bank,-P,-accrued_before,-final_interest))
(60000, 0)
>>> sum((9000, 1000, -10000))  # cash + documented withholding - previously accrued interest
0

```

## Assets, liabilities and net worth

**Phase 6 reporting:** [Overview and Reports](docs/reports.md) implement these definitions from sealed ledger lines. Overview reconciles net worth independently against equity and cumulative results. Period metrics include reversals on their effective dates; a date range never truncates the history required to calculate a closing balance. Interest forecasts, external friend holdings and the alternative IPO deal-profit analysis are excluded from owner assets. Exact integer totals remain valid beyond one SQLite integer or JavaScript's safe-number range.

**Total financial assets at book cost** = owned bank statement balances (available + liens) + common wallet + broker available + still-pending broker proceeds + remaining owned investment basis + FD carrying principal + confirmed uncapitalized/unpaid FD interest + owner IPO pre-debit transit + outstanding friend principal + explicitly agreed unpaid friend profit + ordinary internal-transfer transit + any confirmed recoverable tax asset. Each term is a **disjoint asset ledger role**; reconcile to the complete asset trial balance. No external friend bank/holdings, gross IPO deal profits, projected FD maturity or listing/market price. An IPO allotment belongs inside owned investment basis; its unpaid allotment payable belongs in liabilities. A lien already belongs inside its bank balance. Paid receivables have become cash, not both.

Outstanding liabilities = negative of the signed sum of posted liability accounts. **Net worth = total financial assets − outstanding liabilities**, at the same as-of date. If there are no recorded liabilities, display zero, not an estimate. Personal savings, trading gains and IPO receipts explain changes over time; they are not additive asset categories. Reconcile `assets − liabilities` to opening equity plus cumulative earnings/expenses and controlled equity changes.

Example in rupees: bank ₹12,000 free + ₹1,000 held, cash ₹500, broker ₹2,000 free + ₹200 pending, shares ₹3,000 basis, FD ₹4,000 carrying principal + ₹80 confirmed unpaid interest, IPO transit ₹300, friend ₹1,500 principal + ₹100 agreed profit, liabilities ₹2,500:

```pycon
>>> assets = sum((12000+1000, 500, 2000+200, 3000, 4000+80, 300, 1500+100))
>>> assets, assets-2500
(24680, 22180)

```

## Acceptance at implementation time

For each command test balanced postings, dated state after reopening the DB, read-model totals, reversal/compensation and rejected invalid inputs. Race two commands against the same remaining units/hold/receivable; a duplicate key returns one event, a changed payload conflicts, distinct valid same-amount installments remain possible. Inject a failure after the first leg and check no receipt, cash leg, allocation or status survives. Include non-allotment and cancellation, duplicate refund vs unblock, oversale, partial and final sale with rounding, over-repayment, a receipt covering two applications, broker cash timing, unsupported FD terms and recovery of the same numbers from backup. [Phase gates](DEVELOPMENT_ROADMAP.md) assign these tests to the modules that will actually post the events.
