// The business owner's overview: where the application stands, an indicative grade and limit, what is missing under
// the market's rules, how the grade is built, and the owner's own monthly cash flow.
import { useEffect, useRef, useState } from 'react'
import { GRADE_MEANING, OWNER_STAGES, formatPoints, formatRate, ownerStep } from '../assessment'
import { Link } from 'react-router-dom'
import { isSharedFromOthers } from '../api'
import { countryFlag, countryName, docTypeLabel, formatCompact } from '../format'
import type { Case, CashflowSummary, CreditAssessment, Outlook } from '../types'
import { CapsNote, FactorBars, GapGroups, GradeBadge, RequestedVsLimit } from './AssessmentView'
import { DocIcon, EmptyState, Skeleton, Spinner } from './Badges'
import { BarChart } from './CashflowView'
import { ForecastChart, MoneyMix, OutlookSkeleton, PeersCard } from './OutlookCharts'
import { Icon } from './Icons'

const OWNER_STAGE_LABEL: Record<string, string> = {
  intake: 'Sorting your documents',
  extract: 'Reading every page',
  cashflow: 'Building your monthly cash flow',
}

const STEPS = ['Upload documents', 'Reading', 'Requirements', 'Ready to apply']

interface Props {
  kase: Case
  assessment: CreditAssessment | null
  assessmentLoading: boolean
  assessmentError: string | null
  outlook: Outlook | null
  outlookLoading: boolean
  cashflow: CashflowSummary | null
  cashflowLoading: boolean
  analysing: boolean
  runStartedAt: number | null
  runError: string | null
  onAnalyse: () => void
  onUpload: (files: File[]) => void
  uploading: boolean
  readOnly: boolean
}

function useElapsed(since: number | null): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (since === null) return
    const t = window.setInterval(() => setNow(Date.now()), 500)
    return () => window.clearInterval(t)
  }, [since])
  return since === null ? 0 : Math.max(0, now - since)
}

