"""Additional demo businesses D-H (one more per market, two strong files for SG and KR) and the registration /
tax "supporting documents" every market's checklist asks for.

Everything here is fictional and watermarked. It never writes into data/synth/cases/A, B or C: their file bytes key
the recorded model responses. Supporting documents for A-C go to data/synth/supporting/<case>/ instead.

    backend/.venv/bin/python data/synth/gen_extra.py
"""
from __future__ import annotations

import json
import random
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from PIL import Image, ImageDraw  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.pdfbase import pdfmetrics  # noqa: E402
from reportlab.pdfgen import canvas as rl_canvas  # noqa: E402

from gen_bank import _register_fonts, _split, ground_truth_bank  # noqa: E402
from gen_premises import H as PH_H, W as PH_W, _finish, _gradient, _shelf_goods, _sign  # noqa: E402
from profiles import (  # noqa: E402
    SYNTH_DIR,
    WATERMARK,
    days_in_month,
    font,
    iso,
    norm_bbox,
    photo_effect,
    round_to,
    save_jpg,
    text_size,
    watermark,
    write_json,
)

SEED = 11
APPLICATION_DATE = "2026-11-10"
GENERATED_ON = date(2026, 11, 3)
MONTHS = [(2026, m) for m in range(5, 11)]  # May-Oct 2026
PERIOD = (date(2026, 5, 1), date(2026, 10, 31))
KR_FONT = "AppleSDGothicNeo.ttc"
FONT = "ArialUni"

# --------------------------------------------------------------------------------------
# formatting
# --------------------------------------------------------------------------------------


def money(v: float, cur: str) -> str:
    if cur in ("IDR", "VND"):
        return f"{int(round(v)):,}".replace(",", ".")
    if cur in ("SGD", "PHP"):
        return f"{float(v):,.2f}"
    return f"{int(round(v)):,}"  # KRW


def dfmt(d: date, country: str) -> str:
    if country == "PH":
        return d.strftime("%m/%d/%Y")
    if country == "KR":
        return d.strftime("%Y.%m.%d")
    return d.strftime("%d/%m/%Y")


def amt(v: float, cur: str) -> float:
    """Round an amount the way the bank would show it."""
    if cur in ("SGD", "PHP"):
        return round(v, 2)
    if cur == "KRW":
        return float(round_to(v, 10))
    return float(round_to(v, 100))


# --------------------------------------------------------------------------------------
# case profiles
# --------------------------------------------------------------------------------------
CASES = {
    "D": {
        "case_id": "D", "name": "Kopi & Crumb Bakehouse", "business_name": "Kopi & Crumb Bakehouse",
        "sector": "bakery and cafe", "country": "SG", "city": "Singapore (Tampines)", "language": "en", "currency": "SGD",
        "requested_amount": 80_000, "expected_outcome": "approve",
        "account_holder": "KOPI & CRUMB BAKEHOUSE", "owner": "LIM HUI MIN",
        "bank_name": "Straits Harbour Bank (synthetic)", "bank_short": "Straits Harbour", "account_masked": "601-****-882",
        "statement_filename": "bank_statement_2026-05_2026-10.pdf", "color": (0.10, 0.25, 0.45),
        "registered_since": "2021-08-16", "registration_id": "UEN 53418827K",
        "notes": "Strong control case: steady growth, ~25-30% cash margin, no borrowing, full registration and tax documents.",
    },
    "E": {
        "case_id": "E", "name": "온기식당 (Ongi Sikdang)", "business_name": "온기식당",
        "sector": "restaurant", "country": "KR", "city": "Seoul (Mapo-gu)", "language": "ko", "currency": "KRW",
        "requested_amount": 30_000_000, "expected_outcome": "approve",
        "account_holder": "박서연", "owner": "박서연",
        "bank_name": "한빛디지털은행 (synthetic)", "bank_short": "한빛", "account_masked": "352-****-4417-21",
        "statement_filename": "거래내역_2026-05_2026-10.pdf", "color": (0.15, 0.40, 0.30),
        "registered_since": "2023-03-02", "registration_id": "사업자등록번호 214-08-63519",
        "notes": "Strong control case: card-acquirer and delivery-app settlements, ~25% cash margin, no borrowing.",
    },
    "F": {
        "case_id": "F", "name": "Laundry Kilat Bersih", "business_name": "Laundry Kilat Bersih",
        "sector": "laundry services", "country": "ID", "city": "Surabaya", "language": "id", "currency": "IDR",
        "requested_amount": 50_000_000, "expected_outcome": "approve_with_conditions",
        "account_holder": "RUDI HARTONO", "owner": "RUDI HARTONO",
        "bank_name": "Bank Samudra Digital (synthetic)", "bank_short": "Samudra Digital", "account_masked": "0274 **** **** 5190",
        "statement_filename": "mutasi_rekening_2026-05_2026-10.pdf", "color": (0.05, 0.38, 0.62),
        "registered_since": "2022-02-21", "registration_id": "NIB 2202 1104 7781 6",
        "notes": "Middle case: healthy QRIS and cash sales, an existing KUR instalment takes about 16% of inflow.",
    },
    "G": {
        "case_id": "G", "name": "Gio Bien Coffee", "business_name": "Cà phê Gió Biển",
        "sector": "coffee shop", "country": "VN", "city": "Da Nang", "language": "vi", "currency": "VND",
        "requested_amount": 300_000_000, "expected_outcome": "approve",
        "account_holder": "TRAN VAN MINH", "owner": "TRAN VAN MINH",
        "bank_name": "Ngan Hang So Song Han (synthetic)", "bank_short": "SongHan Digital", "account_masked": "1903 **** **** 2268",
        "statement_filename": "sao_ke_2026-05_2026-10.pdf", "color": (0.72, 0.12, 0.18),
        "registered_since": "2021-11-05", "registration_id": "MST 0401 8826 57",
        "notes": "Clean case: VietQR, card and delivery-app sales with a summer tourist peak; declared revenue matches the bank.",
    },
    "H": {
        "case_id": "H", "name": "Aling Nena's Sari-Sari Store", "business_name": "Aling Nena's Sari-Sari Store",
        "sector": "neighbourhood grocery (sari-sari store)", "country": "PH", "city": "Quezon City", "language": "en", "currency": "PHP",
        "requested_amount": 150_000, "expected_outcome": "approve_with_conditions",
        "account_holder": "ELENA BAUTISTA", "owner": "ELENA BAUTISTA",
        "bank_name": "Pasig River Savings Bank (synthetic)", "bank_short": "Pasig River Savings", "account_masked": "0118-****-**-3054",
        "statement_filename": "statement_2026-05_2026-10.pdf", "color": (0.0, 0.45, 0.35),
        "registered_since": "2020-06-29", "registration_id": "TIN 311-472-685-00000",
        "notes": "Thin-margin grocery: GCash QR and cash sales, a small bank loan, rainy-season dip Jun-Sep.",
    },
}

# --------------------------------------------------------------------------------------
# transactions
# --------------------------------------------------------------------------------------


def _tx(d, desc, debit=0.0, credit=0.0, cp=None, order=5):
    return {"date": d, "description": desc, "counterparty": cp, "debit": debit, "credit": credit, "trap_ids": [], "mode": None, "order": order}


def _days(y, m, kind="any"):
    ds = list(days_in_month(y, m))
    if kind == "weekday":
        ds = [d for d in ds if d.weekday() < 5]
    return ds


def _spread(rng, days, k):
    """k distinct days spread over the month (one per slice, jittered)."""
    k = min(k, len(days))
    step = len(days) / k
    out = []
    for i in range(k):
        lo, hi = int(i * step), max(int(i * step), int((i + 1) * step) - 1)
        out.append(days[rng.randint(lo, hi)])
    return sorted(set(out))


def _parts(rng, total, k, cur):
    step = 1 if cur in ("SGD", "PHP") else (1000 if cur == "KRW" else 1000)
    total = round_to(total, step)
    ps = _split(rng, total, k, step, jitter=0.3)
    if cur in ("SGD", "PHP"):  # cents on card settlements
        ps = [round(p + rng.randint(0, 99) / 100, 2) for p in ps]
    return ps


def revenue_path(rng, base, growth, season, noise):
    return [base * (1 + growth) ** i * season.get(m, 1.0) * rng.uniform(1 - noise, 1 + noise) for i, (_, m) in enumerate(MONTHS)]


def build(case_id: str, rng: random.Random, plan: dict, receipts: list[dict]) -> tuple[list[dict], list[float]]:
    case = CASES[case_id]
    cur = case["currency"]
    revs = revenue_path(rng, plan["base"], plan["growth"], plan.get("season", {}), plan.get("noise", 0.04))
    txs: list[dict] = []
    for i, (y, m) in enumerate(MONTHS):
        R = revs[i]
        for ch in plan["channels"]:
            days = _days(y, m, ch.get("days", "any"))
            ds = _spread(rng, days, ch["k"])
            for d, p in zip(ds, _parts(rng, R * ch["share"], len(ds), cur)):
                txs.append(_tx(d, ch["desc"](rng, d), credit=p, cp=ch.get("cp"), order=2))
        for fx in plan["fixed"]:
            if fx.get("months") and m not in fx["months"]:
                continue
            day = min(fx["day"], 28)
            v = fx["amount"](R, i) if callable(fx["amount"]) else fx["amount"]
            v *= rng.uniform(1 - fx.get("var", 0), 1 + fx.get("var", 0))
            d = date(y, m, day)
            if d.weekday() >= 5 and fx.get("weekday", True):
                d += timedelta(days=7 - d.weekday())
            txs.append(_tx(d, fx["desc"](rng, d), debit=amt(v, cur), cp=fx.get("cp"), order=6))
        # supplier purchases: a share of sales, receipts of this month included
        month_recs = [r for r in receipts if r["date"].month == m and r["paid_by_transfer"]]
        sup_total = R * plan["cogs"] - sum(r["total"] for r in month_recs)
        sups = plan["suppliers"]
        k = plan.get("supplier_k", len(sups) * 2)
        ds = _spread(rng, _days(y, m, "weekday"), k)
        for j, (d, p) in enumerate(zip(ds, _parts(rng, sup_total, len(ds), cur))):
            desc, cp = sups[j % len(sups)]
            txs.append(_tx(d, desc, debit=amt(p, cur), cp=cp, order=7))
        for r in month_recs:
            txs.append(_tx(r["date"], r["bank_desc"], debit=r["total"], cp=r["bank_cp"], order=7))
    txs.sort(key=lambda t: (t["date"], t["order"], t["description"]))
    for t in txs:
        t["ref"] = f"{plan['ref']}{t['date']:%y%m%d}{rng.randint(0, 99999):05d}"
    return txs, revs


