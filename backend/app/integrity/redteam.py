"""Red-team checks for moral hazard in small-business files. Deterministic; no model involved.

Four patterns that make thin-file small businesses hard to assess, each checked against evidence:

* GOV_GAP   - sales the bank shows vs sales declared to the tax authority (unreported sales, or inflated books);
* CIRCULAR  - money flowing both ways with the same party, or with another applicant on the platform
              ("짬짜미": partners passing the same money back and forth to inflate turnover);
* INFORMAL  - undisclosed private loans: a lump sum from an individual repaid in regular instalments (implied rate),
              or regular repayments to an individual with no matching inflow (loan received in cash);
* OFF_BOOK  - cash recorded in the ledger / marketplace that never reaches the bank, or more cash than declared.

Each signal carries the rows and amounts it rests on so an underwriter can verify it, and each becomes a Challenger
objection (Q13-Q16). They are prompts to ask the applicant, not accusations.
"""
from __future__ import annotations

import re
import statistics
from collections import defaultdict
from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, Field

from ..schemas import CashflowSummary, DocumentExtraction, SourceRef
from ..tools.cashflow import MarketPatterns, _norm, _tokens, flatten_transactions
from .gov_records import GovRecord

Kind = Literal["GOV_GAP", "CIRCULAR", "INFORMAL", "OFF_BOOK"]
Sev = Literal["critical", "high", "medium", "low"]
QUESTION = {"GOV_GAP": "Q13", "CIRCULAR": "Q14", "INFORMAL": "Q15", "OFF_BOOK": "Q16"}
QUESTION_TITLE = {"Q13": "Sales vs government records", "Q14": "Circular or mutual transactions",
                  "Q15": "Undisclosed private loans", "Q16": "Cash outside the bank or the books"}

# Payees that are businesses, utilities, platforms or the applicant's own costs, never "an individual lender".
ORG_RE = re.compile(r"\b(PT|CV|TBK|TOKO|GROSIR|INDOMARET|ALFAMART|PLN|PDAM|PAM|TELKOM|SHOPEE|LAZADA|TOKOPEDIA|GRAB|GOJEK|"
                    r"CONG TY|CTY|TNHH|XUONG|NCC|EVN|EVNHCMC|SAWACO|GHN|J&T|JNT|VIETTEL|FPT|BANK|NGAN HANG|FE CREDIT|SPAYLATER|"
                    r"CORP|INC|LTD|TRADING|SUPPLY|AUTOPARTS|MERALCO|MAYNILAD|BDO|BPI|METROBANK|GLOBE|SMART|PLDT|SMARTLINK|"
                    r"QRIS|ATM|CDM|SETOR|NOP TIEN|CASH DEPOSIT|INTEREST|BIAYA|PHI|CHO|PASAR|MARKET|BAZAAR|SHOP|STORE|"
                    r"EVN\w*|CAP NUOC|CAP THOAT NUOC|DIEN LUC|META|PLATFORMS?|GOOGLE|FACEBOOK|IRELAND|PTE|LLC|LIMITED|COMPANY|SDN BHD|"
                    r"SINGTEL|STARHUB|SP SERVICES|CPF|IRAS|KEPCO|GCASH|PAYMAYA|주식회사|한국전력|공단)\b", re.I)
# Debits that name a supplier or a purchase are costs, whoever the payee is.
SUPPLIER_RE = re.compile(r"\b(NCC|NHA CUNG CAP|GROSIR|SUPPLIER|THANH TOAN HANG|BELANJA|PURCHASE|PARTS|VAI|HANG HOA)\b", re.I)
EXPENSE_RE = re.compile(r"\b(SEWA|THUE NHA|TIEN THUE|RENT|GAJI|UPAH|LUONG|SALARY|WAGE|ALLOWANCE|"
                        r"TIEN DIEN|TIEN NUOC|LISTRIK|ELECTRIC\w*|WATER|INTERNET|QUANG CAO|IKLAN|ADS|ADVERTIS\w*|UTILIT\w*|"
                        r"임대료|급여|전기|수도)\b", re.I)


class Signal(BaseModel):
    id: str
    kind: Kind
    question_id: str
    severity: Sev
    title: str
    detail: str
    amount: Optional[float] = Field(default=None, description="Amount at stake in case currency.")
    implied_annual_rate: Optional[float] = None
    counterparty: Optional[str] = None
    row_ids: list[str] = Field(default_factory=list)
    evidence_refs: list[SourceRef] = Field(default_factory=list)
    ask: str = Field(description="What to ask the applicant.")


