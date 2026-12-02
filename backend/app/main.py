"""LedgerLens API. FastAPI on Cloud Run; also serves the built frontend when LEDGERLENS_STATIC_DIR is set.

Access control lives here: every case endpoint resolves the caller (security/auth.py) and checks the case against
the caller's role and tenant before touching data. Owners never see the memo, objections or audit trail; lender
staff only see cases addressed to their lender; page images are served redacted unless lender staff (or the owner)
explicitly ask for the original, which is audited.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal, Optional

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .agents.runner import BudgetExceeded, CacheMiss, spent_usd
from .compliance import retention
from .compliance.rulepack import (LenderPolicy, RulePack, available_markets, lender_policy, normalize_market, publish_pack, resolve_pack,
                                  save_lender_policy)
from .config import Settings, get_settings
from .feedback import compute_priorities, load_priorities
from .llm import budget
from .pipeline import Pipeline, PipelineError
from .schemas import Attestation, Case, CaseCreate, ConsentRecord, Decision, ReadingStatus, Recommendation, ResolutionStatus, StageName, utcnow_iso
from .security import auth
from .security.auth import AuthError, Principal
from .security.privacy import boxes_for_page, redact_image, secret_for
from .storage import build_repository
from .tools.documents import render_page

log = logging.getLogger("ledgerlens")


class ResolutionBody(BaseModel):
    status: ResolutionStatus
    note: Optional[str] = None
    by: Optional[str] = None


class DecisionBody(BaseModel):
    outcome: Recommendation
    conditions: list[str] = []
    rationale: str = ""
    underwriter: str = "demo-underwriter"


class LetterBody(BaseModel):
    # A language code, not free text: the value goes into the prompt and into the cache key.
    language: str = Field(default="en", pattern=r"^[a-z]{2,3}(-[A-Za-z]{2,4})?$")


class ReadingResolutionBody(BaseModel):
    status: ReadingStatus
    value: Optional[float] = None
    note: Optional[str] = Field(default=None, max_length=500)


class AttestationBody(BaseModel):
    requirement_id: str = Field(pattern=r"^[A-Z]{2}-[A-Z0-9-]{3,40}$")
    satisfied: bool
    value: Optional[float] = None
    note: Optional[str] = Field(default=None, max_length=500)


class ConsentBody(BaseModel):
    purposes: list[str]
    language: Optional[str] = Field(default=None, pattern=r"^[a-z]{2,3}$")


class DemoLoginBody(BaseModel):
    role: Literal["owner", "underwriter", "lender_admin"]
    lender: str = "bank-a"
    seed: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$", description="Per-browser id so each judge gets their own demo identity.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    logging.basicConfig(level=settings.log_level)
    repo = build_repository(settings)
    app.state.settings = settings
    app.state.pipeline = Pipeline(repo, settings)
    log.info("LedgerLens starting: storage=%s llm_mode=%s auth=%s privacy=%s docai=%s armor=%s", settings.storage, settings.resolved_llm_mode,
             settings.auth_mode, settings.privacy_provider, settings.docai_provider, settings.model_armor_provider)
    if settings.demo_seed_on_startup:
        try:
            ids = app.state.pipeline.seed_demo_cases()
            log.info("demo cases ready: %s", ids)
        except Exception as e:  # never block startup on demo data
            log.warning("demo seeding skipped: %s", e)
    yield


app = FastAPI(title="LedgerLens API", version="0.2.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origins, allow_methods=["*"], allow_headers=["*"])


# ---------------------------------------------------------------- security headers
def _inline_script_hashes(static_dir: Optional[Path]) -> list[str]:
    if not static_dir or not (Path(static_dir) / "index.html").exists():
        return []
    html = (Path(static_dir) / "index.html").read_text("utf-8")
    out = []
    for m in re.finditer(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, re.DOTALL):
        out.append("'sha256-" + base64.b64encode(hashlib.sha256(m.group(1).encode()).digest()).decode() + "'")
    return out


_SCRIPT_HASHES = " ".join(_inline_script_hashes(get_settings().static_dir))
CSP = ("default-src 'self'; "
       f"script-src 'self' {_SCRIPT_HASHES}; "
       "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; "
       "img-src 'self' data: blob:; connect-src 'self' https://identitytoolkit.googleapis.com https://securetoken.googleapis.com https://*.run.app; "
       "frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Permissions-Policy", "camera=(self), microphone=(), geolocation=()")
    resp.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    if request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https":
        resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    if not request.url.path.startswith("/api/"):
        resp.headers.setdefault("Content-Security-Policy", CSP)
    elif "/documents/" in request.url.path:
        resp.headers["Cache-Control"] = "private, max-age=600"
    else:
        resp.headers.setdefault("Cache-Control", "no-store")
    return resp


# ---------------------------------------------------------------- rate limiting (live AI, uploads, sign-in)
class RateLimiter:
    def __init__(self) -> None:
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def check(self, key: str, limit: int, window_s: int = 60) -> None:
        now = time.time()
        with self.lock:
            q = self.hits[key]
            while q and q[0] < now - window_s:
                q.popleft()
            if len(q) >= limit:
                raise HTTPException(429, "Too many requests; wait a minute and try again.")
            q.append(now)


limiter = RateLimiter()


def pipe(request: Request) -> Pipeline:
    return request.app.state.pipeline


def settings_dep(request: Request) -> Settings:
    return request.app.state.settings


@app.exception_handler(PipelineError)
async def _pipeline_error(_: Request, exc: PipelineError):
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.exception_handler(BudgetExceeded)
async def _budget_error(_: Request, exc: BudgetExceeded):
    return JSONResponse(status_code=402, content={"detail": str(exc), "code": "ai_limit"})


@app.exception_handler(CacheMiss)
async def _cache_error(_: Request, exc: CacheMiss):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.exception_handler(AuthError)
async def _auth_error(_: Request, exc: AuthError):
    return JSONResponse(status_code=exc.status, content={"detail": str(exc), "code": "auth"})


# ---------------------------------------------------------------- identity
def principal_dep(request: Request, authorization: Optional[str] = Header(default=None),
                  x_ledgerlens_workspace: Optional[str] = Header(default=None), x_ledgerlens_role: Optional[str] = Header(default=None),
                  x_ledgerlens_lender: Optional[str] = Header(default=None)) -> Principal:
    s: Settings = request.app.state.settings
    if s.auth_mode == "identity_platform":
        if not authorization or not authorization.lower().startswith("bearer "):
            raise AuthError(401, "sign in required")
        p = auth.verify_id_token(authorization.split(" ", 1)[1].strip(), s)
        p.workspace = p.claims.get("ws") if isinstance(p.claims.get("ws"), str) else None
        return p
    return auth.workspace_principal(x_ledgerlens_workspace, x_ledgerlens_role, x_ledgerlens_lender)


def optional_principal(request: Request, authorization: Optional[str] = Header(default=None),
                       x_ledgerlens_workspace: Optional[str] = Header(default=None), x_ledgerlens_role: Optional[str] = Header(default=None),
                       x_ledgerlens_lender: Optional[str] = Header(default=None)) -> Optional[Principal]:
    try:
        return principal_dep(request, authorization, x_ledgerlens_workspace, x_ledgerlens_role, x_ledgerlens_lender)
    except AuthError:
        return None


SHAREABLE = Pipeline.SHAREABLE_STATUSES


def can_read(case: Case, p: Principal) -> bool:
    if p.mode == "workspace":
        if case.workspace == p.workspace:
            return True
        return bool(case.workspace and case.shared and not case.is_demo and case.status in SHAREABLE)
    if p.role == "owner":
        return case.owner_uid == p.uid
    if p.is_lender_staff:
        return case.lender == p.lender and (p.workspace is None or case.workspace in (None, p.workspace))
    return False  # platform admins administer rule packs and retention, not case contents


def can_write(case: Case, p: Principal) -> bool:
    if p.mode == "workspace":
        return case.workspace == p.workspace
    return can_read(case, p)


def _case_or_404(p: Pipeline, case_id: str) -> Case:
    c = p.repo.get_case(case_id)
    if not c:
        raise HTTPException(404, "case not found")
    return c


def readable_case(p: Pipeline, case_id: str, who: Principal) -> Case:
    c = _case_or_404(p, case_id)
    if not can_read(c, who):
        raise HTTPException(404, "case not found")  # do not reveal that the id exists
    return c


def _owned_case(p: Pipeline, case_id: str, who: Principal) -> Case:
    c = readable_case(p, case_id, who)
    if not can_write(c, who):
        raise HTTPException(403, "This case was shared by another visitor and is read-only. Load the demo cases or create your own.")
    return c


def require_staff(who: Principal) -> None:
    if not who.is_lender_staff:
        raise HTTPException(403, "lender staff only")


def staff_case(p: Pipeline, case_id: str, who: Principal, write: bool = False) -> Case:
    require_staff(who)
    return _owned_case(p, case_id, who) if write else readable_case(p, case_id, who)


def _out(case: Case, who: Principal, s: Settings) -> Case:
    """Never return a workspace id or owner uid: they work like passwords. Clients only learn whether a case is theirs
    ("you") or was shared by another visitor ("shared"). Each response carries a short-lived media token for <img>."""
    tag = None if not case.workspace else ("you" if case.workspace == who.workspace else "shared")
    token = auth.mint_media_token(secret_for(s), case.id, who, s.media_token_ttl_s)
    return case.model_copy(update={"workspace": tag, "owner_uid": None if case.owner_uid != who.uid else "you", "media_token": token})


def _artifact_or_404(p: Pipeline, case: Case, name: str) -> dict:
    data = p.repo.get_artifact(case.id, name)
    if not data:
        raise HTTPException(404, "not ready")
    return data


# ---------------------------------------------------------------- health & auth config
@app.get("/api/health")
def health(s: Settings = Depends(settings_dep), p: Pipeline = Depends(pipe)):
    ai = budget.state(p.repo, s)
    ai["live_available"] = s.resolved_llm_mode == "live" and not ai["exhausted"]
    return {"status": "ok", "llm_mode": s.resolved_llm_mode, "storage": s.storage, "models": {"flash": s.model_flash, "pro": s.model_pro},
            "spent_usd_this_process": round(spent_usd(), 4), "budget_cap_usd": s.budget_cap_usd, "ai_limit": ai,
            "security": {"auth_mode": s.auth_mode, "privacy": s.privacy_provider, "second_reader": s.docai_provider, "model_armor": s.model_armor_provider}}


@app.get("/api/auth/config")
def auth_config(s: Settings = Depends(settings_dep)):
    return {"mode": s.auth_mode, "project": s.gcp_project if s.auth_mode == "identity_platform" else None,
            "api_key": s.identity_api_key if s.auth_mode == "identity_platform" else None,
            "demo_login": s.demo_login_enabled, "email_login": s.email_login_enabled, "lenders": auth.DEMO_LENDERS, "roles": ["owner", "underwriter", "lender_admin"]}


@app.post("/api/auth/demo-login")
def demo_login(body: DemoLoginBody, request: Request, s: Settings = Depends(settings_dep)):
    """One-click demo identities: a custom token with {role, lender, ws} claims, exchanged for an ID token."""
    if s.auth_mode != "identity_platform" or not s.demo_login_enabled:
        raise HTTPException(404, "demo login is not enabled")
    if body.lender not in auth.DEMO_LENDERS:
        raise HTTPException(400, "unknown demo lender")
    limiter.check(f"login:{request.client.host if request.client else '?'}", 20)
    uid = auth.demo_uid(body.role, body.lender if body.role != "owner" else None, body.seed)
    claims = {"role": body.role, "ws": body.seed, "demo": True}
    if body.role != "owner":
        claims["lender"] = body.lender
    tok = auth.exchange_custom_token(auth.mint_custom_token(uid, claims, s), s)
    return {**tok, "role": body.role, "lender": claims.get("lender"), "uid": uid}


@app.get("/api/me")
def me(who: Principal = Depends(principal_dep)):
    return {"uid": who.uid if who.mode != "workspace" else None, "role": who.role, "lender": who.lender, "mode": who.mode, "email": who.email}


# ---------------------------------------------------------------- markets & rule packs
@app.get("/api/markets")
def markets(p: Pipeline = Depends(pipe)):
    out = []
    for m in available_markets():
        pk = resolve_pack(p.repo, m)
        out.append({"market": m, "name": pk.name, "version": pk.version, "currency": pk.currency, "languages": pk.languages,
                    "locale": pk.locale.model_dump(), "privacy_law": pk.privacy.law, "consent_text": pk.privacy.consent_text,
                    "consent_purposes": pk.privacy.consent_purposes, "consent_notice_version": pk.version})
    return out


@app.get("/api/markets/{market}/rulepack", response_model=RulePack)
def get_rulepack(market: str, lender: Optional[str] = None, p: Pipeline = Depends(pipe)):
    m = normalize_market(market, "")
    if not m:
        raise HTTPException(404, "unknown market")
    return resolve_pack(p.repo, m, lender)


@app.put("/api/markets/{market}/rulepack", response_model=RulePack)
def put_rulepack(market: str, body: RulePack, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep),
                 s: Settings = Depends(settings_dep), x_admin_token: Optional[str] = Header(default=None)):
    if not (who.role == "platform_admin" or (s.admin_token and x_admin_token == s.admin_token)):
        raise HTTPException(403, "platform admin only")
    if normalize_market(market, "") != body.market:
        raise HTTPException(400, "market mismatch")
    return publish_pack(p.repo, body, who.actor)


@app.get("/api/markets/{market}/lender-policy")
def get_lender_policy(market: str, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep)):
    require_staff(who)
    pol = lender_policy(p.repo, normalize_market(market), who.lender or "demo-bank")
    return pol.model_dump(mode="json") if pol else {"lender": who.lender, "market": market, "version": 0, "overrides": {}, "extra": []}


@app.put("/api/markets/{market}/lender-policy")
def put_lender_policy(market: str, body: LenderPolicy, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep)):
    if who.role != "lender_admin" and not (who.mode == "workspace" and who.role == "underwriter"):
        raise HTTPException(403, "lender admin only")
    lender = who.lender or "demo-bank"
    if body.lender != lender:
        raise HTTPException(403, "a lender can only edit its own policy")
    body.market = normalize_market(market)
    return save_lender_policy(p.repo, body, who.actor).model_dump(mode="json")


# ---------------------------------------------------------------- cases
@app.get("/api/cases", response_model=list[Case])
def list_cases(p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep), s: Settings = Depends(settings_dep)):
    if who.mode == "workspace":
        cases = p.list_cases(who.workspace)
    else:
        cases = [c for c in p.repo.list_cases() if can_read(c, who)]
    for c in cases:  # one-time backfill for cases analysed before the credit pre-assessment existed
        if c.stats.owner_grade is None and c.stage(StageName.cashflow).status == "done":
            p.refresh_credit(c)
            if c.stats.owner_grade is not None:
                p.repo.save_case(c)
    return [_out(c, who, s) for c in cases]


@app.post("/api/cases", response_model=Case)
def create_case(body: CaseCreate, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep), s: Settings = Depends(settings_dep)):
    if who.mode == "identity_platform":
        if who.role == "owner":
            if not body.lender:
                raise HTTPException(400, "choose the lender to apply to")
        elif who.is_lender_staff:
            body.lender = who.lender  # staff may open a case on behalf of a walk-in applicant
        else:
            raise HTTPException(403, "only owners or lender staff create cases")
    elif not body.lender:
        body.lender = who.lender or "bank-a"
    return _out(p.create_case(body, workspace=who.workspace, owner_uid=who.uid if who.role == "owner" else None), who, s)


@app.get("/api/cases/{case_id}", response_model=Case)
def get_case(case_id: str, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep), s: Settings = Depends(settings_dep)):
    return _out(readable_case(p, case_id, who), who, s)


@app.delete("/api/cases/{case_id}")
def delete_case(case_id: str, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep)):
    """Withdrawal: documents and derived data are erased right away (content-addressed blobs only when no other case
    holds the same file); a short audit stub records that the application was withdrawn."""
    case = _owned_case(p, case_id, who)
    if case.status == "decided" and who.mode == "identity_platform":
        raise HTTPException(409, "decided cases follow the retention schedule")
    retention.purge_case(p.repo, case, p.repo.list_cases())
    p.repo.delete_case(case_id)
    return {"deleted": True}


@app.post("/api/cases/{case_id}/consents", response_model=Case)
def give_consent(case_id: str, body: ConsentBody, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep), s: Settings = Depends(settings_dep)):
    case = _owned_case(p, case_id, who)
    if who.mode == "identity_platform" and who.role != "owner":
        raise HTTPException(403, "consent is given by the applicant")
    pack = p.pack(case)
    sha = hashlib.sha256(pack.privacy.consent_text.encode()).hexdigest()
    for purpose in body.purposes:
        if purpose not in pack.privacy.consent_purposes:
            raise HTTPException(400, f"unknown consent purpose {purpose}")
        case.consents = [c for c in case.consents if c.purpose != purpose]
        case.consents.append(ConsentRecord(purpose=purpose, notice_version=pack.version, notice_sha256=sha, language=body.language or case.language,
                                           by=who.uid))
    p.repo.save_case(case)
    p.audit(case.id, who.actor, "consent_recorded", purposes=body.purposes, notice_version=pack.version, notice_sha256=sha, law=pack.privacy.law)
    return _out(case, who, s)


# ---------------------------------------------------------------- documents
_KIND_RE = re.compile(r"^[a-z_]{3,40}$")


@app.post("/api/cases/{case_id}/documents", response_model=Case)
async def upload_documents(case_id: str, request: Request, files: list[UploadFile] = File(...), kinds: Optional[str] = Form(default=None),
                           p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep), s: Settings = Depends(settings_dep)):
    case = _owned_case(p, case_id, who)
    limiter.check(f"upload:{who.uid}", s.rate_limit_per_minute)
    if case.status == "decided":
        raise PipelineError("Case already decided")
    declared: list[Optional[str]] = []
    if kinds:
        try:
            declared = [k if isinstance(k, str) and _KIND_RE.match(k) else None for k in json.loads(kinds)]
        except (ValueError, TypeError):
            raise HTTPException(400, "kinds must be a JSON list of evidence kinds")
    added = []
    for i, f in enumerate(files):
        data = await f.read()
        added.append(p.add_document(case, f.filename or "upload", data, declared_kind=declared[i] if i < len(declared) else None))
    if all(d.supporting for d in added):
        # Registration and tax certificates only feed the checklist: the analysis stands, the grade and limit update now.
        p.refresh_credit(case)
    else:
        for st in case.stages:  # new evidence for the models invalidates the pipeline
            st.status = "pending"
    p.repo.save_case(case)
    p.audit(case.id, who.actor if who.mode != "workspace" else "system", "documents_uploaded", files=[f.filename for f in files])
    return _out(case, who, s)


@app.delete("/api/cases/{case_id}/documents/{doc_id}", response_model=Case)
def delete_document(case_id: str, doc_id: str, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep), s: Settings = Depends(settings_dep)):
    case = _owned_case(p, case_id, who)
    p.remove_document(case, doc_id)
    for st in case.stages:
        st.status = "pending"
    p.repo.save_case(case)
    return _out(case, who, s)


def _media_principal(request: Request, case_id: str, t: Optional[str], s: Settings) -> Optional[Principal]:
    if t:
        return auth.verify_media_token(secret_for(s), t, case_id)
    return optional_principal(request, request.headers.get("authorization"), request.headers.get("x-ledgerlens-workspace"),
                              request.headers.get("x-ledgerlens-role"), request.headers.get("x-ledgerlens-lender"))


def _may_see_original(case: Case, who: Principal) -> bool:
    return who.is_lender_staff or (who.role == "owner" and (who.mode == "workspace" or case.owner_uid == who.uid))


@app.get("/api/cases/{case_id}/documents/{doc_id}/file")
def document_file(case_id: str, doc_id: str, request: Request, t: Optional[str] = None, p: Pipeline = Depends(pipe), s: Settings = Depends(settings_dep)):
    who = _media_principal(request, case_id, t, s)
    if who is None:
        raise HTTPException(401, "sign in required")
    case = readable_case(p, case_id, who)
    if not _may_see_original(case, who):
        raise HTTPException(403, "original files are limited to the applicant and the lender")
    d = next((d for d in case.documents if d.doc_id == doc_id), None)
    if not d:
        raise HTTPException(404, "document not found")
    data = p.repo.get_blob(d.storage_path)
    if data is None:
        raise HTTPException(404, "file missing" if not case.purged_at else "documents were deleted under the retention policy")
    p.audit(case.id, who.actor, "original_downloaded", doc_id=doc_id)
    safe = re.sub(r'[^A-Za-z0-9._-]', '_', d.filename)
    return Response(content=data, media_type=d.mime_type, headers={"Content-Disposition": f'inline; filename="{safe}"'})


@app.get("/api/cases/{case_id}/documents/{doc_id}/pages/{page}")
def document_page(case_id: str, doc_id: str, page: int, request: Request, scale: int = Query(1, ge=1, le=2),
                  view: Literal["redacted", "original"] = "redacted", t: Optional[str] = None,
                  p: Pipeline = Depends(pipe), s: Settings = Depends(settings_dep)):
    who = _media_principal(request, case_id, t, s)
    if who is None:
        raise HTTPException(401, "sign in required")
    case = readable_case(p, case_id, who)
    d = next((d for d in case.documents if d.doc_id == doc_id), None)
    if not d:
        raise HTTPException(404, "document not found")
    if page < 1 or page > max(1, d.pages):
        raise HTTPException(404, "page out of range")
    if view == "original" and not _may_see_original(case, who):
        raise HTTPException(403, "original pages are limited to the applicant and the lender")
    key = f"renders/{d.sha256}/p{page}_s{scale}_dpi{s.page_render_dpi}.png"  # shared across copies of the same file
    png = p.repo.get_blob(key)
    if png is None:
        data = p.repo.get_blob(d.storage_path)
        if data is None:
            raise HTTPException(404, "file missing")
        png = render_page(data, d.mime_type, page, dpi=s.page_render_dpi * scale, max_width=1200 * scale)
        p.repo.put_blob(key, png, "image/png")
    if view == "redacted" and d.privacy is not None:
        boxes = boxes_for_page(d.privacy, page)
        if boxes:
            rkey = f"renders/{d.sha256}/r_{d.privacy.policy_version}/p{page}_s{scale}_dpi{s.page_render_dpi}.png"
            red = p.repo.get_blob(rkey)
            if red is None:
                red = redact_image(png, boxes, out_format="PNG")
                p.repo.put_blob(rkey, red, "image/png")
            png = red
    elif view == "original" and page == 1:
        p.audit(case.id, who.actor, "original_viewed", doc_id=doc_id)
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "private, max-age=600"})


# ---------------------------------------------------------------- pipeline
OWNER_STAGES = {StageName.intake, StageName.extract, StageName.cashflow}


@app.post("/api/cases/{case_id}/run", response_model=Case)
async def run(case_id: str, stage: str = Query("all"), p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep),
              s: Settings = Depends(settings_dep)):
    _owned_case(p, case_id, who)
    limiter.check(f"run:{who.uid}", s.rate_limit_per_minute)
    if stage == "all":
        if who.role == "owner":  # the owner portal prepares documents; the memo and objections are the lender's
            return _out(await p.run_stage(case_id, StageName.cashflow), who, s)
        return _out(await p.run_all(case_id), who, s)
    try:
        st = StageName(stage)
    except ValueError:
        raise HTTPException(400, f"unknown stage {stage}")
    if who.role == "owner" and st not in OWNER_STAGES:
        raise HTTPException(403, "this stage is run by the lender")
    return _out(await p.run_stage(case_id, st), who, s)


# ---------------------------------------------------------------- artifacts
@app.get("/api/cases/{case_id}/intake")
def get_intake(case_id: str, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep)):
    return _artifact_or_404(p, readable_case(p, case_id, who), "intake")


@app.get("/api/cases/{case_id}/extractions")
def get_extractions(case_id: str, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep)):
    return _artifact_or_404(p, readable_case(p, case_id, who), "extractions")["items"]


@app.get("/api/cases/{case_id}/cashflow")
def get_cashflow(case_id: str, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep)):
    return _artifact_or_404(p, readable_case(p, case_id, who), "cashflow")


@app.get("/api/cases/{case_id}/memo")
def get_memo(case_id: str, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep)):
    return _artifact_or_404(p, staff_case(p, case_id, who), "memo")


@app.get("/api/cases/{case_id}/challenge")
def get_challenge(case_id: str, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep)):
    return _artifact_or_404(p, staff_case(p, case_id, who), "challenge")


@app.get("/api/cases/{case_id}/letter")
def get_letter(case_id: str, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep)):
    return _artifact_or_404(p, readable_case(p, case_id, who), "letter")


@app.get("/api/cases/{case_id}/audit")
def get_audit(case_id: str, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep)):
    case = staff_case(p, case_id, who)
    return [a.model_dump(mode="json") for a in p.repo.list_audit(case.id)]


@app.get("/api/cases/{case_id}/traces")
def get_traces(case_id: str, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep)):
    case = staff_case(p, case_id, who)
    return [t.model_dump(mode="json") for t in p.repo.list_traces(case.id)]


@app.get("/api/cases/{case_id}/readiness")
def get_readiness(case_id: str, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep)):
    case = readable_case(p, case_id, who)
    rep = p.readiness(case)
    if who.role == "owner":  # owners see what to add, not the underwriter's attestation notes
        for it in rep.items:
            if it.status in ("met", "problem") and it.message.startswith(("Confirmed by", "Not satisfied by")):
                it.message = "Reviewed by the lender."
    return rep.model_dump(mode="json")


@app.get("/api/cases/{case_id}/assessment")
def get_assessment(case_id: str, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep)):
    """Indicative credit grade (A-D) and loan size from the cash-flow model and the market's credit policy.
    Owners get the pre-assessment without the Challenger's objections; lender staff get the full view."""
    case = readable_case(p, case_id, who)
    return p.assessment(case, "owner" if who.role == "owner" else "lender").model_dump(mode="json")


