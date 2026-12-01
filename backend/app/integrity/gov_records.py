"""Government records the applicant consents to share: what the business declared to the tax authority.

Production connects per market with the applicant's consent (e.g. Vietnam's tax authority e-invoice / declaration
lookup, Indonesia's DJP tax return and OSS registration, the Philippines' BIR quarterly percentage tax return,
Singapore IRAS GST F5, Korea Hometax VAT returns). Those integrations need agency approval, so this build ships a
*demo connector* that returns synthetic records for the demo cases and labels itself as such.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field

AUTHORITY = {
    "VN": ("General Department of Taxation (Tổng cục Thuế)", "Household-business tax declaration / e-invoice totals"),
    "ID": ("Direktorat Jenderal Pajak (DJP)", "Annual tax return (SPT) with UMKM final-tax turnover"),
    "PH": ("Bureau of Internal Revenue (BIR)", "Quarterly percentage tax return (BIR Form 2551Q)"),
    "SG": ("Inland Revenue Authority of Singapore (IRAS)", "GST return (GST F5)"),
    "KR": ("국세청 홈택스", "부가가치세 신고 (매출 과세표준)"),
}


class DeclaredPeriod(BaseModel):
    period_start: str
    period_end: str
    declared_revenue: float
    filed_on: Optional[str] = None
    reference: Optional[str] = Field(default=None, description="Filing or receipt number as returned by the authority.")


class GovRecord(BaseModel):
    market: str
    authority: str
    record_type: str
    connector: Literal["demo", "live"] = "demo"
    connector_note: str = ""
    business_name: Optional[str] = None
    registration_id: Optional[str] = None
    registered_since: Optional[str] = None
    currency: str
    periods: list[DeclaredPeriod] = Field(default_factory=list)
    declared_staff: Optional[int] = None


def demo_record(synth_dir: Path, synthetic_case_id: Optional[str], market: str) -> Optional[GovRecord]:
    """Synthetic record for a demo case, from data/synth/gov_records/<case>.json."""
    if not synthetic_case_id:
        return None
    p = Path(synth_dir) / "gov_records" / f"{synthetic_case_id}.json"
    if not p.exists():
        return None
    data = json.loads(p.read_text("utf-8"))
    auth, kind = AUTHORITY.get(market, ("Tax authority", "Tax declaration"))
    data.setdefault("authority", auth)
    data.setdefault("record_type", kind)
    data.setdefault("connector_note", "Demo connector: synthetic record for a demo case. Production queries the authority with the applicant's consent.")
    return GovRecord.model_validate(data)
