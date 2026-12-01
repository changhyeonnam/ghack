"""Helpers shared by the agent stages: building multimodal parts and compact text contexts."""
from __future__ import annotations

import io
import json
import re
from typing import Any, Iterable, Optional

from google.genai import types
from PIL import Image

from ..config import Settings
from ..llm import image_ids
from ..schemas import Case, DocumentExtraction, DocumentMeta, Figure, Memo, SourceRef
from ..storage import Repository
from ..tools.documents import pages_for_llm, thumbnail

FIG_TOKEN = re.compile(r"\{fig:([A-Za-z0-9_.\-]+)\}")

# Demo cases are built from generated documents: every page carries a dataset watermark and the premises "photos" are
# rendered illustrations. Those are properties of the dataset, not of the applicant, so downstream agents are told to
# ignore them and the corresponding flags/observations are not passed on. Real uploads (is_demo=False) are unaffected.
DEMO_DATASET_NOTE = (
    "DATASET NOTE: this is a demonstration case built from generated documents. A dataset watermark on every page and the "
    "illustrated look of premises images come from the demo dataset, not from the applicant. Never treat the watermark or "
    "the drawing style as evidence about authenticity, and never mention them. Judge authenticity only from content: "
    "duplicate or reused images, past-case matches, balance chains, dates, names and amounts.")
_DATASET_ARTEFACT = re.compile(r"watermark|synthetic|illustrat|render(?:ed|ing)|for demo|graphic", re.IGNORECASE)
_HIDDEN_FLAGS = {"synthetic_watermark"}


def doc_label(d: DocumentMeta) -> str:
    return f"{d.doc_id} ({d.filename})"


def load_doc_bytes(repo: Repository, d: DocumentMeta) -> bytes:
    data = repo.get_blob(d.storage_path)
    if data is None:
        raise FileNotFoundError(f"document bytes missing for {d.doc_id} at {d.storage_path}")
    return data


def _render_key(d: DocumentMeta, settings: Settings, name: str) -> str:
    """Page renders are stored by source content, so every copy of the same document reuses them."""
    return f"llm_pages/{d.sha256}/w{settings.llm_page_max_width}/{name}"


class PrivacyNotReady(RuntimeError):
    """A real upload must not reach a model before its personal data is masked (fail closed)."""


def redaction_for_llm(case: Case, d: DocumentMeta, settings: Settings):
    """The redaction to apply to what models see, or None for the original page.

    Real uploads: always redacted once privacy scanning is on; a missing or failed scan blocks the document.
    Demo cases: synthetic people, and the recorded Gemini replay was made on the original pages, so they go to the
    model unredacted unless LEDGERLENS_REDACT_DEMO_CASES_FOR_LLM=true (the UI still shows them redacted)."""
    if settings.privacy_provider == "off":
        return None
    if case.is_demo and not settings.redact_demo_cases_for_llm:
        return None
    pv = d.privacy
    if pv is None:
        raise PrivacyNotReady(f"{d.doc_id}: personal-data scan has not run; refusing to send the page to a model")
    if pv.error and "DLP page" in pv.error:
        raise PrivacyNotReady(f"{d.doc_id}: personal-data scan failed ({pv.error[:120]}); refusing to send the page to a model")
    return pv


def original_llm_pages(repo: Repository, d: DocumentMeta, settings: Settings) -> list[bytes]:
    """Unredacted JPEG renders sized for the model, cached by source content."""
    n = max(1, d.pages)
    rendered: list[bytes] = []
    for p in range(1, n + 1):
        b = repo.get_blob(_render_key(d, settings, f"p{p}.jpg"))
        if b is None:
            rendered = []
            break
        rendered.append(b)
    if not rendered:
        for lp in pages_for_llm(load_doc_bytes(repo, d), d.mime_type, max_width=settings.llm_page_max_width):
            repo.put_blob(_render_key(d, settings, f"p{lp.page}.jpg"), lp.data, "image/jpeg")
            rendered.append(lp.data)
    return rendered


def redacted_llm_pages(repo: Repository, d: DocumentMeta, settings: Settings, pv) -> list[bytes]:
    from ..security.privacy import boxes_for_page, redact_image

    out: list[bytes] = []
    originals: Optional[list[bytes]] = None
    for p in range(1, max(1, d.pages) + 1):
        key = _render_key(d, settings, f"r_{pv.policy_version}/p{p}.jpg")
        b = repo.get_blob(key)
        if b is None:
            originals = originals or original_llm_pages(repo, d, settings)
            b = redact_image(originals[p - 1], boxes_for_page(pv, p))
            repo.put_blob(key, b, "image/jpeg")
        out.append(b)
    return out