@app.get("/api/cases/{case_id}/redteam")
def get_redteam(case_id: str, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep)):
    """Moral-hazard checks: declared vs observed sales, circular flows, undisclosed private loans, off-book cash."""
    case = readable_case(p, case_id, who)
    if who.role == "owner":
        raise HTTPException(403, "available to lender staff")
    return p.redteam(case).model_dump(mode="json")


@app.get("/api/cases/{case_id}/outlook")
def get_outlook(case_id: str, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep)):
    """Owner dashboard data: inflow and outflow mix, a 6-month revenue projection and what similar businesses borrowed."""
    case = readable_case(p, case_id, who)
    return p.outlook(case).model_dump(mode="json")


@app.get("/api/cases/{case_id}/market-context")
def get_market_context(case_id: str, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep)):
    from .compliance.market_context import market_context
    from .schemas import CashflowSummary
    case = readable_case(p, case_id, who)
    return market_context(p.extractions(case.id), p.artifact(case.id, "cashflow", CashflowSummary), p.pack(case))


@app.get("/api/cases/{case_id}/privacy")
def get_privacy(case_id: str, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep)):
    """What was masked, per document, and the market's privacy rules (shown in both portals)."""
    case = readable_case(p, case_id, who)
    pack = p.pack(case)
    docs = [{"doc_id": d.doc_id, "filename": d.filename, "counts": d.privacy.counts if d.privacy else {}, "boxes": len(d.privacy.boxes) if d.privacy else 0,
             "provider": d.privacy.provider if d.privacy else None, "llm_input": d.privacy.llm_input if d.privacy else None,
             "error": d.privacy.error if d.privacy else "not scanned yet", "kept_identifiers": d.privacy.kept_identifiers if d.privacy else [],
             "page_quality": [q.model_dump() for q in d.page_quality], "evidence_kinds": d.evidence_kinds, "declared_kind": d.declared_kind}
            for d in case.documents]
    return {"market": pack.market, "law": pack.privacy.law, "regulator": pack.privacy.regulator, "identifier_note": pack.privacy.identifier_note,
            "sensitive_note": pack.privacy.sensitive_note, "cross_border": pack.privacy.cross_border, "breach_notification": pack.privacy.breach_notification,
            "retention": pack.privacy.retention.model_dump(), "retention_until": case.retention_until, "purged_at": case.purged_at,
            "consents": [c.model_dump() for c in case.consents], "documents": docs}


