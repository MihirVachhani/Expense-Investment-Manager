"""Typed command and read contracts for the personal book. Money crosses HTTP as text."""

from datetime import date
from typing import Annotated, Literal

from pydantic import AfterValidator, Field, StringConstraints

from .contracts import Contract, Currency
from .money import MAX_MINOR


def canonical_day(value: str) -> str:
    if date.fromisoformat(value).isoformat() != value:
        raise ValueError("Use YYYY-MM-DD.")
    return value


Day = Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$"), AfterValidator(canonical_day)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Money = Annotated[str, Field(min_length=1, max_length=21)]
Source = Annotated[int, Field(ge=1, le=4)]
PositiveID = Annotated[int, Field(gt=0, le=MAX_MINOR)]
Mode = Literal["Cash", "UPI", "Debit Card"]


class BankInfo(Contract):
    name: Name
    bank_name: Name
    nickname: Name
    active: bool = True


class OpeningBank(BankInfo):
    opening_balance: Money


class AccountSetup(Contract):
    currency: Currency
    opening_date: Day
    banks: Annotated[list[OpeningBank], Field(min_length=3, max_length=3)]
    wallet_opening: Money


class CategoryEdit(Contract):
    name: Name
    active: bool = True


class CategoryItem(CategoryEdit):
    id: int


class CategoryView(CategoryItem):
    subcategories: list[CategoryItem]


class DatedCommand(Contract):
    currency: Currency
    date: Day
    description: Note = ""


class Spend(DatedCommand):
    kind: Literal["income", "expense"]
    source_id: Source
    amount: Money
    category_id: PositiveID
    subcategory_id: PositiveID | None = None
    mode: Mode
    reference: Name | None = None


class Transfer(DatedCommand):
    kind: Literal["transfer"]
    source_id: Source
    destination_id: Source
    amount: Money
    fee: Money = "0"
    delayed: bool = False
    reference: Name | None = None


class Funding(DatedCommand):
    kind: Literal["investment"]
    source_id: Source
    amount: Money
    reference: Name


class Adjustment(DatedCommand):
    kind: Literal["adjustment"]
    source_id: Source
    amount: Money  # signed correction, never a replacement balance
    description: Reason


class Refund(DatedCommand):
    kind: Literal["refund"]
    linked_id: PositiveID
    source_id: Source  # actual receiving source; reporting retains the expense dimensions
    amount: Money
    reference: Name | None = None


class Confirmation(DatedCommand):
    kind: Literal["confirmation"]
    linked_id: PositiveID
    amount: Money
    reference: Name | None = None


class Reversal(DatedCommand):
    kind: Literal["reversal"]
    linked_id: PositiveID
    description: Reason


FinancialCommand = Annotated[
    Spend | Transfer | Funding | Adjustment | Refund | Confirmation | Reversal, Field(discriminator="kind")
]


class Receipt(Contract):
    event_id: int


class AccountView(Contract):
    id: int
    kind: Literal["bank", "wallet"]
    name: str
    nickname: str
    bank_name: str
    active: bool
    opening_date: str
    opening_balance: str
    balance: str
    available: str
    blocked: str


class AccountBook(Contract):
    today: str
    as_of: str
    currency: Currency
    accounts: list[AccountView]
    transfer_in_transit: str
    investment_funding: str


class SpendRow(Contract):
    id: int
    date: str
    day: str
    month: str
    year: int
    kind: str
    transaction_type: str
    category: str
    subcategory: str
    mode: str | None
    source_id: int
    account: str
    destination_id: int | None
    destination: str | None
    amount: str
    fee: str
    currency: str
    description: str
    reference: str | None
    linked_id: int | None
    reversed_by: int | None
    delayed: bool
    account_change: str | None = None
    broker_account: str | None = None
    broker_action: str | None = None


class SpendPage(Contract):
    items: list[SpendRow]
    next_cursor: int | None


class JournalLine(Contract):
    code: str
    account: str
    signed_amount: str


class EventDetail(Contract):
    event: SpendRow
    recorded_at: str
    lines: list[JournalLine]
    related: list[int]
    remaining: str | None
    can_reverse: bool


class Bucket(Contract):
    label: str
    amount: str


class MonthFlow(Contract):
    month: str
    income: str
    expense: str
    savings: str
    expense_change: str | None
    plot_income: int
    plot_expense: int  # common signed scale for both chart series; exact amounts above


class AccountFlow(Contract):
    source_id: int
    account: str
    received: str
    paid: str
    count: int
    expense: str


class PersonalDashboard(Contract):
    start: str
    end: str
    income: str
    expense: str
    net_savings: str
    book: AccountBook
    monthly: list[MonthFlow]
    daily: list[Bucket]
    categories: list[Bucket]
    payment_modes: list[Bucket]
    activity: list[AccountFlow]
