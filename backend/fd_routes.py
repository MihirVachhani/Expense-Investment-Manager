from fastapi import APIRouter, Request

from .fd_models import FDCommand, FDDashboard, FDTerms
from .fixed_deposits import fd_dashboard, open_fd, post_fd
from .personal_models import Day, PositiveID, Receipt
from .personal_routes import Key
from .routes import COOKIE, CSRF, read_book


def fd_routes(store):
    router = APIRouter(prefix="/api/v1", tags=["Fixed deposits"])

    @router.get("/fixed-deposits")
    def dashboard(request: Request, as_of: Day | None = None) -> FDDashboard:
        with read_book(store, request) as db:
            return fd_dashboard(db, as_of)

    @router.post("/fixed-deposits")
    def create(value: FDTerms, request: Request, key: Key, csrf: CSRF = None) -> Receipt:
        with store.access(request.cookies.get(COOKIE), write=True, csrf=csrf) as db:
            return open_fd(db, value, key)

    @router.post("/fixed-deposits/{fd_id}/events")
    def record(fd_id: PositiveID, value: FDCommand, request: Request, key: Key, csrf: CSRF = None) -> Receipt:
        with store.access(request.cookies.get(COOKIE), write=True, csrf=csrf) as db:
            return post_fd(db, fd_id, value, key)

    return router
