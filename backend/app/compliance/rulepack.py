"""Market rule packs: what regulators, lenders and the business each require, per market.

A pack is a versioned JSON document. The bundled files in ./rulepacks are version 1 of each market; the active
version lives in the repository (Firestore in production) under ``rulepack:<MARKET>`` so a compliance officer can
publish a new version without a deploy. Each lender tenant may overlay its own credit policy
(``rulepack:<MARKET>:<lender>``): parameter overrides for existing requirements and extra requirements of its own.
The same resolved pack drives the owner's readiness checklist and the underwriter's view, so the applicant sees the
standard the underwriter applies.
"""
from __future__ import annotations

import copy
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from ..schemas import utcnow_iso

PACK_DIR = Path(__file__).resolve().parent / "rulepacks"

Party = Literal["government", "regulator", "lender", "business"]
CheckType = Literal["document", "document_count", "statement_months", "operating_history", "attestation", "consent", "reconciliation"]
Severity = Literal["blocking", "required", "advisory"]


class Requirement(BaseModel):
    id: str
    party: Party
    title: str
    detail: str = ""
    check: CheckType
    params: dict[str, Any] = Field(default_factory=dict)
    severity: Severity = "required"
    applies_to: list[str] = Field(default_factory=list, description="Programme tags (e.g. efs, kur); empty = always.")
    owner_hint: Optional[str] = None
    added_by: Optional[str] = Field(default=None, description="Lender id when the requirement comes from a lender overlay.")


class Locale(BaseModel):
    thousands: str = ","
    decimal: str = "."
    date_order: Literal["DMY", "MDY", "YMD"] = "DMY"
    minor_units: int = 2
    currency_symbols: list[str] = Field(default_factory=list)


class Retention(BaseModel):
    declined_days: int = 90
    withdrawn_days: int = 30
    approved_days: int = 1825
    basis: str = ""


class Privacy(BaseModel):
    law: str
    regulator: str
    sector_rules: list[str] = Field(default_factory=list)
    consent_text: str
    consent_purposes: list[str] = Field(default_factory=lambda: ["assessment"])
    breach_notification: str = ""
    cross_border: str = ""
    sensitive_note: Optional[str] = None
    identifiers_redact: list[str] = Field(default_factory=list)
    identifiers_keep: list[str] = Field(default_factory=list)
    identifier_note: str = ""
    retention: Retention = Field(default_factory=Retention)
    letter_notice: dict[str, str] = Field(default_factory=dict)


class CreditPolicy(BaseModel):
    """Indicative cash-flow lending policy for a market. Defaults are illustrative and lender-overridable; they size an
    unsecured working-capital loan the way cash-flow lenders commonly do (debt-service coverage, a revenue cap and a
    product cap), they are not a regulator's rule."""

    product: str = "Unsecured working-capital loan"
    annual_rate: float = Field(0.12, description="Indicative annual interest rate used to size instalments.")
    tenor_months: int = 12
    min_dscr: float = Field(1.25, description="Free cash must cover the new instalment this many times.")
    max_revenue_share: float = Field(0.25, description="Loan cannot exceed this share of annualised business inflow.")
    product_cap: float = Field(description="Largest amount of this product, in the market currency.")
    min_amount: float = 0
    round_to: float = 1
    grade_bands: dict[str, float] = Field(default_factory=lambda: {"A": 80, "B": 65, "C": 50})
    grade_limit_factor: dict[str, float] = Field(default_factory=lambda: {"A": 1.0, "B": 0.8, "C": 0.5, "D": 0.0})
    reference: str = ""


class RulePack(BaseModel):
    market: str
    name: str
    version: str
    effective_from: str
    currency: str
    languages: list[str]
    locale: Locale
    sources: list[dict[str, str]] = Field(default_factory=list)
    requirements: list[Requirement]
    reconciliation: dict[str, Any] = Field(default_factory=dict)
    evidence_kinds: dict[str, list[str]] = Field(default_factory=dict)
    privacy: Privacy
    # How money moves in this market, as printed on statements: marketplaces, card / QR / e-wallet settlement, cash
    # deposits, transfer rails, lenders and non-person payees. Extends the cash-flow classifier (tools/cashflow.py).
    statement_patterns: dict[str, list[str]] = Field(default_factory=dict)
    seasonal_peaks: list[dict[str, str]] = Field(default_factory=list, description="Festive / sales seasons {name, start, end}.")
    credit_policy: Optional[CreditPolicy] = None
    lender: Optional[str] = Field(default=None, description="Set when a lender overlay has been applied.")
    lender_policy_version: Optional[int] = None
    published_at: Optional[str] = None
    published_by: Optional[str] = None

    def requirement(self, rid: str) -> Optional[Requirement]:
        return next((r for r in self.requirements if r.id == rid), None)


class LenderPolicy(BaseModel):
    """A lender's overlay on a market pack. Only parameters and severities can be tightened or changed; the
    government/regulator requirements cannot be removed by a lender."""

    lender: str
    market: str
    version: int = 1
    overrides: dict[str, dict[str, Any]] = Field(default_factory=dict, description="requirement id -> {params?, severity?}")
    extra: list[Requirement] = Field(default_factory=list)
    credit: dict[str, Any] = Field(default_factory=dict, description="CreditPolicy fields this lender sets for itself.")
    updated_at: str = Field(default_factory=utcnow_iso)
    updated_by: Optional[str] = None


MARKET_ALIASES = {"SINGAPORE": "SG", "VIETNAM": "VN", "VIET NAM": "VN", "INDONESIA": "ID", "PHILIPPINES": "PH", "KOREA": "KR",
                  "SOUTH KOREA": "KR", "REPUBLIC OF KOREA": "KR"}


