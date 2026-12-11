"""Versioned owner API. The browser's raw session token never enters a response body."""

from typing import Annotated

from fastapi import APIRouter, Header, Request, Response

from .contracts import (
    Credentials,
    OwnerSession,
    OwnerSetup,
    PreferenceChanges,
    Preferences,
    Problem,
    SetupState,
)
from .owner import SESSION_TTL, OwnerStore

COOKIE = "tracker_session"
CSRF = Annotated[str | None, Header(alias="X-CSRF-Token")]


def read_book(store: OwnerStore, request: Request):
    """Background views may opt out of renewing the session, never out of authorization."""
    token = request.cookies.get(COOKIE)
    if request.method == "GET" and request.headers.get("X-Tracker-Refresh") == "background":
        return store.observe(token)
    return store.access(token)


def owner_routes(store: OwnerStore, secure: bool) -> APIRouter:
    router = APIRouter(
        prefix="/api/v1", responses={n: {"model": Problem} for n in (401, 403, 409, 422, 429, 503)}
    )

    def sign_in(response: Response, result: tuple[str, OwnerSession]) -> OwnerSession:
        token, view = result
        response.set_cookie(
            COOKIE, token, max_age=SESSION_TTL, path="/", httponly=True, secure=secure, samesite="strict"
        )
        return view

    @router.get("/setup")
    def setup_state() -> SetupState:
        return SetupState(required=store.setup_required())

    @router.post("/setup", status_code=201)
    def create_owner(data: OwnerSetup, response: Response) -> OwnerSession:
        return sign_in(response, store.setup(data))

    @router.get("/session")
    def session(request: Request) -> OwnerSession:
        return store.session(request.cookies.get(COOKIE))

    @router.post("/session")
    def login(data: Credentials, request: Request, response: Response) -> OwnerSession:
        return sign_in(response, store.login(data, request.cookies.get(COOKIE)))

    @router.delete("/session", status_code=204)
    def logout(request: Request, csrf: CSRF = None) -> Response:
        store.logout(request.cookies.get(COOKIE), csrf)
        response = Response(status_code=204)
        response.delete_cookie(COOKIE, path="/", secure=secure, httponly=True, samesite="strict")
        return response

    @router.get("/settings")
    def settings(request: Request) -> Preferences:
        return store.session(request.cookies.get(COOKIE)).preferences

    @router.patch("/settings")
    def update_settings(value: PreferenceChanges, request: Request, csrf: CSRF = None) -> Preferences:
        return store.save_preferences(request.cookies.get(COOKIE), csrf, value)

    return router
