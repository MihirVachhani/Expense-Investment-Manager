# Using IPO Manager

## Register the issue and application

In **Issues & applications**, register the issue dates, per-share price band, shares per lot, issue details and description. Select an existing stock or enter the new stock's symbol and quote precision. Listing and allotment dates on the master are scheduled dates; a listing quote does not sell shares.

Enter each application separately, including its actual date, lots, description and identifying reference. **IPO Price** is the total subscription amount, not a per-share price; do not multiply it by the lots. **Value** is the original rounded advance. For example, ₹14,972 applied and ₹15,000 advanced stay two different numbers permanently. A self application can leave Value blank or retain a historical literal without creating a receivable. Application creation is a memo: record only actual funding movements in the ledger.

- **Owner:** select the actual paying bank and one of your two Demat accounts. Confirming owned allotment creates one acquisition in that broker/instrument position. It does not debit broker funds or require a separate buy.
- **Friend:** choose the principal-receivable arrangement when the friend owns the external shares. Type or reuse their name inline, enter their applying Demat and subscription-payment aliases, and select the owner's bank that actually sends the advance. The same person can have multiple applications and IPOs. The friend's own bank, holds, refunds and shares are external evidence; only the owner's advance, explicit entitlement and actual collections affect the owner's book. There is no inferred profit split, principal loss or nominee-to-owner transfer.

## Post funding and outcomes

1. For a friend, record **Money sent** on its actual date. Multiple installments can substantiate the original Value. Until then the record shows the difference; unsent money is not outstanding principal.
2. Confirm the actual subscription rail. A **lien** moves free bank cash to held cash within the same bank: statement total is unchanged and available funds fall. A **pre-debit** moves cash out of the statement into application transit. The IPO dashboard shows these separately.
3. Select **Allotted**, **Not Allotted** or **Cancelled**; **Pending** is the opening state. For partial allotment choose Allotted and enter the actual lots, whole shares, issue price and any charges paid from the reserved funds. If lien-funded shares are confirmed before the actual debit, select *debit still pending*: the position is booked against a payable, and the bank statement stays unchanged until **Confirm actual allotment debit**. A non-allotment or cancellation alone does not release cash.
4. Confirm each unused **lien release** or actual **cash refund** on its statement date. Several partial confirmations can clear a reservation. Neither is profit or a second receipt from the friend.

## Sales, agreements and receipts

Keep allotted shares or post one or more sales at the **actual selling price** with selling charges. Record the listing price separately. An owned sale uses the ordinary broker fill mechanics and explicit proceeds availability; a sale made in Demat & Investments also appears in the IPO history through its acquisition link. External sales remain in the friend's custody. **Friend receipts & fills** can allocate one external execution across applications for the same custody account and stock.

**Profit** is the last fill's net realized result at issue cost; **Total Profit** sums effective fill results for that application. The owner portfolio uses its normal per-broker weighted-average basis, so its gain can differ. The dashboard labels both measures and does not add them. Holding shares or recording a listing quote earns no sale profit.

For a friend, record the *cumulative* explicitly agreed owner profit (possibly zero), and whether the agreement is final. Only the increase in entitlement is investment income. When money arrives, enter its actual receiving bank, total, statement reference and application-by-application principal/profit split. An agreement and its collection can be entered together. One receipt produces one bank credit even if it settles several applications. The timeline shows separate principal and profit entries and the balances after each event.

| Example | Principal still owed | Agreed profit still owed |
| --- | ---: | ---: |
| ₹15,000 sent; original IPO Price ₹14,972, Value ₹15,000 | ₹15,000 | ₹0 |
| ₹3,000 owner profit agreed | ₹15,000 | ₹3,000 |
| ₹6,500 received: ₹6,000 principal + ₹500 profit | ₹9,000 | ₹2,500 |
| ₹11,500 received: ₹9,000 principal + ₹2,500 profit | **₹0** | **₹0** |

With the original advance reconciled, confirmed application funds cleared and agreement final, settlement is **Completed**. The original Value remains ₹15,000, and profit **received** totals ₹3,000. Friend settlement, allotment outcome and remaining share quantity are separate facts.

## Corrections and reference data

**Dashboard and reporting:** period flows and end-date balances have separate headings. Selecting an issue or applicant scopes the application totals, issue history and person summaries together. The settlement-receipts report carries the same filters and dates. Its rows show each application's allocation and balances after the event; inspecting the source shows the full posting. The bank table is the owner's whole bank position as of the end date. See [Dashboards and reports](reports.md).

Use a distinct statement **movement** reference for each real debit, fill, refund or receipt. Retries reuse the original submission key; after a lost reply, **Check submission receipt** retrieves the outcome. To correct a posted fact, reverse its latest dependent events in order, supply a reason and rebook. A combined receipt or external fill reverses across all of its allocations together. Correct an owned sale in the broker ledger. To correct application originals after an issue closes, explicitly link a replacement to the voided original and enter its correction date separately from its actual application date.

The implementation follows the supplied `IPO Managment` worksheet labels and worked examples. `Managment.xlsx` was not present for cell/formula verification. `Sheet1` was not read, and no PAN field or data was imported. The ambiguous `Collect` label is not posted as money: actual receipts and outstanding amounts are explicit.