class Triangulation(BaseModel):
    """Monthly sales seen by each source over the same months (annualised where the periods differ)."""

    months: list[str]
    bank_business_inflow: float
    declared_to_authority: Optional[float] = None
    ledger_or_marketplace: Optional[float] = None
    ratio_bank_to_declared: Optional[float] = None


class RedTeamReport(BaseModel):
    case_id: str
    currency: str
    gov_record: Optional[GovRecord] = None
    triangulation: Optional[Triangulation] = None
    signals: list[Signal] = Field(default_factory=list)
    informal_debt_monthly: float = Field(0, description="Estimated monthly service of suspected undisclosed loans.")
    summary: str = ""


def _is_person(name: str, mp: Optional[MarketPatterns] = None) -> bool:
    n = _norm(name)
    if not n or ORG_RE.search(n) or EXPENSE_RE.search(n) or (mp and mp.hit("non_person", n)):
        return False
    toks = [t for t in re.split(r"[^A-Z]+", n) if t]
    return 2 <= len(toks) <= 5


def _party(t) -> str:
    if t.counterparty:
        return _norm(t.counterparty)
    d = _norm(t.description)
    m = re.search(r"(?:TRANSFER (?:TO|FROM)|TRF (?:KE|DARI)|CHUYEN (?:DEN|TIEN TU)|NHAN TU|INSTAPAY (?:TO|FROM)|GCASH TRANSFER (?:TO|FROM))\s+([A-Z .]+)", d)
    return m.group(1).strip() if m else ""


