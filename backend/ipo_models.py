from typing import Annotated, Literal

from pydantic import Field, model_validator

from .contracts import Contract, Currency
from .fd_models import BankID
from .investment_models import BrokerID, InstrumentInput, Timing
from .personal_models import AccountView, Day, Money, Name, Note, PositiveID


class OfferInput(Contract):
    currency: Currency
    name: Name
    instrument_id: PositiveID | None = None
    instrument: InstrumentInput | None = None
    open_date: Day
    close_date: Day
    allotment_date: Day | None = None
    listing_date: Day | None = None
    band_low: Money
    band_high: Money
    lot_size: Annotated[int, Field(gt=0, le=1_000_000_000)]
    issue_details: Note = ""
    description: Note = ""

    @model_validator(mode="after")
    def valid(self):
        if (self.instrument_id is None) == (self.instrument is None):
            raise ValueError("Select a stock or define a new stock.")
        if (
            self.close_date < self.open_date
            or (self.allotment_date and self.allotment_date < self.close_date)
            or (self.listing_date and self.listing_date < (self.allotment_date or self.close_date))
        ):
            raise ValueError("Check the issue calendar.")
        return self


class OfferView(Contract):
    id: int
    name: str
    instrument_id: int
    symbol: str
    open_date: str
    close_date: str
    allotment_date: str | None
    listing_date: str | None
    band_low: str
    band_high: str
    lot_size: int
    issue_details: str
    description: str


class ApplicationInput(Contract):
    currency: Currency
    offer_id: PositiveID
    ownership: Literal["self", "friend_receivable"]
    broker_id: BrokerID | None = None
    friend: Name | None = None
    apply_account: Name | None = None
    external_payment_account: Name | None = None
    bank_id: BankID
    rail: Literal["lien", "predebit"]
    date: Day
    applied_lots: Annotated[int, Field(gt=0, le=1_000_000_000)]
    ipo_price: Money
    value: Money | None = None
    reference: Name
    description: Note = ""
    replaces_id: PositiveID | None = None
    correction_date: Day | None = None


class IPOCommand(Contract):
    action: Literal["advance", "fund", "outcome", "pay", "refund", "listing", "entitle", "sale", "reverse"]
    currency: Currency
    date: Day
    reference: Name
    broker_reference: Name | None = None
    description: Note = ""
    amount: Money = "0"
    outcome: Literal["Allotted", "Not Allotted", "Cancelled"] | None = None
    lots: Annotated[int, Field(ge=0, le=1_000_000_000)] = 0
    quantity: Money = "0"
    unit_price: Money = "0"
    fees: Money = "0"
    payment_timing: Literal["confirmed", "awaiting_debit"] | None = None
    sale_timing: Timing | None = None
    entitlement: Money | None = None
    final: bool = False
    linked_id: PositiveID | None = None
    expected_revision: PositiveID | None = None


class ReceiptSplit(Contract):
    app_id: PositiveID
    principal: Money
    profit: Money
    entitlement: Money | None = None
    final: bool = False
    expected_revision: PositiveID | None = None


class FriendReceipt(Contract):
    currency: Currency
    date: Day
    bank_id: BankID
    amount: Money
    reference: Name
    description: Note = ""
    splits: Annotated[list[ReceiptSplit], Field(min_length=1, max_length=100)]


class ExternalAllocation(Contract):
    app_id: PositiveID
    quantity: Money
    expected_revision: PositiveID | None = None


class ExternalFill(Contract):
    currency: Currency
    date: Day
    reference: Name
    unit_price: Money
    quantity: Money
    fees: Money
    description: Note = ""
    allocations: Annotated[list[ExternalAllocation], Field(min_length=1, max_length=100)]


class IPOHistory(Contract):
    event_id: int
    date: str
    action: str
    reference: str
    amount: str
    principal: str
    profit: str
    entitlement: str | None
    final: bool
    quantity: str
    unit_price: str | None
    fees: str
    deal_profit: str | None
    pooled_profit: str | None
    description: str
    linked_id: int | None
    cash_lines: dict[str, str]
    settlement_components: dict[str, str]
    principal_due_after: str
    profit_due_after: str


class ApplicationView(Contract):
    id: int
    offer_id: int
    ipo_name: str
    applicant: str
    friend_id: int | None
    broker_id: int | None
    apply_account: str
    payment_account: str
    funding_bank_id: int
    rail: str
    application_date: str
    reference: str
    description: str
    applied_lots: int
    ipo_price: str
    value: str | None
    allotted_lots: int
    allotted_quantity: str
    remaining_quantity: str
    allotment_date: str | None
    allotment_status: str
    listing_date: str | None
    listing_price: str | None
    selling_price: str | None
    refund_amount: str
    funded: str
    blocked: str
    in_transit: str
    value_difference: str | None
    replaces_id: int | None
    unpaid_allotment: str
    advanced: str
    principal_returned: str
    outstanding_principal: str
    profit_received: str
    outstanding_profit: str
    profit: str | None
    total_profit: str
    portfolio_profit: str
    settlement_status: str
    revision: int
    reversible_event: int | None
    acquisition_id: int | None
    history: list[IPOHistory]


class IssueSummary(Contract):
    offer_id: int
    name: str
    applications: int
    lots: int
    applied: str
    profit: str


class IPODashboard(Contract):
    currency: Currency
    today: str
    as_of: str
    offers: list[OfferView]
    friends: list[str]
    applications: list[ApplicationView]
    counts: dict[str, int]
    totals: dict[str, str]
    by_ipo: dict[str, int]
    by_friend: dict[str, str]
    friend_profit_due: dict[str, str]
    issue_summaries: list[IssueSummary]
    payment_banks: list[AccountView]
    activity_from: str | None
    period_activity: dict[str, str]
    people: list["PersonSummary"]


class PersonSummary(Contract):
    key: str
    name: str
    applications: int
    allotted: int
    completed: int
    advanced: str
    refunded: str
    principal_due: str
    profit_due: str
    profit_received: str