def page_parts(repo: Repository, case: Case, d: DocumentMeta, settings: Settings) -> list[types.Part]:
    """Label + JPEG for every page of a document, cached as blobs so re-runs do not re-render."""
    pv = redaction_for_llm(case, d, settings)
    rendered = redacted_llm_pages(repo, d, settings, pv) if pv is not None else original_llm_pages(repo, d, settings)
    parts: list[types.Part] = []
    for p, data in enumerate(rendered, 1):
        ident = f"{d.sha256}:page{p}:w{settings.llm_page_max_width}" + (f":r{pv.policy_version}" if pv is not None else "")
        image_ids.register(data, ident)
        parts.append(types.Part.from_text(text=f"doc_id={d.doc_id} page={p} of {len(rendered)}"))
        parts.append(types.Part.from_bytes(data=data, mime_type="image/jpeg"))
    return parts


def thumbnail_part(repo: Repository, case: Case, d: DocumentMeta, settings: Optional[Settings] = None) -> list[types.Part]:
    pv = redaction_for_llm(case, d, settings) if settings is not None else None
    key = f"llm_pages/{d.sha256}/thumb.jpg"  # shared by every case holding the same file
    b = repo.get_blob(key)
    if b is None:
        b = thumbnail(load_doc_bytes(repo, d), d.mime_type)
        repo.put_blob(key, b, "image/jpeg")
    ident = f"{d.sha256}:thumb"
    if pv is not None:
        from ..security.privacy import boxes_for_page, redact_image

        rkey = f"llm_pages/{d.sha256}/thumb_r_{pv.policy_version}.jpg"
        rb = repo.get_blob(rkey)
        if rb is None:
            rb = redact_image(b, boxes_for_page(pv, 1))
            repo.put_blob(rkey, rb, "image/jpeg")
        b, ident = rb, f"{d.sha256}:thumb:r{pv.policy_version}"
    image_ids.register(b, ident)
    return [types.Part.from_text(text=f"doc_id={d.doc_id} filename={d.filename} pages={d.pages}"), types.Part.from_bytes(data=b, mime_type="image/jpeg")]


SUPPORTING_KINDS = {"business_registration", "business_permit", "tax_registration", "tax_assessment", "tax_clearance",
                    "financial_statement", "e_invoice"}


def llm_documents(case: Case) -> list:
    """Documents the cash-flow models read. Registration and tax certificates only feed the market checklist."""
    return [d for d in case.documents if not d.supporting]


def inventory_text(case: Case) -> str:
    docs = llm_documents(case)
    lines = [f"DOCUMENT INVENTORY ({len(docs)} files)"]
    for d in docs:
        lines.append(f"- {d.doc_id}: {d.filename} | type={d.doc_type.value if d.doc_type else '?'} | pages={d.pages} | language={d.language or '?'}"
                     + (f" | flags={','.join(f.value for f in flags)}" if (flags := [f for f in d.quality_flags if f.value not in _HIDDEN_FLAGS]) else ""))
    return "\n".join(lines)


def case_facts(case: Case) -> str:
    return (f"CASE FACTS\n- Applicant business: {case.business_name}\n- Sector: {case.sector or 'unknown'}\n- Country: {case.country or 'unknown'}\n"
            f"- Stated language: {case.language}\n- Currency: {case.currency}\n- Requested amount: {('{:,.0f} ' + case.currency).format(case.requested_amount) if case.requested_amount else 'not stated'}")


def fmt_value(f: Figure) -> str:
    if f.unit == "currency":
        return f"{f.value:,.0f} {f.currency or ''}".strip()
    if f.unit == "percent":
        return f"{f.value:.2f}%"
    if f.unit == "ratio":
        return f"{f.value:.3f}"
    if f.unit in ("count", "months", "days"):
        return f"{int(round(f.value))} {f.unit if f.unit != 'count' else ''}".strip()
    return f"{f.value:g}"


def catalog_text(figures: Iterable[Figure], max_rows: int = 400) -> str:
    rows = ["FIGURE CATALOG (id | label | value | origin | evidence refs | computation)"]
    for i, f in enumerate(figures):
        if i >= max_rows:
            rows.append(f"... ({i} shown)")
            break
        rows.append(f"{f.id} | {f.label} | {fmt_value(f)} | {f.origin} | refs={len(f.source_refs)}" + (f" | {f.computation}" if f.computation else "")
                    + (f" | from={','.join(f.derived_from[:4])}" if f.derived_from else ""))
    return "\n".join(rows)


