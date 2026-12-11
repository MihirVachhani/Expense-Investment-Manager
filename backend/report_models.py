"""Read-only analytics contracts. Financial values are fixed-scale decimal strings."""

from calendar import monthrange
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .contracts import Contract, Currency
from .journal import FinanceError, book_today
from .personal_models import AccountView, Day, PositiveID

Month = Annotated[str, Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]
Year = Annotated[int, Field(ge=1, le=9999)]
Applicant = Annotated[str, Field(pattern=r"^(owner|friend:[1-9][0-9]{0,17})$")]
Section = Literal["personal", "investments", "positions", "ipo", "deposits", "balances"]


def window(db, start=None, end=None, month=None, year=None):
    today = book_today(db)
    if (month or year is not None) and (start or end or (month and year is not None)):
        raise FinanceError("Select a date range, a month, or a year, not more than one.")
    if month:
        try:
            y, m = map(int, month.split("-"))
            start = date(y, m, 1).isoformat()
            end = date(y, m, monthrange(y, m)[1]).isoformat()
        except ValueError as exc:
            raise FinanceError("Choose a valid calendar month.") from exc
    elif year is not None:
        start = date(year, 1, 1).isoformat()
        end = date(year, 12, 31).isoformat()
    if month or year is not None:
        end = min(end, today)
    end = end or today
    if end > today or (start and start > end):
        raise FinanceError("Choose an inclusive period ending on or before the book date.")
    return start, end


class ReportQuery(BaseModel):
    # Query strings arrive as text. The usual validated types coerce IDs only, never financial amounts.
    model_config = ConfigDict(extra="forbid")
    section: Section = "personal"
    start: Day | None = None
    end: Day | None = None
    month: Month | None = None
    year: Year | None = None
    account: Annotated[str, Field(pattern=r"^(cash:[1-4]|demat:[12])$")] | None = None
    category_id: PositiveID | None = None
    instrument_id: PositiveID | None = None
    offer_id: PositiveID | None = None
    applicant: Applicant | None = None
    asset_class: Literal["Stock", "ETF"] | None = None
    position_status: Literal["Open", "Partially Sold", "Closed"] | None = None
    transaction_type: Annotated[str, Field(max_length=40)] | None = None
    component: Annotated[str, Field(max_length=40)] | None = None
    ledger_code: Annotated[str, Field(max_length=96)] | None = None
    cursor: Annotated[str, Field(pattern=r"^[a-f0-9]{24}:[0-9]{8}:[0-9]{1,19}:[0-9]{1,19}$")] | None = None
    limit: Annotated[int, Field(ge=1, le=100)] = 30


class Choice(Contract):
    value: str
    label: str


class LedgerChoice(Choice):
    account: str | None


class ReportOptions(Contract):
    today: str
    currency: Currency
    accounts: list[Choice]
    categories: list[Choice]
    instruments: list[Choice]
    offers: list[Choice]
    applicants: list[Choice]
    components: list[Choice]
    ledgers: dict[str, list[LedgerChoice]]
    types: dict[str, dict[str, str]]


class ReportMetric(Contract):
    key: str
    label: str
    value: str
    unit: Literal["money", "count"]
    basis: Literal["period", "as_of"]


class ReportRecord(Contract):
    event_id: int
    cells: list[str]
    drill: dict[str, str] | None = None


class ReportPage(Contract):
    section: Section
    today: str
    start: str | None
    end: str
    currency: Currency
    metrics: list[ReportMetric]
    columns: list[str]
    rows: list[ReportRecord]
    total_rows: int
    offset: int
    next_cursor: str | None


class BalanceAccount(Contract):
    code: str
    label: str
    amount: str


class BalanceComponent(Contract):
    key: str
    label: str
    definition: str
    amount: str
    asset_share_bps: int | None
    asset_share_percent: str | None
    accounts: list[BalanceAccount]


class Overview(Contract):
    today: str
    as_of: str
    currency: Currency
    financial_assets: str
    outstanding_liabilities: str
    net_worth: str
    components: list[BalanceComponent]
    banks: list[AccountView]
    equity_bridge: dict[str, str]
    posted_events: int


class ReportRevision(Contract):
    revision: str


class SourceLine(Contract):
    code: str
    label: str
    signed_amount: str


class ReportEvent(Contract):
    event_id: int
    date: str
    recorded_at: str
    domain: str
    action: str
    currency: Currency
    description: str
    references: list[str]
    original: int | None
    reversed_by: int | None
    subjects: list[str]
    lines: list[SourceLine]
