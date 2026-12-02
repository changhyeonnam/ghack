import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useParams, useSearchParams } from 'react-router-dom'
import {
  errorMessage,
  getAssessment,
  getRedTeam,
  getOutlook,
  getCase,
  getCashflow,
  getChallenge,
  getMemo,
  optional,
  resolveObjection,
  runStage,
  isSharedFromOthers,
  uploadDocuments,
} from '../api'
import { AssessmentView } from '../components/AssessmentView'
import { RedTeamPanel } from '../components/RedTeamPanel'
import { AuditView } from '../components/AuditView'
import { MarketContextPanel, PrivacyView, ReadinessView, ReadingAlertsPanel } from '../components/ComplianceViews'
import { EmptyState, Skeleton } from '../components/Badges'
import { CaseHeader } from '../components/CaseHeader'
import { CashflowView } from '../components/CashflowView'
import { DecisionView } from '../components/DecisionView'
import { DocumentViewer } from '../components/DocumentViewer'
import { Icon } from '../components/Icons'
import { MemoView } from '../components/MemoView'
import { OwnerCaseHeader, OwnerDashboard } from '../components/OwnerDashboard'
import { OWNER_STAGES } from '../assessment'
import { ObjectionsView } from '../components/ObjectionsView'
import { Pipeline } from '../components/Pipeline'
import { Crumbs } from '../components/Shell'
import { useBreakpoint } from '../components/theme'
import { useToast } from '../components/Toast'
import { ViewerContext, type ViewerApi, type ViewerSelection } from '../components/viewerContext'
import type { Case, CashflowSummary, ChallengeResult, CreditAssessment, Figure, Outlook, Memo, RedTeamReport, ResolutionStatus, SourceRef, StageName } from '../types'
import { STAGE_ORDER } from '../types'
import { isStaff, useSession } from '../session'

type Tab = 'overview' | 'memo' | 'objections' | 'readiness' | 'cashflow' | 'assessment' | 'integrity' | 'decision' | 'privacy' | 'audit'
const TABS: Array<{ id: Tab; label: string }> = [
  { id: 'memo', label: 'Memo' },
  { id: 'objections', label: 'Objections' },
  { id: 'readiness', label: 'Readiness' },
  { id: 'cashflow', label: 'Cashflow' },
  { id: 'assessment', label: 'Assessment' },
  { id: 'integrity', label: 'Moral hazard' },
  { id: 'decision', label: 'Decision' },
  { id: 'privacy', label: 'Privacy' },
  { id: 'audit', label: 'Audit' },
]
// The owner portal: an overview (status, indicative grade and limit, gaps, cash flow), then what the lender will
// check, the owner's own cash-flow detail, and what was masked. No memo, objections or audit.
const OWNER_TABS: Array<{ id: Tab; label: string }> = [
  { id: 'overview', label: 'Overview' },
  { id: 'readiness', label: 'Requirements' },
  { id: 'cashflow', label: 'Cash flow' },
  { id: 'privacy', label: 'Privacy' },
]

// Lender tabs shown in the bar; the rest open from the "more" menu (the open tab always stays visible).
const PRIMARY_TABS = new Set<Tab>(['memo', 'objections', 'assessment', 'integrity', 'decision'])

