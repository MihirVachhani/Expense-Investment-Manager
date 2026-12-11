"""Phase 3 API: quoted prices, quantities, percentages and cash all travel as strings."""

from typing import Annotated, Literal

from pydantic import Field, StringConstraints, field_validator

from .contracts import Contract, Currency
from .personal_models import Day, Money, Name, Note, PositiveID, Reason

BrokerID = Annotated[int, Field(ge=1, le=2)]
BankID = Annotated[int, Field(ge=1, le=3)]
Precision = Annotated[int, Field(ge=0, le=9)]
Timing = Literal["available", "pending"]
CHARGES = ("brokerage", "stt", "gst", "stamp", "other")


class BrokerInfo(Contract):
    nickname: Name
    broker_name: Name
    bank_id: BankID


class OpeningBroker(BrokerInfo):
    opening_balance: Money


class BrokerSetup(Contract):
    currency: Currency
    date: Day
    brokers: Annotated[list[OpeningBroker], Field(min_length=2, max_length=2)]


class InstrumentInput(Contract):
    name: Name
    symbol: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]
    kind: Literal["Stock", "ETF"]
    exchange: Annotated[str, StringConstraints(strip_whitespace=True, max_length=32)] = ""
    quantity_scale: Precision
    price_scale: Precision

    @field_validator("symbol", "exchange", mode="before")
    @classmethod
    def normalize_identity(cls, value):
        return value.strip().upper() if isinstance(value, str) else value


class InstrumentView(InstrumentInput):
    id: int


class Charges(Contract):
    brokerage: Money = "0"
    stt: Money = "0"
    gst: Money = "0"
    stamp: Money = "0"
    other: Money = "0"


class ReportCharges(Contract):
    brokerage: str
    stt: str
    gst: str
    stamp: str
    other: str


class BrokerCommand(Contract):
    broker_id: BrokerID
    currency: Currency
    date: Day
    description: Note = ""
    reference: Name | None = None


class CashTransfer(BrokerCommand):
    kind: Literal["deposit", "withdrawal", "ras"]
    bank_id: BankID
    amount: Money
    fee: Money = "0"
    timing: Timing
    bank_reference: Name | None = None


class LinkedCash(BrokerCommand):
    kind: Literal["match", "confirmation"]
    linked_id: PositiveID
    amount: Money
    bank_reference: Name | None = None
    expected_remaining: Money | None = None


class CashAdjustment(BrokerCommand):
    kind: Literal["adjustment"]
    amount: Money
    description: Reason


class OpeningHolding(BrokerCommand):
    kind: Literal["opening_holding"]
    instrument_id: PositiveID
    quantity: Money
    carrying_cost: Money


class SourceUnits(Contract):
    acquisition_id: PositiveID
    quantity: Money


class Fill(BrokerCommand):
    instrument_id: PositiveID
    quantity: Money
    price: Money
    charges: Charges


class Buy(Fill):
    kind: Literal["buy"]


class Sell(Fill):
    kind: Literal["sell"]
    timing: Timing
    sources: Annotated[list[SourceUnits], Field(max_length=100)] = Field(default_factory=list)


class ReleaseItem(Contract):
    sale_id: PositiveID
    amount: Money
    expected_remaining: Money | None = None


class Release(BrokerCommand):
    kind: Literal["release"]
    amount: Money
    items: Annotated[list[ReleaseItem], Field(min_length=1, max_length=100)]


class BrokerReverse(BrokerCommand):
    kind: Literal["reverse"]
    linked_id: PositiveID
    description: Reason


InvestmentCommand = Annotated[
    CashTransfer | LinkedCash | CashAdjustment | OpeningHolding | Buy | Sell | Release | BrokerReverse,
    Field(discriminator="kind"),
]
FillRequest = Annotated[Buy | Sell, Field(discriminator="kind")]


class FillPreview(Contract):
    gross: str
    charges: str
    purchase_cost: str | None
    net_proceeds: str | None
    released_basis: str | None
    realized: str | None
    return_percent: str | None


class Performance(Contract):
    purchase_cost: str
    gross_sales: str
    net_sales: str
    released_basis: str
    realized: str
    return_percent: str | None
    charges: ReportCharges
    total_charges: str
    transfer_fees: str
    bank_fees: str
    broker_fees: str


class BrokerView(BrokerInfo):
    id: int
    opening_date: str
    opening_funds: str
    available: str
    pending: str
    performance: Performance


class AcquisitionView(Contract):
    event_id: int
    date: str
    kind: str
    quantity: str
    remaining: str
    status: str
    sold_quantity: str
    original_cost: str
    allocated_basis: str
    net_sales: str
    realized: str
    sale_ids: list[int]


class PositionView(Contract):
    broker_id: int
    instrument: InstrumentView
    opened_quantity: str
    ipo_quantity: str
    purchased_quantity: str
    sold_quantity: str
    remaining_quantity: str
    remaining_cost: str
    average_cost: str | None
    average_purchase_cost: str | None
    status: str
    performance: Performance
    acquisitions: list[AcquisitionView]


class Outstanding(Contract):
    event_id: int
    date: str
    kind: str
    original_action: str
    broker_id: int | None
    bank_id: int | None
    reference: str | None
    remaining: str


class BrokerDashboard(Contract):
    today: str
    as_of: str
    performance_from: str | None
    currency: Currency
    banks_ready: bool
    brokers: list[BrokerView]
    instruments: list[InstrumentView]
    positions: list[PositionView]
    performance: Performance
    available_funds: str
    pending_proceeds: str
    outstanding: list[Outstanding]


class AllocationView(Contract):
    event_id: int
    quantity: str
    net: str
    basis: str


class BrokerRow(Contract):
    event_id: int
    date: str
    recorded_at: str
    action: str
    reverses_action: str | None
    broker_id: int
    broker: str
    bank_id: int | None
    instrument_id: int | None
    symbol: str | None
    quantity: str | None
    price: str | None
    currency: str
    amount: str
    fee: str
    gross: str
    net: str
    basis: str
    realized: str
    return_percent: str | None
    charges: ReportCharges | None
    trade_charge_total: str
    pending: bool
    linked_id: int | None
    reversed_by: int | None
    reference: str | None
    bank_reference: str | None
    description: str
    allocations: list[AllocationView]
    releases: list[ReleaseItem]
    lines: dict[str, str]


class BrokerPage(Contract):
    items: list[BrokerRow]
    next_cursor: int | None