def normalize_market(country: Optional[str], default: str = "SG") -> str:
    c = (country or "").strip().upper()
    c = MARKET_ALIASES.get(c, c)
    return c if c in available_markets() else default


@lru_cache
def available_markets() -> tuple[str, ...]:
    return tuple(sorted(p.stem for p in PACK_DIR.glob("*.json")))


@lru_cache
def bundled_pack(market: str) -> RulePack:
    return RulePack.model_validate(json.loads((PACK_DIR / f"{market}.json").read_text("utf-8")))


def _key(market: str, lender: Optional[str] = None) -> str:
    return f"rulepack_{market}" + (f"_{lender}" if lender else "")


def active_pack(repo: Any, market: str) -> RulePack:
    """The published version in the repository if any, else the bundled file."""
    stored = repo.get_global(_key(market)) if repo is not None else None
    if stored and stored.get("current"):
        return RulePack.model_validate(stored["current"])
    return bundled_pack(market)


def publish_pack(repo: Any, pack: RulePack, by: str) -> RulePack:
    """Store a new market version; previous versions are kept for audit (a decision records the version it used)."""
    stored = repo.get_global(_key(pack.market)) or {}
    history = list(stored.get("history") or [])
    if stored.get("current"):
        history.append(stored["current"])
    pack = pack.model_copy(update={"published_at": utcnow_iso(), "published_by": by, "lender": None, "lender_policy_version": None})
    repo.save_global(_key(pack.market), {"current": pack.model_dump(mode="json"), "history": history[-20:]})
    return pack


def lender_policy(repo: Any, market: str, lender: Optional[str]) -> Optional[LenderPolicy]:
    if not lender or repo is None:
        return None
    data = repo.get_global(_key(market, lender))
    return LenderPolicy.model_validate(data) if data else None


def save_lender_policy(repo: Any, policy: LenderPolicy, by: str) -> LenderPolicy:
    prev = lender_policy(repo, policy.market, policy.lender)
    policy = policy.model_copy(update={"version": (prev.version + 1) if prev else 1, "updated_at": utcnow_iso(), "updated_by": by})
    for r in policy.extra:
        if not r.id.startswith(f"{policy.market}-{policy.lender.upper()}-"):
            r.id = f"{policy.market}-{policy.lender.upper()}-{re.sub(r'[^A-Z0-9]', '', r.id.upper())[-6:] or 'X'}"
        r.party = "lender"
        r.added_by = policy.lender
    repo.save_global(_key(policy.market, policy.lender), policy.model_dump(mode="json"))
    return policy


_OVERRIDABLE = {"params", "severity", "owner_hint", "detail"}


def resolve_pack(repo: Any, market: str, lender: Optional[str] = None) -> RulePack:
    pack = copy.deepcopy(active_pack(repo, market))
    pol = lender_policy(repo, market, lender)
    if not pol:
        return pack.model_copy(update={"lender": lender})
    for r in pack.requirements:
        ov = pol.overrides.get(r.id)
        if not ov:
            continue
        if r.party in ("government", "regulator") and "severity" in ov:
            ov = {k: v for k, v in ov.items() if k != "severity"}  # a lender cannot downgrade a legal requirement
        for k, v in ov.items():
            if k == "params" and isinstance(v, dict):
                r.params = {**r.params, **v}
            elif k in _OVERRIDABLE:
                setattr(r, k, v)
    pack.requirements += [r.model_copy(update={"party": "lender", "added_by": pol.lender}) for r in pol.extra]
    if pol.credit and pack.credit_policy:
        pack.credit_policy = CreditPolicy.model_validate({**pack.credit_policy.model_dump(), **pol.credit})
    return pack.model_copy(update={"lender": pol.lender, "lender_policy_version": pol.version})


# ---------------------------------------------------------------------------
# Locale-aware number parsing (1.250.000 in VN/ID, 1,250,000.00 in SG/PH, 1,250,000원 in KR)
# ---------------------------------------------------------------------------
_NUM_TOKEN = re.compile(r"[-−(]?\d[\d.,'\s]*\d|\d")


def parse_amount(text: str, locale: Locale) -> Optional[float]:
    """Parse one printed amount using the market's separators; tolerant of the other convention when unambiguous."""
    if not text:
        return None
    t = text.strip()
    for sym in sorted(locale.currency_symbols, key=len, reverse=True):
        t = t.replace(sym, "")
    neg = t.startswith(("-", "−", "(")) or t.endswith(")")
    m = _NUM_TOKEN.search(t.replace(" ", ""))
    if not m:
        return None
    s = m.group(0).lstrip("-−(").replace("'", "")
    th, dec = locale.thousands, locale.decimal
    if th in s and dec in s:
        s = s.replace(th, "").replace(dec, ".")
    elif dec in s:
        head, _, tail = s.rpartition(dec)
        # "1,250" in a dot-thousands market is still a decimal comma; "1.250.000" with dec="." is thousands.
        if s.count(dec) > 1 or (len(tail) == 3 and locale.minor_units == 0):
            s = s.replace(dec, "")
        else:
            s = head.replace(th, "") + "." + tail
    elif th in s:
        parts = s.split(th)
        if all(len(p) == 3 for p in parts[1:]):
            s = "".join(parts)
        elif len(parts) == 2 and len(parts[1]) in (1, 2):  # "12.50" printed with the other convention
            s = parts[0] + "." + parts[1]
        else:
            s = "".join(parts)
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


def amount_candidates(text: str, locale: Locale) -> list[float]:
    out: list[float] = []
    for m in _NUM_TOKEN.finditer(text or ""):
        v = parse_amount(m.group(0), locale)
        if v is not None:
            out.append(abs(v))
    return out
