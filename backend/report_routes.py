from typing import Annotated

from fastapi import APIRouter, Query, Request

from . import report_book, reports
from .personal_models import Day, PositiveID
from .report_models import Overview, ReportEvent, ReportOptions, ReportPage, ReportQuery, ReportRevision
from .routes import COOKIE, read_book


def report_routes(store):
    router = APIRouter(prefix="/api/v1", tags=["Reports and analytics"])

    @router.get("/dashboards/overview")
    def overview(request: Request, as_of: Day | None = None) -> Overview:
        with read_book(store, request) as db:
            return report_book.overview(db, as_of)

    @router.get("/reports/options")
    def options(request: Request) -> ReportOptions:
        with read_book(store, request) as db:
            return reports.options(db)

    @router.get("/reports/revision")
    def revision(request: Request) -> ReportRevision:
        with store.observe(request.cookies.get(COOKIE)) as db:
            return ReportRevision(revision=report_book.revision(db))

    @router.get("/reports/events/{event_id}")
    def event(event_id: PositiveID, request: Request, as_of: Day | None = None) -> ReportEvent:
        with read_book(store, request) as db:
            return report_book.event_detail(db, event_id, as_of)

    @router.get("/reports")
    def report(request: Request, filters: Annotated[ReportQuery, Query()]) -> ReportPage:
        with read_book(store, request) as db:
            return reports.report(db, filters)

    return router
