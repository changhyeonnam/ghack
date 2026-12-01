// Indicative credit grade (A-D) and loan size: shared building blocks and the lender's Assessment tab.
import { useCallback, type ReactNode } from 'react'
import {
  BINDING_LABEL,
  GRADE_MEANING,
  GRADE_TONE,
  SEVERITY_LABEL,
  baseLimit,
  formatFactorValue,
  formatPoints,
  formatRate,
} from '../assessment'
import { formatCompact, formatCurrency, formatDateTime } from '../format'
import type { AssessmentGap, CreditAssessment, CreditFactor, CreditGrade, Figure, GapSeverity, LoanEstimate, Outlook } from '../types'
import { EmptyState, Skeleton } from './Badges'
import { FigureChip, UnresolvedChip } from './FigureChip'
import { MoneyMix } from './OutlookCharts'
import { Icon } from './Icons'
import { useViewer } from './viewerContext'

// ------------------------------------------------------------------ small pieces

/** The grade letter in a coloured circle. */
export function GradeBadge({ grade, size = 'md', title }: { grade: CreditGrade | null; size?: 'sm' | 'md' | 'xl'; title?: string }) {
  if (!grade) {
    return (
      <span className={`grade-badge grade-none grade-${size}`} title={title ?? 'Not graded yet'} aria-label="Not graded yet">
        –
      </span>
    )
  }
  return (
    <span className={`grade-badge grade-${GRADE_TONE[grade]} grade-${size}`} title={title ?? `Grade ${grade}: ${GRADE_MEANING[grade]}`} aria-label={`Grade ${grade}`}>
      {grade}
    </span>
  )
}

/** Compact "Grade B · up to VND 31M" pill for headers and tables. */
export function GradePill({ grade, limit, currency }: { grade: CreditGrade | null | undefined; limit: number | null | undefined; currency: string }) {
  if (!grade) return null
  return (
    <span className={`grade-pill grade-pill-${GRADE_TONE[grade]} tip tip-left`} data-tip={`Indicative grade · ${GRADE_MEANING[grade]}`}>
      <span className="grade-pill-letter">Grade {grade}</span>
      {limit ? (
        <>
          <span className="grade-pill-sep" aria-hidden="true" />
          <span className="mono">up to {formatCompact(limit, currency)}</span>
        </>
      ) : limit === 0 ? (
        <>
          <span className="grade-pill-sep" aria-hidden="true" />
          <span>not eligible</span>
        </>
      ) : null}
    </span>
  )
}

/** Requested amount against the indicative limit, as two bars on one scale. */
export function RequestedVsLimit({ loan }: { loan: LoanEstimate }) {
  if (!loan.requested_amount) return null
  const req = loan.requested_amount
  const scale = Math.max(req, loan.max_amount, 1)
  const within = loan.requested_within_limit === true
  return (
    <div className="req-bars" aria-label="Requested amount compared with the indicative limit">
      <div className="req-bar-row">
        <span className="req-bar-label">Requested</span>
        <span className="req-track">
          <span className={`req-fill ${within ? 'req-ok' : 'req-over'}`} style={{ width: `${(req / scale) * 100}%` }} />
        </span>
        <span className="mono req-bar-value">{formatCompact(req, loan.currency)}</span>
      </div>
      <div className="req-bar-row">
        <span className="req-bar-label">Limit</span>
        <span className="req-track">
          <span className="req-fill req-limit" style={{ width: `${(loan.max_amount / scale) * 100}%` }} />
        </span>
        <span className="mono req-bar-value">{formatCompact(loan.max_amount, loan.currency)}</span>
      </div>
      <div className={`req-note small ${within ? 'good' : 'warn-text'}`}>
        {within ? (
          <>
            <Icon name="check" size={12} /> Within the indicative limit
            {loan.instalment_at_requested ? (
              <span className="muted">
                {' '}
                · ≈ <span className="mono">{formatCompact(loan.instalment_at_requested, loan.currency)}</span>/month
              </span>
            ) : null}
          </>
        ) : (
          <>
            <Icon name="alert" size={12} /> Above the indicative limit by{' '}
            <span className="mono">{formatCompact(req - loan.max_amount, loan.currency)}</span>
          </>
        )}
      </div>
    </div>
  )
}

