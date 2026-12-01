"""Second reader: Document AI OCR on the *redacted* page image.

Returns tokens with a per-token confidence and a box in the 0-1000 page convention, plus the page text (which also
feeds the Model Armor document screen and the evidence-kind detection). Results are content-addressed by the image
that was sent, so re-runs and every copy of a demo case reuse one call.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import logging
from dataclasses import asdict, dataclass, field
from typing import Any, Optional

from PIL import Image

from ..config import Settings
from ..security.gcp_rest import post
from .quality import unrotate_box

log = logging.getLogger("ledgerlens.docai")


@dataclass
class OcrToken:
    text: str
    confidence: float
    box: tuple[int, int, int, int]  # ymin, xmin, ymax, xmax (0-1000)
    line: int = 0


@dataclass
class OcrPage:
    page: int
    text: str
    tokens: list[OcrToken] = field(default_factory=list)
    mean_confidence: float = 0.0
    reader: str = "document_ai"

    def to_json(self) -> dict[str, Any]:
        return {"page": self.page, "text": self.text, "mean_confidence": self.mean_confidence, "reader": self.reader,
                "tokens": [asdict(t) for t in self.tokens]}

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> "OcrPage":
        return cls(page=d["page"], text=d.get("text", ""), mean_confidence=d.get("mean_confidence", 0.0), reader=d.get("reader", "document_ai"),
                   tokens=[OcrToken(text=t["text"], confidence=t["confidence"], box=tuple(t["box"]), line=t.get("line", 0)) for t in d.get("tokens", [])])


def _seg_text(full: str, anchor: dict[str, Any]) -> str:
    out = []
    for s in anchor.get("textSegments", []) or []:
        a, b = int(s.get("startIndex", 0) or 0), int(s.get("endIndex", 0) or 0)
        out.append(full[a:b])
    return "".join(out)


def _box(layout: dict[str, Any], w: int, h: int, angle: float) -> tuple[int, int, int, int]:
    verts = (layout.get("boundingPoly") or {}).get("normalizedVertices") or []
    if not verts:
        return (0, 0, 0, 0)
    xs = [float(v.get("x", 0)) * w for v in verts]
    ys = [float(v.get("y", 0)) * h for v in verts]
    x0, y0, x1, y1 = unrotate_box((min(xs), min(ys), max(xs), max(ys)), angle, w, h)

    def c(v: float, dim: int) -> int:
        return int(min(max(round(v / dim * 1000), 0), 1000))
    return (c(y0, h), c(x0, w), c(y1, h), c(x1, w))


def parse_document(doc: dict[str, Any], page_no: int, w: int, h: int, angle: float = 0.0) -> OcrPage:
    full = doc.get("text", "") or ""
    pages = doc.get("pages") or []
    if not pages:
        return OcrPage(page=page_no, text=full)
    p = pages[0]
    line_of: list[tuple[int, int, int]] = []
    for li, ln in enumerate(p.get("lines", []) or []):
        for s in ((ln.get("layout") or {}).get("textAnchor") or {}).get("textSegments", []) or []:
            line_of.append((int(s.get("startIndex", 0) or 0), int(s.get("endIndex", 0) or 0), li))
    toks: list[OcrToken] = []
    for t in p.get("tokens", []) or []:
        lay = t.get("layout") or {}
        anchor = lay.get("textAnchor") or {}
        txt = _seg_text(full, anchor).strip()
        if not txt:
            continue
        start = int(((anchor.get("textSegments") or [{}])[0]).get("startIndex", 0) or 0)
        line = next((li for a, b, li in line_of if a <= start < b), 0)
        toks.append(OcrToken(text=txt, confidence=float(lay.get("confidence", 0.0) or 0.0), box=_box(lay, w, h, angle), line=line))
    mean = sum(t.confidence for t in toks) / len(toks) if toks else 0.0
    return OcrPage(page=page_no, text=full, tokens=toks, mean_confidence=round(mean, 4))


def read_page(repo: Any, settings: Settings, image_jpeg: bytes, page_no: int, angle: float = 0.0, doc_sha: str = "misc") -> Optional[OcrPage]:
    if settings.docai_provider != "gcp" or not (settings.gcp_project and settings.docai_processor_id):
        return None
    key = f"ocr/{doc_sha}/{hashlib.sha256(image_jpeg).hexdigest()[:24]}_{settings.docai_processor_id}_a{angle:.1f}.json"
    hit = repo.get_blob(key)
    if hit:
        d = json.loads(hit)
        d["page"] = page_no
        return OcrPage.from_json(d)
    with Image.open(io.BytesIO(image_jpeg)) as im:
        w, h = im.size
    loc = settings.docai_location
    host = "documentai.googleapis.com" if loc == "us" else f"{loc}-documentai.googleapis.com"
    url = f"https://{host}/v1/projects/{settings.gcp_project}/locations/{loc}/processors/{settings.docai_processor_id}:process"
    body = {"rawDocument": {"content": base64.b64encode(image_jpeg).decode(), "mimeType": "image/jpeg"}, "skipHumanReview": True}
    data = post(url, body, timeout=120)
    page = parse_document(data.get("document") or {}, page_no, w, h, angle)
    repo.put_blob(key, json.dumps(page.to_json(), ensure_ascii=False).encode(), "application/json")
    return page
