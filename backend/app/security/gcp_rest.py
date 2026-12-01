"""Thin REST access to Google Cloud APIs (DLP, Document AI, Model Armor, IAM Credentials, Identity Toolkit).

REST through google-auth keeps the container small (no per-API client libraries) and uses the Cloud Run service
account's Application Default Credentials. Every call has a timeout and raises GcpError with the API message.
"""
from __future__ import annotations

import logging
import threading
from typing import Any, Optional

log = logging.getLogger("ledgerlens.gcp")

_session = None
_project: Optional[str] = None
_lock = threading.Lock()


class GcpError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(f"{status}: {message}")
        self.status = status


def session():
    global _session, _project
    with _lock:
        if _session is None:
            import google.auth
            from google.auth.transport.requests import AuthorizedSession

            creds, project = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
            _session = AuthorizedSession(creds)
            _project = project
    return _session


def default_project() -> Optional[str]:
    session()
    return _project


def post(url: str, body: dict[str, Any], timeout: float = 60.0) -> dict[str, Any]:
    r = session().post(url, json=body, timeout=timeout)
    if r.status_code >= 400:
        try:
            msg = r.json().get("error", {}).get("message", r.text)
        except Exception:
            msg = r.text
        raise GcpError(r.status_code, str(msg)[:500])
    return r.json() if r.content else {}


def get(url: str, timeout: float = 30.0) -> dict[str, Any]:
    r = session().get(url, timeout=timeout)
    if r.status_code >= 400:
        raise GcpError(r.status_code, r.text[:500])
    return r.json() if r.content else {}


def service_account_email() -> Optional[str]:
    """The runtime service account (Cloud Run metadata server), or the ADC service account locally."""
    try:
        import requests

        r = requests.get("http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/email",
                         headers={"Metadata-Flavor": "Google"}, timeout=2)
        if r.ok:
            return r.text.strip()
    except Exception:
        pass
    try:
        creds = session().credentials
        return getattr(creds, "service_account_email", None)
    except Exception:
        return None
