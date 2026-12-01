"""Sensitive Data Protection at upload: find personal data on every page and black it out before any model sees it.

Per page:
  * born-digital PDF pages: the text layer gives exact word positions, so the country detectors in pii.py run locally;
  * image pages (photos, screenshots, scanned PDFs): Cloud DLP image inspection returns a bounding box per finding
    (provider=gcp). Without DLP (provider=local) image pages are reported as "not scanned" rather than silently passed.

Redaction keeps amounts and dates readable. Each bank account becomes a stable token (ACCT-xxxxxx) printed inside its
black box, so the extractor reads the token instead of the number and self-transfer detection still works.

Results are content-addressed (privacy/<sha256>/<policy>.json): every copy of the same file reuses one scan.
"""
from __future__ import annotations

import base64
import io
import json
import logging
import os
import re
import secrets
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from PIL import Image, ImageDraw, ImageFont

from ..compliance.rulepack import RulePack
from ..config import Settings
from ..schemas import BBox, DocumentMeta, DocumentPrivacy, PiiBox
from . import pii
from .gcp_rest import GcpError, get, post

log = logging.getLogger("ledgerlens.privacy")

PDF_MIME = "application/pdf"


# ---------------------------------------------------------------------------
# secrets
# ---------------------------------------------------------------------------
@lru_cache
def token_secret(settings_secret: Optional[str], local_dir: str) -> str:
    """Production: Secret Manager (LEDGERLENS_TOKEN_SECRET). Local: a random secret persisted next to the data."""
    if settings_secret:
        return settings_secret
    p = Path(local_dir) / ".token_secret"
    try:
        if p.exists():
            return p.read_text().strip()
        p.parent.mkdir(parents=True, exist_ok=True)
        s = secrets.token_hex(32)
        p.write_text(s)
        os.chmod(p, 0o600)
        return s
    except OSError:
        return "ledgerlens-ephemeral-" + secrets.token_hex(16)


def secret_for(settings: Settings) -> str:
    return token_secret(settings.token_secret, str(settings.local_data_dir))


def policy_version(pack: RulePack, settings: Settings) -> str:
    ids = ",".join(sorted(pack.privacy.identifiers_redact))
    return f"{pii.DETECTOR_VERSION}-{settings.privacy_provider}-{pack.market}-{_short(ids)}"


def _short(s: str) -> str:
    import hashlib
    return hashlib.sha256(s.encode()).hexdigest()[:6]


# ---------------------------------------------------------------------------
# geometry helpers
# ---------------------------------------------------------------------------
def _norm_box(x0: float, y0: float, x1: float, y1: float, w: float, h: float, pad: float = 4.0) -> BBox:
    def c(v: float) -> int:
        return int(min(max(round(v), 0), 1000))
    return BBox(ymin=c(y0 / h * 1000 - pad), xmin=c(x0 / w * 1000 - pad), ymax=c(y1 / h * 1000 + pad), xmax=c(x1 / w * 1000 + pad))


def _label(box_category: str, token: Optional[str]) -> str:
    return token or pii.LABELS.get(box_category, "[REDACTED]")


# ---------------------------------------------------------------------------
# text layer (exact, free)
# ---------------------------------------------------------------------------
def scan_text_layer(pdf_bytes: bytes, detectors: list[pii.Detector], secret: str) -> dict[int, list[PiiBox]]:
    import pymupdf

    out: dict[int, list[PiiBox]] = {}
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
        for pno, page in enumerate(doc, 1):
            words = page.get_text("words")  # x0, y0, x1, y1, text, block, line, word
            if len(words) < 5:
                continue
            text_parts: list[str] = []
            spans: list[tuple[int, int, int]] = []  # (start, end, word index)
            pos = 0
            last_line = None
            for i, w in enumerate(words):
                key = (w[5], w[6])
                sep = "\n" if last_line is not None and key != last_line else (" " if text_parts else "")
                text_parts.append(sep)
                pos += len(sep)
                text_parts.append(w[4])
                spans.append((pos, pos + len(w[4]), i))
                pos += len(w[4])
                last_line = key
            text = "".join(text_parts)
            W, H = page.rect.width, page.rect.height
            for m in pii.find(text, detectors):
                idx = [i for s, e, i in spans if s < m.end and e > m.start]
                if not idx:
                    continue
                x0 = min(words[i][0] for i in idx)
                y0 = min(words[i][1] for i in idx)
                x1 = max(words[i][2] for i in idx)
                y1 = max(words[i][3] for i in idx)
                token = pii.stable_token(secret, m.info_type, m.text) if m.category == "account" else None
                out.setdefault(pno, []).append(PiiBox(page=pno, info_type=m.info_type, bbox=_norm_box(x0, y0, x1, y1, W, H, pad=3), token=token,
                                                      source="textlayer"))
    return out