@app.get("/api/cases/{case_id}/security")
def get_security(case_id: str, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep)):
    case = staff_case(p, case_id, who)
    return {"findings": [f.model_dump(mode="json") for f in p.security_findings(case.id)]}


@app.get("/api/cases/{case_id}/reading-alerts")
def get_reading_alerts(case_id: str, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep)):
    case = readable_case(p, case_id, who)
    data = p.repo.get_artifact(case.id, "reading_alerts") or {"items": []}
    if who.role == "owner":  # owners only learn which pages need a retake
        data = {"items": [a for a in data.get("items", []) if a.get("status") == "retake_requested"]}
    return data


@app.post("/api/cases/{case_id}/reading-alerts/{alert_id}", response_model=Case)
def resolve_reading(case_id: str, alert_id: str, body: ReadingResolutionBody, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep),
                    s: Settings = Depends(settings_dep)):
    case = staff_case(p, case_id, who, write=True)
    if case.status == "decided":
        raise PipelineError("Case already decided")
    alerts = p.reading_alerts(case.id)
    a = next((x for x in alerts if x.id == alert_id), None)
    if a is None:
        raise HTTPException(404, "alert not found")
    if body.status == "use_value" and body.value is None:
        raise HTTPException(400, "value required")
    if body.status == "use_secondary" and a.secondary_value is None:
        raise HTTPException(400, "no second reading to use")
    a.status, a.resolved_value, a.note, a.by, a.at = body.status, body.value, body.note, who.actor, utcnow_iso()
    p.save_reading_alerts(case.id, alerts)
    # the cash flow and everything after it must be recomputed with the ruling
    from .pipeline import STAGE_ORDER
    for st in STAGE_ORDER[STAGE_ORDER.index(StageName.cashflow):]:
        if case.stage(st).status == "done":
            case.stage(st).status = "pending"
    case.updated_at = utcnow_iso()
    p.repo.save_case(case)
    p.audit(case.id, who.actor, "reading_resolved", alert_id=alert_id, status=body.status, value=body.value, field=a.field, doc_id=a.doc_id,
            primary=a.primary_value, secondary=a.secondary_value, reread=a.reread_value)
    return _out(case, who, s)