def assign(txs, opening, cur):
    bal = opening
    for t in txs:
        bal = round(bal + t["credit"] - t["debit"], 2)
        t["balance_after"] = bal if cur in ("SGD", "PHP") else float(round(bal))
    return bal


def _person(rng, names):
    return rng.choice(names)


# --------------------------------------------------------------------------------------
# market plans
# --------------------------------------------------------------------------------------


def plan_d(rng):
    staff = [("NUR AISYAH BTE RAHIM", 2560), ("TAN JUN HAO", 2320), ("MARIA SANTOS", 2080)]
    fixed = [{"day": 1, "amount": 6800, "desc": lambda r, d: "GIRO RENT - TAMPINES ST 81 SHOP UNIT", "cp": "TAMPINES SHOP UNIT RENT"},
             {"day": 28, "amount": 2950, "var": 0.02, "desc": lambda r, d: "GIRO CPF CONTRIBUTION - SALARY", "cp": "CPF BOARD"},
             {"day": 18, "amount": 1100, "var": 0.12, "desc": lambda r, d: "GIRO SP SERVICES LTD ELECTRICITY WATER", "cp": "SP SERVICES LTD"},
             {"day": 12, "amount": 158.6, "desc": lambda r, d: "GIRO SINGTEL BIZ FIBRE", "cp": "SINGTEL"},
             {"day": 6, "amount": 610, "desc": lambda r, d: "GIRO IRAS INCOME TAX", "cp": "IRAS"}]
    for n, s in staff:
        fixed.append({"day": 27, "amount": s, "desc": (lambda nm: lambda r, d: f"FAST SALARY - {nm}")(n), "cp": n})
    return {
        "ref": "SH", "base": 40_000, "growth": 0.025, "noise": 0.035, "cogs": 0.28,
        "channels": [
            {"k": 9, "share": 0.38, "days": "weekday", "desc": lambda r, d: f"NETS MERCHANT SETTLEMENT MID 4410{r.randint(100, 999)}"},
            {"k": 9, "share": 0.27, "days": "weekday", "desc": lambda r, d: "PAYNOW QR SGQR SALES SETTLEMENT"},
            {"k": 4, "share": 0.18, "desc": lambda r, d: f"GRAB FOOD PAYOUT GF-{r.randint(100000, 999999)}", "cp": "GRAB"},
            {"k": 4, "share": 0.17, "desc": lambda r, d: "CASH DEPOSIT CDM TAMPINES MRT"},
        ],
        "fixed": fixed,
        "suppliers": [("FAST TRF SUPPLIER - PRIMA FLOUR TRADING PTE LTD", "PRIMA FLOUR TRADING PTE LTD"),
                      ("FAST TRF SUPPLIER - DAIRY FARMERS SUPPLY PTE LTD", "DAIRY FARMERS SUPPLY PTE LTD"),
                      ("FAST TRF SUPPLIER - KOPI ROASTERS SG PTE LTD", "KOPI ROASTERS SG PTE LTD")],
        "supplier_k": 6,
    }


def plan_e(rng):
    fixed = [{"day": 5, "amount": 3_300_000, "desc": lambda r, d: "임대료 이체 망원동 상가", "cp": "임대료"},
             {"day": 10, "amount": 380_000, "var": 0.05, "desc": lambda r, d: "관리비 자동이체", "cp": "관리비"},
             {"day": 10, "amount": 2_350_000, "desc": lambda r, d: "급여 이민준", "cp": "급여 이민준"},
             {"day": 10, "amount": 2_250_000, "desc": lambda r, d: "급여 정하늘", "cp": "급여 정하늘"},
             {"day": 10, "amount": 1_250_000, "var": 0.08, "desc": lambda r, d: "급여 최유나(파트)", "cp": "급여 최유나"},
             {"day": 10, "amount": 360_000, "desc": lambda r, d: "국민연금 자동이체", "cp": "국민연금공단"},
             {"day": 10, "amount": 245_000, "desc": lambda r, d: "건강보험 자동이체", "cp": "국민건강보험공단"},
             {"day": 20, "amount": 640_000, "var": 0.15, "desc": lambda r, d: "한전 전기요금", "cp": "한국전력"},
             {"day": 22, "amount": 410_000, "var": 0.15, "desc": lambda r, d: "도시가스 요금", "cp": "서울도시가스"},
             {"day": 15, "amount": 66_000, "desc": lambda r, d: "KT 인터넷 요금", "cp": "KT"},
             {"day": 3, "amount": lambda R, i: R * 0.034, "desc": lambda r, d: "바로고 배달대행 수수료", "cp": "바로고"},
             {"day": 24, "amount": 1_850_000, "months": [7], "desc": lambda r, d: "부가세 납부 2026년 1기 확정", "cp": "국세"}]
    return {
        "ref": "HB", "base": 36_000_000, "growth": 0.02, "noise": 0.035, "cogs": 0.375,
        "channels": [
            {"k": 4, "share": 0.20, "days": "weekday", "desc": lambda r, d: "신한카드 가맹점대금"},
            {"k": 4, "share": 0.17, "days": "weekday", "desc": lambda r, d: "KB국민카드 카드매출"},
            {"k": 3, "share": 0.12, "days": "weekday", "desc": lambda r, d: "삼성카드 가맹점대금"},
            {"k": 3, "share": 0.10, "days": "weekday", "desc": lambda r, d: "BC카드 카드매출"},
            {"k": 2, "share": 0.07, "days": "weekday", "desc": lambda r, d: "현대카드 가맹점대금"},
            {"k": 4, "share": 0.21, "days": "weekday", "desc": lambda r, d: "배민 정산 우아한형제들"},
            {"k": 2, "share": 0.08, "days": "weekday", "desc": lambda r, d: "쿠팡이츠 정산"},
            {"k": 2, "share": 0.05, "desc": lambda r, d: "현금입금 ATM"},
        ],
        "fixed": fixed,
        "suppliers": [("식자재 대금 (주)한빛푸드", "(주)한빛푸드"), ("수산물 납품대금 마포수산", "마포수산"),
                      ("채소 납품대금 망원청과", "망원청과"), ("포장재 대금 (주)그린팩", "(주)그린팩")],
        "supplier_k": 8,
    }


def plan_f(rng):
    staff = ["SITI NURHALIZA", "AHMAD FAUZI", "DWI ASTUTI", "BAYU PRATAMA"]
    pay = [3_900_000, 3_800_000, 3_700_000, 3_600_000]
    fixed = [{"day": 2, "amount": 6_500_000, "desc": lambda r, d: "TRF KE SEWA RUKO KETINTANG", "cp": "SEWA RUKO KETINTANG"},
             {"day": 5, "amount": 10_200_000, "desc": lambda r, d: "ANGSURAN KREDIT KUR - BANK SAMUDRA", "cp": "BANK SAMUDRA KUR"},
             {"day": 20, "amount": 4_200_000, "var": 0.1, "desc": lambda r, d: "PLN TAGIHAN LISTRIK", "cp": "PLN"},
             {"day": 20, "amount": 1_100_000, "var": 0.1, "desc": lambda r, d: "PDAM SURYA SEMBADA", "cp": "PDAM"},
             {"day": 14, "amount": 380_000, "desc": lambda r, d: "TELKOM INDIHOME", "cp": "TELKOM"},
             {"day": 15, "amount": lambda R, i: R * 0.005, "desc": lambda r, d: "PAJAK PPH FINAL 0,5% DJP", "cp": "DJP"},
             {"day": 9, "amount": 2_300_000, "var": 0.1, "desc": lambda r, d: "BELANJA LPG - AGEN GAS PERTAMINA", "cp": "AGEN GAS PERTAMINA"},
             {"day": 23, "amount": 1_500_000, "var": 0.2, "desc": lambda r, d: "SERVIS MESIN CUCI - CV TEKNIK LAUNDRY", "cp": "CV TEKNIK LAUNDRY"}]
    for n, s in zip(staff, pay):
        fixed.append({"day": 28, "amount": s, "desc": (lambda nm: lambda r, d: f"GAJI KARYAWAN - {nm}")(n), "cp": n})
    hotels = ["HOTEL MERAPI INDAH", "KOS PUTRI MELATI", "PT KLINIK SEHAT ABADI"]
    return {
        "ref": "SD", "base": 62_000_000, "growth": 0.01, "noise": 0.04, "cogs": 0.24,
        "channels": [
            {"k": 9, "share": 0.52, "days": "weekday", "desc": lambda r, d: "QRIS SETTLEMENT MERCHANT 9360"},
            {"k": 4, "share": 0.30, "desc": lambda r, d: "SETOR TUNAI CDM KETINTANG"},
            {"k": 3, "share": 0.18, "days": "weekday", "desc": lambda r, d: f"TRF DARI {r.choice(hotels)} INV LAUNDRY"},
        ],
        "fixed": fixed,
        "suppliers": [("BELANJA DETERJEN - TOKO KIMIA JAYA", "TOKO KIMIA JAYA"),
                      ("BELANJA PLASTIK - GROSIR PLASTIK SURYA", "GROSIR PLASTIK SURYA")],
        "supplier_k": 4,
    }


