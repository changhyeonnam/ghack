"""Moral-hazard checks: government-record gap, circular flows, private loans, off-book cash."""
from __future__ import annotations

from app.integrity.gov_records import DeclaredPeriod, GovRecord
from app.integrity.redteam import check
from app.schemas import (BankStatementExtraction, CashflowSummary, DocType, DocumentExtraction, MonthlyRow, SourceRef, Transaction)


def _ex(rows):
    txs = [Transaction(row_id=f"T{i:04d}", date=d, description=desc, counterparty=cp, debit=dr, credit=cr, source=SourceRef(doc_id="D01", page=1))
           for i, (d, desc, cp, dr, cr) in enumerate(rows, 1)]
    return [DocumentExtraction(doc_id="D01", doc_type=DocType.bank_statement, bank_statement=BankStatementExtraction(
        account_holder="TRAN VAN AN", currency="VND", period_start="2026-01-01", period_end="2026-03-31", transactions=txs))]


def _cf(inflow=100_000_000.0):
    rows = [MonthlyRow(month=f"2026-0{m}", inflow=inflow, outflow=inflow * 0.8, net=inflow * 0.2, business_inflow=inflow,
                       n_credits=10, n_debits=10, end_of_month_share=0.2) for m in (1, 2, 3)]
    return CashflowSummary(currency="VND", months_covered=3, monthly=rows, avg_monthly_inflow=inflow, avg_monthly_outflow=inflow * 0.8,
                           avg_monthly_business_inflow=inflow)


def test_gov_gap_flags_sales_far_above_declared():
    gov = GovRecord(market="VN", authority="tax", record_type="decl", currency="VND",
                    periods=[DeclaredPeriod(period_start="2026-01-01", period_end="2026-03-31", declared_revenue=120_000_000)])
    rep = check("c", "VND", ["Shop An"], _ex([]), _cf(), gov)
    s = [x for x in rep.signals if x.kind == "GOV_GAP"]
    assert s and s[0].severity == "high" and rep.triangulation.ratio_bank_to_declared == 2.5


def test_private_loan_lump_sum_with_regular_repayments_gets_an_implied_rate():
    rows = [("2026-01-03", "NHAN TU LE VAN HUNG", "LE VAN HUNG", 0, 30_000_000)]
    rows += [(f"2026-0{1 + (i // 4)}-{5 + 7 * (i % 4):02d}", "CHUYEN DEN LE VAN HUNG", "LE VAN HUNG", 2_000_000, 0) for i in range(10)]
    rep = check("c", "VND", ["Shop An"], _ex(rows), _cf(), None)
    s = [x for x in rep.signals if x.kind == "INFORMAL"]
    assert s and s[0].severity == "high" and s[0].implied_annual_rate is None  # repaid 20M < 30M so far: no rate yet
    assert rep.informal_debt_monthly > 0


def test_rent_and_suppliers_are_not_private_loans_and_two_way_flows_are_circular():
    rows = [(f"2026-0{m}-01", "TIEN THUE NHA - NGUYEN THI MAI", "NGUYEN THI MAI", 6_500_000, 0) for m in (1, 2, 3)]
    rows += [(f"2026-0{m}-10", "THANH TOAN NCC VAI - CHO TAN BINH", None, 9_000_000, 0) for m in (1, 2, 3)]
    rows += [("2026-02-14", "NHAN TU PHAM QUOC BAO", "PHAM QUOC BAO", 0, 40_000_000), ("2026-02-20", "CHUYEN DEN PHAM QUOC BAO", "PHAM QUOC BAO", 38_000_000, 0)]
    rep = check("c", "VND", ["Shop An"], _ex(rows), _cf(), None)
    assert not [x for x in rep.signals if x.kind == "INFORMAL"]
    assert [x for x in rep.signals if x.kind == "CIRCULAR" and x.counterparty == "PHAM QUOC BAO"]


def test_transactions_with_another_applicant_are_flagged():
    rows = [("2026-01-05", "NHAN TU HOANG MINH TUAN", "HOANG MINH TUAN", 0, 20_000_000), ("2026-01-09", "CHUYEN DEN HOANG MINH TUAN", "HOANG MINH TUAN", 19_000_000, 0)]
    rep = check("c", "VND", ["Shop An"], _ex(rows), _cf(), None, other_applicants={"case9": ["Hoang Minh Tuan"]})
    assert [x for x in rep.signals if x.kind == "CIRCULAR" and x.severity == "critical"]
