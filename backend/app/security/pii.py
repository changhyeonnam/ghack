"""Country-aware personal-data detectors.

Used three ways:
  * as custom infoTypes sent to Cloud DLP (DLP does the OCR and the matching on images),
  * locally on the PDF text layer, where word positions are exact (no OCR needed),
  * on model output text (customer letter, memo) as the local Model Armor fallback.

Public business identifiers (Singapore UEN, Korean business registration number, Vietnamese enterprise/tax code,
Indonesian NIB) are deliberately *not* masked: they are published in government registries and the readiness check
needs them. Personal identifiers (NRIC, 주민등록번호, NIK, CCCD, TIN/SSS/PhilSys), bank accounts, cards, phone numbers
and e-mail addresses are masked. Amounts and dates are never masked.
"""
from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass
from typing import Callable, Iterable, Optional

DETECTOR_VERSION = "pii-v1"


@dataclass(frozen=True)
class Detector:
    info_type: str
    pattern: re.Pattern
    hotwords: Optional[re.Pattern] = None  # required within `window` chars before the match
    window: int = 40
    validator: Optional[Callable[[str], bool]] = None
    category: str = "id"  # id | account | phone | email | card | business_id
    dlp_regex: Optional[str] = None  # regex given to DLP (defaults to pattern.pattern)


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s)


def _nric_ok(s: str) -> bool:
    s = s.upper()
    if not re.fullmatch(r"[STFGM]\d{7}[A-Z]", s):
        return False
    w = [2, 7, 6, 5, 4, 3, 2]
    total = sum(int(d) * k for d, k in zip(s[1:8], w))
    if s[0] in "TG":
        total += 4
    if s[0] == "M":
        total += 3
    r = total % 11
    if s[0] in "ST":
        return s[8] == "JZIHGFEDCBA"[r]
    if s[0] in "FG":
        return s[8] == "XWUTRQPNMLK"[r]
    return s[8] == "KLJNPQRTUWX"[r]  # M series (2022+)


def _nik_ok(s: str) -> bool:
    d = _digits(s)
    if len(d) != 16:
        return False
    prov, day, month = int(d[0:2]), int(d[6:8]), int(d[8:10])
    return 11 <= prov <= 94 and (1 <= day <= 31 or 41 <= day <= 71) and 1 <= month <= 12


def _luhn(s: str) -> bool:
    d = _digits(s)
    if not 13 <= len(d) <= 19:
        return False
    total, alt = 0, False
    for ch in reversed(d):
        n = int(ch)
        if alt:
            n *= 2
            if n > 9:
                n -= 9
        total += n
        alt = not alt
    return total % 10 == 0


def _not_amount(s: str) -> bool:
    return not looks_like_amount_or_date(s)


_I = re.IGNORECASE
ACCOUNT_HOTWORDS = re.compile(
    r"(account|acct|a/c|ac no|rekening|no\.?\s*rek|norek|số\s*tài\s*khoản|stk|tài\s*khoản|tk\s*số|계좌|account\s*no|savings|current\s*a)", _I)

PHONE_LOCAL = (r"(?<![\d.,])(?:"
               r"0[35789]\d(?:[\s.-]?\d){7}"          # VN mobile
               r"|08\d(?:[\s.-]?\d){7,10}"            # ID mobile
               r"|09\d{2}(?:[\s.-]?\d){7}"            # PH mobile
               r"|[689]\d{3}[\s.-]?\d{4}"             # SG
               r"|01[016789][\s.-]?\d{3,4}[\s.-]?\d{4}"  # KR mobile
               r")(?![\d.,])")
PHONE_HOTWORDS = re.compile(r"(tel|phone|mobile|hp|sđt|đt|điện\s*thoại|liên\s*hệ|telp|hubungi|kontak|contact|call|wa|whatsapp|zalo|viber|"
                            r"gcash|maya|momo|전화|휴대폰|연락처|핸드폰)", _I)