def render_memo_text(memo: Memo) -> str:
    by_id = {f.id: f for f in memo.figures}

    def sub(m: re.Match) -> str:
        f = by_id.get(m.group(1))
        return f"{fmt_value(f)} [{f.id}]" if f else f"[UNRESOLVED {m.group(1)}]"

    out = [f"HEADLINE: {FIG_TOKEN.sub(sub, memo.draft.headline)}", f"RECOMMENDATION: {memo.draft.recommendation}"]
    for s in memo.draft.sections:
        out.append(f"\n## {s.heading}")
        out += [FIG_TOKEN.sub(sub, p) for p in s.paragraphs]
    out.append("\nSTRENGTHS: " + " | ".join(FIG_TOKEN.sub(sub, x) for x in memo.draft.strengths))
    out.append("CONCERNS: " + " | ".join(FIG_TOKEN.sub(sub, x) for x in memo.draft.concerns))
    out.append("CONDITIONS: " + " | ".join(FIG_TOKEN.sub(sub, x) for x in memo.draft.conditions))
    out.append("RATIONALE: " + FIG_TOKEN.sub(sub, memo.draft.rationale))
    return "\n".join(out)


def ref_dict(r: SourceRef) -> dict[str, Any]:
    return {"doc_id": r.doc_id, "page": r.page, "bbox": [r.bbox.ymin, r.bbox.xmin, r.bbox.ymax, r.bbox.xmax] if r.bbox else None, "snippet": r.snippet}


def extraction_digest(extractions: list[DocumentExtraction], docs: dict[str, DocumentMeta], max_tx: int = 0, demo: bool = False) -> str:
    L = ["EXTRACTED DOCUMENT SUMMARY"]
    for ex in extractions:
        name = docs[ex.doc_id].filename if ex.doc_id in docs else ex.doc_id
        if ex.bank_statement:
            b = ex.bank_statement
            cr = sum(1 for t in b.transactions if t.credit > 0)
            L.append(f"- {ex.doc_id} ({name}) bank_statement: bank={b.bank_name} holder={b.account_holder} acct={b.account_number_masked} currency={b.currency} "
                     f"period={b.period_start}..{b.period_end} rows={len(b.transactions)} (credits {cr}, debits {len(b.transactions) - cr}) "
                     f"opening={b.opening_balance.value if b.opening_balance else None} closing={b.closing_balance.value if b.closing_balance else None}")
            if max_tx:
                for t in b.transactions[:max_tx]:
                    L.append(f"    {t.row_id} {t.date} {t.description[:50]} debit={t.debit:,.0f} credit={t.credit:,.0f} bal={t.balance_after}")
        elif ex.seller_dashboard:
            s = ex.seller_dashboard
            mets = ", ".join(f"{m.label}={m.value:,.0f}" for m in s.metrics)
            L.append(f"- {ex.doc_id} ({name}) seller_dashboard: platform={s.platform} shop={s.shop_name} period={s.period_start}..{s.period_end} as_of={s.data_as_of} | {mets}")
        elif ex.receipt:
            r = ex.receipt
            L.append(f"- {ex.doc_id} ({name}) receipt: merchant={r.merchant} date={r.date} no={r.receipt_number} total={r.total.value if r.total else None} {r.currency or ''} direction={r.direction} handwritten={r.handwritten}")
        elif ex.handwritten_ledger:
            lg = ex.handwritten_ledger
            inc = sum(e.amount for e in lg.entries if e.kind == "income")
            L.append(f"- {ex.doc_id} ({name}) handwritten_ledger: header={lg.business_name_header} period={lg.period_label} entries={len(lg.entries)} income_total={inc:,.0f} "
                     f"dates={min((e.date for e in lg.entries), default='?')}..{max((e.date for e in lg.entries), default='?')}")
        elif ex.premises:
            p = ex.premises
            obs = [o.text for o in p.observations if not (demo and _DATASET_ARTEFACT.search(o.text))]
            L.append(f"- {ex.doc_id} ({name}) premises_photo: signage={p.signage_text} type={p.business_type_guess} size={p.apparent_size} inventory={p.inventory_level} | "
                     + "; ".join(obs[:5]))
        else:
            L.append(f"- {ex.doc_id} ({name}) {ex.doc_type.value}: no structured extraction ({ex.extraction_notes or ''})")
    return "\n".join(L)


def json_part(label: str, obj: Any) -> types.Part:
    return types.Part.from_text(text=f"{label}\n```json\n{json.dumps(obj, ensure_ascii=False, default=str)}\n```")


def image_size(data: bytes) -> tuple[int, int]:
    with Image.open(io.BytesIO(data)) as im:
        return im.size
