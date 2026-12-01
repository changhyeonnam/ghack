// Owner portal home: the owner's applications as cards, each with where it stands and an indicative grade and limit.
import { inMarket, useMarket } from '../market'
import { OtherMarkets } from '../components/OtherMarkets'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { errorMessage, getAssessment, isSharedFromOthers, listCases, optional, seedDemo } from '../api'
import { GradeBadge } from '../components/AssessmentView'
import { Skeleton, Spinner } from '../components/Badges'
import { Icon } from '../components/Icons'
import { useToast } from '../components/Toast'
import { countryFlag, countryName, formatCompact, formatRelative } from '../format'
import type { AssessmentStatus, Case } from '../types'

interface StatusInfo {
  status: AssessmentStatus
  label: string
  market: string
}

const STATUS_TONE: Record<AssessmentStatus, string> = {
  needs_documents: 'info',
  processing: 'info',
  missing_items: 'warn',
  ready_to_apply: 'good',
  under_review: 'good',
  decided: 'good',
}

export default function OwnerApplications() {
  const [cases, setCases] = useState<Case[] | null>(null)
  const [loading, setLoading] = useState(true)
  const [seeding, setSeeding] = useState(false)
  const [statuses, setStatuses] = useState<Record<string, StatusInfo | null>>({})
  const toast = useToast()
  const navigate = useNavigate()

  const autoSeeded = useRef(false)
  const refresh = useCallback(async () => {
    try {
      let list = await listCases()
      // First visit from this browser: prepare its own copy of the demo cases (once per page load, never loops).
      if (!autoSeeded.current && !list.some((c) => c.is_demo && c.workspace === 'you')) {
        autoSeeded.current = true
        await seedDemo()
        list = await listCases()
      }
      setCases(list)
      setStatuses({})
    } catch (e) {
      toast.error(`Could not load your applications: ${errorMessage(e)}`)
    } finally {
      setLoading(false)
    }
  }, [toast])

  useEffect(() => {
    void refresh()
  }, [refresh])

  // Status per application comes from the assessment endpoint; fetch lazily (bounded).
  useEffect(() => {
    if (!cases) return
    const targets = cases.filter((c) => !(c.id in statuses)).slice(0, 25)
    if (targets.length === 0) return
    let cancelled = false
    void Promise.all(
      targets.map(async (c) => {
        const a = await optional(getAssessment(c.id)).catch(() => null)
        return [c.id, a ? { status: a.status, label: a.status_label, market: a.market_name } : null] as const
      }),
    ).then((pairs) => {
      if (cancelled) return
      setStatuses((prev) => {
        const next = { ...prev }
        for (const [id, info] of pairs) next[id] = info
        return next
      })
    })
    return () => {
      cancelled = true
    }
  }, [cases, statuses])

  async function onSeed() {
    setSeeding(true)
    try {
      const res = await seedDemo()
      toast.success(`Loaded ${res.cases.length} demo application${res.cases.length === 1 ? '' : 's'}`)
      await refresh()
    } catch (e) {
      toast.error(`Demo seed failed: ${errorMessage(e)}`)
    } finally {
      setSeeding(false)
    }
  }

  const market = useMarket()
  const sorted = useMemo(
    () => (cases ?? []).filter((c) => inMarket(c, market)).sort((a, b) => (a.updated_at < b.updated_at ? 1 : -1)),
    [cases, market],
  )

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1 className="page-title">My applications</h1>
          <p className="page-sub">
            Upload your statements and receipts, see your cash flow, what lenders in your country require, and roughly how much you could borrow.
          </p>
        </div>
        <div className="page-actions">
          <button className="btn btn-secondary" onClick={() => void onSeed()} disabled={seeding}>
            {seeding ? <Spinner small /> : <Icon name="layers" />} Load demo cases
          </button>
          <button className="btn btn-primary" onClick={() => navigate('/cases/new')}>
            <Icon name="plus" /> Start a new application
          </button>
        </div>
      </header>

      {cases ? <OtherMarkets cases={cases} market={market} /> : null}
      {loading ? (
        <div className="app-cards" aria-busy="true">
          {Array.from({ length: 3 }, (_, i) => (
            <div key={i} className="app-card">
              <Skeleton w="60%" h={16} />
              <Skeleton w="40%" h={12} className="mt-2" />
              <div className="app-card-body">
                <Skeleton w={48} h={48} radius={999} />
                <Skeleton w="50%" h={24} />
              </div>
              <Skeleton w="100%" h={32} radius={8} />
            </div>
          ))}
        </div>
      ) : sorted.length === 0 ? (
        <section className="panel owner-empty">
          <h2 className="panel-title">Start your first application</h2>
          <p className="muted">Three steps, about five minutes of your time.</p>
          <ol className="how-steps">
            <li>
              <span className="how-num">1</span>
              <div>
                <strong>Upload</strong>
                <span className="muted small">Bank statements, marketplace seller screenshots, receipts and a photo of your shop.</span>
              </div>
            </li>
            <li>
              <span className="how-num">2</span>
              <div>
                <strong>We read it</strong>
                <span className="muted small">Every number is read from your pages and linked back to where it came from. Personal IDs are masked first.</span>
              </div>
            </li>
            <li>
              <span className="how-num">3</span>
              <div>
                <strong>See your readiness and limit</strong>
                <span className="muted small">What your country's lenders still need, an indicative grade, and how much you could borrow.</span>
              </div>
            </li>
          </ol>
          <div className="form-actions">
            <button className="btn btn-primary" onClick={() => navigate('/cases/new')}>
              <Icon name="plus" /> Start a new application
            </button>
            <button className="btn btn-secondary" onClick={() => void onSeed()} disabled={seeding}>
              {seeding ? <Spinner small /> : null} Load demo cases
            </button>
          </div>
        </section>
      ) : (
        <div className="app-cards">
          {sorted.map((c) => (
            <AppCard key={c.id} c={c} info={statuses[c.id]} onOpen={(analyse) => navigate(`/cases/${c.id}${analyse ? "?analyse=1" : ""}`)} />
          ))}
          <button type="button" className="app-card app-card-new" onClick={() => navigate('/cases/new')}>
            <span className="app-card-new-icon" aria-hidden="true">
              <Icon name="plus" size={20} />
            </span>
            <strong>Start a new application</strong>
            <span className="muted small">Upload documents and see your indicative limit</span>
          </button>
        </div>
      )}
    </div>
  )
}

