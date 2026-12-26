"""Accounts API. Production browser requests enter through the auth gateway."""

from __future__ import annotations

from collections import OrderedDict
from contextlib import asynccontextmanager
from threading import Lock
from time import monotonic
from typing import Literal
from urllib.parse import urlencode
from uuid import UUID

import httpx
import psycopg
from fastapi import BackgroundTasks, Depends, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse, Response
from psycopg_pool import PoolTimeout
from starlette.concurrency import run_in_threadpool

from services.accounts.config import Settings
from services.accounts.identity import OIDC
from services.accounts.mail import Mailer
from services.accounts.notify import (
    AccessRequested,
    AccessReviewed,
    InvitationIssued,
    build_notifier,
)
from services.accounts.schemas import (
    AccessApplication,
    Claim,
    Decision,
    Invite,
    PagesCallback,
    PagesLogin,
    UserPatch,
)
from services.accounts.security import (
    FLOW_COOKIE,
    INVITE_COOKIE,
    SAFE_METHODS,
    SESSION_COOKIE,
    AccountError,
    FlowCipher,
    check_write,
    csrf,
    return_path,
    token,
)
from services.accounts.store import Store

PAGES_FLOW = "__Host-wildfire_pages_flow"
PAGES_SESSION = "__Host-wildfire_pages_session"


def from_pages(request: Request) -> bool:
    origin = request.app.state.settings.pages_origin
    return bool(origin and request.headers.get("Origin") == origin)


def session_token(request: Request) -> str | None:
    return request.cookies.get(PAGES_SESSION if from_pages(request) else SESSION_COOKIE)


def write_origin(request: Request) -> str:
    settings = request.app.state.settings
    return settings.pages_origin if from_pages(request) else settings.public_origin


def pages_cookie(response: Response, name: str, raw: str, age: int) -> None:
    # Python <3.14 SimpleCookie cannot serialize Partitioned. Values are server-generated.
    response.headers.append("Set-Cookie", f"{name}={raw}; Path=/; Max-Age={age}; Secure; HttpOnly; SameSite=None; Partitioned")


class FlowLimit:
    """Bound public login/claim requests without trusting forwarded IP headers."""

    def __init__(self):
        self.clients: OrderedDict[str, tuple[float, int]] = OrderedDict()
        self.lock = Lock()

    def check(self, client: str) -> None:
        with self.lock:
            now = monotonic()
            started, count = self.clients.pop(client, (now, 0))
            if now - started >= 300:
                started, count = now, 0
            self.clients[client] = (started, count + 1)
            while len(self.clients) > 4096:
                self.clients.popitem(last=False)
            if count >= 100:
                raise AccountError(429, "flow_rate_limited", "Please wait before trying again.")


def public_user(user: dict) -> dict:
    return {key: user[key] for key in ("id", "name", "email", "role", "status")}


def set_cookie(response: Response, name: str, raw: str, age: int) -> None:
    response.set_cookie(name, raw, max_age=age, httponly=True, secure=True, samesite="lax", path="/")


def clear_cookie(response: Response, name: str) -> None:
    response.delete_cookie(name, httponly=True, secure=True, samesite="lax", path="/")