DETECTORS: dict[str, Detector] = {d.info_type: d for d in [
    # ---- Korea ----
    Detector("KOREA_RRN", re.compile(r"(?<!\d)\d{6}\s?[-–]\s?[1-8][\d*]{6}(?!\d)"), category="id"),
    Detector("KR_BRN", re.compile(r"(?<!\d)\d{3}-\d{2}-\d{5}(?!\d)"), category="business_id"),
    # ---- Singapore ----
    Detector("SINGAPORE_NATIONAL_REGISTRATION_ID_NUMBER", re.compile(r"(?<![A-Z0-9])[STFGM]\d{7}[A-Z](?![A-Z0-9])", _I), validator=_nric_ok),
    Detector("UEN", re.compile(r"(?<![A-Z0-9])(?:\d{8}[A-Z]|\d{9}[A-Z]|[TSR]\d{2}[A-Z]{2}\d{4}[A-Z])(?![A-Z0-9])"), category="business_id"),
    # ---- Indonesia ----
    Detector("INDONESIA_NIK_NUMBER", re.compile(r"(?<!\d)\d{16}(?!\d)"), validator=_nik_ok),
    Detector("ID_NPWP", re.compile(r"(?<!\d)\d{2}\.\d{3}\.\d{3}\.\d[-.]\d{3}\.\d{3}(?!\d)")),
    Detector("ID_NIB", re.compile(r"(?<!\d)\d{13}(?!\d)"), hotwords=re.compile(r"\bNIB\b|nomor induk berusaha", _I), category="business_id"),
    # ---- Vietnam ----
    Detector("VN_CITIZEN_ID", re.compile(r"(?<!\d)(?:0\d{11}|\d{9})(?!\d)"), hotwords=re.compile(r"CCCD|CMND|CMT|căn\s*cước|chứng\s*minh|định\s*danh", _I),
             window=50),
    Detector("VN_TAX_CODE", re.compile(r"(?<!\d)\d{10}(?:-\d{3})?(?!\d)"), hotwords=re.compile(r"\bMST\b|mã\s*số\s*thuế|mã\s*số\s*doanh\s*nghiệp|tax\s*code", _I),
             category="business_id"),
    # ---- Philippines ----
    Detector("PH_PHILSYS", re.compile(r"(?<!\d)\d{4}-\d{4}-\d{4}-\d{4}(?!\d)")),
    Detector("PH_TIN", re.compile(r"(?<!\d)\d{3}-\d{3}-\d{3}(?:-\d{3,5})?(?!\d)"), hotwords=re.compile(r"\bTIN\b|tax\s*identification", _I), window=30),
    Detector("PH_SSS", re.compile(r"(?<!\d)\d{2}-\d{7}-\d(?!\d)")),
    # ---- generic ----
    # Includes numbers the bank already partly masked ("1120 **** **** 7781"): the visible digits still identify the account.
    Detector("BANK_ACCOUNT", re.compile(r"(?<![\d.,])\d[\d *xX-]{6,24}[\d*xX](?![\d.,])"), hotwords=ACCOUNT_HOTWORDS, window=30,
             validator=lambda s: _not_amount(s) and len(_digits(s)) >= 4, category="account", dlp_regex=r"\d[\d *xX-]{6,24}[\d*xX]"),
    Detector("BANK_ACCOUNT_IN_DESCRIPTION", re.compile(r"(?<![\d.,₫$])(?:\d{9,16})(?![\d.,])"),
             hotwords=re.compile(r"\b(TRF|TRANSFER|CHUYEN|CK|TO|FROM|DEN|TU|IBFT|BI-FAST|INSTAPAY|PESONET|FAST|GIRO|이체|입금|출금)\b", _I), window=25,
             validator=_not_amount, category="account", dlp_regex=r"\d{9,16}"),
    Detector("CREDIT_CARD_NUMBER", re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)"), validator=_luhn, category="card"),
    Detector("PHONE_NUMBER", re.compile(PHONE_LOCAL), hotwords=PHONE_HOTWORDS, window=25, validator=_not_amount, category="phone"),
    Detector("PHONE_NUMBER_INTL", re.compile(r"\+(?:84|62|63|65|82)[\s.-]?\d(?:[\s.-]?\d){6,10}(?!\d)"), category="phone"),
    Detector("EMAIL_ADDRESS", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), category="email"),
]}

