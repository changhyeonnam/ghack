# Security, privacy and market compliance

LedgerLens handles financial documents of real people, so personal data is masked before any model reads a page,
every reading is checked by a second reader, model input and output are screened, and each lender is a tenant that
only sees its own cases. Rules that differ by country live in versioned **market rule packs**.

## Where each control sits

```
upload ─► Sensitive Data Protection ─► Intake (Gemini) ─► Extract (Gemini) ─► Document AI + quality ─► Model Armor ─► cash flow ─► memo ─► Challenger ─► human ─► letter
           (mask IDs/accounts/phones)     on redacted pages            second reader, re-read     doc text screen   held values   screen       + SEC objections        screen + statutory notice
```

| Control | Google Cloud service | Code | What it does |
|---|---|---|---|
| Personal-data masking | Sensitive Data Protection (DLP) `content:inspect` on images | `app/security/privacy.py`, `pii.py` | Finds national IDs, bank accounts, cards, phones, e-mails on every page. Born-digital PDF pages use the exact text layer (free). Boxes are blacked out; each account becomes a stable `ACCT-xxxxxx` token drawn in the box so self-transfer detection still works. Amounts and dates are never masked. Public business IDs (UEN, 사업자등록번호, MST, NIB) stay visible. Real uploads fail closed if the scan is missing. |
| Second reader | Document AI OCR processor | `app/ocr/docai.py`, `crosscheck.py`, `verification.py` | Reads every image page (redacted) a second time with per-token confidence. Values are compared field by field after locale-aware parsing. Disagreements and low-confidence values get a Gemini re-read at high media resolution and medium thinking; whatever still differs is a **reading alert** and is held out of the cash flow until the underwriter picks a reading, enters a value, drops it or asks for a retake. |
| Hard pages | none (numpy) | `app/ocr/quality.py` | Blur, low light, fading, glare and skew per page. Hard pages are deskewed / contrast-stretched / sharpened before Document AI. |
| Prompt-injection screen | Model Armor `sanitizeUserPrompt` | `app/security/model_armor.py` | Page text (text layer or OCR) is screened. A match becomes a critical `SEC` objection the underwriter must rule on; the models' output never suppresses it. A multilingual local screen (en/vi/id/tl/ko/zh) runs offline. |
| Output screen | Model Armor `sanitizeModelResponse` (SDP filter) | `pipeline.py` | Memo and customer letter are screened; personal data found in the letter is masked before it is saved. |
| Identity & tenancy | Identity Platform (custom tokens, custom claims) | `app/security/auth.py`, `main.py` | `role` (owner / underwriter / lender_admin / platform_admin) and `lender` claims are verified on every request. Owners never see memo, objections or audit; lender staff only see their lender's cases. Demo identities are minted with IAM `signJwt`. |
| Page images | HMAC media tokens | `auth.py` | `<img>` loads carry a short-lived token bound to case + principal. Pages are served redacted by default; originals are limited to the applicant and the lender and every view is audited. |
| Secrets | Secret Manager | `deploy/deploy.sh` | Gemini key, token secret, admin token. |
| Runtime identity | Dedicated service account | `deploy/deploy.sh` | `datastore.user`, `dlp.user`, `documentai.apiUser`, `modelarmor.user`, bucket-scoped `storage.objectAdmin`, `serviceAccountTokenCreator` on itself only. |
| Storage | Cloud Storage | `deploy/deploy.sh` | Uniform access, public access prevention, optional CMEK (`KMS_KEY`), 30-day lifecycle on derived renders. |
| Retention | Cloud Scheduler → `/api/admin/retention/purge` | `app/compliance/retention.py` | Decided cases get `retention_until` from the market pack (declined vs approved). The daily purge removes documents, renders, OCR and scans (content-addressed blobs only when no other live case holds them) and keeps the decision and audit trail. Withdrawal (delete) purges immediately. |
| Web hardening | none | `main.py` | CSP with hashed inline script, HSTS, `nosniff`, `frame-ancestors 'none'`, no-store API caching, per-user rate limits on uploads, runs and letters, 404 (not 403) for cases outside the caller's scope. |

