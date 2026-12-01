"""Owner outlook: where the money comes from and goes, a revenue projection, and what similar businesses borrowed.

All deterministic. Peer figures come from a seeded *synthetic* cohort per market (sized with the same credit policy
the assessment uses) plus any anonymised, decided cases already on the platform. The response labels its source so
the UI can say so; in production the cohort is replaced by the lender's own anonymised book.
"""
from __future__ import annotations

import math
import random
import statistics
from datetime import date
from functools import lru_cache
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from ..schemas import Case, CashflowSummary, utcnow_iso
from .credit import _annuity_pv, _grade_for, _lerp, _round_down, monthly_debt_service
from .rulepack import CreditPolicy, RulePack

# Typical monthly business inflow of a micro/small retail or service business, in each market's currency.
# Only the centre of the synthetic cohort; similarity is measured around the applicant's own numbers.
COHORT_CENTRE = {"SG": 30_000, "VN": 80_000_000, "ID": 35_000_000, "PH": 150_000, "KR": 25_000_000}
COHORT_SIZE = 400
K_NEAREST = 30


class Slice(BaseModel):
    key: str
    label: str
    amount: float
    share: float


class ForecastPoint(BaseModel):
    month: str
    expected: float
    low: float
    high: float
    actual: Optional[float] = None
    season: Optional[str] = None


class PeerSummary(BaseModel):
    source: Literal["synthetic_cohort", "synthetic_cohort_and_platform"]
    source_note: str
    n_peers: int
    n_platform_cases: int = 0
    approved_share: float
    amount_p25: float
    amount_median: float
    amount_p75: float
    typical_grade: str
    grade_mix: dict[str, float]
    peer_inflow_median: float
    inflow_percentile: float = Field(description="Applicant's monthly business inflow percentile among the peers (0-100).")
    margin_percentile: float
    similarity: str


class Outlook(BaseModel):
    case_id: str
    market: str
    currency: str
    computed_at: str = Field(default_factory=utcnow_iso)
    available: bool
    inflow_mix: list[Slice] = Field(default_factory=list)
    outflow_mix: list[Slice] = Field(default_factory=list)
    forecast: list[ForecastPoint] = Field(default_factory=list)
    forecast_next_6m_total: float = 0
    forecast_basis: str = ""
    peers: Optional[PeerSummary] = None


# ---------------------------------------------------------------------------
# Composition
# ---------------------------------------------------------------------------
def inflow_mix(market_ctx: dict[str, Any], cf: CashflowSummary) -> list[Slice]:
    slices = [Slice(key=c["kind"], label=c["label"], amount=round(c["amount"], 2), share=0) for c in market_ctx.get("channels", [])]
    other = (market_ctx.get("other") or {}).get("amount", 0.0)
    # Own-account and returned transfers are not sales: carve them out of the channel they were counted in
    # (transfers first, then unrecognised credits) instead of adding them on top.
    self_rt = sum(f.amount for f in cf.flagged if f.reason in ("self_transfer", "round_trip"))
    left = self_rt
    for sl in slices:
        if sl.key == "transfer" and left > 0:
            take = min(sl.amount, left)
            sl.amount, left = round(sl.amount - take, 2), left - take
    take = min(other, left)
    other, left = other - take, left - take
    if self_rt - left > 0:
        slices.append(Slice(key="own_or_returned", label="Own-account and returned transfers (not sales)", amount=round(self_rt - left, 2), share=0))
    if other:
        slices.append(Slice(key="other", label="Other credits", amount=round(other, 2), share=0))
    return _shares([sl for sl in slices if sl.amount > 0])


def outflow_mix(cf: CashflowSummary) -> list[Slice]:
    total = sum(m.outflow for m in cf.monthly)
    months = max(1, cf.months_covered)
    debt = monthly_debt_service(cf) * months
    recurring_other = sum(r.amount * r.occurrences for r in cf.recurring_transfers if not r.likely_debt_service)
    slices = [Slice(key="loan_repayments", label="Existing loan repayments", amount=round(min(debt, total), 2), share=0),
              Slice(key="recurring_costs", label="Rent, utilities and other regular payments",
                    amount=round(min(recurring_other, max(0.0, total - debt)), 2), share=0)]
    used = sum(s.amount for s in slices)
    slices.append(Slice(key="operating", label="Suppliers and other spending", amount=round(max(0.0, total - used), 2), share=0))
    return _shares([s for s in slices if s.amount > 0])


