"""Identity and access: who is calling, in which role, for which lender tenant.

auth_mode=identity_platform: every request carries an Identity Platform (Firebase Auth) ID token. Custom claims put
the user's role and lender tenant into the token; the API checks both on every request:

  owner         a business owner; sees and edits only cases they created (owner_uid), never the memo or objections
  underwriter   a lender's reviewer; sees only cases addressed to their lender; runs the pipeline, rules, signs
  lender_admin  underwriter + edits the lender's credit-policy overlay on the market rule pack
  platform_admin publishes market rule packs, runs retention purges; no access to case contents by default

auth_mode=workspace (public demo, local dev): the per-browser workspace id is the tenant and the caller may pick
owner/underwriter with X-LedgerLens-Role to see both portals. This is a demo convenience, not a security boundary.

Page images are loaded by <img> tags, which cannot send headers, so the API hands out short-lived signed media tokens
(HMAC, bound to case + principal + expiry) that the page endpoint accepts as ?t=.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Literal, Optional

from ..config import Settings

log = logging.getLogger("ledgerlens.auth")

Role = Literal["owner", "underwriter", "lender_admin", "platform_admin"]
ROLES = ("owner", "underwriter", "lender_admin", "platform_admin")
DEMO_LENDERS = {"bank-a": "Bank A (demo)", "bank-b": "Bank B (demo)"}
_LENDER_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,31}$")


class AuthError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


@dataclass
class Principal:
    uid: str
    role: Role
    lender: Optional[str] = None
    email: Optional[str] = None
    workspace: Optional[str] = None  # workspace mode only
    mode: str = "workspace"
    claims: dict = field(default_factory=dict)

    @property
    def is_lender_staff(self) -> bool:
        return self.role in ("underwriter", "lender_admin")

    @property
    def actor(self) -> str:
        return f"{self.role}:{self.uid}"


# ---------------------------------------------------------------------------
# Identity Platform ID tokens
# ---------------------------------------------------------------------------
_req = None


def _google_request():
    global _req
    if _req is None:
        import google.auth.transport.requests
        _req = google.auth.transport.requests.Request()
    return _req


def verify_id_token(token: str, settings: Settings) -> Principal:
    from google.oauth2 import id_token

    if not settings.gcp_project:
        raise AuthError(500, "GOOGLE_CLOUD_PROJECT is required for identity_platform auth")
    try:
        claims = id_token.verify_firebase_token(token, _google_request(), audience=settings.gcp_project, clock_skew_in_seconds=10)
    except Exception as e:
        raise AuthError(401, f"invalid ID token: {e}") from e
    if not claims or claims.get("iss") != f"https://securetoken.google.com/{settings.gcp_project}":
        raise AuthError(401, "ID token from another project")
    role = claims.get("role") or "owner"
    if role not in ROLES:
        raise AuthError(403, f"unknown role {role!r}")
    lender = claims.get("lender")
    if role in ("underwriter", "lender_admin") and not lender:
        raise AuthError(403, "lender staff token without a lender claim")
    return Principal(uid=claims["sub"], role=role, lender=lender, email=claims.get("email"), mode="identity_platform", claims=claims)


# ---------------------------------------------------------------------------
# Workspace mode
# ---------------------------------------------------------------------------
_WORKSPACE_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


def workspace_principal(workspace: Optional[str], role_header: Optional[str], lender_header: Optional[str]) -> Principal:
    ws = workspace if workspace and _WORKSPACE_RE.match(workspace) else None
    role: Role = "owner" if role_header == "owner" else "underwriter"
    lender = lender_header if lender_header and _LENDER_RE.match(lender_header) else None
    return Principal(uid=ws or "anonymous", role=role, lender=lender, workspace=ws, mode="workspace")


# ---------------------------------------------------------------------------
# media tokens for <img> page loads
# ---------------------------------------------------------------------------
def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def mint_media_token(secret: str, case_id: str, p: Principal, ttl_s: int) -> str:
    payload = {"c": case_id, "u": p.uid, "r": p.role, "l": p.lender, "w": p.workspace, "m": p.mode, "e": int(time.time()) + ttl_s}
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    sig = _b64(hmac.new(secret.encode(), f"media.{body}".encode(), hashlib.sha256).digest()[:20])
    return f"{body}.{sig}"


def verify_media_token(secret: str, token: str, case_id: str) -> Principal:
    try:
        body, sig = token.split(".", 1)
        exp_sig = _b64(hmac.new(secret.encode(), f"media.{body}".encode(), hashlib.sha256).digest()[:20])
        if not hmac.compare_digest(sig, exp_sig):
            raise ValueError("bad signature")
        payload = json.loads(_unb64(body))
    except Exception as e:
        raise AuthError(401, f"invalid media token: {e}") from e
    if payload.get("c") != case_id:
        raise AuthError(403, "media token is for another case")
    if int(payload.get("e", 0)) < time.time():
        raise AuthError(401, "media token expired")
    return Principal(uid=payload["u"], role=payload["r"], lender=payload.get("l"), workspace=payload.get("w"), mode=payload.get("m", "workspace"))


# ---------------------------------------------------------------------------
# Demo identities (custom tokens) so judges can try both portals without signing up
# ---------------------------------------------------------------------------
IDT = "https://identitytoolkit.googleapis.com/google.identity.identitytoolkit.v1.IdentityToolkit"


def mint_custom_token(uid: str, claims: dict, settings: Settings) -> str:
    """Sign an Identity Platform custom token with the runtime service account (IAM Credentials signJwt). The Cloud
    Run service account needs roles/iam.serviceAccountTokenCreator on itself."""
    from .gcp_rest import post, service_account_email

    sa = service_account_email()
    if not sa:
        raise AuthError(500, "cannot determine the service account to sign custom tokens")
    now = int(time.time())
    payload = {"iss": sa, "sub": sa, "aud": IDT, "iat": now, "exp": now + 3600, "uid": uid, "claims": claims}
    res = post(f"https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/{sa}:signJwt", {"payload": json.dumps(payload)})
    return res["signedJwt"]


def exchange_custom_token(custom_token: str, settings: Settings) -> dict:
    import requests

    if not settings.identity_api_key:
        raise AuthError(500, "LEDGERLENS_IDENTITY_API_KEY is not set")
    r = requests.post(f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithCustomToken?key={settings.identity_api_key}",
                      json={"token": custom_token, "returnSecureToken": True}, timeout=15)
    if r.status_code >= 400:
        raise AuthError(502, f"Identity Platform sign-in failed: {r.text[:300]}")
    d = r.json()
    return {"id_token": d["idToken"], "refresh_token": d["refreshToken"], "expires_in": int(d.get("expiresIn", 3600))}


def demo_uid(role: str, lender: Optional[str], seed: str) -> str:
    h = hashlib.sha256(f"{role}|{lender}|{seed}".encode()).hexdigest()[:20]
    return f"demo-{role[:5]}-{h}"
