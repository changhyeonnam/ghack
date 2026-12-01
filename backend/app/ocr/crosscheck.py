"""Two readers per page: compare the Gemini extraction with Document AI, field by field.

A value both readers agree on goes forward as evidence. When they disagree, or Document AI is unsure, Gemini reads
the page again (high media resolution, more thinking). If the readings still differ the value becomes a ReadingAlert:
it is held out of the cash flow until the underwriter picks a reading, drops it, or asks the owner for a retake.

Numbers are compared after locale-aware parsing (1.250.000 in VN/ID, 1,250.00 in SG/PH, 1,250,000원 in KR).
"""
from __future__ import annotations

import copy
import uuid
from dataclasses import dataclass
from typing import Iterable, Optional

from ..compliance.rulepack import Locale, parse_amount
from ..schemas import BBox, DocumentExtraction, ReadingAlert
from .docai import OcrPage, OcrToken

CURRENCY_METRICS = {"gross_sales", "net_sales", "payout", "ad_spend"}
PAD = 30  # 0-1000 units of slack around the extractor's box


@dataclass
class ValueRef:
    field: str
    row_id: Optional[str]
    value: float
    page: int
    bbox: Optional[BBox]


def flatten(ex: DocumentExtraction) -> list[ValueRef]:
    out: list[ValueRef] = []
    if ex.bank_statement:
        for t in ex.bank_statement.transactions:
            if t.credit:
                out.append(ValueRef(f"transactions[{t.row_id}].credit", t.row_id, t.credit, t.source.page, t.source.bbox))
            if t.debit:
                out.append(ValueRef(f"transactions[{t.row_id}].debit", t.row_id, t.debit, t.source.page, t.source.bbox))
    if ex.receipt:
        r = ex.receipt
        if r.total:
            out.append(ValueRef("total", None, r.total.value, r.total.source.page, r.total.source.bbox))
        for i, it in enumerate(r.items):
            out.append(ValueRef(f"items[{i}].amount", str(i), it.amount, it.source.page, it.source.bbox))
    if ex.handwritten_ledger:
        for e in ex.handwritten_ledger.entries:
            out.append(ValueRef(f"entries[{e.row_id}].amount", e.row_id, e.amount, e.source.page, e.source.bbox))
    if ex.seller_dashboard:
        for i, m in enumerate(ex.seller_dashboard.metrics):
            if m.key in CURRENCY_METRICS:
                out.append(ValueRef(f"metrics[{i}].value", str(i), m.value, m.source.page, m.source.bbox))
    return out


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= max(0.5, abs(a) * 0.001)


def _inside(tok: OcrToken, box: BBox, pad: int = PAD) -> bool:
    ymin, xmin, ymax, xmax = tok.box
    return not (ymax < box.ymin - pad or ymin > box.ymax + pad or xmax < box.xmin - pad or xmin > box.xmax + pad)


def _numbers(tokens: list[OcrToken], locale: Locale) -> list[tuple[float, float, tuple[int, int, int, int]]]:
    """(value, confidence, box) for single tokens and for adjacent tokens on one line joined ("1" "250" "000")."""
    out: list[tuple[float, float, tuple[int, int, int, int]]] = []
    by_line: dict[int, list[OcrToken]] = {}
    for t in tokens:
        by_line.setdefault(t.line, []).append(t)
    for toks in by_line.values():
        toks.sort(key=lambda t: t.box[1])
        for i in range(len(toks)):
            for j in range(i, min(i + 4, len(toks))):
                group = toks[i:j + 1]
                txt = "".join(t.text for t in group) if j > i else group[0].text
                v = parse_amount(txt, locale)
                if v is not None and any(ch.isdigit() for ch in txt):
                    box = (min(t.box[0] for t in group), min(t.box[1] for t in group), max(t.box[2] for t in group), max(t.box[3] for t in group))
                    out.append((abs(v), min(t.confidence for t in group), box))
    return out


@dataclass
class Reading:
    status: str  # agree | low_confidence | disagree | not_found
    secondary: Optional[float]
    confidence: Optional[float]


def _dist(box: tuple[int, int, int, int], b: BBox) -> float:
    cy, cx = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    return abs(cy - (b.ymin + b.ymax) / 2) * 3 + abs(cx - (b.xmin + b.xmax) / 2)  # rows matter more than columns


def compare_value(v: ValueRef, page: OcrPage, locale: Locale, min_conf: float) -> Reading:
    target = abs(v.value)  # ledgers and statements print expenses unsigned; the extractor may sign them
    region = [t for t in page.tokens if v.bbox is not None and _inside(t, v.bbox)]
    nums = _numbers(region, locale) if region else []
    match = [c for n, c, _ in nums if _close(n, target)]
    if match:
        conf = max(match)
        return Reading("agree" if conf >= min_conf else "low_confidence", v.value, conf)
    anywhere = [c for n, c, _ in _numbers(page.tokens, locale) if _close(n, target)]
    if anywhere:  # the extractor's box is off, but the value is printed on the page
        conf = max(anywhere)
        return Reading("agree" if conf >= min_conf else "low_confidence", v.value, conf)
    # a competing reading must be a plausible amount (within 10x; not a day number or a quantity) at the same place
    plausible = [(n, c, b) for n, c, b in nums if target > 0 and 0.1 <= n / target <= 10]
    if plausible and v.bbox is not None:
        n, c, _ = min(plausible, key=lambda x: _dist(x[2], v.bbox))  # type: ignore[arg-type]
        return Reading("disagree", n, c)
    return Reading("not_found", None, None)