def _shares(slices: list[Slice]) -> list[Slice]:
    tot = sum(s.amount for s in slices)
    for s in slices:
        s.share = round(s.amount / tot, 4) if tot else 0.0
    return sorted((s for s in slices if s.share >= 0.005), key=lambda s: -s.amount)


# ---------------------------------------------------------------------------
# Forecast: least-squares trend on monthly business inflow, an 80% band from the residuals
# ---------------------------------------------------------------------------
def _add_month(ym: str, k: int) -> str:
    y, m = int(ym[:4]), int(ym[5:7]) - 1 + k
    return f"{y + m // 12:04d}-{m % 12 + 1:02d}"


def forecast(cf: CashflowSummary, pack: RulePack, horizon: int = 6) -> tuple[list[ForecastPoint], str]:
    rows = [m for m in cf.monthly if m.n_credits + m.n_debits > 0]
    if len(rows) < 3:
        return [], "At least three months of statements are needed for a projection."
    ys = [m.business_inflow for m in rows]
    xs = list(range(len(ys)))
    xm, ym = statistics.mean(xs), statistics.mean(ys)
    slope = sum((x - xm) * (y - ym) for x, y in zip(xs, ys)) / (sum((x - xm) ** 2 for x in xs) or 1)
    icpt = ym - slope * xm
    resid = [y - (icpt + slope * x) for x, y in zip(xs, ys)]
    sd = statistics.pstdev(resid) if len(resid) > 1 else 0.0
    z = 1.28  # 80% band
    pts = [ForecastPoint(month=m.month, expected=round(icpt + slope * i, 2), low=round(icpt + slope * i, 2),
                         high=round(icpt + slope * i, 2), actual=m.business_inflow) for i, m in enumerate(rows)]
    last = rows[-1].month
    for k in range(1, horizon + 1):
        x = len(ys) - 1 + k
        exp = max(0.0, icpt + slope * x)
        widen = sd * z * math.sqrt(1 + k / len(ys))
        month = _add_month(last, k)
        pts.append(ForecastPoint(month=month, expected=round(exp, 2), low=round(max(0.0, exp - widen), 2), high=round(exp + widen, 2),
                                 season=_season(month, pack)))
    basis = (f"Linear trend of {len(ys)} months of business inflow ({slope / ym * 100 if ym else 0:+.1f}% per month), "
             "80% range from the month-to-month variation. A projection, not a promise; festive seasons are marked, not modelled.")
    return pts, basis


def _season(month: str, pack: RulePack) -> Optional[str]:
    for p in pack.seasonal_peaks:
        s, e = p.get("start", ""), p.get("end", "")
        # seasonal windows are stored with a year; compare month-of-year so they apply to any year
        if s[5:7] and e[5:7] and s[5:7] <= month[5:7] <= e[5:7]:
            return p.get("name")
    return None


# ---------------------------------------------------------------------------
# Peers
# ---------------------------------------------------------------------------
@lru_cache(maxsize=8)
def _cohort(market: str, policy_json: str) -> tuple[tuple[float, float, float, int, str, bool, float], ...]:
    """(monthly inflow, margin, cv, months, grade, approved, amount) per synthetic firm. Seeded per market."""
    policy = CreditPolicy.model_validate_json(policy_json)
    rng = random.Random(f"ledgerlens-peers-{market}-v1")
    centre = COHORT_CENTRE.get(market, 50_000)
    out = []
    for _ in range(COHORT_SIZE):
        inflow = centre * math.exp(rng.gauss(0, 0.7))
        margin = max(-0.15, min(0.45, rng.gauss(0.14, 0.09)))
        cv = max(0.05, min(0.8, rng.gauss(0.25, 0.12)))
        months = rng.choice([6, 6, 9, 12, 12, 18, 24])
        debt_share = max(0.0, rng.gauss(0.06, 0.06))
        score = (30 * _lerp(margin, 0.0, 0.2) + 15 * _lerp(cv, 0.6, 0.15) + 10 * _lerp(rng.gauss(0.5, 2.0), -5, 2)
                 + 15 * _lerp(debt_share, 0.3, 0.0) + 15 * _lerp(months, 0, 6) + 15 * min(1.0, max(0.3, rng.gauss(0.85, 0.15))))
        grade = _grade_for(score, policy.grade_bands)
        free = inflow * margin
        limit = min(_annuity_pv(max(0.0, free) / policy.min_dscr, policy.annual_rate, policy.tenor_months),
                    inflow * 12 * policy.max_revenue_share, policy.product_cap)
        limit *= policy.grade_limit_factor.get(grade, 0.0)
        approved = limit >= max(policy.min_amount, 1) and grade != "D"
        taken = _round_down(limit * rng.uniform(0.55, 1.0), policy.round_to) if approved else 0.0
        out.append((inflow, margin, cv, months, grade, approved, taken))
    return tuple(out)