function AppCard({ c, info, onOpen }: { c: Case; info: StatusInfo | null | undefined; onOpen: (analyse: boolean) => void }) {
  const grade = c.stats.owner_grade ?? null
  const limit = c.stats.owner_max_loan
  const analysed = c.stages.some((s) => s.name === 'cashflow' && s.status === 'done')
  return (
    <article className="app-card">
      <div className="app-card-head">
        <div className="app-card-title">
          <h3 className="truncate" title={c.business_name}>
            {c.business_name || c.name}
          </h3>
          <div className="muted small">
            <span aria-hidden="true">{countryFlag(c.country)}</span> {info?.market ?? countryName(c.country)}
            {c.is_demo ? <span className="tag tag-demo">Demo</span> : null}
            {isSharedFromOthers(c) ? <span className="tag tag-shared">Shared</span> : null}
          </div>
        </div>
        {info === undefined ? (
          <Skeleton w={110} h={20} radius={999} />
        ) : info ? (
          <span className={`badge badge-sm owner-status-${STATUS_TONE[info.status]}`}>
            <span className="badge-dot" aria-hidden="true" />
            {info.label}
          </span>
        ) : null}
      </div>
      {analysed ? (
        <div className="app-card-body">
          <GradeBadge grade={grade} size="md" />
          <div className="app-card-limit">
            <span className="muted small">Indicative limit</span>
            <span className="mono app-card-amount">
              {limit ? formatCompact(limit, c.currency) : <span className="muted">Not eligible yet</span>}
            </span>
          </div>
        </div>
      ) : (
        <div className="app-card-body app-card-todo">
          <Icon name="spark" />
          <div className="app-card-limit">
            <strong>Not analysed yet</strong>
            <span className="muted small">We read your documents and estimate your grade and loan limit in about a minute.</span>
          </div>
        </div>
      )}
      <div className="app-card-foot">
        <span className="muted small">
          {c.documents.length} document{c.documents.length === 1 ? '' : 's'} · updated {formatRelative(c.updated_at)}
        </span>
        {analysed ? (
          <button className="btn btn-secondary btn-sm" onClick={() => onOpen(false)}>
            Open <Icon name="chevron-right" />
          </button>
        ) : (
          <button className="btn btn-primary btn-sm" onClick={() => onOpen(true)} disabled={c.documents.length === 0}>
            Analyse my documents <Icon name="chevron-right" />
          </button>
        )}
      </div>
    </article>
  )
}
