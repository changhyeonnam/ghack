"""Retention: keep application files only as long as the market's law and the lender's record-keeping rules allow.

retention_until is set when a case is decided (approved / declined) or withdrawn; drafts with no activity expire after
the market's withdrawn period counted from the last update. A purge removes documents, page renders, OCR and
privacy scans (only blobs no other live case still references, since storage is content-addressed) and every
artifact except the decision and the audit trail, which regulators expect to outlive the documents.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from ..schemas import Case, utcnow_iso
from .rulepack import RulePack

KEEP_ARTIFACTS = {"letter"}  # the decision itself lives on the case; the customer letter is the record of notice
PURGE_ARTIFACTS = ("intake", "extractions", "cashflow", "memo", "challenge", "reading_alerts", "security", "readiness")
INACTIVE_DRAFT_DAYS = 90


def retention_for(case: Case, pack: RulePack, event: str, now: Optional[datetime] = None) -> str:
    now = now or datetime.now(timezone.utc)
    r = pack.privacy.retention
    days = {"approved": r.approved_days, "approve": r.approved_days, "approve_with_conditions": r.approved_days, "reject": r.declined_days,
            "declined": r.declined_days, "withdrawn": r.withdrawn_days}.get(event, r.declined_days)
    return (now + timedelta(days=days)).date().isoformat()


def expired(case: Case, now: Optional[datetime] = None) -> bool:
    now = now or datetime.now(timezone.utc)
    if case.purged_at or case.is_demo:
        return False
    if case.retention_until:
        return now.date().isoformat() > case.retention_until
    if case.status in ("draft", "documents_uploaded", "failed"):
        try:
            last = datetime.fromisoformat(case.updated_at)
        except ValueError:
            return False
        return now - last > timedelta(days=INACTIVE_DRAFT_DAYS)
    return False


def purge_case(repo: Any, case: Case, all_cases: list[Case]) -> dict[str, Any]:
    live_shas = {d.sha256 for c in all_cases if c.id != case.id and not c.purged_at for d in c.documents}
    removed_blobs = 0
    for d in case.documents:
        if d.sha256 in live_shas:
            continue
        for prefix in (f"docs/{d.sha256}/", f"renders/{d.sha256}/", f"llm_pages/{d.sha256}/", f"privacy/{d.sha256}/", f"ocr/{d.sha256}/"):
            repo.delete_blob_prefix(prefix)
            removed_blobs += 1
    repo.delete_blob_prefix(f"cases/{case.id}/")
    for name in PURGE_ARTIFACTS:
        repo.delete_artifact(case.id, name)
    for d in case.documents:
        d.privacy = None
        d.page_quality = []
    case.purged_at = utcnow_iso()
    repo.save_case(case)
    return {"case_id": case.id, "documents": len(case.documents), "blob_prefixes": removed_blobs}