## Market rule packs

`backend/app/compliance/rulepacks/{SG,VN,ID,PH,KR}.json`, versioned; the active version is stored in Firestore
(`PUT /api/markets/{m}/rulepack`, platform admin) and each lender can overlay its credit policy
(`PUT /api/markets/{m}/lender-policy`). A lender can tighten parameters but cannot downgrade a government rule.

Each pack holds: requirements split by the party that sets them (government / lender / business), the market's
number and date format (e.g. `1.250.000` in VN/ID, month-first dates in PH), evidence keywords in local languages
(BizFile, NIB/OSS, Giấy chứng nhận đăng ký kinh doanh, BIR 2303, 사업자등록증 ...), marketplace / e-wallet / COD
reconciliation notes, and the privacy section: law, regulator, consent text and purposes, identifiers to mask or keep,
breach-notification and cross-border rules, retention periods, and the statutory notice appended to the customer
letter (e.g. 신용정보법 제36조의2 설명요구권 in KR).

| Market | Privacy law | Highlights |
|---|---|---|
| SG | PDPA 2012 (PDPC), MAS TRM / Notice 626 | ACRA UEN, EFS (30% local shareholding, ≤S$100m revenue or ≤200 staff), 6 months statements, 2 years FS, NOA |
| VN | Decree 13/2023, PDP Law 91/2025 | Business / household-business certificate, MST, e-invoices (Decree 123), CIC consent, COD remittances; bank-account data is sensitive |
| ID | UU PDP 27/2022 | NIB (OSS) or SKU, NPWP, KUR ≥6 months, SLIK consent, QRIS/e-wallet settlements |
| PH | RA 10173 Data Privacy Act (NPC) | DTI/SEC, Mayor's permit, BIR 2303 + ITR, CIC consent, TIN/SSS/PhilSys masked |
| KR | 개인정보 보호법, 신용정보법, AI 기본법 | 사업자등록증명, 부가세 과세표준증명, 납세증명서, 카드매출·배달앱 정산 대조, 주민등록번호 처리 제한 |

### How money moves in each market

Each pack also carries `statement_patterns` (how money appears on that market's statements) and `seasonal_peaks`.
The cash-flow classifier (`tools/cashflow.py`) extends its built-in patterns with them, and
`GET /api/cases/{id}/market-context` shows credits by channel, payments to local lenders and festive-season spikes
(Cashflow tab). Korean names and keywords are tokenised as Hangul, so self-transfer detection works for KR statements.

| Market | Settlement channels | Transfer rails | Local lenders (debt service) | Seasons |
|---|---|---|---|---|
| SG | NETS, SGQR/PayNow QR, Stripe/Adyen/2C2P/HitPay, card settlement | PayNow, FAST, GIRO, IBG, MEPS | bank term loans, Funding Societies, Validus, Atome/hoolah, licensed moneylenders | CNY, Hari Raya, 11.11–Christmas |
| VN | MoMo, ZaloPay, VNPay, ShopeePay, Viettel Money, COD thu hộ, order payments | CK / chuyển khoản, NAPAS 247, IBFT | FE Credit, HD Saison, Home Credit, Shinhan Finance, TPBank EVO | Tết, 11.11 / 12.12 |
| ID | QRIS, GoPay, OVO, DANA, ShopeePay, LinkAja, EDC, COD | BI-FAST, RTGS, SKN | KUR, Kredivo, Akulaku, AdaKami, Easycash, Pegadaian, FIF, Adira | Ramadan & Lebaran, Harbolnas |
| PH | GCash, Maya, QR Ph, GrabPay, POS settlement | InstaPay, PESONet | Home Credit, BillEase, Tala, Cashalo, SB Corp, ASA | Christmas (ber months), back to school |
| KR | 카드사 가맹점 매출대금, 네이버·카카오·토스·제로페이, PG 정산, 배민·쿠팡이츠·요기요 | 이체, 오픈뱅킹, 타행 | 캐피탈, 저축은행, 카드론, 소진공·신보·기보 | 설, 추석, 연말 |

The packs summarise public sources listed in each file; they are a starting point for a lender's compliance team,
not legal advice.