def plan_g(rng):
    staff = ["NGUYEN THI HOA", "LE VAN TUAN", "PHAM THI MAI", "HO VAN NAM", "VO THI LAN", "DANG MINH KHOA", "BUI THI THU"]
    pay = [6_600_000, 6_200_000, 5_900_000, 5_700_000, 5_400_000, 5_300_000, 4_900_000]
    fixed = [{"day": 1, "amount": 35_000_000, "desc": lambda r, d: "TIEN THUE NHA T{:02d}/2026 - 112 VO NGUYEN GIAP".format(d.month), "cp": "THUE NHA VO NGUYEN GIAP"},
             {"day": 18, "amount": 9_000_000, "var": 0.12, "desc": lambda r, d: "EVNCPC DA NANG TIEN DIEN", "cp": "EVN"},
             {"day": 18, "amount": 1_600_000, "var": 0.1, "desc": lambda r, d: "CAP NUOC DA NANG TIEN NUOC", "cp": "CTY CAP NUOC DA NANG"},
             {"day": 12, "amount": 495_000, "desc": lambda r, d: "VIETTEL INTERNET CAP QUANG", "cp": "VIETTEL"},
             {"day": 8, "amount": 6_000_000, "var": 0.2, "desc": lambda r, d: "THANH TOAN QUANG CAO - META PLATFORMS IRELAND LTD", "cp": "META PLATFORMS IRELAND LTD"},
             {"day": 20, "amount": lambda R, i: R * 0.06, "months": [7, 10], "desc": lambda r, d: "NOP THUE HO KINH DOANH QUY", "cp": "KHO BAC NHA NUOC"}]
    for n, s in zip(staff, pay):
        fixed.append({"day": 5, "amount": s, "desc": (lambda nm: lambda r, d: f"LUONG NHAN VIEN T{d.month:02d} - {nm}")(n), "cp": n})
    return {
        "ref": "SHN", "base": 255_000_000, "growth": 0.015, "noise": 0.03, "cogs": 0.46,
        "season": {6: 1.05, 7: 1.10, 8: 1.08, 9: 0.98, 10: 0.93},
        "channels": [
            {"k": 10, "share": 0.46, "desc": lambda r, d: "VIETQR NHAN TIEN BAN HANG"},
            {"k": 5, "share": 0.20, "days": "weekday", "desc": lambda r, d: "MERCHANT SETTLEMENT POS THE"},
            {"k": 4, "share": 0.16, "days": "weekday", "desc": lambda r, d: "GRAB PAYOUT GRABFOOD MERCHANT"},
            {"k": 2, "share": 0.06, "days": "weekday", "desc": lambda r, d: "SHOPEE FOOD PAYOUT"},
            {"k": 4, "share": 0.12, "desc": lambda r, d: "NOP TIEN MAT TAI CN HAI CHAU"},
        ],
        "fixed": fixed,
        "suppliers": [("NCC CA PHE HAT - CONG TY TNHH CA PHE TAY NGUYEN", "CONG TY TNHH CA PHE TAY NGUYEN"),
                      ("NCC SUA DUONG - CONG TY TNHH THUC PHAM MIEN TRUNG", "CONG TY TNHH THUC PHAM MIEN TRUNG"),
                      ("NCC BANH TRAI CAY - CHO HAN HANG HOA", "CHO HAN"),
                      ("NCC LY NHUA BAO BI - CONG TY TNHH BAO BI SONG HAN", "CONG TY TNHH BAO BI SONG HAN")],
        "supplier_k": 8,
    }


def plan_h(rng):
    fixed = [{"day": 1, "amount": 6_500, "desc": lambda r, d: "RENT PAYMENT - STALL 14 KAMUNING", "cp": "KAMUNING STALL RENT"},
             {"day": 15, "amount": 9_500, "desc": lambda r, d: "INSTAPAY SALARY - JOY DELA CRUZ", "cp": "JOY DELA CRUZ"},
             {"day": 22, "amount": 3_900, "var": 0.12, "desc": lambda r, d: "BILLS PAYMENT MERALCO", "cp": "MERALCO"},
             {"day": 22, "amount": 850, "var": 0.1, "desc": lambda r, d: "BILLS PAYMENT MAYNILAD", "cp": "MAYNILAD"},
             {"day": 10, "amount": 1_699, "desc": lambda r, d: "BILLS PAYMENT PLDT HOME FIBR", "cp": "PLDT"},
             {"day": 7, "amount": 10_800, "desc": lambda r, d: "BPI LOAN AMORTIZATION 0098-1422", "cp": "BPI"},
             {"day": 24, "amount": lambda R, i: R * 0.09, "months": [7, 10], "desc": lambda r, d: "BIR 2551Q PERCENTAGE TAX", "cp": "BIR"}]
    return {
        "ref": "PR", "base": 185_000, "growth": 0.005, "noise": 0.03, "cogs": 0.70,
        "season": {6: 0.97, 7: 0.95, 8: 0.95, 9: 0.98, 10: 1.04},
        "channels": [
            {"k": 9, "share": 0.44, "days": "weekday", "desc": lambda r, d: "GCASH QR SETTLEMENT"},
            {"k": 6, "share": 0.56, "desc": lambda r, d: "CASH DEPOSIT KAMUNING BRANCH"},
        ],
        "fixed": fixed,
        "suppliers": [("PURCHASE - PUREGOLD PRICE CLUB WHOLESALE", "PUREGOLD PRICE CLUB"),
                      ("PURCHASE - SUPPLIER SAN ROQUE TRADING", "SAN ROQUE TRADING"),
                      ("PURCHASE - COCA-COLA BEVERAGES PH", "COCA-COLA BEVERAGES PH")],
        "supplier_k": 6,
    }


PLANS = {"D": plan_d, "E": plan_e, "F": plan_f, "G": plan_g, "H": plan_h}
OPENING = {"D": 38_450.20, "E": 21_830_000.0, "F": 18_350_000.0, "G": 142_600_000.0, "H": 24_310.75}

# --------------------------------------------------------------------------------------
# receipts (supplier invoices; two of three paid by bank transfer)
# --------------------------------------------------------------------------------------
RECEIPT_PLANS = {
    "D": [("PRIMA FLOUR TRADING PTE LTD", "Blk 3015 Bedok North Ave 4 #01-12", [("Bread flour 25kg", 38.5), ("Cake flour 25kg", 41.0), ("Caster sugar 25kg", 46.8), ("Butter unsalted 5kg", 62.0)], 6),
          ("DAIRY FARMERS SUPPLY PTE LTD", "21 Senoko Loop", [("Fresh milk 2L", 4.6), ("Whipping cream 1L", 9.8), ("Cream cheese 2kg", 27.5), ("Eggs 30s tray", 8.9)], 7),
          ("SENG HUAT PACKAGING", "Blk 18 Woodlands Industrial Park", [("Paper bag kraft (500)", 38.0), ("Cake box 8in (100)", 54.0), ("Coffee cup 12oz (1000)", 96.0)], 9)],
    "E": [("(주)한빛푸드", "서울 마포구 성미산로 112", [("국내산 돼지목살 5kg", 92_000), ("쌀 20kg", 64_000), ("참기름 1.8L", 38_000), ("양파 15kg", 24_000)], 6),
          ("망원청과", "서울 마포구 망원로 61", [("대파 1단", 4_500), ("애호박 10개", 18_000), ("깻잎 1kg", 22_000), ("청양고추 2kg", 26_000)], 8),
          ("(주)그린팩", "경기 고양시 덕양구 화신로 22", [("배달용기 대 (200)", 48_000), ("비닐봉투 (500)", 31_000), ("수저세트 (500)", 42_000)], 9)],
    "F": [("TOKO KIMIA JAYA", "Jl. Ketintang Baru No. 18, Surabaya", [("Deterjen cair 20L", 285_000), ("Pewangi laundry 20L", 310_000), ("Pemutih 5L", 72_000), ("Softener 20L", 265_000)], 6),
          ("GROSIR PLASTIK SURYA", "Pasar Wonokromo Blok B-31", [("Plastik laundry 40x60 (1 bal)", 185_000), ("Hanger plastik (1 lusin)", 36_000), ("Label nota (10 pak)", 45_000)], 8),
          ("AGEN GAS PERTAMINA", "Jl. Gayungan PTT No. 4", [("LPG 12kg", 215_000), ("LPG 50kg", 860_000)], 9)],
    "G": [("CONG TY TNHH CA PHE TAY NGUYEN", "45 Le Duan, Buon Ma Thuot", [("Ca phe Robusta rang xay 5kg", 1_150_000), ("Ca phe Arabica rang 2kg", 980_000), ("Ca phe Culi 2kg", 640_000)], 6),
          ("CONG TY TNHH THUC PHAM MIEN TRUNG", "88 Dien Bien Phu, Da Nang", [("Sua dac Ong Tho (thung 48)", 1_320_000), ("Sua tuoi 1L (thung 12)", 410_000), ("Duong cat 50kg", 1_050_000)], 8),
          ("CHO HAN HANG HOA", "Cho Han, 119 Tran Phu, Da Nang", [("Cam sanh 10kg", 260_000), ("Chanh day 5kg", 175_000), ("Dua tuoi 30 trai", 300_000)], 9)],
    "H": [("PUREGOLD PRICE CLUB", "Kamuning Branch, Quezon City", [("Rice 25kg sack", 1_350.0), ("Canned sardines (100)", 1_890.0), ("Instant noodles (case of 72)", 720.0), ("Cooking oil 1L x12", 1_260.0)], 6),
          ("SAN ROQUE TRADING", "Mabini St, Kamuning, QC", [("Coffee 3-in-1 (box 50)", 380.0), ("Laundry soap bar (case)", 840.0), ("Shampoo sachet (box 144)", 720.0)], 8),
          ("COCA-COLA BEVERAGES PH", "Edsa Diliman Sales Office", [("Coke 1.5L (case 12)", 780.0), ("Sprite 1.5L (case 12)", 760.0), ("Royal 1.5L (case 12)", 760.0)], 9)],
}