@app.post("/api/cases/{case_id}/attestations", response_model=Case)
def attest(case_id: str, body: AttestationBody, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep), s: Settings = Depends(settings_dep)):
    case = staff_case(p, case_id, who, write=True)
    if p.pack(case).requirement(body.requirement_id) is None:
        raise HTTPException(404, "unknown requirement")
    case.attestations = [a for a in case.attestations if a.requirement_id != body.requirement_id]
    case.attestations.append(Attestation(requirement_id=body.requirement_id, satisfied=body.satisfied, value=body.value, note=body.note, by=who.actor))
    p.repo.save_case(case)
    p.audit(case.id, who.actor, "requirement_attested", requirement_id=body.requirement_id, satisfied=body.satisfied, value=body.value)
    return _out(case, who, s)


# ---------------------------------------------------------------- underwriter actions
@app.post("/api/cases/{case_id}/objections/{objection_id}/resolution", response_model=Case)
def resolve(case_id: str, objection_id: str, body: ResolutionBody, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep),
            s: Settings = Depends(settings_dep)):
    case = staff_case(p, case_id, who, write=True)
    by = body.by if who.mode == "workspace" else who.actor  # with real identities the signer is the token, not the form
    return _out(p.resolve_objection(case, objection_id, body.status, body.note, by), who, s)


