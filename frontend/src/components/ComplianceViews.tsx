// Market rule pack readiness, privacy (what was masked and why), and second-reader alerts.
import { useEffect, useState } from 'react'
import { attestRequirement, errorMessage, getMarketContext, getPrivacy, getReadiness, getReadingAlerts, getSecurity, optional, resolveReading } from '../api'
import { isStaff, session } from '../session'
import type { Case, MarketContext, PrivacyReport, ReadinessItem, ReadinessReport, ReadingAlert, ReadingAlertsResponse, ReadingStatus, SecurityFinding } from '../types'
import { Chip, EmptyState, Spinner } from './Badges'
import { Icon } from './Icons'
import { useToast } from './Toast'
import { useViewer } from './viewerContext'

const PARTY_LABEL: Record<string, string> = {
  government: 'Government',
  regulator: 'Regulator',
  lender: 'Lender policy',
  business: 'Business practice',
}
const STATUS_TONE: Record<string, string> = { met: 'good', missing: 'bad', problem: 'warn', needs_review: 'info', not_applicable: '' }
const STATUS_LABEL: Record<string, string> = {
  met: 'Met',
  missing: 'Missing',
  problem: 'Needs fixing',
  needs_review: 'Needs review',
  not_applicable: 'Not applicable',
}
const INFO_TYPE_LABEL: Record<string, string> = {
  BANK_ACCOUNT: 'Bank account',
  BANK_ACCOUNT_IN_DESCRIPTION: 'Account in description',
  PHONE_NUMBER: 'Phone',
  PHONE_NUMBER_INTL: 'Phone',
  EMAIL_ADDRESS: 'E-mail',
  CREDIT_CARD_NUMBER: 'Card',
  KOREA_RRN: '주민등록번호',
  KOREA_PASSPORT: 'Passport',
  SINGAPORE_NATIONAL_REGISTRATION_ID_NUMBER: 'NRIC',
  SINGAPORE_PASSPORT: 'Passport',
  INDONESIA_NIK_NUMBER: 'NIK',
  ID_NPWP: 'NPWP',
  VN_CITIZEN_ID: 'CCCD',
  PH_TIN: 'TIN',
  PH_SSS: 'SSS',
  PH_PHILSYS: 'PhilSys',
}

function useCaseArtifact<T>(loader: () => Promise<T>, key: string): [T | null, boolean, () => void] {
  const [data, setData] = useState<T | null>(null)
  const [loading, setLoading] = useState(true)
  const [tick, setTick] = useState(0)
  useEffect(() => {
    let cancelled = false
    setLoading(true)
    loader()
      .then((d) => !cancelled && setData(d))
      .catch(() => !cancelled && setData(null))
      .finally(() => !cancelled && setLoading(false))
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, tick])
  return [data, loading, () => setTick((t) => t + 1)]
}

