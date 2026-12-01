"""Post-extraction verification: second reader, page quality, document screening, evidence kinds.

Runs inside the extract stage, after Gemini has read every document:

  1. page quality (blur / low light / fading / glare / skew) for every page, deterministic;
  2. Document AI reads every image page a second time, on the *redacted* page (hard pages are enhanced first);
     born-digital PDF pages are already checked against their exact text layer, so they are not sent;
  3. Gemini and Document AI readings are compared field by field; disagreements and low-confidence readings get a
     Gemini re-read at high media resolution; whatever still differs becomes a ReadingAlert;
  4. page text (text layer or OCR) is screened by Model Armor for instructions aimed at the model;
  5. page text is matched against the market's evidence-kind keywords (registration, tax, e-invoice ...).
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any, Optional

from .agents.common import original_llm_pages, redacted_llm_pages
from .agents.extractor import extract_document
from .agents.runner import BudgetExceeded, CacheMiss
from .compliance.readiness import detect_evidence_kinds
from .compliance.rulepack import RulePack
from .config import Settings
from .ocr import crosscheck, docai, quality
from .schemas import Case, DocumentExtraction, DocumentMeta, PageQuality, ReadingAlert, SecurityFinding
from .security import model_armor, pii
from .security.privacy import secret_for
from .storage import Repository

log = logging.getLogger("ledgerlens.verify")


@dataclass
class VerifyResult:
    alerts: list[ReadingAlert] = field(default_factory=list)
    findings: list[SecurityFinding] = field(default_factory=list)
    rereads: int = 0
    reread_skipped: int = 0
    docai_pages: int = 0
    notes: list[str] = field(default_factory=list)


def _text_layer_pages(data: bytes) -> list[str]:
    import pymupdf

    with pymupdf.open(stream=data, filetype="pdf") as doc:
        return [p.get_text() for p in doc]


def _verify_doc_sync(repo: Repository, settings: Settings, case: Case, d: DocumentMeta, ex: Optional[DocumentExtraction], pack: RulePack,
                     detectors: list[pii.Detector], secret: str) -> tuple[list[ReadingAlert], list[SecurityFinding], list[PageQuality], list[str], int, list[str]]:
    notes: list[str] = []
    originals = original_llm_pages(repo, d, settings)
    qs = [quality.measure(img, i + 1) for i, img in enumerate(originals)]
    texts: dict[int, str] = {}
    text_layer: list[bool] = []
    data = repo.get_blob(d.storage_path) or b""
    if d.mime_type == "application/pdf" and data:
        try:
            tl = _text_layer_pages(data)
            text_layer = [len(t.split()) >= 20 for t in tl]
            for i, t in enumerate(tl, 1):
                if text_layer[i - 1]:
                    texts[i] = t
        except Exception as e:  # pragma: no cover
            notes.append(f"text layer unreadable: {e}")
    # second reader on image pages, always on the redacted render
    pages: dict[int, docai.OcrPage] = {}
    docai_pages = 0
    image_pages = [p for p in range(1, len(originals) + 1) if not (text_layer and p <= len(text_layer) and text_layer[p - 1])]
    if image_pages and settings.docai_provider == "gcp":
        imgs = redacted_llm_pages(repo, d, settings, d.privacy) if d.privacy is not None else originals
        for p in image_pages:
            q = qs[p - 1]
            img, angle = (quality.enhance(imgs[p - 1], q) if q.score < settings.quality_threshold else (imgs[p - 1], 0.0))
            try:
                op = docai.read_page(repo, settings, img, p, angle, doc_sha=d.sha256)
            except Exception as e:
                notes.append(f"Document AI page {p}: {e}")
                log.warning("Document AI failed for %s p%s: %s", d.doc_id, p, e)
                continue
            if op is not None:
                pages[p] = op
                texts.setdefault(p, op.text)
                docai_pages += 1
    alerts: list[ReadingAlert] = []
    if ex is not None and pages:
        alerts = crosscheck.compare_extraction(ex, pages, pack.locale, settings.docai_min_confidence, {q.page: q.score for q in qs})
    findings: list[SecurityFinding] = []
    for p, t in texts.items():
        findings += model_armor.screen_document_text(settings, t, doc_id=d.doc_id, page=p, secret=secret, detectors=detectors)
    kinds = detect_evidence_kinds(d.filename, "\n".join(texts.values()), pack)
    return alerts, findings, qs, kinds, docai_pages, notes


async def verify_case(case: Case, extractions: list[DocumentExtraction], *, repo: Repository, settings: Settings, pack: RulePack,
                      mock_context: dict[str, Any]) -> VerifyResult:
    secret = secret_for(settings)
    detectors = pii.detectors_for(pack.privacy.identifiers_redact)
    by_id = {x.doc_id: x for x in extractions}
    sem = asyncio.Semaphore(4)
    out = VerifyResult()

    async def one(d: DocumentMeta) -> None:
        async with sem:
            try:
                alerts, findings, qs, kinds, n, notes = await asyncio.to_thread(_verify_doc_sync, repo, settings, case, d, by_id.get(d.doc_id), pack,
                                                                                detectors, secret)
            except Exception as e:  # verification is additive; never fail the stage on it
                log.exception("verification failed for %s", d.doc_id)
                out.notes.append(f"{d.doc_id}: verification failed: {e}")
                return
        d.page_quality = qs
        d.evidence_kinds = kinds
        out.docai_pages += n
        out.notes += [f"{d.doc_id}: {x}" for x in notes]
        out.findings += findings
        if alerts and settings.reread_on_disagreement:
            try:
                rr = await extract_document(case, d, repo=repo, settings=settings, mock_context=mock_context, hard=True)
                crosscheck.apply_reread(alerts, rr)
                out.rereads += 1
            except (CacheMiss, BudgetExceeded) as e:
                out.reread_skipped += 1
                out.notes.append(f"{d.doc_id}: high-resolution re-read skipped ({type(e).__name__})")
            except Exception as e:
                out.reread_skipped += 1
                out.notes.append(f"{d.doc_id}: high-resolution re-read failed: {e}")
        out.alerts += alerts

    await asyncio.gather(*(one(d) for d in case.documents))
    return out


def merge_alerts(new: list[ReadingAlert], previous: list[ReadingAlert]) -> list[ReadingAlert]:
    """Keep a person's ruling when the same value is flagged again on a re-run."""
    prev = {(a.doc_id, a.field, round(a.primary_value, 2)): a for a in previous if a.status != "open"}
    out = []
    for a in new:
        p = prev.get((a.doc_id, a.field, round(a.primary_value, 2)))
        if p:
            a = a.model_copy(update={"id": p.id, "status": p.status, "resolved_value": p.resolved_value, "note": p.note, "by": p.by, "at": p.at})
        out.append(a)
    return out
