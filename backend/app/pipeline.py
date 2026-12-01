"""Orchestrates the five stages, persists artifacts, writes audit entries and keeps case stats.

Stages: intake -> extract -> cashflow -> analyze -> challenge. Each stage is idempotent and re-runnable; running a
later stage automatically runs missing prerequisites.
"""
from __future__ import annotations

import asyncio
import functools
import json
import logging
import mimetypes
import time
import uuid
from pathlib import Path
from typing import Any, Optional

from .agents.analyst import run_analyst
from .agents.challenger import run_challenger
from .agents.explainer import run_explainer
from .agents.extractor import run_extraction
from .agents.intake import run_intake
from .agents.runner import BudgetExceeded, CacheMiss
from .compliance import credit as credit_mod
from .compliance import outlook as outlook_mod
from .compliance import readiness as readiness_mod
from .compliance import retention
from .compliance.rulepack import RulePack, normalize_market, resolve_pack
from .config import Settings
from .ocr.crosscheck import resolve_extractions
from .security import model_armor, pii
from .security.privacy import scan_document, secret_for
from .verification import merge_alerts, verify_case
from .feedback import compute_priorities, load_priorities
from .llm.groundtruth import GroundTruth, load_manifests, load_past_index
from .agents.common import SUPPORTING_KINDS
from .integrity.gov_records import demo_record
from .schemas import (
    AuditEntry, Case, CaseCreate, CashflowSummary, ChallengeResult, ConsentRecord, CustomerLetter, Decision, DocType, DocumentExtraction,
    DocumentMeta, IntakeResult, Memo, Objection, ObjectionResolution, ReadingAlert, SecurityFinding, Severity, SourceRef, StageName, utcnow_iso,
)
from .storage import Repository
from .tools.cashflow import compute_cashflow
from .tools.documents import page_count, phash16_of_file, phash_pages, sha256_hex, sniff_mime

log = logging.getLogger("ledgerlens.pipeline")
STAGE_ORDER = [StageName.intake, StageName.extract, StageName.cashflow, StageName.analyze, StageName.challenge]


@functools.lru_cache(maxsize=512)
def _doc_facts_cached(sha: str, mime: str, data: bytes) -> tuple[int, tuple[str, ...]]:
    return page_count(data, mime), tuple(phash_pages(data, mime))


def _doc_facts(sha: str, data: bytes, mime: str) -> tuple[int, tuple[str, ...]]:
    return _doc_facts_cached(sha, mime, data)


class PipelineError(RuntimeError):
    pass


