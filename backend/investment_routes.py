"""Owner-only broker commands and investment reporting."""

import time
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request

from . import investment_reads as reads
from . import investments
from .contracts import Problem
from .investment_models import (
    BrokerDashboard,
    BrokerID,
    BrokerInfo,
    BrokerPage,
    BrokerRow,
    BrokerSetup,
    FillPreview,
    FillRequest,
    InstrumentInput,
    InstrumentView,
    InvestmentCommand,
)
from .investment_state import fact, get_one
from .journal import FinanceError
from .owner import OwnerStore, audit
from .personal_models import Day, PositiveID, Receipt
from .personal_routes import Key
from .report_models import Month, Year, window
from .routes import COOKIE, CSRF, read_book


def investment_routes(store: OwnerStore):
    router = APIRouter(
        prefix="/api/v1",
        tags=["Investments"],
        responses={s: {"model": Problem} for s in (401, 403, 404, 409, 422, 503)},
    )

    @router.post("/demat/setup")
    def setup(value: BrokerSetup, request: Request, key: Key, csrf: CSRF = None) -> Receipt:
        with store.access(request.cookies.get(COOKIE), write=True, csrf=csrf) as db:
            return investments.setup_brokers(db, value, key)

    @router.patch("/demat/{broker_id}")
    def configure(broker_id: BrokerID, value: BrokerInfo, request: Request, csrf: CSRF = None) -> BrokerInfo:
        with store.access(request.cookies.get(COOKIE), write=True, csrf=csrf) as db:
            investments.edit_broker(db, broker_id, value)
            audit(db, f"broker.{broker_id}.updated", int(time.time()))
            return value

    @router.post("/instruments", status_code=201)
    def instrument(value: InstrumentInput, request: Request, csrf: CSRF = None) -> InstrumentView:
        with store.access(request.cookies.get(COOKIE), write=True, csrf=csrf) as db:
            pk = investments.add_instrument(db, value)
            audit(db, "instrument.created", int(time.time()))
            return reads.instrument_view(get_one(db, "instruments", pk, "Instrument"))

    @router.post("/investments/commands")
    def post(value: InvestmentCommand, request: Request, key: Key, csrf: CSRF = None) -> Receipt:
        with store.access(request.cookies.get(COOKIE), write=True, csrf=csrf) as db:
            return investments.post(db, value, key)

    @router.get("/dashboards/investments")
    def dashboard(
        request: Request,
        as_of: Day | None = None,
        start: Day | None = None,
        month: Month | None = None,
        year: Year | None = None,
        broker_id: BrokerID | None = None,
        instrument_id: PositiveID | None = None,
    ) -> BrokerDashboard:
        with read_book(store, request) as db:
            start, end = window(db, start, as_of, month, year)
            return reads.dashboard(db, end, start=start, broker_id=broker_id, instrument_id=instrument_id)

    @router.post("/investments/preview")
    def preview(value: FillRequest, request: Request) -> FillPreview:
        with store.access(request.cookies.get(COOKIE)) as db:
            return investments.preview(db, value)

    @router.get("/investments/history")
    def history(
        request: Request,
        broker_id: BrokerID | None = None,
        instrument_id: PositiveID | None = None,
        start: Day | None = None,
        end: Day | None = None,
        trades_only: bool = False,
        cursor: PositiveID | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 40,
        asset_class: Literal["Stock", "ETF"] | None = None,
    ) -> BrokerPage:
        with read_book(store, request) as db:
            return reads.history(
                db, broker_id, instrument_id, start, end, trades_only, cursor, limit, asset_class
            )

    @router.get("/investments/history/{event_id}")
    def event(event_id: PositiveID, request: Request, as_of: Day | None = None) -> BrokerRow:
        with read_book(store, request) as db:
            row = fact(db, event_id)
            if as_of and row["effective_date"] > as_of:
                raise FinanceError("No such broker event through the selected date.", 404, "not_found")
            return reads.row_view(db, row, as_of)

    return router
