// Owner outlook visuals: money in / money out donuts, the six-month revenue projection, and the peer comparison.
// Hand-drawn inline SVG; colours come from the --cat-* tokens in styles.css (light and dark variants).
import { useState } from 'react'
import { GRADE_TONE } from '../assessment'
import { formatCompact, formatCurrency, formatMonth } from '../format'
import type { CreditGrade, ForecastPoint, MixSlice, Outlook, PeerSummary } from '../types'
import { GradeBadge } from './AssessmentView'
import { Skeleton } from './Badges'
import { Icon } from './Icons'

// Fixed colour per category so the same kind of money keeps its colour across cases.
const SLICE_COLOR: Record<string, string> = {
  platform: 'var(--cat-1)',
  sales_settlement: 'var(--cat-2)',
  cash_deposit: 'var(--cat-3)',
  transfer: 'var(--cat-4)',
  other: 'var(--cat-5)',
  own_or_returned: 'var(--cat-muted)',
  loan_repayments: 'var(--warn)',
  recurring_costs: 'var(--cat-3)',
  operating: 'var(--cat-1)',
}
const FALLBACK = ['var(--cat-1)', 'var(--cat-2)', 'var(--cat-3)', 'var(--cat-4)', 'var(--cat-5)', 'var(--cat-6)']

function sliceColor(s: MixSlice, i: number): string {
  return SLICE_COLOR[s.key] ?? FALLBACK[i % FALLBACK.length]!
}

function pct(share: number): string {
  const v = share * 100
  return v > 0 && v < 1 ? '<1%' : `${Math.round(v)}%`
}

// ------------------------------------------------------------------ donut

function arcPath(cx: number, cy: number, r: number, r0: number, a0: number, a1: number): string {
  const p = (rad: number, a: number) => [cx + rad * Math.sin(a), cy - rad * Math.cos(a)] as const
  const large = a1 - a0 > Math.PI ? 1 : 0
  const [x0, y0] = p(r, a0)
  const [x1, y1] = p(r, a1)
  const [x2, y2] = p(r0, a1)
  const [x3, y3] = p(r0, a0)
  return `M${x0} ${y0}A${r} ${r} 0 ${large} 1 ${x1} ${y1}L${x2} ${y2}A${r0} ${r0} 0 ${large} 0 ${x3} ${y3}Z`
}