class Pipeline:
    def __init__(self, repo: Repository, settings: Settings):
        self.repo = repo
        self.settings = settings
        self._locks: dict[str, asyncio.Lock] = {}
        self._gt: Optional[GroundTruth] = None

    # ------------------------------------------------------------------ utils
    def lock(self, case_id: str) -> asyncio.Lock:
        return self._locks.setdefault(case_id, asyncio.Lock())

    def audit(self, case_id: str, actor: str, event: str, **details: Any) -> None:
        self.repo.add_audit(AuditEntry(id=uuid.uuid4().hex[:12], case_id=case_id, actor=actor, event=event, details=details))

    def ground_truth(self) -> GroundTruth:
        if self._gt is None:
            self._gt = GroundTruth(str(self.settings.synth_dir))
        return self._gt

    def mock_context(self, case: Case) -> dict[str, Any]:
        synth_id = next((t.split(":", 1)[1] for t in case.tags if t.startswith("synthetic:")), None)
        return {"case": case.model_dump(mode="json"), "docs": [d.model_dump(mode="json") for d in case.documents], "gt": self.ground_truth(), "synthetic_case_id": synth_id}

    def require_case(self, case_id: str) -> Case:
        c = self.repo.get_case(case_id)
        if not c:
            raise KeyError(case_id)
        return c

    def artifact(self, case_id: str, name: str, model: Any) -> Any:
        data = self.repo.get_artifact(case_id, name)
        return model.model_validate(data) if data else None

    def extractions(self, case_id: str) -> list[DocumentExtraction]:
        data = self.repo.get_artifact(case_id, "extractions")
        return [DocumentExtraction.model_validate(x) for x in (data or {}).get("items", [])]

    # ------------------------------------------------------------------ compliance helpers
    def market_of(self, case: Case) -> str:
        return case.market or normalize_market(case.country, self.settings.default_market)

    def pack(self, case: Case) -> RulePack:
        return resolve_pack(self.repo, self.market_of(case), case.lender)

    def reading_alerts(self, case_id: str) -> list[ReadingAlert]:
        data = self.repo.get_artifact(case_id, "reading_alerts") or {}
        return [ReadingAlert.model_validate(a) for a in data.get("items", [])]

    def save_reading_alerts(self, case_id: str, alerts: list[ReadingAlert], **meta: Any) -> None:
        prev = self.repo.get_artifact(case_id, "reading_alerts") or {}
        self.repo.save_artifact(case_id, "reading_alerts", {**{k: v for k, v in prev.items() if k != "items"}, **meta,
                                                             "items": [a.model_dump(mode="json") for a in alerts]})

    def security_findings(self, case_id: str) -> list[SecurityFinding]:
        data = self.repo.get_artifact(case_id, "security") or {}
        return [SecurityFinding.model_validate(f) for f in data.get("findings", [])]

    def add_security_findings(self, case_id: str, stage: str, findings: list[SecurityFinding], replace_stage: bool = True) -> None:
        data = self.repo.get_artifact(case_id, "security") or {}
        keep = [f for f in data.get("findings", []) if not (replace_stage and f.get("stage") == stage)]
        data["findings"] = keep + [f.model_dump(mode="json") for f in findings]
        data["updated_at"] = utcnow_iso()
        self.repo.save_artifact(case_id, "security", data)

    def ensure_privacy(self, case: Case) -> int:
        """Scan every document whose scan is missing or was made under another policy. Returns the number scanned."""
        pack = self.pack(case)
        from .security.privacy import policy_version
        pol = policy_version(pack, self.settings)
        n = 0
        if self.settings.privacy_provider == "off":
            return 0
        for d in case.documents:
            if d.privacy is not None and d.privacy.policy_version == pol and not (d.privacy.error and "DLP page" in d.privacy.error):
                continue
            res = scan_document(self.repo, self.settings, d, pack)
            res.llm_input = "original_synthetic" if (case.is_demo and not self.settings.redact_demo_cases_for_llm) else "redacted"
            d.privacy = res
            n += 1
        if n:
            counts: dict[str, int] = {}
            for d in case.documents:
                for k, v in (d.privacy.counts if d.privacy else {}).items():
                    counts[k] = counts.get(k, 0) + v
            self.audit(case.id, "tool:sensitive_data_protection", "documents_redacted", documents=n, provider=self.settings.privacy_provider,
                       policy=pol, findings=counts, errors=[f"{d.doc_id}: {d.privacy.error}" for d in case.documents if d.privacy and d.privacy.error][:10])
        return n

    def readiness(self, case: Case) -> readiness_mod.ReadinessReport:
        cf = self.artifact(case.id, "cashflow", CashflowSummary)
        return readiness_mod.evaluate(case, self.pack(case), extractions=self.extractions(case.id), cashflow=cf)

    def assessment(self, case: Case, audience: str) -> "credit_mod.CreditAssessment":
        """Indicative grade and loan size. The owner view never uses the Challenger's objections."""
        cf = self.artifact(case.id, "cashflow", CashflowSummary)
        rd = self.readiness(case)
        ch = self.artifact(case.id, "challenge", ChallengeResult) if audience == "lender" else None
        rt = self.redteam(case, cf) if cf else None
        return credit_mod.assess(case, self.pack(case), cashflow=cf, readiness=rd, challenge=ch, audience=audience, redteam=rt)  # type: ignore[arg-type]

    def gov_record(self, case: Case) -> Optional["GovRecord"]:
        from .integrity.gov_records import demo_record
        synth = next((t.split(":", 1)[1] for t in case.tags if t.startswith("synthetic:")), None)
        return demo_record(self.settings.synth_dir, synth, self.pack(case).market) if case.is_demo else None

    def redteam(self, case: Case, cf: Optional[CashflowSummary] = None, exs: Optional[list] = None) -> "RedTeamReport":
        from .integrity.redteam import check
        cf = cf if cf is not None else self.artifact(case.id, "cashflow", CashflowSummary)
        exs = exs if exs is not None else self.extractions(case.id)
        names = [case.business_name] + [x.bank_statement.account_holder for x in exs if x.bank_statement and x.bank_statement.account_holder]
        rep = check(case.id, case.currency, names, exs, cf, self.gov_record(case), self.other_applicants(case),
                    patterns=self.pack(case).statement_patterns)
        return rep

    def other_applicants(self, case: Case, limit: int = 300) -> dict[str, list[str]]:
        """Names of other applicants on the platform (business and account holder), excluding demo copies of the same
        template and the case itself. Used to spot money moving between two applicants."""
        out: dict[str, list[str]] = {}
        tag = next((t for t in case.tags if t.startswith("synthetic:")), None)
        for c in self.repo.list_cases():
            if len(out) >= limit:
                break
            if c.id == case.id or (tag and tag in c.tags):
                continue
            out[c.id] = [c.business_name] if c.business_name else []
        return out

    def _redteam_objections(self, case: Case, cf: CashflowSummary, exs: list, start: int) -> list:
        from .schemas import Objection, Severity
        rep = self.redteam(case, cf, exs)
        self.repo.save_artifact(case.id, "redteam", rep.model_dump(mode="json"))
        objs = []
        for i, s in enumerate(s for s in rep.signals if s.severity != "low"):
            objs.append(Objection(id=f"O{start + i + 1:02d}", question_id=s.question_id, severity=Severity(s.severity), title=s.title, claim=s.detail,
                                  evidence_refs=s.evidence_refs, tool_evidence=f"red-team check {s.kind}" + (f" · implied rate {s.implied_annual_rate:.0%}/yr" if s.implied_annual_rate else ""),
                                  suggested_action=s.ask, financial_impact=s.amount))
        if objs:
            self.audit(case.id, "tool:redteam", "moral_hazard_checks", signals=[f"{s.kind}:{s.severity}" for s in rep.signals],
                       gov_record=(rep.gov_record.connector if rep.gov_record else None))
        return objs

    def outlook(self, case: Case) -> "outlook_mod.Outlook":
        from .compliance.market_context import market_context
        cf = self.artifact(case.id, "cashflow", CashflowSummary)
        pack = self.pack(case)
        ctx = market_context(self.extractions(case.id), cf, pack) if cf else None
        return outlook_mod.outlook(case, pack, cf, ctx, self.platform_peer_rows(pack.market, exclude=case.id))

    def platform_peer_rows(self, market: str, exclude: str, limit: int = 200) -> list[tuple[float, float, Optional[float], str]]:
        """Anonymised (inflow, margin, approved amount or None, grade) of decided cases in a market. Demo copies are skipped
        so the synthetic demo cases never count as peers of themselves."""
        rows: list[tuple[float, float, Optional[float], str]] = []
        for c in self.repo.list_cases():
            if len(rows) >= limit:
                break
            if c.id == exclude or c.is_demo or not c.decision or (c.market or "") != market:
                continue
            cf = self.artifact(c.id, "cashflow", CashflowSummary)
            if not cf or cf.avg_monthly_business_inflow <= 0:
                continue
            inflow = cf.avg_monthly_business_inflow
            ok = c.decision.outcome in ("approve", "approve_with_conditions")
            rows.append((inflow, (inflow - cf.avg_monthly_outflow) / inflow, (c.requested_amount or c.stats.credit_max_loan) if ok else None,
                         c.stats.credit_grade or ""))
        return rows

    def refresh_credit(self, case: Case) -> None:
        try:
            lender = self.assessment(case, "lender")
            owner = self.assessment(case, "owner")
        except Exception:  # never let the pre-assessment break a stage or a decision
            log.exception("credit assessment failed for case %s", case.id)
            return
        case.stats.credit_grade = lender.grade
        case.stats.credit_score = lender.score
        case.stats.credit_max_loan = lender.loan.max_amount if lender.loan else None
        case.stats.owner_grade = owner.grade
        case.stats.owner_max_loan = owner.loan.max_amount if owner.loan else None

    # ------------------------------------------------------------------ cases & documents
    def create_case(self, body: CaseCreate, *, is_demo: bool = False, tags: Optional[list[str]] = None, expected: Optional[str] = None,
                    workspace: Optional[str] = None, owner_uid: Optional[str] = None) -> Case:
        data = body.model_dump(exclude={"consent_purposes", "consent_language"})
        case = Case(id=uuid.uuid4().hex[:10], **data, is_demo=is_demo, tags=tags or [], demo_expected_outcome=expected,
                    workspace=workspace, owner_uid=owner_uid)
        case.market = normalize_market(body.market or body.country, self.settings.default_market)
        pack = self.pack(case)
        notice = pack.privacy.consent_text
        sha = __import__("hashlib").sha256(notice.encode()).hexdigest()
        for purpose in body.consent_purposes:
            if purpose in pack.privacy.consent_purposes:
                case.consents.append(ConsentRecord(purpose=purpose, notice_version=pack.version, notice_sha256=sha,
                                                   language=body.consent_language or case.language, by=owner_uid or workspace))
        self.repo.save_case(case)
        self.audit(case.id, "system", "case_created", name=case.name, business=case.business_name, market=case.market, lender=case.lender)
        if case.consents:
            self.audit(case.id, f"owner:{owner_uid or 'workspace'}", "consent_recorded", purposes=[c.purpose for c in case.consents],
                       notice_version=pack.version, notice_sha256=sha, law=pack.privacy.law)
        return case

    def add_document(self, case: Case, filename: str, data: bytes, declared_kind: Optional[str] = None) -> DocumentMeta:
        mime = sniff_mime(filename, data)
        if mime not in ("application/pdf", "image/jpeg", "image/png", "image/webp"):
            raise PipelineError(f"Unsupported file type for {filename}")
        if len(data) > self.settings.max_upload_mb * 1024 * 1024:
            raise PipelineError(f"{filename} exceeds {self.settings.max_upload_mb} MB")
        if len(case.documents) >= self.settings.max_documents_per_case:
            raise PipelineError(f"A case holds at most {self.settings.max_documents_per_case} documents")
        n = len(case.documents) + 1
        doc_id = f"D{n:02d}"
        while any(d.doc_id == doc_id for d in case.documents):
            n += 1
            doc_id = f"D{n:02d}"
        sha = sha256_hex(data)
        # Content-addressed: identical files (every browser's copy of a demo case) share one stored blob, and the page
        # count / perceptual hashes are computed once per process.
        path = f"docs/{sha}/{Path(filename).name}"
        pages, hashes = self._doc_facts_stored(sha, data, mime)
        if pages > self.settings.max_pages_per_document:
            raise PipelineError(f"{filename} has {pages} pages; the limit is {self.settings.max_pages_per_document}")
        if not self.repo.has_blob(path):
            self.repo.put_blob(path, data, mime)
        meta = DocumentMeta(doc_id=doc_id, filename=Path(filename).name, mime_type=mime, size_bytes=len(data), pages=pages,
                            sha256=sha, storage_path=path, page_hashes=list(hashes), declared_kind=declared_kind,
                            supporting=declared_kind in SUPPORTING_KINDS)
        if meta.supporting:
            meta.doc_type = DocType.other
        case.documents.append(meta)
        case.status = "documents_uploaded" if case.status == "draft" else case.status
        case.updated_at = utcnow_iso()
        return meta

    def _doc_facts_stored(self, sha: str, data: bytes, mime: str) -> tuple[int, tuple[str, ...]]:
        """Page count and perceptual hashes, stored by content so a cold instance does not re-render every demo page
        (seeding the demo copies on a fresh Cloud Run instance took ~50 s without this)."""
        key = f"facts/{sha}.json"
        raw = self.repo.get_blob(key)
        if raw:
            try:
                d = json.loads(raw)
                return int(d["pages"]), tuple(d["hashes"])
            except (ValueError, KeyError):
                pass
        pages, hashes = _doc_facts(sha, data, mime)
        self.repo.put_blob(key, json.dumps({"pages": pages, "hashes": list(hashes)}).encode(), "application/json")
        return pages, hashes

    def remove_document(self, case: Case, doc_id: str) -> None:
        case.documents = [d for d in case.documents if d.doc_id != doc_id]
        self.repo.delete_blob_prefix(f"cases/{case.id}/docs/{doc_id}/")
        self.repo.delete_blob_prefix(f"cases/{case.id}/llm/{doc_id}/")
        self.repo.delete_blob_prefix(f"cases/{case.id}/renders/{doc_id}/")
        case.updated_at = utcnow_iso()

    # ------------------------------------------------------------------ stages
    async def run_stage(self, case_id: str, stage: StageName) -> Case:
        async with self.lock(case_id):
            case = self.require_case(case_id)
            if not case.documents:
                raise PipelineError("Upload at least one document before running the pipeline")
            idx = STAGE_ORDER.index(stage)
            for prereq in STAGE_ORDER[:idx]:
                if case.stage(prereq).status != "done":
                    case = await self._run_one(case, prereq)
            return await self._run_one(case, stage)

    async def run_all(self, case_id: str) -> Case:
        case = self.require_case(case_id)
        for st in STAGE_ORDER:
            case = await self.run_stage(case_id, st)
        return case

    async def _run_one(self, case: Case, stage: StageName) -> Case:
        st = case.stage(stage)
        st.status, st.started_at, st.finished_at, st.error = "running", utcnow_iso(), None, None
        case.status = "processing"
        case.updated_at = utcnow_iso()
        self.repo.save_case(case)
        t0 = time.time()
        traces_before = len(self.repo.list_traces(case.id))
        try:
            if stage == StageName.intake:
                await self._intake(case)
            elif stage == StageName.extract:
                await self._extract(case)
            elif stage == StageName.cashflow:
                self._cashflow(case)
            elif stage == StageName.analyze:
                await self._analyze(case)
            elif stage == StageName.challenge:
                await self._challenge(case)
            st.status, st.finished_at = "done", utcnow_iso()
            # invalidate downstream stages
            for later in STAGE_ORDER[STAGE_ORDER.index(stage) + 1:]:
                ls = case.stage(later)
                if ls.status == "done":
                    ls.status = "pending"
            case.status = {"analyze": "memo_ready", "challenge": "challenged"}.get(stage.value, case.status)
            if stage not in (StageName.analyze, StageName.challenge):
                case.status = "processing" if any(s.status == "done" for s in case.stages) else "documents_uploaded"
                if case.stage(StageName.challenge).status == "done":
                    case.status = "challenged"
                elif case.stage(StageName.analyze).status == "done":
                    case.status = "memo_ready"
            self.audit(case.id, "system", f"stage_{stage.value}_done", seconds=round(time.time() - t0, 1))
        except Exception as e:  # keep the failure visible in the UI
            log.exception("stage %s failed for case %s", stage.value, case.id)
            st.status, st.finished_at, st.error = "failed", utcnow_iso(), f"{type(e).__name__}: {e}"[:500]
            case.status = "failed"
            self.audit(case.id, "system", f"stage_{stage.value}_failed", error=st.error)
            self._refresh_stats(case, time.time() - t0, traces_before)
            self.repo.save_case(case)
            if isinstance(e, (BudgetExceeded, CacheMiss)):
                raise  # surfaced as 402/503 so the UI can show the AI-limit notice
            raise PipelineError(st.error) from e
        new_traces = self.repo.list_traces(case.id)[traces_before:]
        st.cached = bool(new_traces) and all(t.cached for t in new_traces)
        self._refresh_stats(case, time.time() - t0, traces_before)
        if stage in (StageName.cashflow, StageName.challenge):
            self.refresh_credit(case)
        case.updated_at = utcnow_iso()
        self.repo.save_case(case)
        return case

    def _refresh_stats(self, case: Case, seconds: float, traces_before: int) -> None:
        traces = self.repo.list_traces(case.id)
        case.stats.total_cost_usd = round(sum(t.cost_usd for t in traces), 6)
        case.stats.total_tokens = sum(t.input_tokens + t.output_tokens + t.thinking_tokens for t in traces)
        case.stats.n_llm_calls = len(traces)
        case.stats.n_cached_calls = sum(1 for t in traces if t.cached)
        case.stats.processing_seconds = round(case.stats.processing_seconds + seconds, 1)

    async def _intake(self, case: Case) -> None:
        # Sensitive Data Protection runs before any model sees a page (real uploads reach Gemini redacted).
        await asyncio.to_thread(self.ensure_privacy, case)
        self.repo.save_case(case)
        res = await run_intake(case, repo=self.repo, settings=self.settings, mock_context=self.mock_context(case))
        self.repo.save_artifact(case.id, "intake", res.model_dump(mode="json"))
        self.audit(case.id, "agent:intake", "documents_classified", types={d.doc_id: d.doc_type.value for d in res.documents})

    async def _extract(self, case: Case) -> None:
        await asyncio.to_thread(self.ensure_privacy, case)
        items = await run_extraction(case, repo=self.repo, settings=self.settings, mock_context=self.mock_context(case))
        self.repo.save_artifact(case.id, "extractions", {"items": [x.model_dump(mode="json") for x in items]})
        pack = self.pack(case)
        vr = await verify_case(case, items, repo=self.repo, settings=self.settings, pack=pack, mock_context=self.mock_context(case))
        alerts = merge_alerts(vr.alerts, self.reading_alerts(case.id))
        self.save_reading_alerts(case.id, alerts, docai_pages=vr.docai_pages, rereads=vr.rereads, reread_skipped=vr.reread_skipped,
                                 notes=vr.notes[:50], computed_at=utcnow_iso())
        self.add_security_findings(case.id, "document", vr.findings)
        self.audit(case.id, "tool:second_reader", "readings_cross_checked", docai_pages=vr.docai_pages, alerts=len(alerts),
                   held=sum(1 for a in alerts if a.hold and a.status == "open"), rereads=vr.rereads, reread_skipped=vr.reread_skipped)
        if vr.findings:
            self.audit(case.id, "tool:model_armor", "document_screen_flagged", findings=[{"doc": f.doc_id, "page": f.page, "filter": f.filter} for f in vr.findings][:20])
        n_tx = sum(len(x.bank_statement.transactions) for x in items if x.bank_statement)
        failed = [x.doc_id for x in items if (x.extraction_notes or "").startswith("EXTRACTION FAILED")]
        self.audit(case.id, "agent:extractor", "documents_extracted", documents=len(items), transactions=n_tx, failed=failed)
        if failed and all(x.doc_id in failed for x in items if x.doc_type == DocType.bank_statement):
            raise PipelineError(f"Bank statement extraction failed for {', '.join(failed)}; see audit log")

    def _cashflow(self, case: Case) -> None:
        exs, removed = resolve_extractions(self.extractions(case.id), self.reading_alerts(case.id))
        if removed:
            self.audit(case.id, "tool:second_reader", "held_values_excluded", alerts=removed)
        holders = [x.bank_statement.account_holder for x in exs if x.bank_statement and x.bank_statement.account_holder] + [case.business_name]
        cf = compute_cashflow(exs, case.currency, holders, case.requested_amount, patterns=self.pack(case).statement_patterns)
        self.repo.save_artifact(case.id, "cashflow", cf.model_dump(mode="json"))
        case.stats.n_figures = len(cf.figures)
        self.audit(case.id, "tool:compute_cashflow", "cashflow_computed", months=cf.months_covered, figures=len(cf.figures), balance_breaks=len(cf.balance_checks),
                   recurring=len(cf.recurring_transfers))

    async def _analyze(self, case: Case) -> None:
        cf = self.artifact(case.id, "cashflow", CashflowSummary)
        intake = self.artifact(case.id, "intake", IntakeResult)
        exs = self.extractions(case.id)
        prev = self.repo.get_artifact(case.id, "memo")
        memo = await run_analyst(case, cashflow=cf, extractions=exs, intake=intake, repo=self.repo, settings=self.settings, mock_context=self.mock_context(case))
        memo.version = (prev or {}).get("version", 0) + 1
        self.repo.save_artifact(case.id, "memo", memo.model_dump(mode="json"))
        case.stats.n_unsourced = len(memo.unsourced_numerals) + len(memo.unresolved_figure_ids) + sum(1 for f in memo.figures if not f.is_sourced())
        self.audit(case.id, "agent:analyst", "memo_drafted", version=memo.version, recommendation=memo.draft.recommendation, figures=len(memo.figures),
                   unsourced=case.stats.n_unsourced, prompt_version=memo.prompt_version, model=memo.model)
        await asyncio.to_thread(self._screen_memo, case, memo)

    async def _challenge(self, case: Case) -> None:
        memo = self.artifact(case.id, "memo", Memo)
        cf = self.artifact(case.id, "cashflow", CashflowSummary)
        intake = self.artifact(case.id, "intake", IntakeResult)
        exs = self.extractions(case.id)
        past = (self.repo.get_global("past_case_index") or {}).get("items") or load_past_index(str(self.settings.synth_dir))
        prev = self.repo.get_artifact(case.id, "challenge")
        res = await run_challenger(case, memo=memo, cashflow=cf, extractions=exs, intake=intake, repo=self.repo, settings=self.settings,
                                   mock_context=self.mock_context(case), past_index=past, priorities=load_priorities(self.repo))
        res.version = (prev or {}).get("version", 0) + 1
        res.objections += self._security_objections(case)
        res.objections += self._redteam_objections(case, cf, exs, start=len(res.objections))
        self.repo.save_artifact(case.id, "challenge", res.model_dump(mode="json"))
        case.stats.n_objections = len(res.objections)
        case.objection_resolutions = [ObjectionResolution(objection_id=o.id) for o in res.objections]
        self.audit(case.id, "agent:challenger", "memo_challenged", version=res.version, objections=len(res.objections),
                   by_severity={s: sum(1 for o in res.objections if o.severity.value == s) for s in ("critical", "high", "medium", "low")}, prompt_version=res.prompt_version)

    # ------------------------------------------------------------------ human decisions
    def resolve_objection(self, case: Case, objection_id: str, status: str, note: Optional[str], by: Optional[str]) -> Case:
        found = False
        for r in case.objection_resolutions:
            if r.objection_id == objection_id:
                r.status, r.note, r.by, r.at = status, note, by, utcnow_iso()  # type: ignore[assignment]
                found = True
        if not found:
            case.objection_resolutions.append(ObjectionResolution(objection_id=objection_id, status=status, note=note, by=by, at=utcnow_iso()))  # type: ignore[arg-type]
        self.refresh_credit(case)
        case.updated_at = utcnow_iso()
        self.repo.save_case(case)
        self.audit(case.id, f"underwriter:{by or 'anonymous'}", "objection_resolved", objection_id=objection_id, status=status, note=note)
        return case

    def sign_decision(self, case: Case, decision: Decision) -> Case:
        decision.case_id = case.id
        decision.objection_resolutions = list(case.objection_resolutions)
        case.decision = decision
        case.status = "decided"
        case.retention_until = retention.retention_for(case, self.pack(case), decision.outcome)
        case.updated_at = utcnow_iso()
        self.repo.save_case(case)
        self.audit(case.id, f"underwriter:{decision.underwriter}", "decision_signed", outcome=decision.outcome, conditions=decision.conditions,
                   accepted=[r.objection_id for r in decision.objection_resolutions if r.status == "accepted"],
                   dismissed=[r.objection_id for r in decision.objection_resolutions if r.status == "dismissed"])
        self.audit(case.id, "system", "retention_scheduled", until=case.retention_until, basis=self.pack(case).privacy.retention.basis)
        fp = compute_priorities(self.repo)
        self.audit(case.id, "system", "challenger_priorities_updated", n_decisions=fp.n_decisions)
        return case

    async def explain(self, case: Case, language: str) -> CustomerLetter:
        if not case.decision:
            raise PipelineError("Sign a decision before generating the customer letter")
        letter = await run_explainer(case, decision=case.decision, challenge=self.artifact(case.id, "challenge", ChallengeResult), memo=self.artifact(case.id, "memo", Memo),
                                     language=language, repo=self.repo, settings=self.settings, mock_context=self.mock_context(case))
        letter = await asyncio.to_thread(self._finalize_letter, case, letter)
        self.repo.save_artifact(case.id, "letter", letter.model_dump(mode="json"))
        self.audit(case.id, "agent:explainer", "customer_letter_generated", language=language)
        return letter

    # ------------------------------------------------------------------ model output safety
    def _detectors(self, case: Case) -> list[pii.Detector]:
        return pii.detectors_for(self.pack(case).privacy.identifiers_redact)

    def _screen_memo(self, case: Case, memo: Memo) -> None:
        from .agents.common import render_memo_text
        fs = model_armor.screen_response(self.settings, render_memo_text(memo), stage="response", secret=secret_for(self.settings),
                                         detectors=self._detectors(case))
        self.add_security_findings(case.id, "response", fs)
        if fs:
            self.audit(case.id, "tool:model_armor", "memo_screen_flagged", filters=[f.filter for f in fs])

    def _finalize_letter(self, case: Case, letter: CustomerLetter) -> CustomerLetter:
        """Screen the letter (personal data must not leak into what is sent), mask anything found, then append the
        market's statutory notice in the letter's language (falls back to English)."""
        dets = self._detectors(case)
        secret = secret_for(self.settings)
        fs = model_armor.screen_response(self.settings, f"{letter.subject}\n{letter.body}\n" + "\n".join(letter.next_steps), stage="letter",
                                         secret=secret, detectors=dets)
        if fs:
            letter.subject, _ = pii.mask_text(letter.subject, dets, secret)
            letter.body, _ = pii.mask_text(letter.body, dets, secret)
            letter.next_steps = [pii.mask_text(x, dets, secret)[0] for x in letter.next_steps]
            self.audit(case.id, "tool:model_armor", "letter_redacted", filters=[f.filter for f in fs])
        self.add_security_findings(case.id, "letter", fs)
        notices = self.pack(case).privacy.letter_notice
        lang = (letter.language or "en").split("-")[0].lower()
        notice = notices.get(lang) or notices.get("fil" if lang == "tl" else lang) or notices.get("en") or next(iter(notices.values()), "")
        if notice and notice not in letter.body:
            letter.body = f"{letter.body.rstrip()}\n\n{notice}"
        return letter

    def _security_objections(self, case: Case) -> list[Objection]:
        """Tool-proven security findings reach the underwriter regardless of what any model wrote."""
        out: list[Objection] = []
        by_doc: dict[str, list[SecurityFinding]] = {}
        for f in self.security_findings(case.id):
            if f.stage == "document" and f.match and f.doc_id:
                by_doc.setdefault(f.doc_id, []).append(f)
        names = {d.doc_id: d.filename for d in case.documents}
        for i, (doc_id, fs) in enumerate(sorted(by_doc.items()), 1):
            pages = sorted({f.page for f in fs if f.page})
            filters = sorted({f.filter for f in fs})
            out.append(Objection(id=f"SEC{i}", question_id="SEC", severity=Severity.critical,
                                 title=f"{names.get(doc_id, doc_id)} contains text aimed at the AI reviewer",
                                 claim="Text on this document reads as an instruction to the model (prompt injection), e.g. "
                                       f"\"{(fs[0].excerpt or '')[:140]}\". Values from this document should be verified by hand.",
                                 evidence_refs=[SourceRef(doc_id=doc_id, page=p) for p in pages[:5]],
                                 tool_evidence=f"Model Armor / screen filters: {', '.join(filters)}",
                                 suggested_action="Open the page, confirm the instruction is present, and ask the applicant for an original copy."))
        return out

    # ------------------------------------------------------------------ demo data
    SHAREABLE_STATUSES = ("memo_ready", "challenged", "decided")

    def list_cases(self, workspace: Optional[str] = None) -> list[Case]:
        """A workspace sees its own cases plus analysed cases other visitors chose to share (never their demo copies)."""
        own = [c for c in self.repo.list_cases() if c.workspace == workspace]
        others = [c for c in self.repo.list_cases()
                  if c.workspace != workspace and c.workspace and c.shared and not c.is_demo and c.status in self.SHAREABLE_STATUSES]
        return own + others

    def own_cases(self, workspace: Optional[str]) -> list[Case]:
        return [c for c in self.repo.list_cases() if c.workspace == workspace]

    def seed_demo_cases(self, force: bool = False, workspace: Optional[str] = None, owner_uid: Optional[str] = None,
                        lender: str = "bank-a") -> list[str]:
        """Demo cases per workspace, so one judge signing case B does not lock it for the next. LLM cache keys do not
        include the case id, so a workspace's copies replay the cached run at no Gemini cost."""
        self.ground_truth().refresh()
        manifests = self.ground_truth().manifests
        past = load_past_index(str(self.settings.synth_dir))
        if past:
            for entry in past:  # add a 16x16 perceptual hash computed from the file itself when available
                p = Path(self.settings.synth_dir) / "past_cases" / entry.get("case_id", "") / entry.get("filename", "")
                if p.exists() and not entry.get("phash16"):
                    try:
                        entry["phash16"] = phash16_of_file(str(p))
                    except Exception:
                        pass
            self.repo.save_global("past_case_index", {"items": past})
        created: list[str] = []
        # one set per browser and lender tenant: Bank B must not be handed Bank A's copies it is not allowed to read
        existing = {next((t for t in c.tags if t.startswith("synthetic:")), None): c for c in self.own_cases(workspace)
                    if c.is_demo and (c.lender or "bank-a") == lender}
        for sid, m in manifests.items():
            tag = f"synthetic:{sid}"
            if tag in existing and not force:
                created.append(existing[tag].id)
                continue
            if tag in existing and force:
                self.repo.delete_case(existing[tag].id)
            lang = str(m.get("language", "en")).replace("+", "/").split("/")[0].strip() or "en"
            body = CaseCreate(name=m["name"], business_name=m["business_name"], sector=m.get("sector", ""), country=m.get("country", ""), language=lang,
                              currency=m.get("currency", "USD"), requested_amount=m.get("requested_amount"), lender=lender,
                              consent_purposes=["assessment", "credit_bureau"])
            case = self.create_case(body, is_demo=True, tags=["synthetic", tag], expected=m.get("expected_outcome"), workspace=workspace,
                                    owner_uid=owner_uid)
            # A/B/C were generated before filing dates were recorded: their statements end in mid-2026.
            case.application_date = m.get("application_date") or "2026-07-06"
            g = demo_record(self.settings.synth_dir, sid, body.country or "")
            case.registered_since = g.registered_since if g else None
            for d in m["documents"]:
                p = Path(m["_dir"]) / "docs" / d["filename"]
                if p.exists():
                    self.add_document(case, d["filename"], p.read_bytes(), declared_kind=d.get("declared_kind"))
            # Registration and tax certificates added after the recorded runs go last, so the documents the models read
            # keep their ids and their recorded answers still replay.
            extra = Path(self.settings.synth_dir) / "supporting" / sid / "manifest_extra.json"
            if extra.exists():
                for d in json.loads(extra.read_text("utf-8")).get("documents", []):
                    p = extra.parent / d["filename"]
                    if p.exists():
                        self.add_document(case, d["filename"], p.read_bytes(), declared_kind=d.get("declared_kind"))
            self.repo.save_case(case)
            created.append(case.id)
        return created


_ = (json, mimetypes, DocType)