export function OwnerDashboard({
  kase,
  assessment: a,
  assessmentLoading,
  assessmentError,
  cashflow,
  cashflowLoading,
  analysing,
  runStartedAt,
  runError,
  onAnalyse,
  onUpload,
  uploading,
  readOnly,
  outlook,
  outlookLoading,
}: Props) {
  const fileInput = useRef<HTMLInputElement>(null)
  const gapsRef = useRef<HTMLElement>(null)
  const pickFiles = () => fileInput.current?.click()

  const stageRunning = kase.stages.some((s) => OWNER_STAGES.includes(s.name) && s.status === 'running')
  const busy = analysing || stageRunning
  const ownerDone = OWNER_STAGES.every((n) => kase.stages.find((s) => s.name === n)?.status === 'done')
  const failed = kase.stages.find((s) => OWNER_STAGES.includes(s.name) && s.status === 'failed')
  // Documents added after the last reading are not in the numbers yet.
  const intakeAt = kase.stages.find((s) => s.name === 'intake')?.finished_at ?? null
  const newDocs = ownerDone && intakeAt ? kase.documents.filter((d) => d.uploaded_at > intakeAt).length : 0

  // Without an assessment yet (older API or first load), derive the status from the case.
  const status = a?.status ?? (kase.documents.length === 0 ? 'needs_documents' : 'processing')
  const statusLabel = a?.status_label ?? (kase.documents.length === 0 ? 'Upload your documents to start' : 'Reading your documents')
  const step = ownerStep(status)
  const allDone = status === 'ready_to_apply' || status === 'under_review' || status === 'decided'

  return (
    <div className="owner-dash">
      <input
        ref={fileInput}
        type="file"
        multiple
        hidden
        accept=".pdf,.jpg,.jpeg,.png,.webp"
        onChange={(e) => {
          if (e.target.files && e.target.files.length > 0) onUpload(Array.from(e.target.files))
          e.target.value = ''
        }}
      />

      {/* 1. Status strip */}
      <section className={`panel status-strip${allDone ? ' is-ready' : ''}`} aria-label="Application status">
        <ol className="owner-steps">
          {STEPS.map((label, i) => {
            const state = i < step || (i === step && allDone) ? 'done' : i === step ? 'current' : 'todo'
            return (
              <li key={label} className={`owner-step os-${state}`}>
                <span className="owner-step-num" aria-hidden="true">
                  {state === 'done' ? <Icon name="check" size={12} /> : i === 1 && busy ? <Spinner small /> : i + 1}
                </span>
                <span className="owner-step-label">{label}</span>
              </li>
            )
          })}
        </ol>
        <div className="status-row">
          <div className="status-text">
            <div className="status-label">
              {allDone ? <Icon name="check-circle" size={16} /> : null}
              {busy ? 'Analysing your documents…' : statusLabel}
            </div>
            <div className="muted small">
              {kase.documents.length} document{kase.documents.length === 1 ? '' : 's'} uploaded
              {a ? ` · checked against ${a.market_name} rules` : ''}
            </div>
          </div>
          <div className="status-actions">
            {!readOnly && status !== 'needs_documents' && status !== 'decided' ? (
              <button type="button" className="btn btn-ghost btn-sm" onClick={pickFiles} disabled={uploading || busy}>
                {uploading ? <Spinner small /> : <Icon name="plus" />} Add documents
              </button>
            ) : null}
            <PrimaryAction
              status={status}
              busy={busy}
              uploading={uploading}
              readOnly={readOnly}
              onUpload={pickFiles}
              onAnalyse={onAnalyse}
              onGaps={() => gapsRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
            />
          </div>
        </div>
        {busy ? <AnalyseProgress kase={kase} since={runStartedAt} /> : null}
        {runError || (failed && !busy) ? (
          <div className="callout callout-bad small">
            <Icon name="alert-circle" size={14} />
            <span>
              We could not finish reading your documents{runError ? `: ${runError}` : failed?.error ? `: ${failed.error}` : '.'} Try again, or upload a
              clearer copy.
            </span>
          </div>
        ) : null}
        {newDocs > 0 && !busy && !readOnly ? (
          <div className="callout callout-action small">
            <Icon name="info" size={14} />
            <div className="callout-inline">
              {newDocs} new document{newDocs === 1 ? ' is' : 's are'} not in your numbers yet.
              <button type="button" className="btn btn-secondary btn-sm" onClick={onAnalyse}>
                <Icon name="refresh" /> Analyse again
              </button>
            </div>
          </div>
        ) : null}
      </section>

      {/* 2. Hero cards */}
      {assessmentLoading && !a ? (
        <HeroSkeleton />
      ) : !a || !a.available ? (
        <section className="panel">
          <EmptyState
            icon={assessmentError ? 'alert-circle' : 'layers'}
            tone={assessmentError ? 'bad' : undefined}
            title={assessmentError ? 'Your assessment could not be loaded' : 'Your grade and limit appear here'}
            hint={
              assessmentError ??
              (busy
                ? 'We are reading every page and building your monthly cash flow. Your grade and limit appear as soon as that is done.'
                : kase.documents.length > 0 && ownerDone
                  ? 'We could not find complete months in your bank statements. Upload your bank statement as a PDF from your bank app, then press Analyse again.'
                  : 'Upload at least one bank statement and press Analyse. We read every page, build your monthly cash flow, and check it against your country’s lending rules.')
            }
            action={
              readOnly ? undefined : kase.documents.length === 0 ? (
                <button className="btn btn-primary" onClick={pickFiles} disabled={uploading}>
                  {uploading ? <Spinner small /> : <Icon name="upload" />} Upload documents
                </button>
              ) : !busy && !ownerDone ? (
                <button className="btn btn-primary" onClick={onAnalyse}>
                  <Icon name="play" /> Analyse my documents
                </button>
              ) : undefined
            }
          />
        </section>
      ) : (
        <HeroCards a={a} />
      )}

      {/* 2b. Outlook: money mix, projection, peers */}
      {outlookLoading && !outlook ? (
        <OutlookSkeleton />
      ) : outlook && outlook.available ? (
        <OutlookSections outlook={outlook} period={cashflow ? `${cashflow.months_covered} months` : 'in the statement period'} ownLimit={a?.loan?.eligible ? a.loan.max_amount : null} />
      ) : null}

      {/* 3. Gaps */}
      {a && (a.gaps.length > 0 || a.next_grade) ? (
        <section className="panel" ref={gapsRef} id="owner-gaps">
          <div className="panel-head">
            <h3 className="panel-title">What’s missing for {a.market_name}</h3>
            <span className="muted small">
              {a.gaps.length === 0 ? 'Nothing missing' : `${a.gaps.length} item${a.gaps.length === 1 ? '' : 's'}`}
            </span>
          </div>
          {a.gaps.length > 0 ? <GapGroups gaps={a.gaps} onUpload={readOnly ? undefined : pickFiles} uploading={uploading || busy} /> : null}
          {a.next_grade ? (
            <div className="callout callout-action next-grade">
              <Icon name="spark" size={14} />
              <div>
                <span className="callout-k">To reach the next grade</span>
                {a.next_grade}
              </div>
            </div>
          ) : null}
        </section>
      ) : a && a.available ? (
        <section className="panel" ref={gapsRef} id="owner-gaps">
          <p className="good inline-icon">
            <Icon name="check-circle" size={14} /> Nothing is missing for {a.market_name}. Your file has everything the lender asks for.
          </p>
        </section>
      ) : null}

      {/* 4. Factors */}
      {a && a.available && a.factors.length > 0 ? (
        <section className="panel">
          <div className="panel-head">
            <h3 className="panel-title">How your grade is built</h3>
            <span className="muted small">Points earned out of points available</span>
          </div>
          <FactorBars factors={a.factors.filter((f) => f.key !== 'integrity')} currency={a.currency} />
        </section>
      ) : null}

      {/* 5. Cash flow */}
      {cashflowLoading && !cashflow ? (
        <section className="panel">
          <Skeleton w="30%" h={14} />
          <Skeleton w="100%" h={200} radius={8} className="mt-3" />
        </section>
      ) : cashflow ? (
        <section className="panel">
          <div className="panel-head">
            <h3 className="panel-title">Your cash flow</h3>
            <span className="muted small">
              {cashflow.months_covered} month{cashflow.months_covered === 1 ? '' : 's'} from your bank statements
            </span>
          </div>
          <div className="owner-tiles">
            <Tile label="Average money in" value={formatCompact(cashflow.avg_monthly_inflow, cashflow.currency)} hint="per month" />
            <Tile label="Average money out" value={formatCompact(cashflow.avg_monthly_outflow, cashflow.currency)} hint="per month" />
            <Tile
              label="Average left over"
              value={formatCompact(cashflow.avg_monthly_net, cashflow.currency)}
              hint="per month"
              tone={cashflow.avg_monthly_net >= 0 ? 'good' : 'bad'}
            />
          </div>
          {cashflow.monthly.length > 0 ? <BarChart rows={cashflow.monthly} currency={cashflow.currency} /> : <p className="muted small">No monthly rows.</p>}
        </section>
      ) : null}

      {/* Documents */}
      <section className="panel">
        <div className="panel-head">
          <h3 className="panel-title">
            Your documents <span className="chip mono">{kase.documents.length}</span>
          </h3>
          {!readOnly ? (
            <button type="button" className="btn btn-secondary btn-sm" onClick={pickFiles} disabled={uploading || busy || status === 'decided'}>
              {uploading ? <Spinner small /> : <Icon name="upload" />} Upload
            </button>
          ) : null}
        </div>
        {kase.documents.length === 0 ? (
          <p className="muted small">Bank statements (last 6 months), marketplace seller dashboards, receipts and a photo of your shop. PDF, JPG, PNG.</p>
        ) : (
          <ul className="owner-docs">
            {kase.documents.map((d) => (
              <li key={d.doc_id} className="owner-doc">
                <DocIcon mime={d.mime_type} />
                <span className="truncate" title={d.filename}>
                  {d.filename}
                </span>
                <span className="muted small">
                  {d.doc_type ? docTypeLabel(d.doc_type) : 'Not read yet'} · {d.pages}p
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
      {/* 6. Footer */}
      {a ? (
        <p className="muted small footnote owner-foot">
          {a.disclaimer}
          {a.loan ? (
            <>
              {' '}
              · {a.loan.product}
              {a.loan.reference ? ` · ${a.loan.reference}` : ''}
            </>
          ) : null}
        </p>
      ) : null}

    </div>
  )
}

function PrimaryAction({
  status,
  busy,
  uploading,
  readOnly,
  onUpload,
  onAnalyse,
  onGaps,
}: {
  status: CreditAssessment['status']
  busy: boolean
  uploading: boolean
  readOnly: boolean
  onUpload: () => void
  onAnalyse: () => void
  onGaps: () => void
}) {
  if (busy) {
    return (
      <button type="button" className="btn btn-primary" disabled>
        <Spinner small /> Analysing…
      </button>
    )
  }
  switch (status) {
    case 'needs_documents':
      return (
        <button type="button" className="btn btn-primary" onClick={onUpload} disabled={uploading || readOnly}>
          {uploading ? <Spinner small /> : <Icon name="upload" />} Upload documents
        </button>
      )
    case 'processing':
      return (
        <button type="button" className="btn btn-primary" onClick={onAnalyse} disabled={readOnly}>
          <Icon name="play" /> Analyse my documents
        </button>
      )
    case 'missing_items':
      return (
        <button type="button" className="btn btn-primary" onClick={onGaps}>
          See what’s missing <Icon name="chevron-down" />
        </button>
      )
    case 'decided':
      return (
        <button type="button" className="btn btn-secondary" disabled>
          <Icon name="pen" /> Decision signed
        </button>
      )
    default:
      return (
        <button type="button" className="btn btn-success" disabled>
          <Icon name="check" /> Your file is ready
        </button>
      )
  }
}

function AnalyseProgress({ kase, since }: { kase: Case; since: number | null }) {
  const elapsed = useElapsed(since)
  const done = OWNER_STAGES.filter((n) => kase.stages.find((s) => s.name === n)?.status === 'done').length
  const running = OWNER_STAGES.findIndex((n) => kase.stages.find((s) => s.name === n)?.status === 'running')
  const pct = ((running >= 0 ? running + 0.5 : done) / OWNER_STAGES.length) * 100
  return (
    <div className="owner-progress">
      <div className="progress is-running" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(pct)}>
        <div className="progress-bar" style={{ width: `${Math.max(6, pct)}%` }} />
      </div>
      <ol className="owner-progress-stages">
        {OWNER_STAGES.map((n) => {
          const st = kase.stages.find((s) => s.name === n)?.status ?? 'pending'
          return (
            <li key={n} className={`ops ops-${st}`}>
              {st === 'running' ? <Spinner small /> : st === 'done' ? <Icon name="check" size={12} /> : <span className="stage-dot" />}
              {OWNER_STAGE_LABEL[n]}
            </li>
          )
        })}
        {since !== null ? <li className="mono muted ops-timer">{Math.floor(elapsed / 1000)} s</li> : null}
      </ol>
      <p className="muted small">A first reading takes about two minutes. You can leave this page; the analysis keeps running.</p>
    </div>
  )
}

function HeroCards({ a }: { a: CreditAssessment }) {
  const loan = a.loan
  return (
    <section className="hero-cards" aria-label="Your indicative grade and limit">
      <div className="hero-card">
        <div className="hero-label">Indicative grade</div>
        <div className="hero-grade">
          <GradeBadge grade={a.grade} size="xl" />
          <div>
            <div className="hero-score mono">
              {a.score === null ? '—' : formatPoints(a.score)} <span className="muted">/ 100</span>
            </div>
            {a.grade ? <div className="muted small">{GRADE_MEANING[a.grade]}</div> : null}
          </div>
        </div>
        <CapsNote a={a} />
      </div>

      <div className="hero-card">
        <div className="hero-label">Indicative loan limit</div>
        {!loan ? (
          <div className="muted">No lending policy is set up for {a.market_name} yet.</div>
        ) : loan.eligible ? (
          <>
            <div className="hero-amount mono">{formatCompact(loan.max_amount, loan.currency)}</div>
            <div className="muted small">
              ≈ <span className="mono">{formatCompact(loan.instalment_at_max, loan.currency)}</span>/month over {loan.tenor_months} months at {formatRate(loan.annual_rate)}
            </div>
            {loan.max_amount_if_resolved > loan.max_amount ? (
              <div className="accent-text small hero-upside">
                <Icon name="spark" size={12} /> Up to <span className="mono">{formatCompact(loan.max_amount_if_resolved, loan.currency)}</span> once the missing items are done
              </div>
            ) : null}
            <RequestedVsLimit loan={loan} />
          </>
        ) : (
          <>
            <div className="hero-amount muted">Not eligible yet</div>
            <div className="small warn-text">Not eligible yet — see what to fix below.</div>
            {loan.max_amount_if_resolved > 0 ? (
              <div className="accent-text small hero-upside">
                <Icon name="spark" size={12} /> Up to <span className="mono">{formatCompact(loan.max_amount_if_resolved, loan.currency)}</span> once the missing items are done
              </div>
            ) : null}
          </>
        )}
      </div>

      <div className="hero-card">
        <div className="hero-label">Monthly cash surplus</div>
        {loan ? (
          <>
            <div className={`hero-amount mono ${loan.monthly_free_cash > 0 ? '' : 'bad'}`}>{formatCompact(loan.monthly_free_cash, loan.currency)}</div>
            <div className="muted small">What your business keeps in an average month after all money going out.</div>
            <div className="small hero-dscr">
              Lenders here want it to cover the instalment <span className="mono">{loan.min_dscr}×</span>
              {loan.max_monthly_instalment > 0 ? (
                <span className="muted">
                  {' '}
                  — so up to <span className="mono">{formatCompact(loan.max_monthly_instalment, loan.currency)}</span>/month
                </span>
              ) : null}
            </div>
          </>
        ) : (
          <div className="muted">—</div>
        )}
      </div>
    </section>
  )
}

function HeroSkeleton() {
  return (
    <section className="hero-cards" aria-busy="true">
      {Array.from({ length: 3 }, (_, i) => (
        <div key={i} className="hero-card">
          <Skeleton w="45%" h={12} />
          <Skeleton w={i === 0 ? 72 : '70%'} h={i === 0 ? 72 : 30} radius={i === 0 ? 999 : 6} className="mt-3" />
          <Skeleton w="80%" h={12} className="mt-3" />
        </div>
      ))}
    </section>
  )
}

function Tile({ label, value, hint, tone }: { label: string; value: string; hint?: string; tone?: 'good' | 'bad' }) {
  return (
    <div className={`kpi kpi-compact${tone ? ` kpi-${tone}` : ''}`}>
      <div className="kpi-label">{label}</div>
      <div className="kpi-value mono">{value}</div>
      {hint ? <div className="kpi-hint">{hint}</div> : null}
    </div>
  )
}

/** Owner portal header: business, market, where the application stands. No memo or Challenger statistics. */
export function OwnerCaseHeader({ kase, assessment, onOpenViewer }: { kase: Case; assessment: CreditAssessment | null; onOpenViewer?: () => void }) {
  const status = assessment?.status
  const tone =
    status === 'ready_to_apply' || status === 'under_review' || status === 'decided' ? 'good' : status === 'missing_items' ? 'warn' : 'info'
  return (
    <header className="case-header owner-header">
      <div className="case-header-row">
        <Link to="/" className="back-link tip" data-tip="Back to my applications" aria-label="Back to my applications">
          <Icon name="arrow-left" />
        </Link>
        <div className="case-title-block">
          <div className="case-title-row">
            <h1 className="case-title">{kase.business_name || kase.name}</h1>
            {assessment ? (
              <span className={`badge badge-sm owner-status-${tone}`}>
                <span className="badge-dot" aria-hidden="true" />
                {assessment.status_label}
              </span>
            ) : null}
            {kase.is_demo ? (
              <span className="tag tag-demo tip" data-tip="Demo application with synthetic documents">
                Demo
              </span>
            ) : null}
            {isSharedFromOthers(kase) ? (
              <span className="tag tag-shared tip" data-tip="Analysed by another visitor. Read-only.">
                Shared · read-only
              </span>
            ) : null}
          </div>
          <div className="case-sub">
            <span className="case-sub-item">{kase.name}</span>
            <span className="case-sub-sep" aria-hidden="true" />
            <span className="case-sub-item">
              <span aria-hidden="true">{countryFlag(kase.country)}</span> {assessment?.market_name ?? countryName(kase.country)}
            </span>
            {kase.requested_amount ? (
              <>
                <span className="case-sub-sep" aria-hidden="true" />
                <span className="case-sub-item">
                  Asking for <span className="mono">{formatCompact(kase.requested_amount, kase.currency)}</span>
                </span>
              </>
            ) : null}
          </div>
        </div>
        <div className="case-header-right">
          {onOpenViewer ? (
            <button className="btn btn-secondary btn-sm" onClick={onOpenViewer}>
              <Icon name="eye" /> Documents
            </button>
          ) : null}
        </div>
      </div>
    </header>
  )
}

function OutlookSections({ outlook, period, ownLimit }: { outlook: Outlook; period: string; ownLimit: number | null }) {
  const cur = outlook.currency
  const hasMix = outlook.inflow_mix.length > 0 || outlook.outflow_mix.length > 0
  return (
    <>
      {hasMix ? (
        <section className="panel">
          <div className="panel-head">
            <h3 className="panel-title">Where your money comes from and where it goes</h3>
            <span className="muted small">From your bank statements · hover a slice for the amount</span>
          </div>
          <MoneyMix outlook={outlook} period={period} />
        </section>
      ) : null}

      {outlook.forecast.length > 0 ? (
        <section className="panel">
          <div className="panel-head">
            <h3 className="panel-title">Expected revenue (next 6 months)</h3>
          </div>
          <div className="fc-headline">
            <span className="fc-total mono">≈ {formatCompact(outlook.forecast_next_6m_total, cur)}</span>
            <span className="muted">expected in the next 6 months</span>
          </div>
          <ForecastChart points={outlook.forecast} currency={cur} />
          {outlook.forecast_basis ? <p className="muted small fc-basis">{outlook.forecast_basis}</p> : null}
        </section>
      ) : null}

      <section className="panel">
        <div className="panel-head">
          <h3 className="panel-title">Businesses like yours</h3>
        </div>
        {outlook.peers ? (
          <PeersCard peers={outlook.peers} currency={cur} ownLimit={ownLimit} />
        ) : (
          <p className="muted small">No comparison group for this market yet.</p>
        )}
      </section>
    </>
  )
}