def _pct(xs: list[float], q: float) -> float:
    if not xs:
        return 0.0
    s = sorted(xs)
    i = (len(s) - 1) * q
    lo, hi = math.floor(i), math.ceil(i)
    return s[lo] + (s[hi] - s[lo]) * (i - lo)


def peers(case: Case, pack: RulePack, cf: CashflowSummary, platform_cases: list[tuple[float, float, Optional[float], str]]) -> Optional[PeerSummary]:
    policy = pack.credit_policy
    if not policy or cf.avg_monthly_business_inflow <= 0:
        return None
    inflow = cf.avg_monthly_business_inflow
    margin = (inflow - cf.avg_monthly_outflow) / inflow
    cv = cf.inflow_volatility_cv
    cohort = list(_cohort(pack.market, policy.model_dump_json()))

    def dist(f: tuple) -> float:
        return math.hypot(math.log(f[0] / inflow), (f[1] - margin) / 0.08, (f[2] - cv) / 0.15)

    near = sorted(cohort, key=dist)[:K_NEAREST]
    amounts = [f[6] for f in near if f[5]]
    # anonymised decided cases on the platform in the same market: (inflow, margin, approved amount or None, grade)
    plat = [p for p in platform_cases if p[0] > 0 and abs(math.log(p[0] / inflow)) < 0.7]
    amounts += [p[2] for p in plat if p[2]]
    n = len(near) + len(plat)
    approved = sum(1 for f in near if f[5]) + sum(1 for p in plat if p[2])
    grades = [f[4] for f in near] + [p[3] for p in plat if p[3]]
    mix = {g: round(grades.count(g) / len(grades), 3) for g in "ABCD"} if grades else {}
    typical = max(mix, key=mix.get) if mix else "-"
    inflows = sorted(f[0] for f in near)
    margins = sorted(f[1] for f in near)
    pct = lambda arr, v: round(100 * sum(1 for a in arr if a <= v) / len(arr), 1) if arr else 50.0  # noqa: E731
    return PeerSummary(
        source="synthetic_cohort_and_platform" if plat else "synthetic_cohort",
        source_note=(f"{len(near)} most similar businesses from a synthetic {pack.market} demo cohort sized with the same credit policy"
                     + (f", plus {len(plat)} anonymised decided case(s) on LedgerLens" if plat else "")
                     + ". In production this is the lender's own anonymised loan book."),
        n_peers=n, n_platform_cases=len(plat), approved_share=round(approved / n, 3) if n else 0.0,
        amount_p25=_round_down(_pct(amounts, 0.25), policy.round_to), amount_median=_round_down(_pct(amounts, 0.5), policy.round_to),
        amount_p75=_round_down(_pct(amounts, 0.75), policy.round_to), typical_grade=typical, grade_mix=mix,
        peer_inflow_median=round(statistics.median(inflows), 2) if inflows else 0.0,
        inflow_percentile=pct(inflows, inflow), margin_percentile=pct(margins, margin),
        similarity="Similar monthly business inflow, cash margin and month-to-month stability.")


def outlook(case: Case, pack: RulePack, cf: Optional[CashflowSummary], market_ctx: Optional[dict[str, Any]],
            platform_cases: list[tuple[float, float, Optional[float], str]]) -> Outlook:
    base = dict(case_id=case.id, market=pack.market, currency=pack.currency)
    if not cf or cf.months_covered == 0:
        return Outlook(**base, available=False)
    pts, basis = forecast(cf, pack)
    future = [p for p in pts if p.actual is None]
    return Outlook(**base, available=True, inflow_mix=inflow_mix(market_ctx or {}, cf), outflow_mix=outflow_mix(cf),
                   forecast=pts, forecast_next_6m_total=round(sum(p.expected for p in future), 2), forecast_basis=basis,
                   peers=peers(case, pack, cf, platform_cases))


_ = date