// ------------------------------------------------------------------ readiness
export function ReadinessView({
  kase,
  onCaseUpdate,
  onUpload,
  uploading,
}: {
  kase: Case
  onCaseUpdate: (c: Case) => void
  onUpload?: (kind: string | null) => void
  uploading?: boolean
}) {
  const toast = useToast()
  const viewer = useViewer()
  const [report, loading, reload] = useCaseArtifact<ReadinessReport>(() => getReadiness(kase.id), `${kase.id}|${kase.updated_at}`)
  const [busy, setBusy] = useState<string | null>(null)
  const staff = isStaff()

  if (loading && !report) return <Spinner />
  if (!report) return <EmptyState icon="alert-circle" title="Readiness unavailable" hint="The market rule pack could not be evaluated." />

  const attest = async (it: ReadinessItem, satisfied: boolean) => {
    setBusy(it.requirement_id)
    try {
      let value: number | null = null
      if (it.requirement_id.includes('LND-03') || it.title.toLowerCase().includes('operating history') || it.title.includes('업력')) {
        const v = window.prompt('Months of operating history confirmed from the documents:', '')
        if (v === null) return
        value = Number(v)
      }
      onCaseUpdate(await attestRequirement(kase.id, { requirement_id: it.requirement_id, satisfied, value }))
      reload()
    } catch (e) {
      toast.error(errorMessage(e))
    } finally {
      setBusy(null)
    }
  }

  const groups = ['government', 'regulator', 'lender', 'business'].map((p) => ({ party: p, items: report.items.filter((i) => i.party === p) }))
  return (
    <div className="readiness">
      <div className={`readiness-summary ${report.ready ? 'ready' : 'not-ready'}`}>
        <div>
          <div className="readiness-title">
            <Icon name={report.ready ? 'check-circle' : 'alert-circle'} size={16} />
            {report.ready ? 'Ready for the lender' : staff ? 'Application is incomplete' : 'Add these before you apply'}
          </div>
          <div className="muted small">
            {report.market_name} rule pack v{report.pack_version}
            {report.lender ? ` · ${report.lender} credit policy${report.lender_policy_version ? ` v${report.lender_policy_version}` : ' (market default)'}` : ''}
            {' · '}the owner and the underwriter see the same list
          </div>
        </div>
        <div className="readiness-score" aria-label="Share of required items met">
          <span className="mono">{Math.round(report.score * 100)}%</span>
          <span className="muted small">required items met</span>
        </div>
      </div>
      {groups
        .filter((g) => g.items.length > 0)
        .map((g) => (
          <section key={g.party} className="panel readiness-group">
            <div className="panel-head">
              <h3 className="panel-title">{PARTY_LABEL[g.party] ?? g.party}</h3>
              <span className="muted small">{g.items.filter((i) => i.status === 'met').length} / {g.items.filter((i) => i.status !== 'not_applicable').length} met</span>
            </div>
            <ul className="readiness-items">
              {g.items.map((it) => (
                <li key={it.requirement_id} className={`readiness-item rs-${it.status}`}>
                  <div className="readiness-item-head">
                    <Chip tone={STATUS_TONE[it.status]}>{STATUS_LABEL[it.status]}</Chip>
                    <span className="readiness-item-title">{it.title}</span>
                    {it.severity === 'blocking' ? <Chip tone="bad">Blocking</Chip> : it.severity === 'advisory' ? <Chip>Advisory</Chip> : null}
                    {it.added_by ? <Chip tone="info">{it.added_by}</Chip> : null}
                    <span className="mono muted small readiness-id">{it.requirement_id}</span>
                  </div>
                  <div className="readiness-msg">{it.message}</div>
                  {it.detail ? <div className="muted small">{it.detail}</div> : null}
                  {it.owner_action && it.status !== 'met' && !staff ? (
                    <div className="readiness-action">
                      <span>
                        <Icon name="upload" size={12} /> {it.owner_action}
                      </span>
                      {onUpload && it.upload_kind && kase.status !== 'decided' ? (
                        <button type="button" className="btn btn-secondary btn-sm" disabled={uploading} onClick={() => onUpload(it.upload_kind ?? null)}>
                          <Icon name="upload" size={12} /> Upload
                        </button>
                      ) : null}
                    </div>
                  ) : null}
                  <div className="readiness-foot">
                    {it.evidence_doc_ids.map((d) => (
                      <button key={d} className="ref-chip" onClick={() => viewer.openDocument(d, 1)}>
                        <span className="ref-doc truncate">{viewer.docName(d)}</span>
                      </button>
                    ))}
                    {staff && (it.status === 'needs_review' || it.status === 'problem') && kase.status !== 'decided' ? (
                      <span className="readiness-attest">
                        <button className="btn btn-sm" disabled={busy === it.requirement_id} onClick={() => void attest(it, true)}>
                          <Icon name="check" size={12} /> Confirm
                        </button>
                        <button className="btn btn-sm btn-ghost" disabled={busy === it.requirement_id} onClick={() => void attest(it, false)}>
                          Not satisfied
                        </button>
                      </span>
                    ) : null}
                  </div>
                </li>
              ))}
            </ul>
          </section>
        ))}
    </div>
  )
}