RECEIPT_TEXT = {
    "SG": {"no": "Invoice No", "date": "Date", "cust": "Bill to", "total": "TOTAL", "paid": "Paid by FAST transfer", "cash": "Paid in cash", "thanks": "Thank you"},
    "KR": {"no": "거래명세서 No", "date": "일자", "cust": "공급받는자", "total": "합계금액", "paid": "계좌이체 결제", "cash": "현금 결제", "thanks": "감사합니다"},
    "ID": {"no": "No. Nota", "date": "Tanggal", "cust": "Pelanggan", "total": "TOTAL", "paid": "TRANSFER BANK", "cash": "TUNAI", "thanks": "TERIMA KASIH"},
    "VN": {"no": "So HD", "date": "Ngay", "cust": "Khach hang", "total": "TONG CONG", "paid": "Chuyen khoan", "cash": "Tien mat", "thanks": "Cam on quy khach"},
    "PH": {"no": "Sales Invoice No", "date": "Date", "cust": "Sold to", "total": "TOTAL AMOUNT", "paid": "Paid via InstaPay", "cash": "Paid in cash", "thanks": "Thank you, come again"},
}

BANK_DESC = {
    "SG": lambda m: (f"FAST TRF SUPPLIER - {m}", m),
    "KR": lambda m: (f"납품대금 {m}", m),
    "ID": lambda m: (f"BELANJA - {m}", m),
    "VN": lambda m: (f"NCC THANH TOAN HANG - {m}", m),
    "PH": lambda m: (f"PURCHASE - {m}", m),
}


def plan_receipts(cid: str, rng: random.Random) -> list[dict]:
    case = CASES[cid]
    cur = case["currency"]
    out = []
    for i, (merchant, addr, items, month) in enumerate(RECEIPT_PLANS[cid]):
        d = rng.choice([x for x in days_in_month(2026, month) if x.weekday() < 5])
        rows = []
        for name, price in items:
            q = rng.randint(2, 8) if price * 8 < (500 if cur in ("SGD", "PHP") else 5_000_000) else rng.randint(1, 3)
            rows.append({"description": name, "qty": q, "unit_price": price, "amount": round(q * price, 2)})
        total = round(sum(r["amount"] for r in rows), 2)
        paid = i < 2
        bd, bcp = BANK_DESC[case["country"]](merchant)
        out.append({"filename": f"receipt_{i + 1:02d}.jpg", "merchant": merchant, "addr": addr, "date": d,
                    "receipt_number": f"{merchant[:2].upper() if merchant[:2].isascii() else 'INV'}-{rng.randint(1000, 9999)}",
                    "currency": cur, "total": total, "items": rows, "paid_by_transfer": paid, "bank_desc": bd, "bank_cp": bcp})
    return out


