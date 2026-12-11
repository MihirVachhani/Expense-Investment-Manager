from fastapi import APIRouter, Request

from .ipo_models import (
    ApplicationInput,
    ExternalFill,
    FriendReceipt,
    IPOCommand,
    IPODashboard,
    OfferInput,
    OfferView,
)
from .ipo_reads import dashboard, offers
from .ipos import create_application, create_offer, external_sale, post, receipt
from .personal_models import Day, PositiveID, Receipt
from .personal_routes import Key
from .report_models import Applicant, Month, Year, window
from .routes import COOKIE, CSRF, read_book


def ipo_routes(store):
    r = APIRouter(prefix="/api/v1", tags=["IPO management"])

    @r.get("/dashboards/ipo")
    def read(
        request: Request,
        as_of: Day | None = None,
        start: Day | None = None,
        month: Month | None = None,
        year: Year | None = None,
        offer_id: PositiveID | None = None,
        applicant: Applicant | None = None,
    ) -> IPODashboard:
        with read_book(store, request) as db:
            start, end = window(db, start, as_of, month, year)
            return dashboard(db, end, start=start, offer_id=offer_id, applicant=applicant)

    @r.post("/ipos", status_code=201)
    def offer(v: OfferInput, request: Request, csrf: CSRF = None) -> OfferView:
        with store.access(request.cookies.get(COOKIE), write=True, csrf=csrf) as db:
            pk = create_offer(db, v)
            return next(o for o in offers(db) if o.id == pk)

    @r.post("/ipo-applications")
    def apply(v: ApplicationInput, request: Request, key: Key, csrf: CSRF = None) -> Receipt:
        with store.access(request.cookies.get(COOKIE), write=True, csrf=csrf) as db:
            return create_application(db, v, key)

    @r.post("/ipo-applications/{app_id}/events")
    def event(app_id: PositiveID, v: IPOCommand, request: Request, key: Key, csrf: CSRF = None) -> Receipt:
        with store.access(request.cookies.get(COOKIE), write=True, csrf=csrf) as db:
            return post(db, app_id, v, key)

    @r.post("/ipo-receipts")
    def collect(v: FriendReceipt, request: Request, key: Key, csrf: CSRF = None) -> Receipt:
        with store.access(request.cookies.get(COOKIE), write=True, csrf=csrf) as db:
            return receipt(db, v, key)

    @r.post("/ipo-external-sales")
    def sale(v: ExternalFill, request: Request, key: Key, csrf: CSRF = None) -> Receipt:
        with store.access(request.cookies.get(COOKIE), write=True, csrf=csrf) as db:
            return external_sale(db, v, key)

    return r