@app.post("/api/cases/{case_id}/decision", response_model=Case)
def decide(case_id: str, body: DecisionBody, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep), s: Settings = Depends(settings_dep)):
    case = staff_case(p, case_id, who, write=True)
    underwriter = body.underwriter if who.mode == "workspace" else (who.email or who.uid)
    return _out(p.sign_decision(case, Decision(case_id=case.id, outcome=body.outcome, conditions=body.conditions, rationale=body.rationale,
                                                underwriter=underwriter)), who, s)


@app.post("/api/cases/{case_id}/letter")
async def letter(case_id: str, body: LetterBody, p: Pipeline = Depends(pipe), who: Principal = Depends(principal_dep), s: Settings = Depends(settings_dep)):
    case = staff_case(p, case_id, who, write=True)
    limiter.check(f"letter:{who.uid}", s.rate_limit_per_minute)
    return (await p.explain(case, body.language)).model_dump(mode="json")


# ---------------------------------------------------------------- retention
@app.post("/api/admin/retention/purge")
def purge(dry_run: bool = True, p: Pipeline = Depends(pipe), who: Optional[Principal] = Depends(optional_principal), s: Settings = Depends(settings_dep),
          x_admin_token: Optional[str] = Header(default=None)):
    """Cloud Scheduler calls this daily with X-Admin-Token. Purges documents of cases past their retention date."""
    if not ((who and who.role == "platform_admin") or (s.admin_token and x_admin_token == s.admin_token)):
        raise HTTPException(403, "platform admin only")
    cases = p.repo.list_cases()
    due = [c for c in cases if retention.expired(c)]
    if dry_run:
        return {"dry_run": True, "due": [{"case_id": c.id, "retention_until": c.retention_until, "status": c.status} for c in due]}
    out = []
    for c in due:
        out.append(retention.purge_case(p.repo, c, cases))
        p.audit(c.id, "system", "retention_purged", until=c.retention_until)
    return {"dry_run": False, "purged": out}