def _months(a: str, b: str) -> list[str]:
    out, y, m = [], int(a[:4]), int(a[5:7])
    while (y, m) <= (int(b[:4]), int(b[5:7])):
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def check(case_id: str, currency: str, applicant_names: list[str], extractions: list[DocumentExtraction], cf: Optional[CashflowSummary],
          gov: Optional[GovRecord], other_applicants: Optional[dict[str, list[str]]] = None,
          patterns: Optional[dict[str, list[str]]] = None) -> RedTeamReport:
    mp = MarketPatterns.from_lists(patterns) if patterns else None
    rep = RedTeamReport(case_id=case_id, currency=currency, gov_record=gov)
    if not cf or not cf.monthly:
        rep.summary = "Runs once the cash flow is built."
        return rep
    rows = flatten_transactions(extractions)
    own = set()
    for n in applicant_names:
        own |= _tokens(n)
    sigs: list[Signal] = []

    def add(**kw) -> None:
        sigs.append(Signal(id=f"RT{len(sigs) + 1:02d}", question_id=QUESTION[kw["kind"]], **kw))

    active = {m.month: m for m in cf.monthly if m.n_credits + m.n_debits > 0}

    # ---- GOV_GAP: bank vs declared sales over overlapping months ------------------------------------------------
    if gov and gov.periods:
        bank_sum = declared = 0.0
        months_used: list[str] = []
        for p in gov.periods:
            pm = _months(p.period_start, p.period_end)
            overlap = [m for m in pm if m in active]
            if not overlap:
                continue
            share = len(overlap) / len(pm)
            declared += p.declared_revenue * share
            bank_sum += sum(active[m].business_inflow for m in overlap)
            months_used += overlap
        if declared > 0 and months_used:
            ratio = bank_sum / declared
            ledger = (cf.ledger_income_comparable or 0) + (cf.dashboard_gross_sales_total or 0)
            rep.triangulation = Triangulation(months=sorted(set(months_used)), bank_business_inflow=round(bank_sum, 2),
                                              declared_to_authority=round(declared, 2), ledger_or_marketplace=round(ledger, 2) or None,
                                              ratio_bank_to_declared=round(ratio, 3))
            src = f"{gov.authority} ({gov.record_type})"
            if ratio >= 1.5:
                add(kind="GOV_GAP", severity="high" if ratio >= 2 else "medium", amount=round(bank_sum - declared, 2),
                    title=f"Bank sales are {ratio:.1f}x what was declared to the tax authority",
                    detail=f"Over {len(set(months_used))} overlapping months the account received {bank_sum:,.0f} {currency} of business inflow, "
                           f"but {src} shows {declared:,.0f} {currency} declared. Either sales are under-reported, or part of the inflow is not sales.",
                    ask="Ask which inflows are sales. Lend on declared income, or ask the applicant to amend the filing before relying on the higher figure.")
            elif ratio <= 0.6:
                add(kind="GOV_GAP", severity="high", amount=round(declared - bank_sum, 2),
                    title="Declared sales are well above what the bank shows",
                    detail=f"{src} shows {declared:,.0f} {currency} declared for months where the account received only {bank_sum:,.0f} {currency}. "
                           "Sales may run through other accounts, or turnover was inflated in the filing.",
                    ask="Request statements for all business accounts covering the declared period.")
    elif gov is None:
        add(kind="GOV_GAP", severity="low", title="No government record to cross-check sales",
            detail="The applicant has not connected a tax filing, so declared sales cannot be compared with the bank.",
            ask="Ask for consent to retrieve the latest tax filing, or for a copy of it.")

    # ---- per-party flows ----------------------------------------------------------------------------------------
    by_party: dict[str, dict] = defaultdict(lambda: {"in": [], "out": []})
    for r in rows:
        p = _party(r.tx)
        if not p or (r.tx.debit > 0 and (EXPENSE_RE.search(_norm(r.tx.description)) or SUPPLIER_RE.search(_norm(r.tx.description)))):
            continue  # rent and wages paid to a person are costs, not loan repayments
        if r.tx.credit > 0:
            by_party[p]["in"].append(r)
        elif r.tx.debit > 0:
            by_party[p]["out"].append(r)
    total_in = sum(m.inflow for m in active.values()) or 1.0
    avg_in = total_in / max(1, len(active))

    # ---- CIRCULAR: two-way flows with one party ----------------------------------------------------------------
    for p, f in by_party.items():
        if own and len(_tokens(p) & own) >= min(2, len(own)):
            continue  # own accounts are covered by the self-transfer check
        if ORG_RE.search(p) and not re.search(r"\b(CV|PT|TOKO|CONG TY|CTY|TNHH|TRADING|CORP)\b", p):
            continue
        i_sum = sum(r.tx.credit for r in f["in"])
        o_sum = sum(r.tx.debit for r in f["out"])
        if i_sum <= 0 or o_sum <= 0:
            continue
        small, big = min(i_sum, o_sum), max(i_sum, o_sum)
        if small / big >= 0.6 and i_sum >= 0.05 * total_in:
            rws = sorted(f["in"] + f["out"], key=lambda r: r.d)
            add(kind="CIRCULAR", severity="high", counterparty=p, amount=round(i_sum, 2),
                title=f"Money flows both ways with {p.title()}",
                detail=f"{len(f['in'])} credit(s) of {i_sum:,.0f} and {len(f['out'])} debit(s) of {o_sum:,.0f} {currency} with the same party, "
                       + ("so the money came back in full. " if abs(i_sum - o_sum) < 0.01 * big else f"a net {i_sum - o_sum:+,.0f}. ")
                       + f"Turnover that goes out again to the payer is not sales and can be used to inflate both parties' books.",
                row_ids=[r.tx.row_id for r in rws][:12], evidence_refs=[r.tx.source for r in rws][:8],
                ask=f"Ask for the invoices behind the payments to and from {p.title()}, and exclude the matched amounts from revenue.")

    # cross-applicant links: counterparties that are other applicants on the platform
    for other_id, names in (other_applicants or {}).items():
        tok_sets = [_tokens(n) for n in names if n]
        for p, f in by_party.items():
            pt = _tokens(p)
            if not pt or not any(len(pt & ts) >= min(2, len(ts)) for ts in tok_sets if ts):
                continue
            i_sum = sum(r.tx.credit for r in f["in"])
            o_sum = sum(r.tx.debit for r in f["out"])
            both = i_sum > 0 and o_sum > 0
            rws = f["in"] + f["out"]
            add(kind="CIRCULAR", severity="critical" if both else "medium", counterparty=p, amount=round(i_sum + o_sum, 2),
                title=f"Transactions with another LedgerLens applicant ({p.title()})",
                detail=f"{p.title()} is also applying for credit (case {other_id}). Received {i_sum:,.0f}, paid {o_sum:,.0f} {currency}. "
                       + ("Money moving both ways between two applicants is the pattern of mutually inflated books." if both else
                          "Check that the two files do not count the same money."),
                row_ids=[r.tx.row_id for r in rws][:12], evidence_refs=[r.tx.source for r in rws][:8],
                ask="Review both files together before deciding either.")

    # ---- INFORMAL: private loans ----------------------------------------------------------------------------
    informal_monthly = 0.0
    for p, f in by_party.items():
        if not _is_person(p, mp) or (own and len(_tokens(p) & own) >= min(2, len(own))):
            continue
        outs = sorted(f["out"], key=lambda r: r.d)
        if len(outs) < 4:
            continue
        amts = [r.tx.debit for r in outs]
        cv = statistics.pstdev(amts) / statistics.mean(amts) if statistics.mean(amts) else 1
        gaps = [(outs[i + 1].d - outs[i].d).days for i in range(len(outs) - 1)]
        cadence = statistics.median(gaps) if gaps else 0
        if cv > 0.15 or not (1 <= cadence <= 35):
            continue  # not a regular instalment pattern
        months_span = max(1.0, ((outs[-1].d - outs[0].d).days + cadence) / 30.4)
        repaid = sum(amts)
        monthly = repaid / months_span
        lumps = [r for r in f["in"] if r.tx.credit >= max(0.1 * avg_in, 4 * statistics.mean(amts)) and r.d <= outs[0].d]
        freq = "daily" if cadence <= 2 else "weekly" if cadence <= 9 else "monthly"
        if lumps:
            principal = sum(r.tx.credit for r in lumps)
            interest = repaid - principal
            rate = (interest / principal) / (months_span / 12) if principal and interest > 0 else None
            add(kind="INFORMAL", severity="high", counterparty=p, amount=round(principal, 2), implied_annual_rate=round(rate, 3) if rate else None,
                title=f"Private loan from {p.title()} repaid {freq}",
                detail=f"{principal:,.0f} {currency} received from an individual, then {len(outs)} {freq} payments of about {statistics.mean(amts):,.0f} "
                       f"to the same person ({repaid:,.0f} so far)" + (f", an implied rate of about {rate:.0%} a year." if rate else "."),
                row_ids=[r.tx.row_id for r in lumps + outs][:14], evidence_refs=[r.tx.source for r in lumps + outs[:5]],
                ask="Ask the applicant to disclose the loan (balance, rate, term) and count its instalments as existing debt.")
        else:
            add(kind="INFORMAL", severity="high" if freq != "monthly" else "medium", counterparty=p, amount=round(repaid, 2),
                title=f"{freq.capitalize()} payments to an individual with no matching inflow",
                detail=f"{len(outs)} payments of about {statistics.mean(amts):,.0f} {currency} to {p.title()}, every ~{cadence:.0f} days, "
                       f"about {monthly:,.0f} a month, with no money received from that person. This is the shape of a loan taken in cash "
                       "(e.g. an informal lender) and repaid from the account.",
                row_ids=[r.tx.row_id for r in outs][:14], evidence_refs=[r.tx.source for r in outs[:6]],
                ask="Ask what the payments are for. If it is a loan, record the balance and treat the payments as debt service.")
        informal_monthly += monthly
    rep.informal_debt_monthly = round(informal_monthly, 2)

    # ---- OFF_BOOK: recorded cash that never reaches the bank, or more than declared ----------------------------
    ledger = cf.ledger_income_comparable or 0.0
    if ledger > 0 and cf.cash_deposit_total >= 0:
        unbanked = ledger - cf.cash_deposit_total
        if ledger > 0 and unbanked / ledger >= 0.3:
            add(kind="OFF_BOOK", severity="medium", amount=round(unbanked, 2),
                title="Recorded cash sales that were never deposited",
                detail=f"The ledger records {ledger:,.0f} {currency} of cash sales for the statement months; only {cf.cash_deposit_total:,.0f} reached the bank. "
                       "Cash kept outside the account is invisible to repayment and may also be missing from the tax filing.",
                ask="Ask where undeposited cash goes; request a cash book or e-wallet history.")
    if rep.triangulation and rep.triangulation.declared_to_authority and (cf.dashboard_gross_sales_total or 0) > 0:
        dash = cf.dashboard_gross_sales_total
        decl = rep.triangulation.declared_to_authority
        if dash >= 1.5 * decl:
            add(kind="OFF_BOOK", severity="medium", amount=round(dash - decl, 2),
                title="Marketplace sales exceed declared sales",
                detail=f"Seller dashboards show {dash:,.0f} {currency} of gross sales against {decl:,.0f} declared for the same months.",
                ask="Check whether the platform withheld tax on these sales, and ask for the reconciliation.")

    rep.signals = sigs
    serious = [s for s in sigs if s.severity in ("critical", "high")]
    n = len(sigs)
    if not sigs:
        rep.summary = "No moral-hazard pattern found."
    else:
        lead = serious or sigs
        rep.summary = (f"{n} {'pattern' if n == 1 else 'patterns'} to ask about"
                       + (f", {len(serious)} serious" if serious else "")
                       + ": " + "; ".join(s.title for s in lead[:3]) + ".")
    return rep


_ = date