function MoreTabs({ tabs, onPick }: { tabs: Array<{ id: Tab; label: string }>; onPick: (t: Tab) => void }) {
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === 'Escape' : !ref.current?.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', close)
    return () => {
      document.removeEventListener('mousedown', close)
      document.removeEventListener('keydown', close)
    }
  }, [open])
  if (tabs.length === 0) return null
  return (
    <div className="tabs-more" ref={ref}>
      <button type="button" className={`tab tabs-more-btn${open ? ' active-more' : ''}`} aria-haspopup="menu" aria-expanded={open} aria-label={`More tabs: ${tabs.map((t) => t.label).join(", ")}`} title={tabs.map((t) => t.label).join(", ")} onClick={() => setOpen((v) => !v)}>
        More
        <span className="tab-count">{tabs.length}</span>
        <Icon name="chevron-down" size={14} />
      </button>
      {open ? (
        <div className="tabs-more-menu" role="menu">
          {tabs.map((t) => (
            <button
              key={t.id}
              type="button"
              role="menuitem"
              className="tabs-more-item"
              onClick={() => {
                setOpen(false)
                onPick(t.id)
              }}
            >
              {t.label}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  )
}

const POLL_MS = 2000

function stageDone(c: Case | null, name: StageName): boolean {
  return c?.stages.find((s) => s.name === name)?.status === 'done'
}
function stageKey(c: Case | null, name: StageName): string {
  const s = c?.stages.find((x) => x.name === name)
  return s ? `${s.status}:${s.finished_at ?? ''}` : ''
}

export default function Workbench() {
  const { id = '' } = useParams()
  const toast = useToast()
  const bp = useBreakpoint()
  const [params, setParams] = useSearchParams()
  const sess = useSession()
  const staff = isStaff(sess)
  const tabs = staff ? TABS : OWNER_TABS
  const tab = (tabs.some((t) => t.id === params.get('tab')) ? params.get('tab') : staff ? 'memo' : 'overview') as Tab
  const setTab = useCallback((t: Tab) => setParams({ tab: t }, { replace: true }), [setParams])

  const [kase, setKase] = useState<Case | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [running, setRunning] = useState<StageName | null>(null)
  const [runStartedAt, setRunStartedAt] = useState<number | null>(null)
  const [runQueue, setRunQueue] = useState<StageName[]>([])
  const [runError, setRunError] = useState<string | null>(null)
  const [uploading, setUploading] = useState(false)
  const [busyObjection, setBusyObjection] = useState<string | null>(null)

  const [memo, setMemo] = useState<Memo | null>(null)
  const [cashflow, setCashflow] = useState<CashflowSummary | null>(null)
  const [challenge, setChallenge] = useState<ChallengeResult | null>(null)
  const [artifactLoading, setArtifactLoading] = useState({ memo: false, cashflow: false, challenge: false })
  const [assessment, setAssessment] = useState<CreditAssessment | null>(null)
  const [assessmentLoading, setAssessmentLoading] = useState(false)
  const [assessmentError, setAssessmentError] = useState<string | null>(null)
  const [outlook, setOutlook] = useState<Outlook | null>(null)
  const [outlookLoading, setOutlookLoading] = useState(false)
  // Owner portal: "Analyse my documents" runs intake → extract → cashflow in one request while the case is polled.
  const [analysing, setAnalysing] = useState(false)

  const [selection, setSelection] = useState<ViewerSelection | null>(null)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const viewerRef = useRef<HTMLDivElement>(null)
  const nonce = useRef(0)

  // ---- Case loading & polling ----
  const refreshCase = useCallback(async () => {
    try {
      const c = await getCase(id)
      setKase(c)
      setLoadError(null)
      return c
    } catch (e) {
      setLoadError(errorMessage(e))
      return null
    }
  }, [id])

  useEffect(() => {
    setKase(null)
    setMemo(null)
    setCashflow(null)
    setChallenge(null)
    setAssessment(null)
    setOutlook(null)
    setSelection(null)
    void refreshCase()
  }, [refreshCase])

  const serverRunning = kase?.status === 'processing' || kase?.stages.some((s) => s.status === 'running')
  useEffect(() => {
    if (!running && !analysing && !serverRunning) return
    const t = window.setInterval(() => void refreshCase(), POLL_MS)
    return () => window.clearInterval(t)
  }, [running, analysing, serverRunning, refreshCase])

  // Default viewer document once the case loads.
  useEffect(() => {
    if (kase && !selection && kase.documents.length > 0) {
      setSelection({ docId: kase.documents[0]!.doc_id, page: 1, highlights: [], nonce: 0 })
    }
  }, [kase, selection])

  // Close the slide-over when leaving the mid breakpoint.
  useEffect(() => {
    if (bp !== 'mid') setDrawerOpen(false)
  }, [bp])

  // ---- Artifacts: (re)load when the owning stage finishes ----
  const cashflowKey = stageKey(kase, 'cashflow')
  const analyzeKey = stageKey(kase, 'analyze')
  const challengeKey = stageKey(kase, 'challenge')

  useEffect(() => {
    if (!cashflowKey.startsWith('done:')) {
      setCashflow(null)
      return
    }
    let cancelled = false
    setArtifactLoading((s) => ({ ...s, cashflow: true }))
    optional(getCashflow(id))
      .then((v) => !cancelled && setCashflow(v))
      .catch((e) => toast.error(`Cashflow: ${errorMessage(e)}`))
      .finally(() => !cancelled && setArtifactLoading((s) => ({ ...s, cashflow: false })))
    return () => {
      cancelled = true
    }
  }, [id, cashflowKey, toast])

  useEffect(() => {
    if (!analyzeKey.startsWith('done:') || !staff) {
      setMemo(null)
      return
    }
    let cancelled = false
    setArtifactLoading((s) => ({ ...s, memo: true }))
    optional(getMemo(id))
      .then((v) => !cancelled && setMemo(v))
      .catch((e) => toast.error(`Memo: ${errorMessage(e)}`))
      .finally(() => !cancelled && setArtifactLoading((s) => ({ ...s, memo: false })))
    return () => {
      cancelled = true
    }
  }, [id, analyzeKey, toast, staff])

  useEffect(() => {
    if (!challengeKey.startsWith('done:') || !staff) {
      setChallenge(null)
      return
    }
    let cancelled = false
    setArtifactLoading((s) => ({ ...s, challenge: true }))
    optional(getChallenge(id))
      .then((v) => !cancelled && setChallenge(v))
      .catch((e) => toast.error(`Challenge: ${errorMessage(e)}`))
      .finally(() => !cancelled && setArtifactLoading((s) => ({ ...s, challenge: false })))
    return () => {
      cancelled = true
    }
  }, [id, challengeKey, toast, staff])

  // The indicative grade is recomputed server-side after the cashflow and challenge stages and after each
  // underwriter action, so refetch it when any of those change.
  const resolutionsKey = (kase?.objection_resolutions ?? []).map((r) => `${r.objection_id}:${r.status}`).join(',')
  const assessmentKey = kase
    ? [
        cashflowKey,
        challengeKey,
        resolutionsKey,
        kase.documents.length,
        kase.decision?.decided_at ?? '',
        (kase.attestations ?? []).length,
        (kase.consents ?? []).length,
        staff ? 'lender' : 'owner',
      ].join('|')
    : ''
  useEffect(() => {
    if (!assessmentKey) return
    let cancelled = false
    setAssessmentLoading(true)
    optional(getAssessment(id))
      .then((v) => {
        if (cancelled) return
        setAssessment(v)
        setAssessmentError(null)
      })
      .catch((e) => !cancelled && setAssessmentError(errorMessage(e)))
      .finally(() => !cancelled && setAssessmentLoading(false))
    return () => {
      cancelled = true
    }
  }, [id, assessmentKey])

  // Moral-hazard checks (lender only) follow the same inputs; loaded here so the tab can show how many fired.
  const [redTeam, setRedTeam] = useState<RedTeamReport | null>(null)
  const [redTeamError, setRedTeamError] = useState<string | null>(null)
  useEffect(() => {
    if (!assessmentKey || !staff) return
    let cancelled = false
    optional(getRedTeam(id))
      .then((v) => {
        if (cancelled) return
        setRedTeam(v)
        setRedTeamError(null)
      })
      .catch((e) => !cancelled && setRedTeamError(errorMessage(e)))
    return () => {
      cancelled = true
    }
  }, [id, assessmentKey, staff])

  // The outlook (money mix, projection, peers) follows the same inputs as the assessment.
  useEffect(() => {
    if (!assessmentKey) return
    let cancelled = false
    setOutlookLoading(true)
    optional(getOutlook(id))
      .then((v) => !cancelled && setOutlook(v))
      .catch(() => !cancelled && setOutlook(null))
      .finally(() => !cancelled && setOutlookLoading(false))
    return () => {
      cancelled = true
    }
  }, [id, assessmentKey])

  // ---- Pipeline control ----
  const runStages = useCallback(
    async (stages: StageName[]) => {
      setRunError(null)
      setRunQueue(stages)
      setRunStartedAt(Date.now())
      for (const stage of stages) {
        setRunning(stage)
        try {
          const c = await runStage(id, stage)
          setKase(c)
          const st = c.stages.find((s) => s.name === stage)
          if (st?.status === 'failed') {
            setRunError(`${stage} failed: ${st.error ?? 'unknown error'}`)
            break
          }
        } catch (e) {
          const msg = `${stage} failed: ${errorMessage(e)}`
          setRunError(msg)
          toast.error(msg)
          await refreshCase()
          break
        }
      }
      setRunning(null)
      setRunQueue([])
      setRunStartedAt(null)
      await refreshCase()
    },
    [id, refreshCase, toast],
  )

  const pendingStages = useMemo(
    () =>
      STAGE_ORDER.filter((s) => kase?.stages.find((x) => x.name === s)?.status !== 'done').filter((s) => staff || OWNER_STAGES.includes(s)),
    [kase, staff],
  )

  const onRunNext = () => {
    const next = pendingStages[0]
    if (next) void runStages([next])
  }
  const onRunAll = () => {
    if (pendingStages.length > 0) void runStages(pendingStages)
  }
  const onRerun = (stage: StageName) => {
    // Re-running a stage re-runs it and everything after it.
    const idx = STAGE_ORDER.indexOf(stage)
    void runStages(STAGE_ORDER.slice(idx).filter((s) => staff || OWNER_STAGES.includes(s)))
  }

  // Owner: read the documents up to the cash-flow model. If it already ran, re-read from intake so newly added
  // documents are included.
  const onAnalyse = useCallback(async () => {
    if (analysing || running) return
    setRunError(null)
    setAnalysing(true)
    setRunStartedAt(Date.now())
    try {
      const current = (await getCase(id)) ?? kase
      const ownerDone = OWNER_STAGES.every((n) => current?.stages.find((s) => s.name === n)?.status === 'done')
      let c: Case
      if (ownerDone) {
        c = await runStage(id, 'intake')
        setKase(c)
      }
      c = await runStage(id, 'all')
      setKase(c)
      const failed = c.stages.find((s) => OWNER_STAGES.includes(s.name) && s.status === 'failed')
      if (failed) setRunError(failed.error ?? `${failed.name} failed`)
      else toast.success('Your documents are analysed')
    } catch (e) {
      const msg = errorMessage(e)
      setRunError(msg)
      toast.error(`Analysis failed: ${msg}`)
    } finally {
      setAnalysing(false)
      setRunStartedAt(null)
      await refreshCase()
    }
  }, [analysing, running, id, kase, refreshCase, toast])

  // Arriving from "Analyse my documents" on the new-application page: start once the case has loaded.
  const autoAnalysed = useRef(false)
  useEffect(() => {
    if (staff || autoAnalysed.current || !kase || params.get('analyse') !== '1') return
    autoAnalysed.current = true
    setParams({ tab: 'overview' }, { replace: true })
    if (kase.documents.length > 0) void onAnalyse()
  }, [staff, kase, params, setParams, onAnalyse])

  const onUpload = async (files: File[], kind?: string | null) => {
    setUploading(true)
    try {
      const c = await uploadDocuments(id, files, kind ? files.map(() => kind) : undefined)
      setKase(c)
      const certs = kind ? c.documents.slice(-files.length).every((d) => d.supporting) : false
      toast.success(
        certs
          ? `Added ${files.length} file${files.length === 1 ? '' : 's'}. Your checklist, grade and limit are updated.`
          : `Uploaded ${files.length} file${files.length === 1 ? '' : 's'}. Analyse again to include ${files.length === 1 ? 'it' : 'them'} in your numbers.`,
      )
    } catch (e) {
      toast.error(`Upload failed: ${errorMessage(e)}`)
    } finally {
      setUploading(false)
    }
  }

  // Owner uploads from any tab; `kind` tells the API which checklist item the file answers.
  const ownerInput = useRef<HTMLInputElement>(null)
  const ownerKind = useRef<string | null>(null)
  const pickOwnerUpload = (kind: string | null) => {
    ownerKind.current = kind
    ownerInput.current?.click()
  }

  const onResolve = async (objectionId: string, status: ResolutionStatus) => {
    setBusyObjection(objectionId)
    try {
      setKase(await resolveObjection(id, objectionId, { status, by: 'demo-underwriter' }))
    } catch (e) {
      toast.error(`Could not update objection: ${errorMessage(e)}`)
    } finally {
      setBusyObjection(null)
    }
  }

  // Catalog figures for the Assessment tab's evidence chips: cash-flow model first, memo figures on top.
  const figures = useMemo(() => {
    const m = new Map<string, Figure>()
    for (const f of cashflow?.figures ?? []) m.set(f.id, f)
    for (const f of memo?.figures ?? []) if (!m.has(f.id)) m.set(f.id, f)
    return m
  }, [cashflow, memo])

  const onExportMemo = () => {
    if (tab !== 'memo') setTab('memo')
    window.setTimeout(() => window.print(), 200)
  }

  // ---- Viewer API ----
  const revealViewer = useCallback(() => {
    if (bp === 'mid') setDrawerOpen(true)
    else if (bp === 'narrow') viewerRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }, [bp])

  const viewerApi = useMemo<ViewerApi>(() => {
    const documents = kase?.documents ?? []
    const docName = (docId: string) => documents.find((d) => d.doc_id === docId)?.filename ?? docId
    const openRefs = (refs: SourceRef[], label: string) => {
      if (refs.length === 0) return
      nonce.current += 1
      const first = refs[0]!
      setSelection({
        docId: first.doc_id,
        page: first.page || 1,
        highlights: refs.map((ref, i) => ({ ref, label, index: i + 1 })),
        nonce: nonce.current,
      })
      revealViewer()
    }
    return {
      caseId: id,
      documents,
      selection,
      docName,
      openRefs,
      openRef: (ref, label) => openRefs([ref], label),
      openDocument: (docId, page = 1) => {
        const doc = documents.find((d) => d.doc_id === docId)
        const clamped = Math.min(Math.max(1, page), doc?.pages ?? page)
        setSelection((prev) => ({
          docId,
          page: clamped,
          // Keep highlights when just paging within the same doc so the user can return to them.
          highlights: prev && prev.docId === docId ? prev.highlights : [],
          nonce: prev?.nonce ?? 0,
        }))
      },
    }
  }, [id, kase?.documents, selection, revealViewer])

  // ---- Render ----
  if (loadError && !kase) {
    return (
      <div className="page narrow">
        <Crumbs items={[{ label: 'Portfolio', to: '/' }, { label: 'Case' }]} />
        <EmptyState icon="alert-circle" title="Could not load case" hint={loadError} tone="bad" />
      </div>
    )
  }
  if (!kase) return <WorkbenchSkeleton />

  const refreshKey = `${kase.updated_at}|${kase.status}|${kase.stats.n_llm_calls}`
  const viewer = <DocumentViewer />
  const viewerAside =
    bp === 'mid' ? (
      <>
        <div className={`drawer-scrim${drawerOpen ? ' open' : ''}`} onClick={() => setDrawerOpen(false)} aria-hidden="true" />
        <aside className={`wb-right drawer${drawerOpen ? ' open' : ''}`} ref={viewerRef} aria-label="Document viewer" aria-hidden={!drawerOpen}>
          <button className="drawer-close icon-btn" onClick={() => setDrawerOpen(false)} aria-label="Close viewer">
            <Icon name="x" />
          </button>
          {viewer}
        </aside>
      </>
    ) : (
      <aside className="wb-right" ref={viewerRef} aria-label="Document viewer">
        {viewer}
      </aside>
    )

  if (!staff) {
    const overview = tab === 'overview'
    return (
      <ViewerContext.Provider value={viewerApi}>
        <div className={`workbench owner-wb bp-${bp}`}>
          <OwnerCaseHeader kase={kase} assessment={assessment} onOpenViewer={bp === 'mid' && !overview ? () => setDrawerOpen(true) : undefined} />
          <nav className="tabs owner-tabs" role="tablist">
            <span className="portal-tag" title="Owner portal: see your cash flow, what lenders require and what you could borrow">
              <Icon name="user" size={12} /> Owner portal
            </span>
            {tabs.map((t) => (
              <button key={t.id} role="tab" aria-selected={tab === t.id} className={`tab${tab === t.id ? ' active' : ''}`} onClick={() => setTab(t.id)}>
                {t.label}
                {t.id === 'overview' && assessment?.grade ? <span className="tab-count">{assessment.grade}</span> : null}
              </button>
            ))}
            {!isSharedFromOthers(kase) && kase.status !== 'decided' ? (
              <button type="button" className="btn btn-secondary btn-sm owner-add-docs" disabled={uploading} onClick={() => pickOwnerUpload(null)}>
                <Icon name="upload" size={14} /> Add documents
              </button>
            ) : null}
            <input
              ref={ownerInput}
              type="file"
              multiple
              hidden
              accept=".pdf,.jpg,.jpeg,.png,.webp"
              onChange={(e) => {
                if (e.target.files && e.target.files.length > 0) void onUpload(Array.from(e.target.files), ownerKind.current)
                e.target.value = ''
              }}
            />
          </nav>
          {overview ? (
            <div className="owner-page">
              <OwnerDashboard
                kase={kase}
                assessment={assessment}
                assessmentLoading={assessmentLoading}
                assessmentError={assessmentError}
                cashflow={cashflow}
                cashflowLoading={artifactLoading.cashflow}
                analysing={analysing}
                runStartedAt={runStartedAt}
                runError={runError}
                onAnalyse={() => void onAnalyse()}
                onUpload={(files, kind) => void onUpload(files, kind)}
                uploading={uploading}
                readOnly={isSharedFromOthers(kase)}
                outlook={outlook}
                outlookLoading={outlookLoading}
              />
            </div>
          ) : (
            <div className="owner-grid">
              <main className="wb-center">
                <div className={`tab-panel panel-${tab}`}>
                  {tab === 'cashflow' && stageDone(kase, 'cashflow') ? <MarketContextPanel kase={kase} /> : null}
                  {tab === 'cashflow' ? (
                    <CashflowView cashflow={cashflow} cashflowDone={stageDone(kase, 'cashflow')} loading={artifactLoading.cashflow} />
                  ) : null}
                  {tab === 'readiness' ? (
                    <ReadinessView kase={kase} onCaseUpdate={setKase} onUpload={isSharedFromOthers(kase) ? undefined : pickOwnerUpload} uploading={uploading} />
                  ) : null}
                  {tab === 'privacy' ? <PrivacyView kase={kase} /> : null}
                </div>
              </main>
              {viewerAside}
            </div>
          )}
        </div>
      </ViewerContext.Provider>
    )
  }

  return (
    <ViewerContext.Provider value={viewerApi}>
      <div className={`workbench bp-${bp}`}>
        <CaseHeader
          kase={kase}
          memo={memo}
          challenge={challenge}
          onExportMemo={onExportMemo}
          onOpenViewer={bp === 'mid' ? () => setDrawerOpen(true) : undefined}
        />
        <div className="wb-grid">
          <Pipeline
            kase={kase}
            running={running}
            runQueue={runQueue}
            runStartedAt={runStartedAt}
            runError={runError}
            onRunNext={onRunNext}
            onRunAll={onRunAll}
            onRerun={onRerun}
            onUpload={(files) => void onUpload(files)}
            uploading={uploading}
          />

          <main className="wb-center">
            <nav className="tabs" role="tablist">
              {(staff ? tabs.filter((t) => PRIMARY_TABS.has(t.id) || t.id === tab) : tabs).map((t) => {
                let count: number | null = null
                if (t.id === 'objections' && challenge) count = challenge.objections.length
                if (t.id === 'integrity' && redTeam) count = redTeam.signals.length
                const grade = t.id === 'assessment' ? (assessment?.grade ?? kase.stats.credit_grade ?? null) : null
                return (
                  <button
                    key={t.id}
                    role="tab"
                    aria-selected={tab === t.id}
                    className={`tab${tab === t.id ? ' active' : ''}`}
                    onClick={() => setTab(t.id)}
                  >
                    {t.label}
                    {count !== null ? <span className="tab-count">{count}</span> : null}
                    {grade ? <span className={`tab-count tab-grade grade-text-${grade.toLowerCase()}`}>{grade}</span> : null}
                    {t.id === 'decision' && kase.decision ? (
                      <span className="tab-check">
                        <Icon name="check" size={12} />
                      </span>
                    ) : null}
                  </button>
                )
              })}
              {staff ? <MoreTabs tabs={tabs.filter((t) => !PRIMARY_TABS.has(t.id) && t.id !== tab)} onPick={setTab} /> : null}
            </nav>
            <div className={`tab-panel panel-${tab}`}>
              {tab === 'memo' ? (
                <MemoView memo={memo} kase={kase} analyzeDone={stageDone(kase, 'analyze')} loading={artifactLoading.memo} />
              ) : null}
              {tab === 'objections' ? (
                <ObjectionsView
                  kase={kase}
                  challenge={challenge}
                  memo={memo}
                  challengeDone={stageDone(kase, 'challenge')}
                  loading={artifactLoading.challenge}
                  busyId={busyObjection}
                  onResolve={(oid, status) => void onResolve(oid, status)}
                />
              ) : null}
              {tab === 'cashflow' && stageDone(kase, 'cashflow') ? <MarketContextPanel kase={kase} /> : null}
              {tab === 'cashflow' ? (
                <CashflowView cashflow={cashflow} cashflowDone={stageDone(kase, 'cashflow')} loading={artifactLoading.cashflow} />
              ) : null}
              {tab === 'assessment' ? (
                <AssessmentView
                  assessment={assessment}
                  loading={assessmentLoading}
                  error={assessmentError}
                  cashflowDone={stageDone(kase, 'cashflow')}
                  figures={figures}
                  outlook={outlook}
                  period={cashflow ? `${cashflow.months_covered} months` : 'in the statement period'}
                />
              ) : null}
              {tab === 'integrity' ? (
                stageDone(kase, 'cashflow') ? (
                  <RedTeamPanel report={redTeam} error={redTeamError} />
                ) : (
                  <section className="panel">
                    <p className="muted">Moral-hazard checks run once the cash flow is built. Run the analysis first.</p>
                  </section>
                )
              ) : null}
              {tab === 'decision' ? (
                <>
                  <ReadingAlertsPanel kase={kase} onCaseUpdate={setKase} />
                  <DecisionView kase={kase} memo={memo} challenge={challenge} onCaseUpdate={setKase} />
                </>
              ) : null}
              {tab === 'readiness' ? <ReadinessView kase={kase} onCaseUpdate={setKase} /> : null}
              {tab === 'privacy' ? <PrivacyView kase={kase} /> : null}
              {tab === 'audit' ? <AuditView caseId={id} refreshKey={refreshKey} /> : null}
            </div>
          </main>

          {viewerAside}
        </div>
      </div>
    </ViewerContext.Provider>
  )
}

function WorkbenchSkeleton() {
  return (
    <div className="workbench" aria-busy="true">
      <div className="case-header">
        <div className="case-header-row">
          <Skeleton w={240} h={20} />
          <Skeleton w={90} h={22} radius={999} />
        </div>
        <div className="stats-strip">
          <Skeleton w={360} h={12} />
        </div>
      </div>
      <div className="wb-grid">
        <aside className="rail">
          <div className="rail-section">
            <Skeleton w={80} h={12} />
            <div className="skeleton-stack">
              {Array.from({ length: 5 }, (_, i) => (
                <Skeleton key={i} h={32} />
              ))}
            </div>
          </div>
        </aside>
        <main className="wb-center">
          <div className="tabs">
            {TABS.map((t) => (
              <span key={t.id} className="tab">
                <Skeleton w={56} h={12} />
              </span>
            ))}
          </div>
          <div className="tab-panel">
            <div className="skeleton-stack">
              <Skeleton w="60%" h={24} />
              <Skeleton w="40%" h={12} />
              <div className="skeleton-row">
                {Array.from({ length: 4 }, (_, i) => (
                  <Skeleton key={i} h={64} />
                ))}
              </div>
              <Skeleton w="100%" h={12} />
              <Skeleton w="92%" h={12} />
              <Skeleton w="70%" h={12} />
            </div>
          </div>
        </main>
        <aside className="wb-right">
          <div className="viewer">
            <div className="viewer-toolbar">
              <Skeleton w="50%" h={28} />
            </div>
            <div className="viewer-stage">
              <Skeleton w="80%" h={320} />
            </div>
          </div>
        </aside>
      </div>
    </div>
  )
}
