"""Owner-only personal finance API. Each command is one writer transaction."""

import time
from typing import Annotated

from fastapi import APIRouter, Header, Query, Request

from . import personal
from . import personal_reads as reads
from .contracts import Problem
from .owner import OwnerStore, audit
from .personal_models import (
    AccountBook,
    AccountSetup,
    BankInfo,
    CategoryEdit,
    CategoryView,
    Day,
    EventDetail,
    FinancialCommand,
    PersonalDashboard,
    PositiveID,
    Receipt,
    SpendPage,
)
from .report_models import Month, Year, window
from .routes import COOKIE, CSRF, read_book

Key = Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)]


def personal_routes(store: OwnerStore) -> APIRouter:
    router = APIRouter(
        prefix="/api/v1",
        tags=["Personal finance"],
        responses={s: {"model": Problem} for s in (401, 403, 404, 409, 422, 503)},
    )

    @router.get("/accounts")
    def accounts(request: Request, as_of: Day | None = None) -> AccountBook:
        with read_book(store, request) as db:
            return reads.accounts(db, as_of)

    @router.post("/accounts/setup")
    def setup(value: AccountSetup, request: Request, key: Key, csrf: CSRF = None) -> Receipt:
        with store.access(request.cookies.get(COOKIE), write=True, csrf=csrf) as db:
            return personal.setup_accounts(db, value, key)

    @router.patch("/accounts/{bank_id}")
    def bank(bank_id: PositiveID, value: BankInfo, request: Request, csrf: CSRF = None) -> AccountBook:
        with store.access(request.cookies.get(COOKIE), write=True, csrf=csrf) as db:
            personal.edit_bank(db, bank_id, value)
            audit(db, f"bank.{bank_id}.updated", int(time.time()))
            return reads.accounts(db)

    @router.get("/categories")
    def categories(request: Request) -> list[CategoryView]:
        with read_book(store, request) as db:
            return reads.categories(db)

    def category_change(request, csrf, value, **options):
        with store.access(request.cookies.get(COOKIE), write=True, csrf=csrf) as db:
            personal.edit_category(db, value, **options)
            audit(db, "categories.updated", int(time.time()))
            return reads.categories(db)

    @router.post("/categories")
    def add_category(value: CategoryEdit, request: Request, csrf: CSRF = None) -> list[CategoryView]:
        return category_change(request, csrf, value)

    @router.patch("/categories/{item_id}")
    def category(
        item_id: PositiveID, value: CategoryEdit, request: Request, csrf: CSRF = None
    ) -> list[CategoryView]:
        return category_change(request, csrf, value, item_id=item_id)

    @router.post("/categories/{parent_id}/subcategories")
    def add_subcategory(
        parent_id: PositiveID, value: CategoryEdit, request: Request, csrf: CSRF = None
    ) -> list[CategoryView]:
        return category_change(request, csrf, value, parent_id=parent_id, sub=True)

    @router.patch("/subcategories/{item_id}")
    def subcategory(
        item_id: PositiveID, value: CategoryEdit, request: Request, csrf: CSRF = None
    ) -> list[CategoryView]:
        return category_change(request, csrf, value, item_id=item_id, sub=True)

    @router.post("/transactions")
    def post(value: FinancialCommand, request: Request, key: Key, csrf: CSRF = None) -> Receipt:
        with store.access(request.cookies.get(COOKIE), write=True, csrf=csrf) as db:
            return personal.post(db, value, key)

    @router.get("/transactions/{event_id}")
    def detail(event_id: PositiveID, request: Request) -> EventDetail:
        with read_book(store, request) as db:
            return reads.detail(db, event_id)

    @router.get("/commands/{command_key}")
    def receipt(command_key: str, request: Request) -> Receipt | None:
        with read_book(store, request) as db:
            row = db.execute(
                "SELECT event_id FROM command_receipts WHERE command_key=?", (command_key,)
            ).fetchone()
            return Receipt(event_id=row[0]) if row else None

    @router.get("/daily-spend")
    def daily(
        request: Request,
        start: Day | None = None,
        end: Day | None = None,
        source_id: Annotated[int | None, Query(ge=1, le=4)] = None,
        cursor: PositiveID | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> SpendPage:
        with read_book(store, request) as db:
            return reads.daily_spend(
                db, start=start, end=end, source_id=source_id, cursor=cursor, limit=limit
            )

    @router.get("/dashboards/personal")
    def dashboard(
        request: Request,
        start: Day | None = None,
        end: Day | None = None,
        month: Month | None = None,
        year: Year | None = None,
        source_id: Annotated[int | None, Query(ge=1, le=4)] = None,
        category_id: PositiveID | None = None,
        transaction_type: str | None = None,
        from_opening: bool = False,
    ) -> PersonalDashboard:
        with read_book(store, request) as db:
            start, end = window(db, start, end, month, year)
            if from_opening and start is None:
                start = (
                    db.execute(
                        "SELECT min(effective_date) FROM events WHERE sealed=1 AND effective_date<=?", (end,)
                    ).fetchone()[0]
                    or end
                )
            return reads.dashboard(
                db,
                start,
                end,
                source_id=source_id,
                category_id=category_id,
                transaction_type=transaction_type,
            )

    return router