def has_text_layer(pdf_bytes: bytes) -> list[bool]:
    import pymupdf

    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
        return [len(p.get_text("words")) >= 20 for p in doc]


# ---------------------------------------------------------------------------
# Cloud DLP image inspection
# ---------------------------------------------------------------------------
_LOOKAROUND = re.compile(r"\(\?<?[!=](?:[^()\\]|\\.|\((?:[^()\\]|\\.)*\))*\)")


def _re2(pattern: str, flags: int) -> str:
    p = _LOOKAROUND.sub("", pattern)
    return ("(?i)" if flags & re.IGNORECASE else "") + p


@lru_cache(maxsize=4)
def _dlp_builtin_names(location: str) -> frozenset[str]:
    try:
        data = get(f"https://dlp.googleapis.com/v2/infoTypes?locationId={location}")
        return frozenset(t["name"] for t in data.get("infoTypes", []))
    except Exception as e:  # pragma: no cover - network
        log.warning("could not list DLP infoTypes: %s", e)
        return frozenset({"PHONE_NUMBER", "EMAIL_ADDRESS", "CREDIT_CARD_NUMBER"})


def dlp_inspect_config(identifiers: list[str], location: str) -> dict[str, Any]:
    builtins = _dlp_builtin_names(location)
    info_types, custom = [], []
    for name in identifiers:
        if name in builtins:
            info_types.append({"name": name})
            continue
        for d in pii.detectors_for([name]):
            if d.info_type in builtins:
                info_types.append({"name": d.info_type})
                continue
            ct: dict[str, Any] = {"infoType": {"name": d.info_type},
                                  "regex": {"pattern": _re2(d.dlp_regex or d.pattern.pattern, d.pattern.flags)}}
            if d.hotwords is not None:
                ct["likelihood"] = "UNLIKELY"  # only a hotword nearby makes it a finding
                ct["detectionRules"] = [{"hotwordRule": {"hotwordRegex": {"pattern": _re2(d.hotwords.pattern, d.hotwords.flags)},
                                                         "proximity": {"windowBefore": d.window},
                                                         "likelihoodAdjustment": {"fixedLikelihood": "VERY_LIKELY"}}}]
            else:
                ct["likelihood"] = "LIKELY"
            custom.append(ct)
    seen: set[str] = set()
    info_types = [t for t in info_types if not (t["name"] in seen or seen.add(t["name"]))]  # type: ignore[func-returns-value]
    return {"infoTypes": info_types, "customInfoTypes": custom, "minLikelihood": "LIKELY", "includeQuote": True,
            "limits": {"maxFindingsPerRequest": 300}}


def dlp_scan_image(jpeg: bytes, page: int, project: str, location: str, identifiers: list[str], secret: str) -> list[PiiBox]:
    with Image.open(io.BytesIO(jpeg)) as im:
        W, H = im.size
    body = {"item": {"byteItem": {"type": "IMAGE_JPEG", "data": base64.b64encode(jpeg).decode()}},
            "inspectConfig": dlp_inspect_config(identifiers, location)}
    data = post(f"https://dlp.googleapis.com/v2/projects/{project}/locations/{location}/content:inspect", body, timeout=90)
    out: list[PiiBox] = []
    for f in (data.get("result") or {}).get("findings", []) or []:
        name = (f.get("infoType") or {}).get("name", "UNKNOWN")
        quote = f.get("quote") or ""
        if quote and pii.looks_like_amount_or_date(quote) and pii.category_of(name) != "email":
            continue  # never black out an amount or a date
        det = pii.DETECTORS.get(name)
        if det is not None and det.validator and quote and not det.validator(quote):
            continue
        token = pii.stable_token(secret, name, quote) if pii.category_of(name) == "account" and quote else None
        for cl in (f.get("location") or {}).get("contentLocations", []) or []:
            for b in (cl.get("imageLocation") or {}).get("boundingBoxes", []) or []:
                x0, y0 = float(b.get("left", 0)), float(b.get("top", 0))
                x1, y1 = x0 + float(b.get("width", 0)), y0 + float(b.get("height", 0))
                out.append(PiiBox(page=page, info_type=name, bbox=_norm_box(x0, y0, x1, y1, W, H), token=token, source="dlp",
                                  likelihood=f.get("likelihood")))
    return out


