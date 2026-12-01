"""Indicative credit grade and loan size: deterministic, per-market policy, owner vs lender views."""
from __future__ import annotations

from test_pipeline_mock import client  # noqa: F401  (fixture)
from app.compliance.credit import _annuity_pv, _payment, assess, monthly_debt_service
from app.compliance.rulepack import available_markets, bundled_pack
from app.schemas import Case, CashflowSummary, MonthlyRow, RecurringTransfer, SourceRef


def _cf(inflow: float, outflow: float, months: int = 6, cv: float = 0.1, trend: float = 1.0, missing=None, debt=None) -> CashflowSummary:
    rows = [MonthlyRow(month=f"2026-{m:02d}", inflow=inflow, outflow=outflow, net=inflow - outflow, business_inflow=inflow,
                       n_credits=20, n_debits=10, end_of_month_share=0.2) for m in range(1, months + 1)]
    return CashflowSummary(currency="VND", months_covered=months, months_missing=missing or [], monthly=rows,
                           avg_monthly_inflow=inflow, avg_monthly_outflow=outflow, avg_monthly_net=inflow - outflow,
                           avg_monthly_business_inflow=inflow, revenue_trend_pct_per_month=trend, inflow_volatility_cv=cv,
                           recurring_transfers=debt or [])


def _case(**kw) -> Case:
    return Case(id="c1", name="t", business_name="Shop", country="VN", market="VN", currency="VND", **kw)


def test_every_market_has_a_credit_policy():
    for m in available_markets():
        p = bundled_pack(m)
        assert p.credit_policy and p.credit_policy.product_cap > 0 and 0 < p.credit_policy.annual_rate < 1


def test_annuity_round_trip():
    pv = _annuity_pv(1000, 0.12, 12)
    assert abs(_payment(pv, 0.12, 12) - 1000) < 1e-6


def test_healthy_file_without_readiness_gaps_gets_a_good_grade_and_a_limit():
    a = assess(_case(requested_amount=50_000_000), bundled_pack("VN"), cashflow=_cf(100_000_000, 75_000_000), readiness=None,
               challenge=None, audience="owner")
    assert a.available and a.grade in ("A", "B")
    L = a.loan
    assert L.eligible and 0 < L.max_amount <= min(L.by_cash_coverage, L.by_revenue_share, L.product_cap)
    assert L.max_amount % bundled_pack("VN").credit_policy.round_to == 0
    assert L.requested_within_limit is not None


def test_no_surplus_means_grade_d_and_no_loan():
    a = assess(_case(), bundled_pack("VN"), cashflow=_cf(50_000_000, 60_000_000), readiness=None, challenge=None, audience="owner")
    assert a.grade == "D" and not a.loan.eligible and a.loan.max_amount == 0


def test_missing_months_cap_the_grade_and_the_unlockable_amount_is_reported():
    a = assess(_case(), bundled_pack("VN"), cashflow=_cf(100_000_000, 70_000_000, missing=["2026-03"]), readiness=None,
               challenge=None, audience="owner")
    assert a.grade in ("C", "D") and any("missing" in c.reason.lower() for c in a.caps)
    assert a.loan.max_amount_if_resolved >= a.loan.max_amount


def test_existing_debt_lowers_the_score():
    src = [SourceRef(doc_id="D01", page=1)]
    debt = [RecurringTransfer(counterparty="FE CREDIT", amount=20_000_000, day_of_month_mode=5, months=["2026-01", "2026-02", "2026-03"],
                              occurrences=3, row_ids=["T1", "T2", "T3"], likely_debt_service=True, source_refs=src)]
    clean = assess(_case(), bundled_pack("VN"), cashflow=_cf(100_000_000, 70_000_000), readiness=None, challenge=None, audience="owner")
    owed = assess(_case(), bundled_pack("VN"), cashflow=_cf(100_000_000, 70_000_000, debt=debt), readiness=None, challenge=None, audience="owner")
    assert monthly_debt_service(_cf(1, 0, debt=debt)) == 20_000_000
    assert owed.score < clean.score


def test_no_cashflow_is_not_available_and_status_follows_documents():
    a = assess(_case(), bundled_pack("SG"), cashflow=None, readiness=None, challenge=None, audience="owner")
    assert not a.available and a.status == "needs_documents" and a.grade is None


def test_assessment_endpoint_owner_vs_lender(client):  # noqa: F811
    ws = {"X-LedgerLens-Workspace": "ws-credit-0001"}
    ids = client.post("/api/demo/seed", headers={**ws, "X-LedgerLens-Role": "underwriter"}).json()["cases"]
    cid = next(c["id"] for c in client.get("/api/cases", headers={**ws, "X-LedgerLens-Role": "underwriter"}).json() if "Linh" in c["name"])
    assert cid in ids
    lender = {**ws, "X-LedgerLens-Role": "underwriter"}
    assert client.post(f"/api/cases/{cid}/run?stage=all", headers=lender).status_code == 200
    a_l = client.get(f"/api/cases/{cid}/assessment", headers=lender).json()
    assert a_l["audience"] == "lender" and a_l["integrity_checked"] and a_l["grade"] in "ABCD"
    owner = {**ws, "X-LedgerLens-Role": "owner"}
    a_o = client.get(f"/api/cases/{cid}/assessment", headers=owner).json()
    assert a_o["audience"] == "owner" and not a_o["integrity_checked"]
    assert all(f["key"] != "integrity" for f in a_o["factors"])
    case = client.get(f"/api/cases/{cid}", headers=lender).json()
    assert case["stats"]["credit_grade"] == a_l["grade"] and case["stats"]["owner_grade"] == a_o["grade"]


def test_outlook_endpoint_shares_forecast_and_synthetic_peers(client):  # noqa: F811
    hdr = {"X-LedgerLens-Workspace": "ws-outlook-0001", "X-LedgerLens-Role": "owner"}
    client.post("/api/demo/seed", headers=hdr)
    cid = next(c["id"] for c in client.get("/api/cases", headers=hdr).json() if "Linh" in c["name"])
    assert client.post(f"/api/cases/{cid}/run?stage=all", headers=hdr).status_code == 200
    o = client.get(f"/api/cases/{cid}/outlook", headers=hdr).json()
    assert o["available"]
    for mix in (o["inflow_mix"], o["outflow_mix"]):
        assert mix and abs(sum(s["share"] for s in mix) - 1) < 0.02
    assert len([f for f in o["forecast"] if f["actual"] is None]) == 6
    pr = o["peers"]
    assert pr["source"].startswith("synthetic_cohort") and "synthetic" in pr["source_note"]
    assert pr["amount_p25"] <= pr["amount_median"] <= pr["amount_p75"]
    # deterministic: same answer twice
    assert client.get(f"/api/cases/{cid}/outlook", headers=hdr).json()["peers"] == pr