def create_app(settings: Settings | None = None, store=None, identity=None, mailer=None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI):
        resolved = settings or Settings.from_env()
        database = store or Store(resolved)
        client = httpx.AsyncClient(timeout=10, follow_redirects=False)
        application.state.settings = resolved
        application.state.store = database
        application.state.identity = identity or OIDC(resolved, client)
        application.state.mailer = mailer or Mailer(resolved)
        application.state.notifier = build_notifier(database, application.state.mailer)
        application.state.cipher = FlowCipher(resolved.secret)
        application.state.limiter = FlowLimit()
        try:
            database.open()
            yield
        finally:
            database.close()
            await client.aclose()

    application = FastAPI(title="Wildfire accounts", version="0.1.0", lifespan=lifespan)

    @application.middleware("http")
    async def private_responses(request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @application.exception_handler(AccountError)
    async def account_error(request: Request, error: AccountError):
        return JSONResponse(status_code=error.status, content={"error": {"code": error.code, "message": error.message}})

    @application.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError):
        # Validation errors can contain the submitted invitation or credentials.
        return JSONResponse(status_code=422, content={"error": {"code": "invalid_input", "message": "Please check the submitted fields."}})

    async def database_error(request: Request, error: Exception):
        return JSONResponse(status_code=503, content={"error": {"code": "accounts_unavailable", "message": "Account services are temporarily unavailable."}})

    application.add_exception_handler(psycopg.Error, database_error)
    application.add_exception_handler(PoolTimeout, database_error)

    def current_user(request: Request) -> dict:
        raw = session_token(request)
        if not raw:
            raise AccountError(401, "sign_in_required", "Please sign in.")
        user = request.app.state.store.authenticate(raw)
        if request.method not in SAFE_METHODS:
            cfg = request.app.state.settings
            check_write(cfg.secret, raw, request.headers.get("X-CSRF-Token"), request.headers.get("Origin"), write_origin(request))
        return user

    def administrator(user: dict = Depends(current_user)) -> dict:
        if user["status"] != "active" or user["role"] != "admin":
            raise AccountError(403, "admin_required", "Administrator access is required.")
        return user

    @application.get("/health")
    def health(request: Request):
        request.app.state.store.health()
        return {"status": "ok", "service": "accounts"}

    def sign_in_failed(request: Request, code: str) -> RedirectResponse:
        """The page explaining a failed sign-in shows only this stable code."""
        response = RedirectResponse(request.app.state.settings.public_origin + "/sign-in-error?" + urlencode({"code": code}), status_code=302)
        clear_cookie(response, FLOW_COOKIE)
        return response

    @application.get("/auth/login")
    def login(request: Request, return_to: str = "/"):
        try:
            return start_login(request, return_to)
        except AccountError as error:
            return sign_in_failed(request, error.code)
        except (psycopg.Error, PoolTimeout):
            return sign_in_failed(request, "accounts_unavailable")

    def start_login(request: Request, return_to: str) -> RedirectResponse:
        state = request.app.state
        state.limiter.check(request.client.host if request.client else "unknown")
        destination = return_path(return_to)
        invitation = None
        claim = request.cookies.get(INVITE_COOKIE)
        if claim:
            try:
                invitation = state.cipher.open(state.store.take_flow("invite", claim, claim))
            except AccountError as error:
                if error.code != "invalid_login_flow":
                    raise
                # Expired optional invitation context must not block normal login.
                invitation = None
        return begin_flow(state, destination, invitation, pages=False)

    def begin_flow(state, destination: str, invitation: dict | None, *, pages: bool) -> Response:
        raw, browser, nonce, verifier = token(), token(), token(), token()
        if pages:
            raw = "pages." + raw
        payload = {"nonce": nonce, "verifier": verifier, "return_to": destination, "invitation": invitation}
        state.store.save_flow("login", raw, browser, state.cipher.seal(payload))
        url = state.identity.authorize_url(raw, nonce, verifier)
        if pages:
            response = JSONResponse({"login_url": url})
            pages_cookie(response, PAGES_FLOW, browser, state.settings.flow_seconds)
            return response
        response = RedirectResponse(url, status_code=302)
        set_cookie(response, FLOW_COOKIE, browser, state.settings.flow_seconds)
        clear_cookie(response, INVITE_COOKIE)
        return response

    def require_pages(request: Request) -> None:
        if not from_pages(request):
            raise AccountError(403, "origin_required", "Please sign in on the website.")

    @application.post("/api/auth/pages/start", dependencies=[Depends(require_pages)])
    def pages_start(request: Request, body: PagesLogin):
        context = request.app.state
        context.limiter.check(request.client.host if request.client else "unknown")
        destination = return_path(body.return_to)
        invitation = None
        if body.invitation:
            row = context.store.claim_invite(body.invitation)
            invitation = {"id": str(row["id"]), "token_hash": row["token_hash"]}
        return begin_flow(context, destination, invitation, pages=True)

    @application.post("/api/auth/pages/finish", dependencies=[Depends(require_pages)])
    async def pages_finish(request: Request, body: PagesCallback):
        payload = request.app.state.cipher.open(body.ticket)
        if not payload.get("pages_state", "").startswith("pages.") or not payload.get("code"):
            raise AccountError(401, "invalid_login_flow", "Please start signing in again.")
        return await finish_login(request, payload["pages_state"], payload["code"], pages=True)

    @application.get("/auth/callback")
    async def callback(request: Request, state: str | None = None, code: str | None = None, error: str | None = None):
        # Only a fetch from the Pages top-level site has its partitioned browser
        # cookie. Relay the sealed response there, then consume the original
        # one-use, browser-bound flow before exchanging the authorization code.
        context = request.app.state
        if context.settings.pages_url and state and state.startswith("pages."):
            if error or not code or len(state) > 200 or len(code) > 4096:
                target = context.settings.site_link("/sign-in-error") + "&code=identity_provider_error"
            else:
                ticket = context.cipher.seal({"pages_state": state, "code": code})
                target = context.settings.pages_url + "#ticket=" + ticket
            return RedirectResponse(target, status_code=302)
        # The identity provider sends `error` instead of `code` when it did not sign the person in.
        if error or not state or not code:
            return sign_in_failed(request, "identity_provider_error")
        if len(state) > 200 or len(code) > 4096:
            return sign_in_failed(request, "invalid_login_flow")
        try:
            return await finish_login(request, state, code)
        except AccountError as failure:
            return sign_in_failed(request, failure.code)
        except (psycopg.Error, PoolTimeout):
            return sign_in_failed(request, "accounts_unavailable")

    async def finish_login(request: Request, state: str, code: str, *, pages: bool = False) -> Response:
        context = request.app.state
        browser = request.cookies.get(PAGES_FLOW if pages else FLOW_COOKIE)
        if not browser:
            raise AccountError(401, "invalid_login_flow", "Please start signing in again.")
        flow = context.cipher.open(await run_in_threadpool(context.store.take_flow, "login", state, browser))
        verified = await context.identity.exchange(code, flow["verifier"], flow["nonce"])
        raw = token()
        invitation = flow["invitation"]
        user = await run_in_threadpool(context.store.create_session,
            verified, raw, UUID(invitation["id"]) if invitation else None,
            invitation["token_hash"] if invitation else None,
            previous_token=request.cookies.get(PAGES_SESSION if pages else SESSION_COOKIE),
        )
        if invitation and user["status"] != "suspended":
            destination = "/invite"
        elif user["status"] == "active":
            destination = flow["return_to"]
        else:
            destination = "/access-status"
        if pages:
            response = JSONResponse({"destination": destination})
            pages_cookie(response, PAGES_SESSION, raw, context.settings.session_seconds)
            pages_cookie(response, PAGES_FLOW, "", 0)
            return response
        response = RedirectResponse(context.settings.public_origin + destination, status_code=302)
        set_cookie(response, SESSION_COOKIE, raw, context.settings.session_seconds)
        clear_cookie(response, FLOW_COOKIE)
        return response

    @application.get("/api/auth/me")
    def me(request: Request, user: dict = Depends(current_user)):
        return {
            "user": public_user(user), "application": request.app.state.store.application(user["id"]),
            "csrf_token": csrf(request.app.state.settings.secret, session_token(request)),
        }

    @application.post("/auth/logout", status_code=204)
    def logout(request: Request):
        cfg = request.app.state.settings
        raw = session_token(request)
        if raw:
            check_write(cfg.secret, raw, request.headers.get("X-CSRF-Token"), request.headers.get("Origin"), write_origin(request))
            request.app.state.store.logout(raw)
        elif request.headers.get("Origin") != write_origin(request):
            raise AccountError(403, "origin_required", "Open this action on the website.")
        response = Response(status_code=204)
        if from_pages(request):
            pages_cookie(response, PAGES_SESSION, "", 0)
            pages_cookie(response, PAGES_FLOW, "", 0)
            return response
        clear_cookie(response, SESSION_COOKIE)
        clear_cookie(response, FLOW_COOKIE)
        clear_cookie(response, INVITE_COOKIE)
        return response

    @application.post("/api/access-requests", status_code=201)
    def apply(body: AccessApplication, request: Request, tasks: BackgroundTasks, user: dict = Depends(current_user)):
        row = request.app.state.store.apply(user["id"], body.name, body.organization, body.purpose)
        # Administrators hear about it after the response; a failed alert never undoes the request.
        tasks.add_task(request.app.state.notifier.publish, AccessRequested(row["id"], body.name, user["email"], body.organization, body.purpose))
        return row

    @application.get("/api/access-requests/me")
    def my_application(request: Request, user: dict = Depends(current_user)):
        return {"application": request.app.state.store.application(user["id"])}

    @application.post("/api/invitations/claim")
    def claim(body: Claim, request: Request):
        context = request.app.state
        if request.headers.get("Origin") != context.settings.public_origin:
            raise AccountError(403, "origin_required", "Open the invitation on this website.")
        context.limiter.check(request.client.host if request.client else "unknown")
        invitation = context.store.claim_invite(body.token)
        raw = token()
        context.store.save_flow("invite", raw, raw, context.cipher.seal({"id": str(invitation["id"]), "token_hash": invitation["token_hash"]}))
        response = JSONResponse({"login_url": "/auth/login?return_to=/invite"})
        set_cookie(response, INVITE_COOKIE, raw, context.settings.flow_seconds)
        return response

    @application.post("/api/invitations/accept")
    def accept(request: Request, user: dict = Depends(current_user)):
        return request.app.state.store.accept_invite(user["id"], user["session_id"])

    @application.get("/api/admin/access-requests")
    def applications(
        request: Request, user: dict = Depends(administrator),
        status: Literal["pending", "approved", "rejected"] | None = None,
        cursor: UUID | None = None, limit: int = Query(default=25, ge=1, le=100),
    ):
        return request.app.state.store.list_rows(user["id"], "access_requests", cursor, limit, status)

    @application.post("/api/admin/access-requests/{request_id}/decision")
    def decision(request_id: UUID, body: Decision, request: Request, user: dict = Depends(administrator)):
        context = request.app.state
        result = context.store.decide(user["id"], request_id, body.decision, body.note, body.public_note)
        email = result.pop("_recipient")
        return send_review(request, result, email, body.public_note)

    def send_review(request: Request, result: dict, email: str, public_note: str) -> dict:
        context = request.app.state
        status = context.notifier.publish(AccessReviewed(result["id"], email, result["status"], public_note))
        context.store.review_delivery(result["id"], status)
        return {**result, "notification_status": status}

    @application.post("/api/admin/access-requests/{request_id}/notify")
    def notify(request_id: UUID, request: Request, user: dict = Depends(administrator)):
        result = request.app.state.store.review_notification(user["id"], request_id)
        email = result.pop("email")
        return send_review(request, result, email, result.pop("public_note"))

    def send_invitation(request: Request, invitation: dict, raw: str) -> dict:
        context = request.app.state
        status = context.notifier.publish(InvitationIssued(invitation["id"], invitation["email"], raw))
        context.store.delivery(invitation["id"], raw, status)
        return {**invitation, "delivery_status": status}

    @application.get("/api/admin/invitations")
    def invitations(request: Request, user: dict = Depends(administrator), cursor: UUID | None = None, limit: int = Query(default=25, ge=1, le=100)):
        return request.app.state.store.list_rows(user["id"], "invitations", cursor, limit)

    @application.post("/api/admin/invitations", status_code=201)
    def invite(body: Invite, request: Request, user: dict = Depends(administrator)):
        raw = token()
        row = request.app.state.store.create_invite(user["id"], body.email, raw)
        return send_invitation(request, row, raw)

    @application.post("/api/admin/invitations/{invitation_id}/resend")
    def resend(invitation_id: UUID, request: Request, user: dict = Depends(administrator)):
        raw = token()
        row = request.app.state.store.update_invite(user["id"], invitation_id, raw)
        return send_invitation(request, row, raw)

    @application.post("/api/admin/invitations/{invitation_id}/revoke", status_code=204)
    def revoke(invitation_id: UUID, request: Request, user: dict = Depends(administrator)):
        request.app.state.store.update_invite(user["id"], invitation_id, None)
        return Response(status_code=204)

    @application.get("/api/admin/users")
    def users(
        request: Request, user: dict = Depends(administrator),
        status: Literal["pending", "active", "suspended"] | None = None,
        q: str | None = Query(default=None, max_length=254),
        cursor: UUID | None = None, limit: int = Query(default=25, ge=1, le=100),
    ):
        return request.app.state.store.list_rows(user["id"], "users", cursor, limit, status, q.strip() if q else None)

    @application.patch("/api/admin/users/{user_id}")
    def patch_user(user_id: UUID, body: UserPatch, request: Request, user: dict = Depends(administrator)):
        if body.role is None and body.status is None:
            raise AccountError(422, "empty_update", "Choose a role or account status.")
        return request.app.state.store.patch_user(user["id"], user_id, body.role, body.status)

    @application.get("/api/admin/audit-events")
    def audit(request: Request, user: dict = Depends(administrator), cursor: UUID | None = None, limit: int = Query(default=25, ge=1, le=100)):
        return request.app.state.store.list_rows(user["id"], "audit_events", cursor, limit)

    @application.get("/internal/auth/active", status_code=204)
    def active(request: Request, user: dict = Depends(current_user)):
        if not request.client or request.client.host not in {"127.0.0.1", "::1"}:
            raise AccountError(404, "not_found", "Not found.")
        if user["status"] != "active":
            raise AccountError(403, "access_pending", "Platform access is not active.")
        method = request.headers.get("X-Original-Method")
        if method not in {"GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"}:
            raise AccountError(403, "invalid_gateway_request", "The request could not be verified.")
        if method not in SAFE_METHODS:
            cfg = request.app.state.settings
            check_write(cfg.secret, session_token(request), request.headers.get("X-CSRF-Token"), request.headers.get("Origin"), write_origin(request))
        return Response(status_code=204, headers={"X-Account-User-Id": str(user["id"])})

    return application


app = create_app()