/** One horizontal bar per factor: points earned out of the points available. */
export function FactorBars({
  factors,
  currency,
  renderFigures,
}: {
  factors: CreditFactor[]
  currency: string
  renderFigures?: (ids: string[]) => ReactNode
}) {
  const maxWeight = Math.max(1, ...factors.map((f) => f.weight))
  return (
    <ul className="factor-list">
      {factors.map((f) => {
        const penalty = f.weight === 0 && f.points < 0
        const pct = penalty ? (Math.abs(f.points) / maxWeight) * 100 : f.weight > 0 ? (Math.max(0, f.points) / f.weight) * 100 : 0
        const tone = penalty ? 'penalty' : pct >= 75 ? 'strong' : pct >= 40 ? 'mid' : 'weak'
        return (
          <li key={f.key} className={`factor factor-${tone}`}>
            <div className="factor-head">
              <span className="factor-label">{f.label}</span>
              <span className="factor-value mono">{formatFactorValue(f, currency)}</span>
              <span className="factor-points mono">
                {penalty ? (
                  <span className="bad">−{formatPoints(Math.abs(f.points))} pts</span>
                ) : (
                  <>
                    {formatPoints(f.points)}
                    <span className="muted"> / {formatPoints(f.weight)}</span>
                  </>
                )}
              </span>
            </div>
            <div
              className="factor-track"
              role="meter"
              aria-label={f.label}
              aria-valuemin={penalty ? -maxWeight : 0}
              aria-valuemax={penalty ? 0 : f.weight}
              aria-valuenow={f.points}
            >
              <span className="factor-fill" style={{ width: `${Math.min(100, pct)}%` }} />
            </div>
            <div className="factor-detail">{f.detail}</div>
            {f.tip ? (
              <div className="factor-tip">
                <Icon name="spark" size={11} /> {f.tip}
              </div>
            ) : null}
            {renderFigures && f.figure_ids.length > 0 ? <div className="factor-figs">{renderFigures(f.figure_ids)}</div> : null}
          </li>
        )
      })}
    </ul>
  )
}

const GAP_ICON: Record<AssessmentGap['kind'], 'file' | 'alert' | 'shield-check' | 'eye' | 'layers'> = {
  document: 'file',
  data: 'layers',
  integrity: 'alert',
  consent: 'shield-check',
  review: 'eye',
}

/** Gaps grouped by severity. Document gaps get an Upload button when `onUpload` is given. */
export function GapGroups({ gaps, onUpload, uploading }: { gaps: AssessmentGap[]; onUpload?: (kind: string | null) => void; uploading?: boolean }) {
  const order: GapSeverity[] = ['blocking', 'required', 'advisory']
  return (
    <div className="gap-groups">
      {order.map((sev) => {
        const items = gaps.filter((g) => g.severity === sev)
        if (items.length === 0) return null
        return (
          <section key={sev} className={`gap-group gap-${sev}`}>
            <h4 className="gap-group-title">
              {SEVERITY_LABEL[sev]} <span className="chip mono">{items.length}</span>
            </h4>
            <ul className="gap-list">
              {items.map((g, i) => (
                <li key={`${g.requirement_id ?? g.title}-${i}`} className={`gap gap-kind-${g.kind}`}>
                  <span className="gap-icon" aria-hidden="true">
                    <Icon name={GAP_ICON[g.kind]} size={14} />
                  </span>
                  <div className="gap-text">
                    <div className="gap-title">
                      {g.title}
                      {g.kind !== 'document' ? <span className="chip gap-kind">{g.kind}</span> : null}
                    </div>
                    <div className="gap-action">{g.action}</div>
                  </div>
                  {onUpload && g.kind === 'document' ? (
                    <button type="button" className="btn btn-secondary btn-sm gap-upload" onClick={() => onUpload(g.upload_kind ?? null)} disabled={uploading}>
                      <Icon name="upload" /> Upload
                    </button>
                  ) : g.requirement_id ? (
                    <span className="mono muted small gap-id">{g.requirement_id}</span>
                  ) : null}
                </li>
              ))}
            </ul>
          </section>
        )
      })}
    </div>
  )
}