# ---------------------------------------------------------------- feedback, benchmark, demo
@app.get("/api/feedback/priorities")
def priorities(p: Pipeline = Depends(pipe)):
    fp = load_priorities(p.repo)
    if fp.n_decisions == 0:
        fp = compute_priorities(p.repo)
    return fp.model_dump(mode="json")


@app.get("/api/benchmark/latest")
def benchmark_latest(p: Pipeline = Depends(pipe)):
    data = p.repo.get_global("benchmark_latest")
    if not data:
        here = Path(__file__).resolve()
        # repo checkout: <root>/backend/app/main.py; container: /app/app/main.py with results copied to /app/benchmark
        bench_file = next((d / "benchmark" / "results" / "latest.json" for d in (here.parents[2], here.parents[1])
                           if (d / "benchmark" / "results" / "latest.json").exists()), None)
        if bench_file:
            return json.loads(bench_file.read_text("utf-8"))
        raise HTTPException(404, "no benchmark run yet")
    return data


@app.post("/api/demo/seed")
def seed(force: bool = False, x_admin_token: Optional[str] = Header(default=None), p: Pipeline = Depends(pipe), s: Settings = Depends(settings_dep),
         who: Principal = Depends(principal_dep)):
    # A workspace may (re)seed only its own demo copies; touching the shared cases still needs the admin token.
    if who.workspace is None and s.admin_token and x_admin_token != s.admin_token:
        raise HTTPException(403, "admin token required")
    if who.mode == "identity_platform" and who.workspace is None:
        raise HTTPException(403, "demo cases are for demo identities")
    lender = who.lender if who.is_lender_staff and who.lender else "bank-a"
    return {"cases": p.seed_demo_cases(force=force, workspace=who.workspace, lender=lender,
                                       owner_uid=auth.demo_uid("owner", None, who.workspace) if who.mode == "identity_platform" and who.workspace else None)}


# ---------------------------------------------------------------- static frontend (optional)
_static = get_settings().static_dir
if _static and Path(_static).exists():
    app.mount("/assets", StaticFiles(directory=str(Path(_static) / "assets")), name="assets")

    _static_root = Path(_static).resolve()

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        candidate = (_static_root / full_path).resolve()
        # "..%2f" segments must not escape the static dir (would expose source, /etc, /proc/self/environ)
        if full_path and candidate.is_relative_to(_static_root) and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(_static_root / "index.html")