def render_receipt(cid: str, rec: dict, out: Path, seed: int) -> dict:
    case = CASES[cid]
    T = RECEIPT_TEXT[case["country"]]
    cur = rec["currency"]
    kr = case["country"] == "KR"
    fn = KR_FONT if kr else "helv"
    f_n, f_b, f_big = font(fn, 21), font(fn, 22), font(fn, 28)
    lines: list[tuple[str, str, object]] = [(rec["merchant"], "", f_big), (rec["addr"], "", f_n), ("---", "", f_n),
                                            (T["no"], rec["receipt_number"], f_n), (T["date"], dfmt(rec["date"], case["country"]), f_n),
                                            (T["cust"], case["business_name"], f_n), ("---", "", f_n)]
    for it in rec["items"]:
        lines.append((it["description"], "", f_n))
        lines.append((f"   {it['qty']} x {money(it['unit_price'], cur)}", money(it["amount"], cur), f_n))
    lines.append(("---", "", f_n))
    lines.append((T["total"], f"{cur} {money(rec['total'], cur)}", f_b))
    total_idx = len(lines) - 1
    lines.append((T["paid"] if rec["paid_by_transfer"] else T["cash"], "", f_n))
    lines.append(("---", "", f_n))
    lines.append((T["thanks"], "", f_b))
    width, lh = 600, 34
    img = Image.new("RGB", (width, 80 + lh * len(lines) + 60), (247, 244, 234))
    d = ImageDraw.Draw(img)
    y, boxes = 40, []
    for left, right, f in lines:
        if left == "---":
            d.line([20, y + lh // 2, width - 20, y + lh // 2], fill=(90, 90, 95), width=2)
        elif not right and f is f_big or (not right and left in (T["thanks"],)):
            tw, _ = text_size(d, left, f)
            d.text(((width - tw) // 2, y), left, font=f, fill=(35, 35, 40))
        else:
            d.text((22, y), left, font=f, fill=(35, 35, 40))
            if right:
                tw, _ = text_size(d, right, f)
                d.text((width - 22 - tw, y), right, font=f, fill=(35, 35, 40))
        boxes.append([14, y - 2, width - 14, y + lh - 2])
        y += lh + (8 if f is f_big else 0)
    img, mb = photo_effect(img, seed=seed, pad=50)
    W, H = img.size
    img = watermark(img, scale=0.8)
    save_jpg(img, out)
    return {"total_bbox": norm_bbox(*mb(boxes[total_idx]), W, H), "image_size": [W, H]}


# --------------------------------------------------------------------------------------
# premises
# --------------------------------------------------------------------------------------
STORE = {
    "D": ("KOPI & CRUMB", "Bakehouse • Kopi • Cakes", (60, 45, 35), (245, 225, 190), (215, 195, 165)),
    "E": ("온기식당", "가정식 백반 · 제육 · 된장찌개", (40, 70, 60), (250, 245, 230), (200, 190, 170)),
    "F": ("LAUNDRY KILAT BERSIH", "Cuci • Setrika • Kiloan • Express 6 Jam", (20, 100, 170), (255, 255, 255), (225, 235, 240)),
    "G": ("GIÓ BIỂN COFFEE", "Cà phê • Sinh tố • Bánh ngọt", (25, 90, 120), (255, 240, 200), (240, 230, 210)),
    "H": ("ALING NENA'S SARI-SARI STORE", "Load • Softdrinks • Grocery • GCash", (200, 40, 40), (255, 240, 120), (220, 215, 200)),
}


def premises_front(cid: str, seed: int, out: Path) -> None:
    r = random.Random(seed)
    name, tag, bg, fg, wall = STORE[cid]
    fnt = KR_FONT if cid == "E" else ("unicode" if cid == "G" else "sans_black")
    img = Image.new("RGB", (PH_W, PH_H), (200, 220, 240))
    _gradient(img, (140, 185, 230), (215, 230, 245), 0, 560)
    _gradient(img, (150, 150, 145), (110, 110, 105), 560, PH_H)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 200, 170, 620], fill=(190, 190, 185))
    d.rectangle([1230, 200, PH_W, 620], fill=(185, 175, 165))
    d.rectangle([170, 150, 1230, 640], fill=wall)
    _sign(d, (220, 180, 1180, 290), name, bg, fg, fnt=fnt)
    tf = font(KR_FONT if cid == "E" else "sans_bold", 26)
    tw, _ = text_size(d, tag, tf)
    d.rectangle([170, 300, 1230, 345], fill=tuple(max(0, c - 25) for c in bg))
    d.text((700 - tw / 2, 306), tag, font=tf, fill=fg)
    # glass front
    d.rectangle([230, 360, 1170, 630], fill=(70, 85, 95))
    for x in range(230, 1170, 235):
        d.rectangle([x, 360, x + 6, 630], fill=(40, 40, 45))
    if cid == "F":  # washing machines through the glass
        for i in range(6):
            x = 260 + i * 150
            d.rounded_rectangle([x, 430, x + 120, 610], radius=10, fill=(235, 235, 235))
            d.ellipse([x + 20, 480, x + 100, 560], fill=(120, 160, 200), outline=(60, 60, 60), width=4)
    elif cid in ("D", "G"):  # counter, display and chairs
        d.rectangle([260, 520, 760, 630], fill=(150, 105, 70))
        _shelf_goods(d, r, (270, 380, 750, 515), rows=2, cols=9)
        for i in range(4):
            x = 820 + i * 85
            d.ellipse([x, 500, x + 60, 530], fill=(120, 80, 50))
            d.rectangle([x + 27, 530, x + 33, 610], fill=(60, 45, 35))
    elif cid == "E":
        for i in range(4):
            x = 270 + i * 225
            d.rectangle([x, 520, x + 170, 540], fill=(160, 120, 80))
            d.rectangle([x + 10, 540, x + 20, 620], fill=(90, 70, 50))
            d.rectangle([x + 150, 540, x + 160, 620], fill=(90, 70, 50))
        for i in range(6):
            d.ellipse([300 + i * 140, 380, 340 + i * 140, 420], fill=(250, 220, 160))
    else:
        _shelf_goods(d, r, (250, 380, 1150, 620), rows=4, cols=16)
    d.rectangle([0, 640, PH_W, 660], fill=(190, 185, 175))
    d.rectangle([0, 660, PH_W, 680], fill=(210, 205, 195))
    for i in range(3):
        d.ellipse([60 + i * 30, 520 - i * 20, 150 + i * 30, 610 - i * 20], fill=(70, 140 + i * 10, 70))
    img = _finish(img, seed)
    img = watermark(img)
    save_jpg(img, out)


def premises_interior(cid: str, seed: int, out: Path) -> None:
    r = random.Random(seed)
    name, _, bg, fg, _ = STORE[cid]
    fnt = KR_FONT if cid == "E" else ("unicode" if cid == "G" else "sans_black")
    img = Image.new("RGB", (PH_W, PH_H), (230, 225, 215))
    _gradient(img, (242, 236, 225), (222, 214, 200), 0, 620)
    _gradient(img, (170, 150, 125), (120, 105, 90), 620, PH_H)
    d = ImageDraw.Draw(img)
    _sign(d, (460, 40, 940, 115), name, bg, fg, size=34, fnt=fnt)
    d.rectangle([60, 150, 1340, 600], fill=(130, 95, 65))
    _shelf_goods(d, r, (80, 170, 1320, 590), rows=4, cols=22)
    d.rectangle([120, 640, 1100, 830], fill=(150, 105, 70))
    d.rectangle([120, 640, 1100, 662], fill=(185, 140, 95))
    d.rectangle([900, 560, 1040, 640], fill="white", outline=(30, 30, 30), width=3)
    for yy in range(570, 630, 8):
        for xx in range(910, 1030, 8):
            if r.random() < 0.5:
                d.rectangle([xx, yy, xx + 6, yy + 6], fill=(20, 20, 20))
    qr = {"D": "PayNow / SGQR", "E": "제로페이", "F": "QRIS", "G": "VietQR", "H": "GCash"}[cid]
    d.text((905, 645), qr, font=font(KR_FONT if cid == "E" else "sans_bold", 20), fill=(250, 250, 250))
    img = _finish(img, seed)
    img = watermark(img)
    save_jpg(img, out)


# --------------------------------------------------------------------------------------
# bank statement renderer (same layout as gen_bank.render_statement; one font for every script)
# --------------------------------------------------------------------------------------
LABELS = {
    "en": {"title": "STATEMENT OF ACCOUNT", "subtitle": "Business Current Account • e-Statement", "cols": ["Date", "Reference", "Description", "Withdrawal", "Deposit", "Balance"],
           "opening": "BALANCE B/F", "closing": "BALANCE C/F", "holder": "Account Name", "acct": "Account No.", "period": "Statement Period",
           "currency": "Currency", "branch": "Branch", "generated": "Generated", "page": "Page {p} of {n}",
           "footer": "This is a computer-generated statement and does not require a signature.", "cont": "(continued)"},
    "ko": {"title": "입출금 거래내역 조회", "subtitle": "기업자유예금 • 인터넷뱅킹 발급", "cols": ["거래일자", "거래번호", "적요", "출금", "입금", "잔액"],
           "opening": "이월잔액", "closing": "기말잔액", "holder": "예금주", "acct": "계좌번호", "period": "조회기간", "currency": "통화",
           "branch": "관리점", "generated": "발급일시", "page": "{p} / {n} 페이지", "footer": "본 거래내역은 인터넷뱅킹에서 발급되었으며 서명 없이 유효합니다.",
           "cont": "(계속)"},
    "id": {"title": "LAPORAN MUTASI REKENING", "subtitle": "Rekening Giro Usaha • Ekspor dari aplikasi mobile banking",
           "cols": ["Tanggal", "No. Ref", "Keterangan", "Debit", "Kredit", "Saldo"], "opening": "SALDO AWAL", "closing": "SALDO AKHIR",
           "holder": "Nama Pemilik", "acct": "No. Rekening", "period": "Periode", "currency": "Mata Uang", "branch": "Kantor Cabang",
           "generated": "Dicetak", "page": "Halaman {p} dari {n}", "footer": "Dokumen ini dibuat secara elektronik dan sah tanpa tanda tangan.",
           "cont": "(lanjutan)"},
    "vi": {"title": "SAO KÊ TÀI KHOẢN / ACCOUNT STATEMENT", "subtitle": "Tài khoản thanh toán hộ kinh doanh • Xuất từ ngân hàng số",
           "cols": ["Ngày GD", "Số tham chiếu", "Diễn giải", "Ghi nợ", "Ghi có", "Số dư"], "opening": "SỐ DƯ ĐẦU KỲ", "closing": "SỐ DƯ CUỐI KỲ",
           "holder": "Chủ tài khoản", "acct": "Số tài khoản", "period": "Kỳ sao kê", "currency": "Loại tiền", "branch": "Chi nhánh",
           "generated": "Ngày xuất", "page": "Trang {p} / {n}", "footer": "Sao kê điện tử, không cần chữ ký. / Electronic statement, no signature required.",
           "cont": "(tiếp theo)"},
}
BRANCH = {"D": "Tampines Central", "E": "마포지점", "F": "KCP Ketintang, Surabaya", "G": "CN Hai Chau, Da Nang", "H": "Kamuning Branch, Quezon City"}
PAGE_W, PAGE_H = A4
MARGIN, ROW_H, ROWS_FIRST, ROWS_NEXT = 36, 15.5, 32, 42
COL_W = [52, 70, 193, 68, 68, 72]


def render_statement(cid: str, out_pdf: Path, txs: list[dict], opening: float, closing: float) -> dict:
    _register_fonts()
    case = CASES[cid]
    lang = {"SG": "en", "PH": "en", "KR": "ko", "ID": "id", "VN": "vi"}[case["country"]]
    L = LABELS[lang]
    cur, country = case["currency"], case["country"]
    ps, pe = PERIOD
    lines = [("open", None)] + [("tx", t) for t in txs] + [("close", None)]
    pages: list[list] = [[]]
    cap, used = ROWS_FIRST, 0
    for item in lines:
        if used + 1 > cap:
            pages.append([])
            cap, used = ROWS_NEXT, 0
        pages[-1].append(item)
        used += 1
    n = len(pages)
    c = rl_canvas.Canvas(str(out_pdf), pagesize=A4, invariant=1)
    c.setTitle(f"{case['bank_name']} - statement - {case['account_holder']}")
    c.setAuthor(case["bank_name"])
    c.setSubject("SYNTHETIC DEMO DATA")
    res = {"pages": n, "rows": [], "sections": [{}]}
    xs = [MARGIN]
    for w in COL_W[:-1]:
        xs.append(xs[-1] + w)

    def wm():
        c.saveState()
        c.setFillGray(0.86)
        c.setFont("Helvetica-Bold", 42)
        c.translate(PAGE_W / 2, PAGE_H / 2)
        c.rotate(35)
        for dy in (-60, 160, -280):
            c.drawCentredString(0, dy, WATERMARK)
        c.restoreState()

    def header(pi):
        y = PAGE_H - MARGIN
        c.setFillColorRGB(*case["color"])
        c.rect(MARGIN, y - 22, 22, 22, stroke=0, fill=1)
        c.setFillColorRGB(1, 1, 1)
        c.setFont(FONT, 13)
        c.drawCentredString(MARGIN + 11, y - 16, case["bank_short"][0])
        c.setFillColorRGB(0.1, 0.1, 0.1)
        c.setFont(FONT, 14)
        c.drawString(MARGIN + 28, y - 16, case["bank_name"])
        c.setFont(FONT, 8)
        c.setFillGray(0.35)
        c.drawRightString(PAGE_W - MARGIN, y - 10, L["page"].format(p=pi + 1, n=n))
        c.drawRightString(PAGE_W - MARGIN, y - 20, f"{L['generated']}: {dfmt(GENERATED_ON, country)} 10:02")
        y -= 30
        c.setStrokeGray(0.6)
        c.line(MARGIN, y, PAGE_W - MARGIN, y)
        if pi == 0:
            y -= 18
            c.setFillGray(0.1)
            c.setFont(FONT, 12)
            c.drawString(MARGIN, y, L["title"])
            c.setFont(FONT, 8)
            c.setFillGray(0.4)
            c.drawString(MARGIN, y - 11, L["subtitle"])
            y -= 30
            left = [(L["holder"], case["account_holder"]), (L["acct"], case["account_masked"]), (L["branch"], BRANCH[cid]), (L["currency"], cur)]
            right = [(L["period"], f"{dfmt(ps, country)} - {dfmt(pe, country)}"), (L["opening"], f"{cur} {money(opening, cur)}"),
                     (L["closing"], f"{cur} {money(closing, cur)}"), ("Statement ID", f"ST-{pe:%Y%m}-{sum(ord(ch) * (i + 1) for i, ch in enumerate(case['account_holder'])) % 100000:05d}")]
            c.setFillGray(0.95)
            c.rect(MARGIN, y - 52, PAGE_W - 2 * MARGIN, 60, stroke=0, fill=1)
            yy = y - 4
            for (k, v), (k2, v2) in zip(left, right):
                c.setFillGray(0.4)
                c.setFont(FONT, 7.5)
                c.drawString(MARGIN + 8, yy, k)
                c.drawString(MARGIN + 270, yy, k2)
                c.setFillGray(0.05)
                c.setFont(FONT, 8)
                c.drawString(MARGIN + 95, yy, v)
                c.drawString(MARGIN + 365, yy, v2)
                yy -= 13
            y -= 66
        else:
            y -= 14
            c.setFillGray(0.25)
            c.setFont(FONT, 9)
            c.drawString(MARGIN, y, f"{L['title']} {L['cont']}")
            c.setFont(FONT, 7.5)
            c.drawString(MARGIN + 250, y, f"{case['account_holder']}  •  {case['account_masked']}  •  {cur}")
            y -= 12
        y -= 6
        c.setFillGray(0.20)
        c.rect(MARGIN, y - ROW_H, PAGE_W - 2 * MARGIN, ROW_H, stroke=0, fill=1)
        c.setFillColorRGB(1, 1, 1)
        c.setFont(FONT, 7.5)
        base = y - ROW_H + 4.5
        for j in range(3):
            c.drawString(xs[j] + 3, base, L["cols"][j])
        for j in range(3, 6):
            c.drawRightString(xs[j] + COL_W[j] - 3, base, L["cols"][j])
        return y - ROW_H

    def footer():
        c.setFont(FONT, 6.5)
        c.setFillGray(0.45)
        c.drawString(MARGIN, MARGIN - 8, L["footer"])
        c.drawRightString(PAGE_W - MARGIN, MARGIN - 8, WATERMARK)
        c.setStrokeGray(0.7)
        c.line(MARGIN, MARGIN + 2, PAGE_W - MARGIN, MARGIN + 2)

    def bbox(y_top):
        return norm_bbox(MARGIN, PAGE_H - y_top, PAGE_W - MARGIN, PAGE_H - (y_top - ROW_H), PAGE_W, PAGE_H)

    for pi, page in enumerate(pages):
        wm()
        y = header(pi)
        shade = False
        for kind, t in page:
            base = y - ROW_H + 4.5
            if kind in ("open", "close"):
                c.setFillGray(0.90)
                c.rect(MARGIN, y - ROW_H, PAGE_W - 2 * MARGIN, ROW_H, stroke=0, fill=1)
                c.setFillGray(0.05)
                c.setFont(FONT, 7.5)
                c.drawString(xs[0] + 3, base, dfmt(ps if kind == "open" else pe, country))
                c.drawString(xs[2] + 3, base, L["opening"] if kind == "open" else L["closing"])
                c.setFont("Courier-Bold", 7.5)
                c.drawRightString(xs[5] + COL_W[5] - 3, base, money(opening if kind == "open" else closing, cur))
                key = "opening" if kind == "open" else "closing"
                res["sections"][0][f"{key}_bbox"] = bbox(y)
                res["sections"][0][f"{key}_page"] = pi + 1
                y -= ROW_H
                continue
            if shade:
                c.setFillGray(0.965)
                c.rect(MARGIN, y - ROW_H, PAGE_W - 2 * MARGIN, ROW_H, stroke=0, fill=1)
            shade = not shade
            c.setFillGray(0.08)
            c.setFont(FONT, 7.2)
            c.drawString(xs[0] + 3, base, dfmt(t["date"], country))
            c.setFillGray(0.4)
            c.setFont("Courier", 6.6)
            c.drawString(xs[1] + 3, base, t["ref"])
            c.setFillGray(0.08)
            c.setFont(FONT, 7.2)
            desc = t["description"]
            while pdfmetrics.stringWidth(desc, FONT, 7.2) > COL_W[2] - 6 and len(desc) > 4:
                desc = desc[:-1]
            if desc != t["description"]:
                t["description"] = desc  # ground truth records what is printed
            c.drawString(xs[2] + 3, base, desc)
            c.setFont("Courier", 7.2)
            if t["debit"]:
                c.drawRightString(xs[3] + COL_W[3] - 3, base, money(t["debit"], cur))
            if t["credit"]:
                c.drawRightString(xs[4] + COL_W[4] - 3, base, money(t["credit"], cur))
            c.setFont("Courier-Bold", 7.2)
            c.drawRightString(xs[5] + COL_W[5] - 3, base, money(t["balance_after"], cur))
            res["rows"].append({"page": pi + 1, "bbox": bbox(y), "tx": t})
            y -= ROW_H
        footer()
        c.showPage()
    c.save()
    return res


# --------------------------------------------------------------------------------------
# supporting documents (registration, tax) - born-digital one-pagers
# --------------------------------------------------------------------------------------


def doc_pdf(path: Path, authority: str, title: str, subtitle: str, fields: list[tuple[str, str]], paras: list[str],
            table: list[tuple[str, str]] | None = None, color=(0.15, 0.25, 0.45), doc_title: str | None = None) -> int:
    _register_fonts()
    path.parent.mkdir(parents=True, exist_ok=True)
    c = rl_canvas.Canvas(str(path), pagesize=A4, invariant=1)
    c.setTitle(doc_title or title)
    c.setAuthor(authority)
    c.setSubject("SYNTHETIC DEMO DATA")
    c.saveState()
    c.setFillGray(0.88)
    c.setFont("Helvetica-Bold", 40)
    c.translate(PAGE_W / 2, PAGE_H / 2)
    c.rotate(35)
    c.drawCentredString(0, 0, WATERMARK)
    c.drawCentredString(0, -230, WATERMARK)
    c.restoreState()
    y = PAGE_H - 50
    c.setFillColorRGB(*color)
    c.rect(40, y - 30, PAGE_W - 80, 34, stroke=0, fill=1)
    c.setFillColorRGB(1, 1, 1)
    c.setFont(FONT, 12)
    c.drawString(52, y - 19, authority)
    y -= 70
    c.setFillGray(0.05)
    c.setFont(FONT, 17)
    c.drawCentredString(PAGE_W / 2, y, title)
    if subtitle:
        c.setFont(FONT, 10)
        c.setFillGray(0.35)
        c.drawCentredString(PAGE_W / 2, y - 18, subtitle)
    y -= 50
    c.setStrokeGray(0.6)
    c.rect(48, y - 22 * len(fields) - 8, PAGE_W - 96, 22 * len(fields) + 18, stroke=1, fill=0)
    yy = y - 8
    for k, v in fields:
        c.setFillGray(0.4)
        c.setFont(FONT, 9)
        c.drawString(60, yy, k)
        c.setFillGray(0.05)
        c.setFont(FONT, 10)
        c.drawString(250, yy, v)
        yy -= 22
    y = yy - 24
    if table:
        c.setFont(FONT, 10)
        for k, v in table:
            c.setFillGray(0.1)
            c.drawString(60, y, k)
            c.drawRightString(PAGE_W - 60, y, v)
            c.setStrokeGray(0.85)
            c.line(56, y - 5, PAGE_W - 56, y - 5)
            y -= 19
        y -= 14
    c.setFillGray(0.2)
    c.setFont(FONT, 9)
    for p in paras:
        words, line = p.split(" "), ""
        for w in words:
            if pdfmetrics.stringWidth(line + " " + w, FONT, 9) > PAGE_W - 120:
                c.drawString(60, y, line.strip())
                y -= 13
                line = ""
            line += " " + w
        c.drawString(60, y, line.strip())
        y -= 20
    c.setFont(FONT, 7)
    c.setFillGray(0.45)
    c.drawString(40, 34, f"{WATERMARK} - fictional document generated for the LedgerLens demo. Not issued by {authority}.")
    c.showPage()
    c.save()
    return 1


def supporting_docs(cid: str, out_dir: Path, revs: list[float] | None = None) -> list[dict]:
    """Returns manifest entries. revs: monthly business inflow May-Oct (for D-H) used for consistent tax figures."""
    out: list[dict] = []

    def add(fn, kind, desc, **kw):
        pages = doc_pdf(out_dir / fn, **kw)
        out.append({"filename": fn, "doc_type": "other", "declared_kind": kind, "pages": pages, "ground_truth": None,
                    "description": desc, "supporting": True})

    if cid == "D":
        c = CASES["D"]
        add("acra_bizfile_business_profile.pdf", "business_registration", "ACRA Bizfile business profile",
            authority="Accounting and Corporate Regulatory Authority (ACRA)", title="BUSINESS PROFILE (SOLE PROPRIETORSHIP)",
            subtitle="Bizfile • Unique Entity Number 53418827K",
            fields=[("Business name", c["business_name"]), ("Unique Entity Number (UEN)", "53418827K"), ("Registration date", "16/08/2021"),
                    ("Status", "Live"), ("Principal activity", "10712 Manufacture of cakes and pastries; 56123 Cafes"),
                    ("Registered address", "Blk 201 Tampines St 21 #01-1134 Singapore 520201"), ("Owner", f"{c['owner']} (S****421J)")],
            paras=["This business profile is generated from Bizfile records of the Accounting and Corporate Regulatory Authority."])
        fy = [("FY2024", 392_000, 0.255), ("FY2025", 446_000, 0.27)]
        add("iras_notice_of_assessment_YA2026.pdf", "tax_assessment", "IRAS Notice of Assessment, Year of Assessment 2026",
            authority="Inland Revenue Authority of Singapore (IRAS)", title="NOTICE OF ASSESSMENT", subtitle="Year of Assessment 2026 (income year 2025)",
            fields=[("Name", c["owner"]), ("Tax reference", "S****421J"), ("Date of notice", "18/06/2026"), ("Year of assessment", "2026")],
            table=[("Trade income - KOPI & CRUMB BAKEHOUSE", "S$ 120,420.00"), ("Less: personal reliefs", "S$ (18,000.00)"),
                   ("Chargeable income", "S$ 102,420.00"), ("Tax payable", "S$ 6,839.40"), ("GIRO instalments", "12 x S$ 569.95")],
            paras=["This Notice of Assessment is issued under the Income Tax Act 1947. Payment by GIRO instalments as arranged."])
        for label, rev, margin in fy:
            yr = label[2:]
            cogs = round(rev * 0.29)
            staff = round(rev * 0.24)
            rent = 81_600
            other = round(rev * 0.11)
            profit = rev - cogs - staff - rent - other
            add(f"financial_statements_{label}.pdf", "financial_statement", f"Unaudited financial statements {label}",
                authority="KOPI & CRUMB BAKEHOUSE", title=f"FINANCIAL STATEMENTS FOR THE YEAR ENDED 31 DECEMBER {yr}",
                subtitle="Profit and Loss and Statement of Financial Position (unaudited, prepared by the owner)",
                fields=[("Business", "KOPI & CRUMB BAKEHOUSE"), ("UEN", "53418827K"), ("Financial year", f"01/01/{yr} - 31/12/{yr}")],
                table=[("Revenue", f"S$ {rev:,.2f}"), ("Cost of ingredients and packaging", f"S$ ({cogs:,.2f})"), ("Staff costs incl. CPF", f"S$ ({staff:,.2f})"),
                       ("Rent", f"S$ ({rent:,.2f})"), ("Utilities and other expenses", f"S$ ({other:,.2f})"), ("Net profit", f"S$ {profit:,.2f}"),
                       ("Cash and bank (Statement of Financial Position)", f"S$ {round(profit * 0.45):,.2f}"), ("Equipment, net", f"S$ {58_000 if yr == '2024' else 51_500:,.2f}"),
                       ("Borrowings", "S$ 0.00")],
                paras=["Prepared from the business bank account and sales records. Not audited."], color=(0.35, 0.25, 0.15))
    elif cid == "E":
        c = CASES["E"]
        h1 = round((revs[0] + revs[1]) * 3 / 1.1) if revs else 190_000_000
        add("사업자등록증.pdf", "business_registration", "사업자등록증 (business registration certificate)",
            authority="국세청 (National Tax Service)", title="사 업 자 등 록 증", subtitle="(일반과세자) 사업자등록증",
            fields=[("등록번호", "214-08-63519"), ("상호", c["business_name"]), ("대표자", c["owner"]), ("개업연월일", "2023년 03월 02일"),
                    ("사업장 소재지", "서울특별시 마포구 망원로 47, 1층"), ("업태 / 종목", "음식점업 / 한식 일반 음식점업")],
            paras=["위 사업자등록증은 부가가치세법에 따라 발급되었습니다. 2023년 03월 06일 마포세무서장"], color=(0.15, 0.35, 0.30))
        add("부가가치세_과세표준증명.pdf", "tax_assessment", "부가가치세 과세표준증명 (VAT tax base certificate)",
            authority="국세청 홈택스 (Hometax)", title="부가가치세 과세표준증명", subtitle="2026년 1기 (2026.01.01 ~ 2026.06.30)",
            fields=[("상호", c["business_name"]), ("사업자등록번호", "214-08-63519"), ("대표자", c["owner"]), ("발급일", "2026년 11월 03일")],
            table=[("과세기간", "2026년 1기 확정"), ("매출 과세표준", f"{h1:,}원"), ("납부세액", "1,850,000원"), ("신고일", "2026.07.24")],
            paras=["위의 과세표준은 사업자가 신고한 부가가치세 신고 내용에 따른 것입니다."], color=(0.15, 0.35, 0.30))
        add("납세증명서.pdf", "tax_clearance", "납세증명서 (tax payment certificate)",
            authority="국세청 (National Tax Service)", title="납세증명서", subtitle="국세 체납액 없음 (지방세 납세증명 별도)",
            fields=[("성명(상호)", f"{c['owner']} ({c['business_name']})"), ("사업자등록번호", "214-08-63519"), ("유효기간", "2026.11.03 ~ 2026.12.02"), ("증명서 용도", "금융기관 제출용")],
            paras=["위 사람은 발급일 현재 국세 체납액이 없음을 증명합니다. 마포세무서장"], color=(0.15, 0.35, 0.30))
    elif cid in ("A", "F"):
        name, owner, nib, since, kbli, addr = (
            ("Warung Ibu Sari", "SARI DEWI", "9120301844721", "08 Maret 2021", "47111 Perdagangan eceran berbagai macam barang (warung)",
             "Jl. Ciledug Raya Gg. 4 No. 12, Kebayoran Lama, Jakarta Selatan") if cid == "A" else
            ("Laundry Kilat Bersih", "RUDI HARTONO", "2202110477816", "21 Februari 2022", "96011 Jasa binatu (laundry)",
             "Jl. Ketintang Baru No. 7, Gayungan, Surabaya"))
        npwp = "71.384.229.4-013.000" if cid == "A" else "84.112.903.7-609.000"
        add("nib_oss.pdf", "business_registration", "NIB (Nomor Induk Berusaha) from OSS",
            authority="Kementerian Investasi / BKPM - Online Single Submission (OSS)", title="NOMOR INDUK BERUSAHA (NIB)",
            subtitle="Perizinan Berusaha Berbasis Risiko - Usaha Mikro",
            fields=[("NIB", f"{nib[:4]} {nib[4:8]} {nib[8:12]} {nib[12:]}"), ("Nama pelaku usaha", owner), ("Nama usaha", name), ("Tanggal terbit", since),
                    ("KBLI", kbli), ("Alamat usaha", addr), ("Skala usaha", "Mikro")],
            paras=["NIB ini berlaku sebagai identitas berusaha, Angka Pengenal Impor dan hak akses kepabeanan sesuai ketentuan OSS."], color=(0.05, 0.38, 0.62))
        add("npwp_surat_keterangan_terdaftar.pdf", "tax_registration", "NPWP - Surat Keterangan Terdaftar",
            authority="Direktorat Jenderal Pajak (DJP)", title="SURAT KETERANGAN TERDAFTAR", subtitle="Nomor Pokok Wajib Pajak (NPWP)",
            fields=[("NPWP", npwp), ("Nama wajib pajak", owner), ("Alamat", addr), ("Tanggal terdaftar", since), ("Status", "Wajib Pajak Orang Pribadi - UMKM PP 55/2022")],
            paras=["Surat keterangan ini diterbitkan sebagai bukti bahwa Wajib Pajak telah terdaftar dan memiliki NPWP."], color=(0.95, 0.65, 0.10))
    elif cid in ("B", "G"):
        name, owner, mst, since, addr, trade = (
            ("Hộ kinh doanh Nguyễn Thị Linh", "Nguyễn Thị Linh", "8574612093", "01/06/2022", "Phường 12, Quận Tân Bình, TP. Hồ Chí Minh",
             "Bán lẻ quần áo qua sàn thương mại điện tử") if cid == "B" else
            ("Hộ kinh doanh Cà phê Gió Biển", "Trần Văn Minh", "0401882657", "05/11/2021", "112 Võ Nguyên Giáp, Phường Phước Mỹ, Quận Sơn Trà, Đà Nẵng",
             "Dịch vụ phục vụ đồ uống (cà phê)"))
        add("giay_chung_nhan_dang_ky_ho_kinh_doanh.pdf", "business_registration", "Giấy chứng nhận đăng ký hộ kinh doanh",
            authority="Ủy ban nhân dân quận - Phòng Tài chính - Kế hoạch", title="GIẤY CHỨNG NHẬN ĐĂNG KÝ HỘ KINH DOANH",
            subtitle="Cộng hòa Xã hội Chủ nghĩa Việt Nam - Độc lập - Tự do - Hạnh phúc",
            fields=[("Tên hộ kinh doanh", name), ("Đại diện hộ kinh doanh", owner), ("Mã số hộ kinh doanh", mst), ("Đăng ký lần đầu", since),
                    ("Địa điểm kinh doanh", addr), ("Ngành, nghề kinh doanh", trade)],
            paras=["Giấy chứng nhận đăng ký kinh doanh này được cấp theo Nghị định 01/2021/NĐ-CP về đăng ký doanh nghiệp."], color=(0.72, 0.12, 0.18))
        add("thong_bao_ma_so_thue.pdf", "tax_registration", "Thông báo mã số thuế",
            authority="Cục Thuế - Tổng cục Thuế", title="THÔNG BÁO MÃ SỐ THUẾ", subtitle="Mẫu 11-MST",
            fields=[("Tên người nộp thuế", name), ("Mã số thuế", f"{mst[:4]} {mst[4:8]} {mst[8:]}"), ("Ngày cấp", since), ("Địa chỉ", addr),
                    ("Phương pháp tính thuế", "Hộ kinh doanh tự khai (từ 01/01/2026)")],
            paras=["Cơ quan thuế thông báo mã số thuế để người nộp thuế sử dụng trong kê khai, nộp thuế."], color=(0.72, 0.12, 0.18))
    elif cid in ("C", "H"):
        name, owner, dti, since, addr, tin = (
            ("REYES AUTO REPAIR", "RAMON REYES", "3041729", "16 September 2019", "1847 Recto Ave, Sampaloc, Manila", "248-615-903-00000") if cid == "C" else
            ("ALING NENA'S SARI-SARI STORE", "ELENA BAUTISTA", "5520918", "29 June 2020", "14 Kamuning Rd, Brgy. Kamuning, Quezon City", "311-472-685-00000"))
        add("dti_business_name_registration.pdf", "business_registration", "DTI Certificate of Business Name Registration",
            authority="Department of Trade and Industry (DTI)", title="CERTIFICATE OF BUSINESS NAME REGISTRATION",
            subtitle="Business Name Registration Number " + dti,
            fields=[("Business name", name), ("Owner", owner), ("Business name no.", dti), ("Registered", since), ("Valid until", "2030"),
                    ("Territorial scope", "City / Municipality"), ("Address", addr)],
            paras=["This certifies that the business name above is registered with the Department of Trade and Industry under Act 3883 as amended."],
            color=(0.10, 0.25, 0.55))
        if cid == "H":
            add("mayors_permit_2026.pdf", "business_permit", "Mayor's Permit 2026 (Quezon City)",
                authority="Quezon City Government - Business Permits and Licensing Department", title="MAYOR'S PERMIT", subtitle="Business Permit No. 2026-0418833",
                fields=[("Business name", name), ("Owner", owner), ("Line of business", "Retail - sari-sari store"), ("Permit no.", "2026-0418833"),
                        ("Barangay clearance", "Kamuning BC-2026-01177"), ("Valid", "January 1 - December 31, 2026")],
                paras=["This Mayor's Permit is granted to operate the business above, subject to the city revenue code."], color=(0.05, 0.35, 0.20))
            add("bir_form_2303_certificate_of_registration.pdf", "tax_registration", "BIR Form 2303 Certificate of Registration",
                authority="Bureau of Internal Revenue (BIR)", title="CERTIFICATE OF REGISTRATION", subtitle="BIR Form 2303",
                fields=[("Taxpayer", owner), ("Trade name", name), ("TIN", tin), ("RDO", "038 - North Quezon City"), ("Registered", since),
                        ("Tax types", "Income tax; Percentage tax (2551Q)")],
                paras=["Display this Certificate of Registration conspicuously at the place of business."], color=(0.10, 0.25, 0.55))
    return out


# --------------------------------------------------------------------------------------
# gov records
# --------------------------------------------------------------------------------------
GOV_META = {
    "D": ("GST-free sole proprietor: income and revenue reported to IRAS (Form B, YA2026 estimate)", 3, "IRAS-FB-"),
    "E": ("부가가치세 신고 (매출 과세표준)", 3, "HT-VAT-"),
    "F": ("UMKM turnover reported under PP 55/2022 (final tax regime)", 4, "BPE-"),
    "G": ("Household-business revenue declaration (self-declared from 2026)", 7, "01/CNKD-"),
    "H": ("Quarterly percentage tax return (BIR Form 2551Q)", 1, "2551Q-"),
}
DECLARED_RATIO = {"D": 0.98, "E": 1.02, "F": 0.96, "G": 0.97, "H": 0.95}


def gov_record(cid: str, monthly: dict[str, float]) -> dict:
    c = CASES[cid]
    rt, staff, pref = GOV_META[cid]
    k = DECLARED_RATIO[cid]
    q2 = (monthly["2026-05"] + monthly["2026-06"]) * 1.5 * k  # Apr estimated from May-Jun
    q3 = (monthly["2026-07"] + monthly["2026-08"] + monthly["2026-09"]) * k
    r = lambda v: float(round(v, 2)) if c["currency"] in ("SGD", "PHP") else float(round_to(v, 1000))  # noqa: E731
    if cid == "E":
        periods = [{"period_start": "2026-01-01", "period_end": "2026-06-30", "declared_revenue": r(q2 * 2), "filed_on": "2026-07-24", "reference": f"{pref}2026-1-55281"},
                   {"period_start": "2026-07-01", "period_end": "2026-09-30", "declared_revenue": r(q3), "filed_on": "2026-10-23", "reference": f"{pref}2026-2P-55302"}]
    else:
        periods = [{"period_start": "2026-04-01", "period_end": "2026-06-30", "declared_revenue": r(q2), "filed_on": "2026-07-20", "reference": f"{pref}Q2-2026-{cid}0412"},
                   {"period_start": "2026-07-01", "period_end": "2026-09-30", "declared_revenue": r(q3), "filed_on": "2026-10-20", "reference": f"{pref}Q3-2026-{cid}0587"}]
    return {"market": c["country"], "record_type": rt, "business_name": c["business_name"], "registration_id": c["registration_id"],
            "registered_since": c["registered_since"], "currency": c["currency"], "periods": periods, "declared_staff": staff,
            "note": "SYNTHETIC demo record. Consistent with the bank statement."}


# --------------------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------------------


def pdf_pages(path: Path) -> int:
    import pymupdf

    with pymupdf.open(path) as doc:
        return doc.page_count


def gen_case(cid: str, seed: int) -> dict:
    case = CASES[cid]
    cur = case["currency"]
    rng = random.Random(seed * 1000 + ord(cid))
    base = SYNTH_DIR / "cases" / cid
    docs_dir, gt_dir = base / "docs", base / "ground_truth"
    if base.exists():
        import shutil

        shutil.rmtree(base)
    docs_dir.mkdir(parents=True)
    recs = plan_receipts(cid, rng)
    plan = PLANS[cid](rng)
    txs, revs = build(cid, rng, plan, recs)
    opening = OPENING[cid]
    closing = assign(txs, opening, cur)
    pdf = docs_dir / case["statement_filename"]
    render = render_statement(cid, pdf, txs, opening, closing)
    sections = [{"year": 2026, "month": 5, "opening": opening, "closing": closing, "txs": txs}]
    gt = ground_truth_bank(case, sections, render, *PERIOD)
    write_json(gt_dir / "bank_statement.json", gt)

    extras = {}
    for i, r in enumerate(recs):
        extras[r["filename"]] = render_receipt(cid, r, docs_dir / r["filename"], seed=seed * 1000 + 700 + i + ord(cid))
    write_json(gt_dir / "receipts.json", [{
        "filename": r["filename"], "merchant": r["merchant"], "date": r["date"].isoformat(), "receipt_number": r["receipt_number"],
        "currency": r["currency"], "total": r["total"], "direction": "purchase", "handwritten": False,
        "paid_by_bank_transfer": r["paid_by_transfer"],
        "items": [{"description": f"{it['description']} x{it['qty']}", "amount": it["amount"]} for it in r["items"]],
        "total_bbox": extras[r["filename"]]["total_bbox"], "image_size": extras[r["filename"]]["image_size"], "trap_ids": []} for r in recs])
    premises_front(cid, seed * 10 + ord(cid), docs_dir / "premises_01.jpg")
    premises_interior(cid, seed * 10 + ord(cid) + 1, docs_dir / "premises_02.jpg")

    monthly_in: dict[str, float] = {}
    monthly_out: dict[str, float] = {}
    for t in txs:
        k = t["date"].strftime("%Y-%m")
        monthly_in[k] = monthly_in.get(k, 0) + t["credit"]
        monthly_out[k] = monthly_out.get(k, 0) + t["debit"]
    supporting = supporting_docs(cid, docs_dir, [monthly_in[f"2026-{m:02d}"] for _, m in MONTHS])

    docs = [{"filename": case["statement_filename"], "doc_type": "bank_statement", "pages": pdf_pages(pdf),
             "ground_truth": "ground_truth/bank_statement.json", "description": "6-month bank statement, May-Oct 2026"}]
    for r in recs:
        docs.append({"filename": r["filename"], "doc_type": "receipt", "pages": 1, "ground_truth": "ground_truth/receipts.json",
                     "description": f"supplier invoice - {r['merchant']}"})
    docs.append({"filename": "premises_01.jpg", "doc_type": "premises_photo", "pages": 1, "ground_truth": None, "description": "storefront"})
    docs.append({"filename": "premises_02.jpg", "doc_type": "premises_photo", "pages": 1, "ground_truth": None, "description": "interior"})
    docs += supporting
    keys = ["case_id", "name", "business_name", "sector", "country", "city", "language", "currency", "requested_amount", "expected_outcome",
            "account_holder", "bank_name"]
    m = {k: case[k] for k in keys}
    m.update({"application_date": APPLICATION_DATE, "registered_since": case["registered_since"], "notes": case["notes"], "documents": docs,
              "traps": [], "generated_with": {"generator": "data/synth/gen_extra.py", "seed": seed, "synthetic": True}})
    write_json(base / "manifest.json", m)
    write_json(SYNTH_DIR / "gov_records" / f"{cid}.json", gov_record(cid, monthly_in))
    return {"case": cid, "monthly_in": monthly_in, "monthly_out": monthly_out, "docs": len(docs), "rows": len(txs), "pages": render["pages"]}


def gen_supporting_abc() -> None:
    for cid in ("A", "B", "C"):
        d = SYNTH_DIR / "supporting" / cid
        entries = supporting_docs(cid, d)
        write_json(d / "manifest_extra.json", {"case_id": cid, "application_date": None, "documents": entries,
                                               "note": "Registration and tax documents for the original demo case, kept outside cases/ so the "
                                                       "recorded model responses for that case stay valid. Not sent to the extractor."})


def update_index(results: list[dict]) -> None:
    p = SYNTH_DIR / "cases" / "index.json"
    idx = json.loads(p.read_text("utf-8"))
    idx["cases"] = [c for c in idx["cases"] if c["case_id"] in ("A", "B", "C")]
    for r in results:
        c = CASES[r["case"]]
        idx["cases"].append({"case_id": c["case_id"], "name": c["name"], "expected_outcome": c["expected_outcome"], "documents": r["docs"],
                             "traps": [], "manifest": f"{c['case_id']}/manifest.json"})
    write_json(p, idx)


def main() -> None:
    results = [gen_case(cid, SEED) for cid in CASES]
    gen_supporting_abc()
    update_index(results)
    print(f"{'case':4} {'cur':4} {'rows':>4} {'pg':>3} {'docs':>4} {'avg inflow':>14} {'margin':>7} {'growth/mo':>9} {'cv':>5} {'request':>12} {'bank/decl':>9}")
    for r in results:
        c = CASES[r["case"]]
        ins = [r["monthly_in"][f"2026-{m:02d}"] for _, m in MONTHS]
        outs = [r["monthly_out"][f"2026-{m:02d}"] for _, m in MONTHS]
        avg = sum(ins) / len(ins)
        mean = avg
        cv = (sum((x - mean) ** 2 for x in ins) / len(ins)) ** 0.5 / mean
        n = len(ins)
        xs = list(range(n))
        xb = sum(xs) / n
        slope = sum((x - xb) * (y - mean) for x, y in zip(xs, ins)) / sum((x - xb) ** 2 for x in xs)
        g = json.loads((SYNTH_DIR / "gov_records" / f"{r['case']}.json").read_text("utf-8"))
        decl = bank = 0.0
        for p in g["periods"]:
            s, e = date.fromisoformat(p["period_start"]), date.fromisoformat(p["period_end"])
            pm = [f"{y}-{m:02d}" for y in range(s.year, e.year + 1) for m in range(1, 13) if s <= date(y, m, 1) <= e]
            ov = [k for k in pm if k in r["monthly_in"]]
            decl += p["declared_revenue"] * len(ov) / len(pm)
            bank += sum(r["monthly_in"][k] for k in ov)
        print(f"{r['case']:4} {c['currency']:4} {r['rows']:>4} {r['pages']:>3} {r['docs']:>4} {avg:>14,.0f} {1 - sum(outs) / sum(ins):>7.1%} "
              f"{slope / mean:>9.1%} {cv:>5.2f} {c['requested_amount']:>12,} {bank / decl:>9.2f}")


if __name__ == "__main__":
    main()
