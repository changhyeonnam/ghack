"""Readiness checklist: evaluates a case against its market rule pack (plus the lender's overlay).

Deterministic. The owner portal shows it as "what to add before you apply"; the lender workbench shows the same list
as "what is still missing". Each item is one of: met, missing, problem (present but not good enough), needs_review
(only a person can confirm it, e.g. shareholding), not_applicable.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timezone
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from ..schemas import Case, CashflowSummary, DocType, DocumentExtraction, utcnow_iso
from .rulepack import Requirement, RulePack

ItemStatus = Literal["met", "missing", "problem", "needs_review", "not_applicable"]

# Evidence kinds implied by the Intake document type.
DOC_TYPE_KINDS: dict[DocType, list[str]] = {
    DocType.bank_statement: ["bank_statement"],
    DocType.seller_dashboard: ["marketplace_report"],
    DocType.receipt: ["receipt"],
    DocType.logistics_receipt: ["logistics_receipt"],
    DocType.handwritten_ledger: ["ledger"],
    DocType.premises_photo: ["premises_photo"],
}

EVIDENCE_KIND_LABELS = {
    "bank_statement": "Bank statement", "marketplace_report": "Marketplace / seller report", "receipt": "Receipt",
    "logistics_receipt": "Logistics / COD receipt", "ledger": "Ledger", "premises_photo": "Premises photo",
    "business_registration": "Business registration", "business_permit": "Business permit", "tax_registration": "Tax registration",
    "tax_assessment": "Tax return / assessment", "tax_clearance": "Tax clearance", "financial_statement": "Financial statements",
    "e_invoice": "E-invoices", "id_document": "Identity document",
}


class ReadinessItem(BaseModel):
    requirement_id: str
    party: str
    title: str
    detail: str = ""
    severity: str
    status: ItemStatus
    message: str
    evidence_doc_ids: list[str] = Field(default_factory=list)
    owner_action: Optional[str] = None
    added_by: Optional[str] = None
    upload_kind: Optional[str] = Field(default=None, description="Evidence kind an upload for this item should be declared as; "
                                                                 "bank_statement means the file is read by the models.")


class ReadinessReport(BaseModel):
    case_id: str
    market: str
    market_name: str
    pack_version: str
    lender: Optional[str] = None
    lender_policy_version: Optional[int] = None
    computed_at: str = Field(default_factory=utcnow_iso)
    items: list[ReadinessItem]
    counts: dict[str, int]
    ready: bool = Field(description="No blocking or required item is missing or a problem.")
    score: float = Field(description="Share of applicable blocking/required items that are met (0-1).")


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").lower()
    return s


def detect_evidence_kinds(filename: str, text: str, pack: RulePack) -> list[str]:
    """Keyword match in the market's languages (filename + any text we already have: PDF text layer or OCR)."""
    hay = _fold(f"{filename.replace('_', ' ').replace('-', ' ')}\n{text[:20000]}")
    found: list[str] = []
    for kind, words in pack.evidence_kinds.items():
        for w in words:
            wf = _fold(w)
            if len(wf) <= 4:  # short acronyms (nib, noa, uen, tin, dti) must stand alone
                if re.search(rf"(?<![a-z0-9]){re.escape(wf)}(?![a-z0-9])", hay):
                    found.append(kind)
                    break
            elif wf in hay:
                found.append(kind)
                break
    return found