def compare_extraction(ex: DocumentExtraction, pages: dict[int, OcrPage], locale: Locale, min_conf: float,
                       page_scores: dict[int, float]) -> list[ReadingAlert]:
    alerts: list[ReadingAlert] = []
    for v in flatten(ex):
        page = pages.get(v.page)
        if page is None:
            continue
        r = compare_value(v, page, locale, min_conf)
        if r.status == "agree":
            continue
        alerts.append(ReadingAlert(id="RA" + uuid.uuid4().hex[:8], doc_id=ex.doc_id, page=v.page, field=v.field, row_id=v.row_id, primary_value=v.value,
                                   secondary_value=r.secondary, secondary_confidence=r.confidence, kind=r.status,  # type: ignore[arg-type]
                                   bbox=v.bbox, page_quality=page_scores.get(v.page), hold=r.status == "disagree"))
    return alerts


def _iou(a: Optional[BBox], b: Optional[BBox]) -> float:
    if a is None or b is None:
        return 0.0
    y0, x0 = max(a.ymin, b.ymin), max(a.xmin, b.xmin)
    y1, x1 = min(a.ymax, b.ymax), min(a.xmax, b.xmax)
    inter = max(0, y1 - y0) * max(0, x1 - x0)
    ua = (a.ymax - a.ymin) * (a.xmax - a.xmin) + (b.ymax - b.ymin) * (b.xmax - b.xmin) - inter
    return inter / ua if ua > 0 else 0.0


def apply_reread(alerts: list[ReadingAlert], reread: DocumentExtraction) -> None:
    """Match each alert to the re-read value at the same place (same page, best box overlap, else same field path)."""
    vals = flatten(reread)
    for a in alerts:
        same_page = [v for v in vals if v.page == a.page]
        best = max(same_page, key=lambda v: _iou(v.bbox, a.bbox), default=None)
        if best is None or _iou(best.bbox, a.bbox) < 0.2:
            best = next((v for v in vals if v.field == a.field), None)
        if best is None:
            continue
        a.reread_value = best.value
        if _close(abs(best.value), abs(a.primary_value)):
            # Gemini read the same value twice: enough when Document AI was only unsure or could not find it;
            # an outright disagreement with Document AI still needs a person
            a.hold = a.kind == "disagree"
        else:
            # the re-read differs from the first reading (it may side with Document AI): a person picks the value
            a.hold = True


def resolve_extractions(extractions: list[DocumentExtraction], alerts: Iterable[ReadingAlert]) -> tuple[list[DocumentExtraction], list[str]]:
    """Apply reading decisions before the cash flow: held values are removed, chosen readings replace the value.
    Returns (adjusted copies, ids of alerts that removed a value)."""
    by_doc: dict[str, list[ReadingAlert]] = {}
    for a in alerts:
        by_doc.setdefault(a.doc_id, []).append(a)
    out: list[DocumentExtraction] = []
    removed: list[str] = []
    for ex in extractions:
        als = by_doc.get(ex.doc_id)
        if not als:
            out.append(ex)
            continue
        ex = copy.deepcopy(ex)
        for a in als:
            new: Optional[float]
            if a.status == "use_primary":
                continue
            if a.status == "use_secondary":
                new = a.secondary_value
            elif a.status == "use_value":
                new = a.resolved_value
            elif a.status in ("dropped", "retake_requested") or (a.status == "open" and a.hold):
                new = None
            else:
                continue
            if new is None:
                removed.append(a.id)
            _set_value(ex, a, new)
        if ex.seller_dashboard:
            ex.seller_dashboard.metrics = [m for m in ex.seller_dashboard.metrics if m.value == m.value]
        out.append(ex)
    return out, removed


def _set_value(ex: DocumentExtraction, a: ReadingAlert, new: Optional[float]) -> None:
    f = a.field
    if ex.bank_statement and f.startswith("transactions["):
        txs = ex.bank_statement.transactions
        if new is None:
            ex.bank_statement.transactions = [t for t in txs if t.row_id != a.row_id]
        else:
            for t in txs:
                if t.row_id == a.row_id:
                    setattr(t, "credit" if f.endswith(".credit") else "debit", new)
    elif ex.receipt and f == "total":
        if new is None:
            ex.receipt.total = None
        elif ex.receipt.total:
            ex.receipt.total.value = new
    elif ex.receipt and f.startswith("items["):
        i = int(a.row_id or -1)
        if 0 <= i < len(ex.receipt.items):
            if new is None:
                ex.receipt.items[i].amount = 0
            else:
                ex.receipt.items[i].amount = new
    elif ex.handwritten_ledger and f.startswith("entries["):
        if new is None:
            ex.handwritten_ledger.entries = [e for e in ex.handwritten_ledger.entries if e.row_id != a.row_id]
        else:
            for e in ex.handwritten_ledger.entries:
                if e.row_id == a.row_id:
                    e.amount = new
    elif ex.seller_dashboard and f.startswith("metrics["):
        i = int(a.row_id or -1)
        if 0 <= i < len(ex.seller_dashboard.metrics):
            # NaN marks removal; filtered after all alerts so indices of later alerts stay valid
            ex.seller_dashboard.metrics[i].value = float("nan") if new is None else new