// ------------------------------------------------------------------ privacy & security
export function PrivacyView({ kase }: { kase: Case }) {
  const viewer = useViewer()
  const [rep, loading] = useCaseArtifact<PrivacyReport>(() => getPrivacy(kase.id), `${kase.id}|${kase.updated_at}`)
  const staff = isStaff()
  const [sec] = useCaseArtifact<{ findings: SecurityFinding[] } | null>(
    () => (staff ? optional(getSecurity(kase.id)) : Promise.resolve(null)),
    `${kase.id}|${kase.updated_at}|${session().role}`,
  )
  if (loading && !rep) return <Spinner />
  if (!rep) return <EmptyState icon="shield-check" title="No privacy report yet" hint="Run Intake: documents are scanned for personal data first." />
  const total = rep.documents.reduce((n, d) => n + d.boxes, 0)
  const findings = sec?.findings ?? []
  return (
    <div className="privacy">
      <section className="panel">
        <div className="panel-head">
          <h3 className="panel-title">
            <Icon name="shield-check" size={16} /> {rep.law}
          </h3>
          <Chip tone="info">{rep.market}</Chip>
        </div>
        <dl className="privacy-facts">
          <dt>Regulator</dt>
          <dd>{rep.regulator}</dd>
          <dt>Masked on every page</dt>
          <dd>{rep.identifier_note}</dd>
          {rep.sensitive_note ? (
            <>
              <dt>Sensitive data</dt>
              <dd>{rep.sensitive_note}</dd>
            </>
          ) : null}
          <dt>Cross-border processing</dt>
          <dd>{rep.cross_border}</dd>
          <dt>Breach notification</dt>
          <dd>{rep.breach_notification}</dd>
          <dt>Retention</dt>
          <dd>
            Declined {rep.retention.declined_days} days · withdrawn {rep.retention.withdrawn_days} days · approved {Math.round(rep.retention.approved_days / 365)} years.{' '}
            {rep.purged_at ? <strong>Documents deleted {rep.purged_at.slice(0, 10)}.</strong> : rep.retention_until ? <strong>This case: until {rep.retention_until}.</strong> : null}
            <div className="muted small">{rep.retention.basis}</div>
          </dd>
          <dt>Consent</dt>
          <dd>
            {rep.consents.length === 0
              ? 'None recorded.'
              : rep.consents.map((c) => (
                  <Chip key={c.purpose} tone="good" title={`notice ${c.notice_version} · sha256 ${c.notice_sha256.slice(0, 12)}…`}>
                    {c.purpose} · {c.at.slice(0, 10)}
                  </Chip>
                ))}
          </dd>
        </dl>
      </section>

      <section className="panel">
        <div className="panel-head">
          <h3 className="panel-title">Sensitive Data Protection</h3>
          <span className="muted small">{total} region{total === 1 ? '' : 's'} blacked out before any model saw the page</span>
        </div>
        <table className="privacy-table">
          <thead>
            <tr>
              <th>Document</th>
              <th>Masked</th>
              <th>Model input</th>
              <th>Page quality</th>
              <th>Evidence kind</th>
            </tr>
          </thead>
          <tbody>
            {rep.documents.map((d) => {
              const worst = d.page_quality.length ? Math.min(...d.page_quality.map((q) => q.score)) : null
              const issues = Array.from(new Set(d.page_quality.flatMap((q) => q.issues)))
              return (
                <tr key={d.doc_id}>
                  <td>
                    <button className="link-btn truncate" onClick={() => viewer.openDocument(d.doc_id, 1)} title={d.filename}>
                      {d.filename}
                    </button>
                  </td>
                  <td>
                    {Object.keys(d.counts).length === 0 ? (
                      <span className="muted small">{d.error ? 'not scanned' : 'nothing found'}</span>
                    ) : (
                      Object.entries(d.counts).map(([k, v]) => (
                        <Chip key={k}>
                          {INFO_TYPE_LABEL[k] ?? k} ×{v}
                        </Chip>
                      ))
                    )}
                    {d.error ? (
                      <div className="muted small" title={d.error}>
                        <Icon name="info" size={12} />{' '}
                        {d.error.includes('Cloud DLP is off') ? 'image pages need Cloud DLP' : d.error.length > 80 ? `${d.error.slice(0, 80)}…` : d.error}
                      </div>
                    ) : null}
                  </td>
                  <td className="small">
                    {d.llm_input === 'redacted' ? (
                      <Chip tone="good">redacted</Chip>
                    ) : d.llm_input === 'original_synthetic' ? (
                      <Chip title="Synthetic demo document: the recorded Gemini run used the original page">synthetic · original</Chip>
                    ) : (
                      <span className="muted">—</span>
                    )}
                  </td>
                  <td className="small">
                    {worst === null ? (
                      <span className="muted">—</span>
                    ) : (
                      <>
                        <span className={`mono ${worst < 0.55 ? 'bad-text' : ''}`}>{worst.toFixed(2)}</span>
                        {issues.length ? <span className="muted"> · {issues.join(', ')}</span> : null}
                      </>
                    )}
                  </td>
                  <td className="small">
                    {[d.declared_kind, ...d.evidence_kinds].filter(Boolean).map((k) => (
                      <Chip key={k!}>{k!.replace(/_/g, ' ')}</Chip>
                    ))}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </section>

      {staff ? (
        <section className="panel">
          <div className="panel-head">
            <h3 className="panel-title">Model Armor</h3>
            <span className="muted small">document text screened for instructions aimed at the model; memo and letter screened for personal data</span>
          </div>
          {findings.length === 0 ? (
            <div className="muted small">
              <Icon name="check" size={12} /> No findings.
            </div>
          ) : (
            <ul className="security-findings">
              {findings.map((f) => (
                <li key={f.id} className={`security-finding stage-${f.stage}`}>
                  <Chip tone={f.stage === 'document' ? 'bad' : 'warn'}>{f.stage}</Chip>
                  <span className="mono small">{f.filter}</span>
                  {f.doc_id ? (
                    <button className="ref-chip" onClick={() => viewer.openDocument(f.doc_id!, f.page ?? 1)}>
                      <span className="ref-doc truncate">{viewer.docName(f.doc_id)}</span>
                      {f.page ? <span className="ref-page mono">p.{f.page}</span> : null}
                    </button>
                  ) : null}
                  <span className="muted small">
                    {f.provider === 'model_armor' ? 'Model Armor' : 'local screen'} · {f.action}
                  </span>
                  {f.excerpt ? <div className="security-excerpt">“{f.excerpt}”</div> : null}
                </li>
              ))}
            </ul>
          )}
        </section>
      ) : null}
    </div>
  )
}

// ------------------------------------------------------------------ second-reader alerts
const KIND_LABEL: Record<string, string> = {
  disagree: 'Readers disagree',
  low_confidence: 'Low OCR confidence',
  not_found: 'Not found by OCR',
}

function fmt(n: number | null | undefined, currency: string) {
  if (n === null || n === undefined) return '—'
  return `${n.toLocaleString(undefined, { maximumFractionDigits: 2 })} ${currency}`
}

export function ReadingAlertsPanel({ kase, onCaseUpdate }: { kase: Case; onCaseUpdate: (c: Case) => void }) {
  const toast = useToast()
  const viewer = useViewer()
  const [data, loading, reload] = useCaseArtifact<ReadingAlertsResponse | null>(() => optional(getReadingAlerts(kase.id)), `${kase.id}|${kase.updated_at}`)
  const [busy, setBusy] = useState<string | null>(null)
  const items = data?.items ?? []
  if (loading && !data) return null
  if (!data) return null

  const act = async (a: ReadingAlert, status: ReadingStatus, preset?: number) => {
    setBusy(a.id)
    try {
      let value: number | null = preset ?? null
      if (status === 'use_value' && preset === undefined) {
        const v = window.prompt('Value to use:', String(a.reread_value ?? a.primary_value))
        if (v === null) return
        value = Number(v.replace(/[^\d.-]/g, ''))
      }
      onCaseUpdate(await resolveReading(kase.id, a.id, { status, value }))
      reload()
      toast.success('Ruling saved. Re-run Cashflow and later stages to apply it.')
    } catch (e) {
      toast.error(errorMessage(e))
    } finally {
      setBusy(null)
    }
  }

  const open = items.filter((a) => a.status === 'open')
  const held = open.filter((a) => a.hold)
  return (
    <section className="panel reading-alerts">
      <div className="panel-head">
        <h3 className="panel-title">
          <Icon name="eye" size={16} /> Second reader
          {held.length ? <Chip tone="bad">{held.length} held out of cash flow</Chip> : null}
        </h3>
        <span className="muted small">
          Document AI read {data.docai_pages ?? 0} page{data.docai_pages === 1 ? '' : 's'} · {data.rereads ?? 0} high-resolution re-read
          {data.rereads === 1 ? '' : 's'}
          {data.reread_skipped ? ` · ${data.reread_skipped} skipped` : ''}
        </span>
      </div>
      {items.length === 0 ? (
        <div className="muted small">
          <Icon name="check" size={12} /> Every value read from image pages matched between Gemini and Document AI
          {data.docai_pages ? '' : ' (Document AI is off in this environment; born-digital statements are checked against their text layer)'}.
        </div>
      ) : (
        <ul className="alert-rows">
          {items.map((a) => (
            <li key={a.id} className={`alert-row${a.hold && a.status === 'open' ? ' held' : ''}`}>
              <div className="alert-row-head">
                <Chip tone={a.kind === 'disagree' ? 'bad' : 'warn'}>{KIND_LABEL[a.kind]}</Chip>
                <button className="ref-chip" onClick={() => a.bbox && viewer.openRef({ doc_id: a.doc_id, page: a.page, bbox: a.bbox, snippet: null }, a.field)}>
                  <span className="ref-doc truncate">{viewer.docName(a.doc_id)}</span>
                  <span className="ref-page mono">p.{a.page}</span>
                </button>
                <span className="mono small muted">{a.field}</span>
                {a.page_quality !== null && a.page_quality < 0.55 ? <Chip tone="warn">hard page {a.page_quality.toFixed(2)}</Chip> : null}
                {a.status !== 'open' ? <Chip tone="good">{a.status.replace(/_/g, ' ')}</Chip> : null}
              </div>
              <div className="alert-readings">
                <span>
                  Gemini <strong className="mono">{fmt(a.primary_value, kase.currency)}</strong>
                </span>
                <span>
                  Document AI <strong className="mono">{fmt(a.secondary_value, kase.currency)}</strong>
                  {a.secondary_confidence !== null ? <span className="muted small"> ({Math.round(a.secondary_confidence * 100)}%)</span> : null}
                </span>
                <span>
                  Re-read <strong className="mono">{fmt(a.reread_value, kase.currency)}</strong>
                </span>
              </div>
              {a.status === 'open' && isStaff() && kase.status !== 'decided' ? (
                <div className="alert-actions">
                  <button className="btn btn-sm" disabled={busy === a.id} onClick={() => void act(a, 'use_primary')}>
                    Use Gemini
                  </button>
                  <button className="btn btn-sm" disabled={busy === a.id || a.secondary_value === null} onClick={() => void act(a, 'use_secondary')}>
                    Use Document AI
                  </button>
                  {a.reread_value !== null && a.reread_value !== a.primary_value ? (
                    <button className="btn btn-sm" disabled={busy === a.id} onClick={() => void act(a, 'use_value', a.reread_value!)}>
                      Use re-read
                    </button>
                  ) : null}
                  <button className="btn btn-sm" disabled={busy === a.id} onClick={() => void act(a, 'use_value')}>
                    Enter value
                  </button>
                  <button className="btn btn-sm btn-ghost" disabled={busy === a.id} onClick={() => void act(a, 'dropped')}>
                    Drop
                  </button>
                  <button className="btn btn-sm btn-ghost" disabled={busy === a.id} onClick={() => void act(a, 'retake_requested')}>
                    Ask for retake
                  </button>
                </div>
              ) : null}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

// ------------------------------------------------------------------ market payment systems & seasons
export function MarketContextPanel({ kase }: { kase: Case }) {
  const [ctx] = useCaseArtifact<MarketContext | null>(() => optional(getMarketContext(kase.id)), `${kase.id}|${kase.updated_at}`)
  if (!ctx || ctx.total_credits === 0) return null
  return (
    <section className="panel market-context">
      <div className="panel-head">
        <h3 className="panel-title">
          <Icon name="layers" size={16} /> How money moves in {ctx.market_name}
        </h3>
        <span className="muted small">statement credits by channel, from the {ctx.market} rule pack</span>
      </div>
      <div className="mc-bars">
        {ctx.channels.map((c) => (
          <div key={c.kind} className="mc-bar">
            <span className="mc-label">{c.label}</span>
            <span className="mc-track">
              <span className="mc-fill" style={{ width: `${Math.max(2, c.share * 100)}%` }} />
            </span>
            <span className="mono small">{Math.round(c.share * 100)}% · {c.credits}</span>
          </div>
        ))}
        <div className="mc-bar">
          <span className="mc-label muted">Not recognised</span>
          <span className="mc-track">
            <span className="mc-fill mc-other" style={{ width: `${Math.max(2, ctx.unrecognised.share * 100)}%` }} />
          </span>
          <span className="mono small">{Math.round(ctx.unrecognised.share * 100)}% · {ctx.unrecognised.credits}</span>
        </div>
      </div>
      {ctx.lender_debits.debits > 0 ? (
        <div className="small">
          <Icon name="alert" size={12} /> {ctx.lender_debits.debits} payment{ctx.lender_debits.debits === 1 ? '' : 's'} to local lenders
          <span className="muted"> · {ctx.lender_debits.examples.slice(0, 3).join(' · ')}</span>
        </div>
      ) : null}
      {ctx.seasons.length > 0 ? (
        <div className="mc-seasons">
          {ctx.seasons.map((s) => (
            <Chip key={s.name} tone={s.ratio_to_other_months && s.ratio_to_other_months >= 1.3 ? 'warn' : undefined} title={`${s.start} → ${s.end}`}>
              {s.name}
              {s.ratio_to_other_months ? ` · ${s.ratio_to_other_months}x` : ''}
            </Chip>
          ))}
        </div>
      ) : null}
      {ctx.notes.map((n) => (
        <div key={n} className="mc-note small">
          <Icon name="info" size={12} /> {n}
        </div>
      ))}
    </section>
  )
}