def _d(s: Optional[str]) -> Optional[date]:
    if not s:
        return None
    try:
        return datetime.strptime(s[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _months_between(a: date, b: date) -> int:
    return (b.year - a.year) * 12 + (b.month - a.month) + (1 if b.day >= a.day else 0)


def evaluate(case: Case, pack: RulePack, *, extractions: list[DocumentExtraction], cashflow: Optional[CashflowSummary],
             programmes: Optional[list[str]] = None, today: Optional[date] = None) -> ReadinessReport:
    today = today or datetime.now(timezone.utc).date()
    progs = set(programmes if programmes is not None else case.programmes)
    kinds_by_doc: dict[str, set[str]] = {}
    for d in case.documents:
        ks = set(d.evidence_kinds)
        if d.declared_kind:
            ks.add(d.declared_kind)
        if d.doc_type in DOC_TYPE_KINDS:
            ks.update(DOC_TYPE_KINDS[d.doc_type])  # type: ignore[index]
        kinds_by_doc[d.doc_id] = ks
    consents = {c.purpose for c in case.consents if c.granted}
    attest = {a.requirement_id: a for a in case.attestations}

    def docs_of(kinds: list[str]) -> list[str]:
        return [doc for doc, ks in kinds_by_doc.items() if ks & set(kinds)]

    items: list[ReadinessItem] = []
    for r in pack.requirements:
        it = _evaluate_one(r, progs, docs_of, consents, attest, extractions, cashflow, case, today)
        items.append(it)

    counts: dict[str, int] = {}
    for it in items:
        counts[it.status] = counts.get(it.status, 0) + 1
    gating = [it for it in items if it.severity in ("blocking", "required") and it.status != "not_applicable"]
    ready = not any(it.status in ("missing", "problem") for it in gating)
    score = round(sum(1 for it in gating if it.status == "met") / len(gating), 3) if gating else 1.0
    return ReadinessReport(case_id=case.id, market=pack.market, market_name=pack.name, pack_version=pack.version, lender=pack.lender,
                           lender_policy_version=pack.lender_policy_version, items=items, counts=counts, ready=ready, score=score)


def _evaluate_one(r: Requirement, progs: set[str], docs_of: Any, consents: set[str], attest: dict[str, Any],
                  extractions: list[DocumentExtraction], cashflow: Optional[CashflowSummary], case: Case, today: date) -> ReadinessItem:
    upload_kind = (list(r.params.get("kinds") or [None])[0] if r.check in ("document", "document_count")
                   else "bank_statement" if r.check == "statement_months" else None)
    base = dict(requirement_id=r.id, party=r.party, title=r.title, detail=r.detail, severity=r.severity, added_by=r.added_by,
                upload_kind=upload_kind)
    if r.applies_to and not (set(r.applies_to) & progs):
        return ReadinessItem(**base, status="not_applicable", message=f"Applies only to: {', '.join(r.applies_to)}.")
    p = r.params

    if r.check in ("document", "document_count"):
        kinds = list(p.get("kinds") or [])
        docs = docs_of(kinds)
        need = int(p.get("min_count", 1))
        label = " / ".join(EVIDENCE_KIND_LABELS.get(k, k) for k in kinds)
        if len(docs) >= need:
            return ReadinessItem(**base, status="met", message=f"{label}: {', '.join(docs)}.", evidence_doc_ids=docs)
        if docs:
            return ReadinessItem(**base, status="problem", message=f"{label}: {len(docs)} of {need} provided.", evidence_doc_ids=docs,
                                 owner_action=r.owner_hint)
        return ReadinessItem(**base, status="missing", message=f"No {label.lower()} uploaded.", owner_action=r.owner_hint or f"Upload {label.lower()}.")

    if r.check == "statement_months":
        need = int(p.get("min_months", 6))
        max_age = int(p.get("max_age_days", 45))
        stmts = [x for x in extractions if x.bank_statement]
        if not stmts:
            docs = docs_of(["bank_statement"])
            if docs:
                return ReadinessItem(**base, status="needs_review", message="Statements uploaded but not read yet; run extraction.", evidence_doc_ids=docs)
            return ReadinessItem(**base, status="missing", message=f"No bank statements. {need} consecutive months are required.",
                                 owner_action=r.owner_hint)
        covered = cashflow.months_covered if cashflow else 0
        missing_m = cashflow.months_missing if cashflow else []
        end = max((_d(x.bank_statement.period_end) for x in stmts if x.bank_statement), default=None, key=lambda v: v or date.min)
        docs = [x.doc_id for x in stmts]
        problems = []
        if covered < need:
            problems.append(f"{covered} of {need} months covered")
        if missing_m:
            problems.append(f"gaps: {', '.join(missing_m)}")
        age_ref = _d((case.application_date or case.created_at)[:10]) or today
        if end and (age_ref - end).days > max_age:
            problems.append(f"latest statement ends {end.isoformat()}, more than {max_age} days before the application")
        if problems:
            return ReadinessItem(**base, status="problem", message="; ".join(problems).capitalize() + ".", evidence_doc_ids=docs,
                                 owner_action=r.owner_hint)
        return ReadinessItem(**base, status="met", message=f"{covered} consecutive months, latest ending {end.isoformat() if end else '?'}.",
                             evidence_doc_ids=docs)

    if r.check == "operating_history":
        need = int(p.get("min_months", 12))
        dates: list[date] = []
        for x in extractions:
            if x.bank_statement:
                dates += [d for d in [_d(x.bank_statement.period_start)] + [_d(t.date) for t in x.bank_statement.transactions[:1]] if d]
            if x.handwritten_ledger:
                dates += [d for d in (_d(e.date) for e in x.handwritten_ledger.entries) if d]
            if x.receipt and _d(x.receipt.date):
                dates.append(_d(x.receipt.date))  # type: ignore[arg-type]
        a = attest.get(r.id)
        if a and a.value is not None:
            months = int(a.value)
            st = "met" if months >= need else "problem"
            return ReadinessItem(**base, status=st, message=f"{months} months confirmed by {a.by}.")
        reg = _d(case.registered_since) if case.registered_since and docs_of(["business_registration"]) else None
        if reg:
            dates.append(reg)
        if not dates:
            return ReadinessItem(**base, status="needs_review", message=f"No dated evidence yet; {need} months required.", owner_action=r.owner_hint)
        start = min(dates)
        months = _months_between(start, _d((case.application_date or case.created_at)[:10]) or today)
        if months >= need:
            src = "registered" if reg and start == reg else "trading evidenced"
            return ReadinessItem(**base, status="met", message=f"{src.capitalize()} since {start.isoformat()} ({months} months).")
        reg_docs = docs_of(["business_registration"])
        return ReadinessItem(**base, status="needs_review" if reg_docs else "problem",
                             message=f"Documents only evidence {months} months (since {start.isoformat()}); {need} required."
                                     + (" Check the registration date on the registration document." if reg_docs else ""),
                             evidence_doc_ids=reg_docs, owner_action=r.owner_hint or "Upload older statements or the registration certificate.")

    if r.check == "attestation":
        a = attest.get(r.id)
        ev = docs_of(list(p.get("evidence_kinds") or []))
        if a:
            st: ItemStatus = "met" if a.satisfied else "problem"
            return ReadinessItem(**base, status=st, message=f"{'Confirmed' if a.satisfied else 'Not satisfied'} by {a.by}" + (f": {a.note}" if a.note else "."),
                                 evidence_doc_ids=ev)
        return ReadinessItem(**base, status="needs_review", message="An underwriter must confirm this from the documents." if ev else
                             "No supporting document yet; an underwriter must confirm this.", evidence_doc_ids=ev, owner_action=r.owner_hint)

    if r.check == "consent":
        purpose = p.get("purpose", "assessment")
        if purpose in consents:
            c = next(c for c in case.consents if c.purpose == purpose and c.granted)
            return ReadinessItem(**base, status="met", message=f"Consent recorded {c.at[:10]} (notice {c.notice_version}).")
        return ReadinessItem(**base, status="missing", message="Consent not recorded.", owner_action="Give consent in the application form.")

    if r.check == "reconciliation":
        if not cashflow:
            return ReadinessItem(**base, status="needs_review", message="Runs after the cash flow is computed.")
        kind = p.get("kind")
        if kind == "payout":
            if not cashflow.dashboard_gross_sales_total and not cashflow.platform_payout_total:
                return ReadinessItem(**base, status="not_applicable", message="No marketplace or e-wallet flows found.")
            if cashflow.dashboard_payout_total and cashflow.platform_payout_total:
                ratio = cashflow.platform_payout_total / cashflow.dashboard_payout_total if cashflow.dashboard_payout_total else 0
                ok = 0.85 <= ratio <= 1.15
                return ReadinessItem(**base, status="met" if ok else "problem",
                                     message=f"Bank payouts are {ratio:.0%} of dashboard payouts." + ("" if ok else " Check for double counting or missing months."))
            return ReadinessItem(**base, status="needs_review", message="Marketplace flows found on one side only; the Challenger reconciles them.")
        if kind == "cash":
            income = cashflow.ledger_income_comparable or cashflow.receipts_sales_total
            if not income:
                return ReadinessItem(**base, status="not_applicable", message="No cash-sales records.")
            dep = cashflow.cash_deposit_total
            ratio = dep / income if income else 0
            return ReadinessItem(**base, status="met" if ratio >= 0.5 else "problem",
                                 message=f"Cash deposits are {ratio:.0%} of recorded cash sales for the same months.")
    return ReadinessItem(**base, status="needs_review", message="Unknown check type.")