/** Plain-words caps line: "Held at C: required documents are missing". */
export function CapsNote({ a }: { a: CreditAssessment }) {
  if (!a.grade || a.caps.length === 0) return null
  const lower = (r: string) => r.charAt(0).toLowerCase() + r.slice(1)
  const held = !!a.uncapped_grade && a.uncapped_grade !== a.grade
  // Held: the caps that set the grade. Otherwise the score is already below every cap; say what would still cap it.
  const shown = held ? a.caps.filter((c) => c.max_grade === a.grade) : a.caps
  const ceiling = [...a.caps].sort((x, y) => (x.max_grade < y.max_grade ? 1 : -1))[0]!.max_grade
  return (
    <div className="caps-note">
      <div className="caps-line">
        <Icon name="alert" size={12} />
        <span>
          {held ? `Held at ${a.grade}` : `Capped at ${ceiling} until fixed`}: {(shown.length > 0 ? shown : a.caps).map((c) => lower(c.reason)).join('; ')}
        </span>
      </div>
      {a.uncapped_grade && a.uncapped_grade !== a.grade ? (
        <div className="caps-uncapped muted small">
          Cash flow alone scores <strong>{a.uncapped_grade}</strong>
        </div>
      ) : null}
    </div>
  )
}

export function AssessmentSkeleton() {
  return (
    <div className="assessment" aria-busy="true">
      <div className="hero-cards">
        {Array.from({ length: 3 }, (_, i) => (
          <div key={i} className="hero-card">
            <Skeleton w="40%" h={12} />
            <Skeleton w={72} h={72} radius={999} className="mt-3" />
            <Skeleton w="70%" h={12} className="mt-3" />
          </div>
        ))}
      </div>
      <div className="panel">
        <Skeleton w="30%" h={14} />
        <div className="skeleton-stack mt-3">
          {Array.from({ length: 5 }, (_, i) => (
            <Skeleton key={i} h={10} w={`${90 - i * 8}%`} />
          ))}
        </div>
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ lender tab

interface Props {
  assessment: CreditAssessment | null
  loading: boolean
  error: string | null
  cashflowDone: boolean
  /** Catalog figures (cash-flow model + memo) to resolve factor figure ids into evidence chips. */
  figures: Map<string, Figure>
  /** Optional money in / money out mix, shown read-only under the factors. */
  outlook?: Outlook | null
  period?: string
}

export function AssessmentView({ assessment: a, loading, error, cashflowDone, figures, outlook, period }: Props) {
  const viewer = useViewer()
  const openFigure = useCallback(
    (fig: Figure) => {
      let refs = fig.source_refs
      if (refs.length === 0 && fig.derived_from.length > 0) refs = fig.derived_from.flatMap((id) => figures.get(id)?.source_refs ?? [])
      if (refs.length > 0) viewer.openRefs(refs, fig.label)
    },
    [figures, viewer],
  )

  if (loading && !a) return <AssessmentSkeleton />
  if (!a) {
    return (
      <EmptyState
        icon={error ? 'alert-circle' : 'layers'}
        tone={error ? 'bad' : undefined}
        title={error ? 'Assessment unavailable' : 'No assessment yet'}
        hint={error ?? 'The indicative grade is computed once the Cashflow stage has run.'}
      />
    )
  }
  if (!a.available) {
    return (
      <div className="assessment">
        <EmptyState
          icon="layers"
          title="Grade not available yet"
          hint={
            cashflowDone
              ? 'The cash-flow model has no complete months, so there is nothing to grade. Check the bank statements.'
              : 'Run the pipeline through the Cashflow stage. The grade and limit are computed by code from the cash-flow model and the market policy.'
          }
        />
        {a.gaps.length > 0 ? (
          <section className="panel">
            <div className="panel-head">
              <h3 className="panel-title">Open items · {a.market_name}</h3>
            </div>
            <GapGroups gaps={a.gaps} />
          </section>
        ) : null}
      </div>
    )
  }

  const loan = a.loan
  const renderFigures = (ids: string[]) =>
    ids.map((id) => {
      const fig = figures.get(id)
      return fig ? <FigureChip key={id} figure={fig} onSelect={openFigure} /> : <UnresolvedChip key={id} id={id} />
    })

  return (
    <div className="assessment">
      {!a.integrity_checked ? (
        <div className="callout callout-warn">
          <Icon name="alert" size={14} />
          <span>Challenger not run yet — grade excludes integrity checks.</span>
        </div>
      ) : null}

      <section className="hero-cards" aria-label="Assessment summary">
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
          <div className="hero-label">Indicative limit</div>
          {loan ? (
            <>
              <div className={`hero-amount${loan.eligible ? ' mono' : ' muted'}`}>{loan.eligible ? formatCompact(loan.max_amount, loan.currency) : 'Not eligible'}</div>
              {loan.eligible ? (
                <div className="muted small">
                  ≈ <span className="mono">{formatCompact(loan.instalment_at_max, loan.currency)}</span>/month over {loan.tenor_months} months at {formatRate(loan.annual_rate)}
                </div>
              ) : (
                <div className="muted small">Below the product minimum at this grade.</div>
              )}
              {loan.max_amount_if_resolved > loan.max_amount ? (
                <div className="accent-text small">Up to {formatCompact(loan.max_amount_if_resolved, loan.currency)} once the capping issues are fixed</div>
              ) : null}
              <RequestedVsLimit loan={loan} />
            </>
          ) : (
            <div className="muted">No credit policy for this market.</div>
          )}
        </div>

        <div className="hero-card hero-card-wide">
          <div className="hero-label">Integrity</div>
          {a.integrity_checked ? (
            (() => {
              const f = a.factors.find((x) => x.key === 'integrity')
              const n = f?.value ?? 0
              return (
                <>
                  <div className={`hero-amount ${n > 0 ? 'mono bad' : 'good'}`}>{n > 0 ? `−${formatPoints(Math.abs(f?.points ?? 0))} pts` : 'Clear'}</div>
                  <div className="muted small">{f?.detail ?? 'No open critical or high objections.'}</div>
                </>
              )
            })()
          ) : (
            <>
              <div className="hero-amount muted">Not checked</div>
              <div className="muted small">Run the Challenge stage; open critical objections cap the grade at C.</div>
            </>
          )}
          <div className="muted small mt-2">
            {a.market_name} policy · computed {formatDateTime(a.computed_at)}
          </div>
        </div>
      </section>

      {loan ? <LoanSizing loan={loan} grade={a.grade} /> : null}

      <section className="panel">
        <div className="panel-head">
          <h3 className="panel-title">How the grade is built</h3>
          <span className="muted small">Points earned / available · click a value to open its evidence</span>
        </div>
        <FactorBars factors={a.factors} currency={a.currency} renderFigures={renderFigures} />
      </section>

      {outlook && outlook.available && (outlook.inflow_mix.length > 0 || outlook.outflow_mix.length > 0) ? (
        <section className="panel">
          <div className="panel-head">
            <h3 className="panel-title">Money in and out</h3>
            <span className="muted small">Same breakdown the applicant sees</span>
          </div>
          <MoneyMix outlook={outlook} period={period ?? 'in the statement period'} />
        </section>
      ) : null}

      <section className="panel">
        <div className="panel-head">
          <h3 className="panel-title">
            Open items · {a.market_name} <span className="chip mono">{a.gaps.length}</span>
          </h3>
        </div>
        {a.gaps.length === 0 ? (
          <p className="muted small inline-icon">
            <Icon name="check" size={12} /> Nothing outstanding against the {a.market_name} rule pack.
          </p>
        ) : (
          <GapGroups gaps={a.gaps} />
        )}
        {a.next_grade ? (
          <div className="callout callout-action next-grade">
            <Icon name="spark" size={14} />
            <div>
              <span className="callout-k">Next grade</span>
              {a.next_grade}
            </div>
          </div>
        ) : null}
      </section>

      <p className="muted small footnote">
        {a.disclaimer}
        {loan ? (
          <>
            {' '}
            · {loan.product}
            {loan.reference ? ` · ${loan.reference}` : ''}
          </>
        ) : null}
      </p>
    </div>
  )
}

/** The three sizing constraints, the binding one highlighted, then the grade factor. */
function LoanSizing({ loan, grade }: { loan: LoanEstimate; grade: CreditGrade | null }) {
  const base = baseLimit(loan)
  const cur = loan.currency
  const minKey = base === loan.by_cash_coverage ? 'cash_coverage' : base === loan.by_revenue_share ? 'revenue_share' : 'product_cap'
  const rows: Array<{ key: 'cash_coverage' | 'revenue_share' | 'product_cap'; label: string; how: string; value: number | null }> = [
    {
      key: 'cash_coverage',
      label: 'By cash coverage',
      how: `Free cash ${formatCompact(loan.monthly_free_cash, cur)}/mo ÷ ${loan.min_dscr}× DSCR = ${formatCompact(loan.max_monthly_instalment, cur)}/mo instalment, over ${loan.tenor_months} months at ${formatRate(loan.annual_rate)}`,
      value: loan.by_cash_coverage,
    },
    { key: 'revenue_share', label: 'By revenue share', how: 'Share of annualised business inflow allowed by the policy', value: loan.by_revenue_share },
    { key: 'product_cap', label: 'Product cap', how: loan.product, value: loan.product_cap > 0 ? loan.product_cap : null },
  ]
  return (
    <section className="panel">
      <div className="panel-head">
        <h3 className="panel-title">Loan sizing</h3>
        <span className="muted small">
          Binding constraint: <strong>{BINDING_LABEL[loan.binding]}</strong>
        </span>
      </div>
      <div className="table-scroll">
        <table className="table sizing-table">
          <tbody>
            {rows.map((r) => (
              <tr key={r.key} className={r.key === minKey ? 'sizing-binding' : undefined}>
                <td className="sizing-label">
                  {r.label}
                  {r.key === minKey ? <span className="chip chip-info">lowest</span> : null}
                </td>
                <td className="muted small">{r.how}</td>
                <td className="num mono">{r.value === null ? <span className="muted">no cap</span> : formatCurrency(r.value, cur)}</td>
              </tr>
            ))}
            <tr className={loan.binding === 'grade' ? 'sizing-binding' : undefined}>
              <td className="sizing-label">
                Grade factor{grade ? ` (${grade})` : ''}
                {loan.binding === 'grade' ? <span className="chip chip-info">binding</span> : null}
              </td>
              <td className="muted small">
                Lowest constraint {formatCompact(base, cur)} × {Math.round(loan.grade_factor * 100)}%, rounded down
              </td>
              <td className="num mono">× {loan.grade_factor.toFixed(2)}</td>
            </tr>
            <tr className="sizing-total">
              <td className="sizing-label">Indicative limit</td>
              <td className="muted small">{loan.eligible ? `≈ ${formatCompact(loan.instalment_at_max, cur)}/month` : 'Below the product minimum'}</td>
              <td className="num mono">
                <strong>{loan.eligible ? formatCurrency(loan.max_amount, cur) : '—'}</strong>
              </td>
            </tr>
            {loan.requested_amount ? (
              <tr>
                <td className="sizing-label">Requested</td>
                <td className="muted small">
                  {loan.instalment_at_requested ? `≈ ${formatCompact(loan.instalment_at_requested, cur)}/month` : ''}
                </td>
                <td className={`num mono ${loan.requested_within_limit ? 'good' : 'bad'}`}>{formatCurrency(loan.requested_amount, cur)}</td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>
    </section>
  )
}