# Built-in DLP infoTypes we rely on when the market asks for them (validated against DLP's own list at runtime).
DLP_BUILTINS = {"KOREA_RRN", "KOREA_PASSPORT", "SINGAPORE_NATIONAL_REGISTRATION_ID_NUMBER", "SINGAPORE_PASSPORT", "INDONESIA_NIK_NUMBER",
                "PHONE_NUMBER", "EMAIL_ADDRESS", "CREDIT_CARD_NUMBER", "IBAN_CODE"}

# Market identifier names map to detectors (BANK_ACCOUNT covers both account detectors).
EXPANSIONS = {"BANK_ACCOUNT": ["BANK_ACCOUNT", "BANK_ACCOUNT_IN_DESCRIPTION"], "PHONE_NUMBER": ["PHONE_NUMBER", "PHONE_NUMBER_INTL"]}

AMOUNT_RE = re.compile(r"^[\s₫đ$₱₩RpSGDVNDPHPIDRKRW원.-]*\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?[\s₫đ$₱₩원a-zA-Z]*$|^\d+[.,]\d{2}$")
DATE_RE = re.compile(r"^\s*(?:\d{1,4}[/.\-]\d{1,2}[/.\-]\d{1,4}|\d{4}\s?년.*)\s*$")


def looks_like_amount_or_date(s: str) -> bool:
    t = s.strip()
    return bool(AMOUNT_RE.match(t) or DATE_RE.match(t))


def detectors_for(identifiers: Iterable[str]) -> list[Detector]:
    out: list[Detector] = []
    for name in identifiers:
        for n in EXPANSIONS.get(name, [name]):
            d = DETECTORS.get(n)
            if d and d.category != "business_id":
                out.append(d)
    return out


@dataclass
class Match:
    info_type: str
    start: int
    end: int
    text: str
    category: str


def find(text: str, detectors: Iterable[Detector]) -> list[Match]:
    out: list[Match] = []
    for d in detectors:
        for m in d.pattern.finditer(text):
            s = m.group(0)
            if d.hotwords is not None and not d.hotwords.search(text[max(0, m.start() - d.window): m.start()]):
                continue
            if d.validator and not d.validator(s):
                continue
            if d.category != "email" and looks_like_amount_or_date(s):
                continue
            out.append(Match(d.info_type, m.start(), m.end(), s, d.category))
    # drop overlaps: keep the longest
    out.sort(key=lambda m: (m.start, -(m.end - m.start)))
    kept: list[Match] = []
    for m in out:
        if kept and m.start < kept[-1].end:
            continue
        kept.append(m)
    return kept


def category_of(info_type: str) -> str:
    d = DETECTORS.get(info_type)
    if d:
        return d.category
    if "PHONE" in info_type:
        return "phone"
    if "EMAIL" in info_type:
        return "email"
    if "CARD" in info_type:
        return "card"
    if "ACCOUNT" in info_type or "IBAN" in info_type:
        return "account"
    return "id"


def stable_token(secret: str, info_type: str, value: str) -> str:
    """Same account number -> same token across documents and cases, so self-transfer detection still works."""
    norm = _digits(value) or value.strip().lower()
    h = hmac.new(secret.encode(), f"{category_of(info_type)}:{norm}".encode(), hashlib.sha256).hexdigest()[:6].upper()
    return f"ACCT-{h}"


LABELS = {"id": "[ID]", "phone": "[PHONE]", "email": "[EMAIL]", "card": "[CARD]"}


def mask_text(text: str, detectors: Iterable[Detector], secret: str) -> tuple[str, list[Match]]:
    """Replace matches in text: accounts by their stable token, everything else by a label."""
    ms = find(text, detectors)
    out, last = [], 0
    for m in ms:
        out.append(text[last:m.start])
        out.append(stable_token(secret, m.info_type, m.text) if m.category == "account" else LABELS.get(m.category, "[REDACTED]"))
        last = m.end
    out.append(text[last:])
    return "".join(out), ms
