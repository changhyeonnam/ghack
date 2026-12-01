// Lender view of the moral-hazard checks: declared vs observed sales, circular flows, private loans, off-book cash.
import { useEffect, useState } from 'react'
import { errorMessage, getRedTeam } from '../api'
import { formatCompact } from '../format'
import type { RedTeamReport, RedTeamSignal } from '../types'
import { RefList } from './RefChip'
import { SeverityPill, Skeleton } from './Badges'
import { Icon } from './Icons'

const KIND_LABEL: Record<RedTeamSignal['kind'], string> = {
  GOV_GAP: 'Government record',
  CIRCULAR: 'Circular flows',
  INFORMAL: 'Private loan',
  OFF_BOOK: 'Off-book cash',
}

export function RedTeamPanel({ caseId, refreshKey }: { caseId: string; refreshKey: string }) {
  const [rep, setRep] = useState<RedTeamReport | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => {
    let live = true
    getRedTeam(caseId)
      .then((r) => live && (setRep(r), setErr(null)))
      .catch((e) => live && setErr(errorMessage(e)))
    return () => {
      live = false
    }
  }, [caseId, refreshKey])

  return (
    <section className="panel redteam">
      <div className="panel-head">
        <h3 className="panel-title">
          <Icon name="shield-check" /> Moral-hazard checks
        </h3>
        <span className="muted small">Unreported sales · circular transactions · private loans · off-book cash</span>
      </div>
      {err ? <p className="bad-text small">{err}</p> : !rep ? <Skeleton w="100%" h={120} radius={8} /> : <Body rep={rep} />}
    </section>
  )
}

function Body({ rep }: { rep: RedTeamReport }) {
  const cur = rep.currency
  const t = rep.triangulation
  const bars = t
    ? [
        { k: 'Declared to the tax authority', v: t.declared_to_authority ?? 0, cls: 'rt-bar-gov' },
        { k: 'Business inflow in the bank', v: t.bank_business_inflow, cls: 'rt-bar-bank' },
        ...(t.ledger_or_marketplace ? [{ k: 'Ledger / marketplace sales', v: t.ledger_or_marketplace, cls: 'rt-bar-books' }] : []),
      ]
    : []
  const max = Math.max(1, ...bars.map((b) => b.v))
  return (
    <>
      <p className={rep.signals.some((s) => s.severity === 'critical' || s.severity === 'high') ? 'warn-text' : 'good'}>{rep.summary}</p>
      {rep.gov_record ? (
        <div className="rt-gov">
          <div className="small">
            <strong>{rep.gov_record.authority}</strong> · {rep.gov_record.record_type}
            {rep.gov_record.registration_id ? <span className="muted mono"> · {rep.gov_record.registration_id}</span> : null}
          </div>
          {rep.gov_record.connector === 'demo' ? (
            <div className="muted small rt-note">
              <Icon name="info" size={12} /> {rep.gov_record.connector_note}
            </div>
          ) : null}
        </div>
      ) : (
        <p className="muted small">No government record connected for this applicant.</p>
      )}
      {t ? (
        <div className="rt-tri" aria-label="Sales by source for the same months">
          <div className="muted small">Same {t.months.length} months ({t.months[0]} to {t.months[t.months.length - 1]})</div>
          {bars.map((b) => (
            <div key={b.k} className="rt-row">
              <span className="rt-k small">{b.k}</span>
              <span className="rt-track">
                <span className={`rt-bar ${b.cls}`} style={{ width: `${(b.v / max) * 100}%` }} />
              </span>
              <span className="mono small">{formatCompact(b.v, cur)}</span>
            </div>
          ))}
          {t.ratio_bank_to_declared ? (
            <div className="small">
              Bank / declared: <strong className="mono">{t.ratio_bank_to_declared.toFixed(2)}×</strong>
            </div>
          ) : null}
        </div>
      ) : null}
      {rep.signals.length > 0 ? (
        <ul className="rt-signals">
          {rep.signals.map((s) => (
            <li key={s.id} className={`rt-signal rt-sev-${s.severity}`}>
              <div className="rt-signal-head">
                <SeverityPill severity={s.severity} />
                <span className="chip">{KIND_LABEL[s.kind]}</span>
                <strong>{s.title}</strong>
              </div>
              <p className="small">{s.detail}</p>
              <div className="rt-signal-meta small">
                {s.amount ? (
                  <span>
                    At stake <span className="mono">{formatCompact(s.amount, cur)}</span>
                  </span>
                ) : null}
                {s.implied_annual_rate ? (
                  <span>
                    Implied rate <span className="mono">{Math.round(s.implied_annual_rate * 100)}%</span> a year
                  </span>
                ) : null}
              </div>
              {s.evidence_refs.length > 0 ? <RefList refs={s.evidence_refs} label={s.title} /> : null}
              <div className="callout callout-action small">
                <Icon name="chevron-right" size={12} /> {s.ask}
              </div>
            </li>
          ))}
        </ul>
      ) : null}
      {rep.informal_debt_monthly > 0 ? (
        <p className="small muted">
          Suspected private-loan payments of about <span className="mono">{formatCompact(rep.informal_debt_monthly, cur)}</span> a month are counted as
          existing debt in the grade and limit.
        </p>
      ) : null}
    </>
  )
}
