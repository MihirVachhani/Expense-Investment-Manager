"""Explicit fixed-deposit conventions; an unrecognised product can be tracked at quoted value."""

from typing import Annotated, Literal

from pydantic import Field, model_validator

from .contracts import Contract, Currency
from .personal_models import Day, Money, Name, Note, PositiveID

BankID = Annotated[int, Field(ge=1, le=3)]
Basis = Literal["gross", "net", "unknown"]


class FDTerms(Contract):
    currency: Currency
    name: Name
    reference: Name
    bank: Name
    bank_id: BankID
    principal: Money
    start_date: Day
    maturity_date: Day
    rate: Money | None = None
    interest_type: Literal["simple", "compound", "manual"]
    treatment: Literal["at_maturity", "periodic_payout", "reinvest", "unknown"]
    day_count: Literal["ACT/365F", "scheduled", "unknown"]
    frequency: Literal[1, 2, 4, 12] | None = None
    anchor: Literal["same_day", "month_end", "unknown"]
    stub: Literal["proportional", "unknown"]
    rounding: Literal["final", "each_period", "unknown"]
    quote: Money | None = None
    quote_basis: Basis | None = None
    description: Note = ""

    @model_validator(mode="after")
    def consistent(self):
        if self.start_date >= self.maturity_date:
            raise ValueError("Maturity must follow the start date.")
        if (self.quote is None) != (self.quote_basis is None):
            raise ValueError("Record quote amount and gross/net basis together.")
        if self.interest_type == "simple" and (
            self.day_count != "ACT/365F" or self.treatment not in ("at_maturity", "periodic_payout")
        ):
            raise ValueError("Simple estimates require ACT/365F and an explicit payout treatment.")
        if self.interest_type == "compound" and (
            self.day_count != "scheduled" or self.treatment != "reinvest"
        ):
            raise ValueError("Compound estimates require a scheduled reinvestment contract.")
        if self.interest_type != "manual" and self.rate is None:
            raise ValueError("Enter the nominal annual percentage rate or choose manual terms.")
        return self


class FDAllocation(Contract):
    accrual_id: PositiveID
    amount: Money


class FDCommand(Contract):
    action: Literal["quote", "evidence", "accrue", "payout", "capitalize", "mature", "reverse"]
    currency: Currency
    date: Day
    reference: Name
    description: Note = ""
    gross: Money = "0"
    new_interest: Money = "0"
    allocations: Annotated[list[FDAllocation], Field(max_length=500)] = Field(default_factory=list)
    cash: Money = "0"
    withheld: Money = "0"
    tax_kind: Literal["none", "recoverable", "expense"]
    quote: Money | None = None
    quote_basis: Basis | None = None
    period_start: Day | None = None
    period_end: Day | None = None
    linked_id: PositiveID | None = None
    expected_last_event: PositiveID | None = None


class FDActionView(Contract):
    event_id: int
    date: str
    action: str
    reference: str
    description: str
    gross: str
    new_interest: str
    period_start: str | None
    period_end: str | None
    cash: str
    withheld: str
    tax_kind: str
    quote: str | None
    quote_basis: str | None
    linked_id: int | None
    lines: dict[str, str]
    allocations: dict[str, str]
    can_reverse: bool


class FDView(Contract):
    id: int
    terms: FDTerms
    status: str
    days_remaining: int
    carrying_principal: str
    earned: str
    unpaid_interest: str
    open_accruals: dict[str, str]
    revision: int
    estimated_interest: str | None
    estimated_accrued: str | None
    estimated_maturity: str | None
    original_estimate: str | None
    quoted_maturity: str | None
    quote_basis: str | None
    actual_maturity: str | None
    history: list[FDActionView]


class FDDashboard(Contract):
    currency: Currency
    today: str
    as_of: str
    deposits: list[FDView]
    total_principal: str
    carrying_principal: str
    estimated_maturity: str | None
    unknown_estimates: int
    earned: str
    estimated_accrued: str | None
    bank_distribution: dict[str, str]
    upcoming: list[int]