# ---------------------------------------------------------------------------
# drawing
# ---------------------------------------------------------------------------
def redact_image(img_bytes: bytes, boxes: list[PiiBox], out_format: str = "JPEG") -> bytes:
    if not boxes:
        return img_bytes
    with Image.open(io.BytesIO(img_bytes)) as im:
        im = im.convert("RGB")
        W, H = im.size
        draw = ImageDraw.Draw(im)
        for b in boxes:
            x0, y0 = b.bbox.xmin / 1000 * W, b.bbox.ymin / 1000 * H
            x1, y1 = b.bbox.xmax / 1000 * W, b.bbox.ymax / 1000 * H
            if x1 - x0 < 2 or y1 - y0 < 2:
                continue
            draw.rectangle([x0, y0, x1, y1], fill=(0, 0, 0))
            label = _label(pii.category_of(b.info_type), b.token)
            size = max(8, int((y1 - y0) * 0.7))
            try:
                font = ImageFont.load_default(size=size)
            except TypeError:  # Pillow < 10.1
                font = ImageFont.load_default()
            tw = draw.textlength(label, font=font)
            if tw > (x1 - x0) and size > 8:
                size = max(8, int(size * (x1 - x0) / tw))
                try:
                    font = ImageFont.load_default(size=size)
                except TypeError:
                    font = ImageFont.load_default()
            draw.text((x0 + 2, y0 + max(0, ((y1 - y0) - size) / 2)), label, fill=(255, 255, 255), font=font)
        buf = io.BytesIO()
        if out_format == "PNG":
            im.save(buf, format="PNG", optimize=True)
        else:
            im.save(buf, format="JPEG", quality=88)
        return buf.getvalue()


def boxes_for_page(privacy: Optional[DocumentPrivacy], page: int) -> list[PiiBox]:
    return [b for b in (privacy.boxes if privacy else []) if b.page == page]


# ---------------------------------------------------------------------------
# orchestration
# ---------------------------------------------------------------------------
def _store_key(sha: str, policy: str) -> str:
    return f"privacy/{sha}/{policy}.json"


def scan_document(repo: Any, settings: Settings, doc: DocumentMeta, pack: RulePack, page_jpegs: Optional[list[bytes]] = None) -> DocumentPrivacy:
    """Scan once per (file, policy); later copies read the stored result."""
    policy = policy_version(pack, settings)
    key = _store_key(doc.sha256, policy)
    cached = repo.get_blob(key)
    if cached:
        return DocumentPrivacy.model_validate(json.loads(cached))
    secret = secret_for(settings)
    identifiers = list(pack.privacy.identifiers_redact)
    detectors = pii.detectors_for(identifiers)
    data = repo.get_blob(doc.storage_path)
    if data is None:
        return DocumentPrivacy(policy_version=policy, provider=settings.privacy_provider, error="document bytes missing")
    boxes: list[PiiBox] = []
    errors: list[str] = []
    text_pages: list[bool] = []
    if doc.mime_type == PDF_MIME:
        try:
            text_pages = has_text_layer(data)
            for pno, bxs in scan_text_layer(data, detectors, secret).items():
                boxes += bxs
        except Exception as e:  # pragma: no cover
            errors.append(f"text layer scan failed: {e}")
    image_pages = [p for p in range(1, max(1, doc.pages) + 1) if not (text_pages and p <= len(text_pages) and text_pages[p - 1])]
    if image_pages:
        if settings.privacy_provider == "gcp" and settings.gcp_project:
            if page_jpegs is None:
                from ..tools.documents import pages_for_llm
                page_jpegs = [lp.data for lp in pages_for_llm(data, doc.mime_type, max_width=settings.llm_page_max_width)]
            for p in image_pages:
                try:
                    boxes += dlp_scan_image(page_jpegs[p - 1], p, settings.gcp_project, settings.dlp_location, identifiers, secret)
                except (GcpError, Exception) as e:
                    errors.append(f"DLP page {p}: {e}")
                    log.warning("DLP scan failed for %s page %s: %s", doc.doc_id, p, e)
        else:
            errors.append(f"image pages {image_pages} not scanned: Cloud DLP is off (privacy_provider={settings.privacy_provider})")
    counts: dict[str, int] = {}
    for b in boxes:
        counts[b.info_type] = counts.get(b.info_type, 0) + 1
    res = DocumentPrivacy(policy_version=policy, provider=settings.privacy_provider, boxes=boxes, counts=counts,
                          kept_identifiers=list(pack.privacy.identifiers_keep), error="; ".join(errors) or None)
    if not any("DLP page" in e for e in errors):  # do not cache transient API failures
        repo.put_blob(key, res.model_dump_json().encode(), "application/json")
    return res