export function Donut({
  title,
  slices,
  currency,
  period,
  ariaLabel,
  big = false,
}: {
  title: string
  slices: MixSlice[]
  currency: string
  period: string
  ariaLabel: string
  big?: boolean
}) {
  const [hover, setHover] = useState<number | null>(null)
  const total = slices.reduce((a, s) => a + s.amount, 0)
  const size = 168
  const c = size / 2
  const r = 78
  const r0 = 52
  const gap = slices.length > 1 ? 0.012 : 0
  let angle = 0
  const sum = slices.reduce((a, s) => a + s.share, 0) || 1
  const active = hover !== null ? slices[hover] : null

  return (
    <div className={`donut-block${big ? ' is-big' : ''}`}>
      {title ? <h4 className="donut-title">{title}</h4> : null}
      {slices.length === 0 || total <= 0 ? (
        <p className="muted small">Nothing to show for this period.</p>
      ) : (
        <div className="donut-wrap">
          <svg viewBox={`0 0 ${size} ${size}`} className="donut-svg" role="img" aria-label={ariaLabel} onMouseLeave={() => setHover(null)}>
            {slices.length === 1 ? (
              <circle cx={c} cy={c} r={(r + r0) / 2} fill="none" strokeWidth={r - r0} style={{ stroke: sliceColor(slices[0]!, 0) }}>
                <title>{`${slices[0]!.label}: ${formatCurrency(slices[0]!.amount, currency)} (100%)`}</title>
              </circle>
            ) : (
              slices.map((s, i) => {
                const a0 = angle
                const a1 = angle + (s.share / sum) * Math.PI * 2
                angle = a1
                if (a1 - a0 <= gap * 2) return null
                return (
                  <path
                    key={s.key}
                    d={arcPath(c, c, hover === i ? r + 3 : r, r0, a0 + gap, a1 - gap)}
                    className="donut-slice"
                    style={{ fill: sliceColor(s, i), opacity: hover !== null && hover !== i ? 0.45 : 1 }}
                    onMouseEnter={() => setHover(i)}
                  >
                    <title>{`${s.label}: ${formatCurrency(s.amount, currency)} (${pct(s.share)})`}</title>
                  </path>
                )
              })
            )}
            <text x={c} y={c - 4} textAnchor="middle" className="donut-total">
              {formatCompact(active ? active.amount : total, currency)}
            </text>
            <text x={c} y={c + 14} textAnchor="middle" className="donut-sub">
              {active ? pct(active.share) : period}
            </text>
          </svg>
          <ul className="donut-legend">
            {slices.map((s, i) => (
              <li
                key={s.key}
                className={`donut-leg${s.key === 'own_or_returned' ? ' is-muted' : ''}${s.key === 'loan_repayments' ? ' is-warn' : ''}${hover === i ? ' is-hover' : ''}`}
                onMouseEnter={() => setHover(i)}
                onMouseLeave={() => setHover(null)}
              >
                <i className="donut-swatch" style={{ background: sliceColor(s, i) }} aria-hidden="true" />
                <span className="donut-leg-label" title={s.label}>{s.label}</span>
                <span className="donut-leg-share mono">{pct(s.share)}</span>
                <span className="donut-leg-amount mono">{formatCompact(s.amount, currency)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

/** Both donuts side by side, with the own-account footnote. */
export function MoneyMix({ outlook, period }: { outlook: Outlook; period: string }) {
  const hasOwn = outlook.inflow_mix.some((s) => s.key === 'own_or_returned')
  return (
    <>
      <div className="donut-pair">
        <Donut title="Where your money comes from" slices={outlook.inflow_mix} currency={outlook.currency} period={period} ariaLabel="Money in by source" />
        <Donut title="Where it goes" slices={outlook.outflow_mix} currency={outlook.currency} period={period} ariaLabel="Money out by kind" />
      </div>
      {hasOwn ? <p className="muted small donut-note">Own-account and returned transfers are not counted as sales.</p> : null}
    </>
  )
}

/** One large pie: money in or money out (toggle), with the two numbers an owner reads first. */
export function MoneyPie({ outlook, period, monthlySurplus }: { outlook: Outlook; period: string; monthlySurplus?: number | null }) {
  const [side, setSide] = useState<'in' | 'out'>('in')
  const slices = side === 'in' ? outlook.inflow_mix : outlook.outflow_mix
  const cur = outlook.currency
  const total = slices.reduce((a, s) => a + s.amount, 0)
  const notSales = outlook.inflow_mix.filter((s) => s.key === 'own_or_returned').reduce((a, s) => a + s.amount, 0)
  const loans = outlook.outflow_mix.filter((s) => s.key === 'loan_repayments').reduce((a, s) => a + s.amount, 0)
  const top = slices[0]
  return (
    <div className="money-pie">
      <div className="money-pie-head">
        <div className="segmented" role="tablist" aria-label="Money in or out">
          <button role="tab" aria-selected={side === 'in'} className={`segment${side === 'in' ? ' active' : ''}`} onClick={() => setSide('in')}>
            Money in
          </button>
          <button role="tab" aria-selected={side === 'out'} className={`segment${side === 'out' ? ' active' : ''}`} onClick={() => setSide('out')}>
            Money out
          </button>
        </div>
        <span className="muted small">From your bank statements · {period}</span>
      </div>
      <Donut big title="" slices={slices} currency={cur} period={period} ariaLabel={side === 'in' ? 'Money in by source' : 'Money out by kind'} />
      <div className="money-pie-facts">
        {monthlySurplus !== undefined && monthlySurplus !== null ? (
          <div className={`mp-fact is-key${monthlySurplus > 0 ? '' : ' is-bad'}`}>
            <span className="mp-fact-label">You keep each month</span>
            <span className="mp-fact-value mono">{formatCurrency(monthlySurplus, cur)}</span>
            <span className="muted small">Average money in minus money out. Lenders size your loan from this.</span>
          </div>
        ) : null}
        <div className="mp-fact">
          <span className="mp-fact-label">{side === 'in' ? 'Total money in' : 'Total money out'}</span>
          <span className="mp-fact-value mono">{formatCurrency(total, cur)}</span>
        </div>
        {top ? (
          <div className="mp-fact">
            <span className="mp-fact-label">{side === 'in' ? 'Largest source' : 'Largest spend'}</span>
            <span className="mp-fact-value">
              {top.label} <span className="mono muted">{pct(top.share)}</span>
            </span>
          </div>
        ) : null}
        {side === 'in' && notSales > 0 ? (
          <div className="mp-fact is-muted">
            <span className="mp-fact-label">Not counted as sales</span>
            <span className="mp-fact-value mono">{formatCurrency(notSales, cur)}</span>
            <span className="muted small">Transfers from your own accounts or money sent back. Lenders exclude them.</span>
          </div>
        ) : null}
        {side === 'out' && loans > 0 ? (
          <div className="mp-fact is-warn">
            <span className="mp-fact-label">Existing loan repayments</span>
            <span className="mp-fact-value mono">{formatCurrency(loans, cur)}</span>
            <span className="muted small">Lenders count these against how much more you can borrow. Disclose them.</span>
          </div>
        ) : null}
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ forecast

function niceCeil(v: number): number {
  if (v <= 0) return 1
  const exp = Math.pow(10, Math.floor(Math.log10(v)))
  const n = v / exp
  const step = [1, 1.2, 1.6, 2, 2.4, 3, 4, 5, 6, 8, 10].find((x) => n <= x) ?? 10
  return step * exp
}

export function ForecastChart({ points, currency }: { points: ForecastPoint[]; currency: string }) {
  const [hover, setHover] = useState<number | null>(null)
  if (points.length === 0) return <p className="muted small">Not enough months to project.</p>
  const W = 640
  const H = 250
  const padL = 56
  const padR = 14
  const padT = 30
  const padB = 28
  const innerW = W - padL - padR
  const innerH = H - padT - padB
  const max = niceCeil(Math.max(1, ...points.map((p) => Math.max(p.high, p.expected, p.actual ?? 0))))
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => f * max)
  const step = points.length > 1 ? innerW / (points.length - 1) : 0
  const x = (i: number) => padL + (points.length > 1 ? step * i : innerW / 2)
  const y = (v: number) => padT + innerH - (Math.max(0, v) / max) * innerH

  const lastHist = points.reduce((acc, p, i) => (p.actual !== null ? i : acc), -1)
  const hist = points.map((p, i) => ({ p, i })).filter((d) => d.p.actual !== null)
  const proj = points.map((p, i) => ({ p, i })).filter((d) => d.p.actual === null)
  // The projection starts from the last observed month so the lines join.
  const anchor = lastHist >= 0 ? [{ i: lastHist, v: points[lastHist]!.actual! }] : []
  const projLine = [...anchor, ...proj.map((d) => ({ i: d.i, v: d.p.expected }))]
  const bandTop = [...anchor, ...proj.map((d) => ({ i: d.i, v: d.p.high }))]
  const bandBottom = [...anchor, ...proj.map((d) => ({ i: d.i, v: d.p.low }))].reverse()
  const band = [...bandTop, ...bandBottom].map((d) => `${x(d.i)},${y(d.v)}`).join(' ')
  const todayX = lastHist >= 0 && lastHist < points.length - 1 ? (x(lastHist) + x(lastHist + 1)) / 2 : null
  const active = hover !== null ? points[hover] : null

  return (
    <div className="chart forecast-chart" onMouseLeave={() => setHover(null)}>
      <svg viewBox={`0 0 ${W} ${H}`} className="chart-svg" role="img" aria-label="Monthly business inflow: history and six-month projection">
        {ticks.map((t) => (
          <g key={t}>
            <line x1={padL} x2={W - padR} y1={y(t)} y2={y(t)} className="chart-grid" />
            <text x={padL - 8} y={y(t)} className="chart-tick" textAnchor="end" dominantBaseline="middle">
              {formatCompact(t, currency).replace(/^[A-Z]{3}\s?/, '')}
            </text>
          </g>
        ))}
        {proj.length > 0 ? <polygon points={band} className="fc-band" /> : null}
        {todayX !== null ? (
          <g>
            <line x1={todayX} x2={todayX} y1={padT - 6} y2={padT + innerH} className="fc-today" />
            <text x={todayX + 4} y={padT + innerH - 6} className="fc-today-label">
              Today
            </text>
          </g>
        ) : null}
        {hist.length > 1 ? <polyline points={hist.map((d) => `${x(d.i)},${y(d.p.actual!)}`).join(' ')} className="fc-actual" /> : null}
        {projLine.length > 1 ? <polyline points={projLine.map((d) => `${x(d.i)},${y(d.v)}`).join(' ')} className="fc-proj" /> : null}
        {points.map((p, i) => (
          <g key={p.month} onMouseEnter={() => setHover(i)} className={hover === i ? 'fc-hover' : undefined}>
            <rect x={x(i) - step / 2} y={padT} width={Math.max(step, 8)} height={innerH} className="chart-hit" />
            {p.actual !== null ? (
              <circle cx={x(i)} cy={y(p.actual)} r={hover === i ? 4.5 : 3.2} className="fc-dot" />
            ) : (
              <circle cx={x(i)} cy={y(p.expected)} r={hover === i ? 4 : 2.6} className="fc-dot-proj" />
            )}
            {p.season ? (
              <g>
                <rect x={x(i) - 38} y={4} width={76} height={15} rx={7.5} className="fc-season-bg" />
                <text x={x(i)} y={12} textAnchor="middle" dominantBaseline="middle" className="fc-season">
                  <title>{p.season}</title>
                  {p.season.length > 14 ? `${p.season.slice(0, 13)}…` : p.season}
                </text>
              </g>
            ) : null}
            <text x={x(i)} y={H - 9} className="chart-label" textAnchor="middle">
              {formatMonth(p.month).slice(0, 3)}
            </text>
          </g>
        ))}
        <line x1={padL} x2={W - padR} y1={padT + innerH} y2={padT + innerH} className="chart-axis" />
      </svg>
      <div className="chart-footer">
        <div className="legend">
          <span>
            <i className="fc-key fc-key-actual" /> Your months
          </span>
          <span>
            <i className="fc-key fc-key-proj" /> Expected
          </span>
          <span>
            <i className="fc-key fc-key-band" /> 80% range
          </span>
        </div>
        <div className="chart-readout mono" aria-live="polite">
          {active ? (
            <>
              <strong>{formatMonth(active.month)}</strong>
              {active.actual !== null ? (
                <span>actual {formatCompact(active.actual, currency)}</span>
              ) : (
                <>
                  <span>expected {formatCompact(active.expected, currency)}</span>
                  <span className="muted">
                    {formatCompact(active.low, currency)}–{formatCompact(active.high, currency)}
                  </span>
                </>
              )}
              {active.season ? <span className="muted">{active.season}</span> : null}
            </>
          ) : (
            <span className="muted">Hover a month for values</span>
          )}
        </div>
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ peers

const GRADES: CreditGrade[] = ['A', 'B', 'C', 'D']

export function PeersCard({ peers, currency, ownLimit }: { peers: PeerSummary; currency: string; ownLimit: number | null }) {
  const scaleMax = Math.max(peers.amount_p75, peers.amount_median, ownLimit ?? 0, 1) * 1.12
  const at = (v: number) => `${Math.min(100, Math.max(0, (v / scaleMax) * 100))}%`
  const typical = GRADES.includes(peers.typical_grade as CreditGrade) ? (peers.typical_grade as CreditGrade) : null
  return (
    <div className="peers">
      <div className="peers-source">
        <Icon name="info" size={14} />
        <span>{peers.source_note}</span>
      </div>

      <div className="peers-head">
        <div className="peers-big mono">{formatCompact(peers.amount_median, currency)}</div>
        <div className="peers-headline">
          Typical loan of similar businesses
          <span className="muted">
            {' '}
            (most between <span className="mono">{formatCompact(peers.amount_p25, currency)}</span> and{' '}
            <span className="mono">{formatCompact(peers.amount_p75, currency)}</span>)
          </span>
        </div>
        <div className="peers-stats">
          <span className="peers-stat">
            <strong className="mono">{Math.round(peers.approved_share * 100)}%</strong> were approved
          </span>
          <span className="peers-stat">
            Typical grade <GradeBadge grade={typical} size="sm" />
          </span>
          <span className="muted small">{peers.n_peers} businesses · {peers.similarity}</span>
        </div>
      </div>

      <div className="peer-range" aria-label="Loan amounts of similar businesses compared with your indicative limit">
        <div className="peer-track">
          <span className="peer-iqr" style={{ left: at(peers.amount_p25), width: `calc(${at(peers.amount_p75)} - ${at(peers.amount_p25)})` }} />
          <span className="peer-median" style={{ left: at(peers.amount_median) }} title={`Median ${formatCurrency(peers.amount_median, currency)}`} />
          {ownLimit !== null ? (
            <span className="peer-own" style={{ left: at(ownLimit) }}>
              <span
                className="peer-own-label"
                style={{
                  transform: ownLimit / scaleMax > 0.75 ? 'translateX(-90%)' : ownLimit / scaleMax < 0.25 ? 'translateX(-10%)' : undefined,
                }}
              >
                Your indicative limit <span className="mono">{formatCompact(ownLimit, currency)}</span>
              </span>
            </span>
          ) : null}
        </div>
        <div className="peer-axis mono">
          <span>0</span>
          <span>{formatCompact(scaleMax, currency)}</span>
        </div>
        <div className="peer-keys small">
          <span>
            <i className="peer-key-iqr" /> Middle half of similar loans
          </span>
          <span>
            <i className="peer-key-median" /> Median
          </span>
          {ownLimit !== null ? (
            <span>
              <i className="peer-key-own" /> You
            </span>
          ) : null}
        </div>
      </div>

      <div className="peer-grades">
        <span className="muted small">Their grades</span>
        <div className="grade-mix" role="img" aria-label="Grade mix of similar businesses">
          {GRADES.map((g) => {
            const share = peers.grade_mix[g] ?? 0
            return share > 0 ? (
              <span key={g} className={`grade-mix-seg gm-${GRADE_TONE[g]}`} style={{ width: `${share * 100}%` }} title={`Grade ${g}: ${Math.round(share * 100)}%`} />
            ) : null
          })}
        </div>
        <div className="grade-mix-pills">
          {GRADES.map((g) => (
            <span key={g} className={`grade-pill grade-pill-${GRADE_TONE[g]}`}>
              {g} <span className="mono">{Math.round((peers.grade_mix[g] ?? 0) * 100)}%</span>
            </span>
          ))}
        </div>
      </div>

      <div className="peer-chips">
        <span className="chip chip-info">Your monthly sales are higher than {Math.round(peers.inflow_percentile)}% of them</span>
        <span className="chip chip-info">Your cash margin beats {Math.round(peers.margin_percentile)}%</span>
      </div>
    </div>
  )
}

export function OutlookSkeleton() {
  return (
    <section className="panel" aria-busy="true">
      <Skeleton w="35%" h={14} />
      <div className="donut-pair mt-3">
        {Array.from({ length: 2 }, (_, i) => (
          <div key={i} className="donut-wrap">
            <Skeleton w={150} h={150} radius={999} />
            <div className="skeleton-stack" style={{ flex: 1 }}>
              <Skeleton w="80%" h={12} />
              <Skeleton w="65%" h={12} />
              <Skeleton w="70%" h={12} />
            </div>
          </div>
        ))}
      </div>
    </section>
  )
}
