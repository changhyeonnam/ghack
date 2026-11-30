"""How this market's money moves, read off the statements: which channels the credits came through, how much was
not recognised, and whether inflow spikes fall in a festive / mega-sale season (Tết, Lebaran, 설·추석, CNY, 12.12).

Deterministic and advisory: it does not change the cash flow. Seasonal spikes are context for the underwriter (a
pre-Tết month is not a trend), and a high unrecognised share says the rule pack needs more vocabulary.
"""
from __future__ import annotations

import statistics
from datetime import date
from typing import Any, Optional

from ..schemas import CashflowSummary, DocumentExtraction
from ..tools.cashflow import (CASH_DEPOSIT_RE, LENDER_RE, PLATFORM_RE, SALES_SETTLEMENT_RE, TRANSFER_WORDS_RE, MarketPatterns, _is)
from .rulepack import RulePack

CHANNELS = [("platform", PLATFORM_RE, "Marketplace / delivery payouts"), ("sales_settlement", SALES_SETTLEMENT_RE, "Card / QR / e-wallet settlement"),
            ("cash_deposit", CASH_DEPOSIT_RE, "Cash deposits"), ("transfer", TRANSFER_WORDS_RE, "Bank transfers")]


def _d(s: str) -> Optional[date]:
    try:
        return date.fromisoformat(s[:10])
    except (ValueError, TypeError):
        return None


def market_context(extractions: list[DocumentExtraction], cashflow: Optional[CashflowSummary], pack: RulePack) -> dict[str, Any]:
    mp = MarketPatterns.from_lists(pack.statement_patterns) if pack.statement_patterns else None
    counts = {k: {"label": label, "credits": 0, "amount": 0.0} for k, _, label in CHANNELS}
    other = {"credits": 0, "amount": 0.0, "examples": []}
    lender_debits = {"debits": 0, "amount": 0.0, "examples": []}
    total = 0.0
    for ex in extractions:
        if not ex.bank_statement:
            continue
        for t in ex.bank_statement.transactions:
            text = f"{t.description} {t.counterparty or ''}"
            if t.credit > 0:
                total += t.credit
                kind = next((k for k, rx, _ in CHANNELS if _is(k, rx, text, mp)), None)
                if kind:
                    counts[kind]["credits"] += 1
                    counts[kind]["amount"] += t.credit
                else:
                    other["credits"] += 1
                    other["amount"] += t.credit
                    if len(other["examples"]) < 5:
                        other["examples"].append(t.description[:60])
            elif t.debit > 0 and _is("lender", LENDER_RE, text, mp):
                lender_debits["debits"] += 1
                lender_debits["amount"] += t.debit
                if len(lender_debits["examples"]) < 5:
                    lender_debits["examples"].append(t.description[:60])
    channels = [{"kind": k, **v, "share": round(v["amount"] / total, 3) if total else 0} for k, v in counts.items() if v["credits"]]
    unrecognised_share = round(other["amount"] / total, 3) if total else 0

    seasons: list[dict[str, Any]] = []
    if cashflow and cashflow.monthly:
        inflow = {m.month: m.business_inflow or m.inflow for m in cashflow.monthly}
        for p in pack.seasonal_peaks:
            s, e = _d(p.get("start", "")), _d(p.get("end", ""))
            if not s or not e:
                continue
            months = sorted({f"{y:04d}-{mo:02d}" for y, mo in ((s.year, s.month), (e.year, e.month))} & set(inflow))
            if not months:
                continue
            rest = [v for m, v in inflow.items() if m not in months]
            base = statistics.median(rest) if rest else 0
            peak = max(inflow[m] for m in months)
            spikes = [f for f in cashflow.flagged if f.reason == "large_one_off" and (dd := _d(f.date)) and s <= dd <= e]
            seasons.append({"name": p.get("name"), "start": p["start"], "end": p["end"], "months": months,
                            "ratio_to_other_months": round(peak / base, 2) if base else None,
                            "large_one_offs_in_window": [{"row_id": f.row_id, "date": f.date, "amount": f.amount} for f in spikes]})
    notes: list[str] = []
    for se in seasons:
        if se["ratio_to_other_months"] and se["ratio_to_other_months"] >= 1.3:
            notes.append(f"Inflow in {', '.join(se['months'])} is {se['ratio_to_other_months']}x the other months and falls in {se['name']}; "
                         "treat it as seasonal, not as trend.")
        if se["large_one_offs_in_window"]:
            notes.append(f"{len(se['large_one_offs_in_window'])} large one-off credit(s) fall in {se['name']}.")
    if unrecognised_share > 0.3:
        notes.append(f"{unrecognised_share:.0%} of credits match no known {pack.name} payment channel; check them by hand or extend the rule pack.")
    return {"market": pack.market, "market_name": pack.name, "total_credits": round(total, 2), "channels": channels,
            "unrecognised": {**other, "amount": round(other["amount"], 2), "share": unrecognised_share},
            "lender_debits": {**lender_debits, "amount": round(lender_debits["amount"], 2)}, "seasons": seasons, "notes": notes}
