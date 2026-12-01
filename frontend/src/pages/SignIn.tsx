import { useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { demoLogin, errorMessage } from '../api'
import { Spinner } from '../components/Badges'
import { Icon, LensMark, type IconName } from '../components/Icons'
import { useTheme } from '../components/theme'
import { MARKETS } from '../market'
import { authConfig, setDemoRole, setTokens, type Role } from '../session'

/** Landing page: pick the business-owner portal or the lender workbench.
 *
 * Workspace (public demo) mode: the choice is remembered in this browser and travels as a header; nothing to sign in to.
 * Identity Platform mode: demo identities are minted server-side as custom tokens with {role, lender} claims, so a
 * reviewer can try the owner portal and each lender tenant without creating accounts. */
export default function SignIn() {
  const cfg = authConfig()
  const workspace = !cfg || cfg.mode === 'workspace'
  const navigate = useNavigate()
  const [theme, toggleTheme] = useTheme()
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const lenders = Object.entries(cfg?.lenders ?? {})
  const demoLoginOn = workspace || !!cfg?.demo_login

  const go = async (role: Role, lender: string | null) => {
    setError(null)
    if (workspace) {
      navigate('/', { replace: true })
      setDemoRole(role)
      return
    }
    setBusy(`${role}:${lender ?? ''}`)
    try {
      const t = await demoLogin(role, lender ?? lenders[0]?.[0] ?? 'bank-a')
      navigate('/', { replace: true })
      setTokens(t)
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(null)
    }
  }

  const ownerGo = demoLoginOn ? () => void go('owner', null) : undefined
  const lenderGo = workspace ? () => void go('underwriter', null) : undefined

  return (
    <div className="landing">
      <button
        type="button"
        className="icon-btn landing-theme"
        onClick={toggleTheme}
        aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
        title={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
      >
        <Icon name={theme === 'dark' ? 'sun' : 'moon'} />
      </button>

      <header className="landing-hero">
        <div className="landing-brand">
          <LensMark size={30} />
          <span>LedgerLens</span>
        </div>
        <h1 className="landing-title">
          Credit for small businesses
          <br />
          <span className="landing-title-accent">that have records, not a credit file.</span>
        </h1>
        <p className="landing-sub">
          Bank statements, seller dashboards, receipts and handwritten ledgers become a cash-flow picture. Every number links back to the page it came
          from, each market's rules are applied, and a second agent argues against the memo before a person decides.
        </p>
        <ul className="landing-proof" aria-label="What is built in">
          <li>
            <strong>5</strong>
            <span>markets with their own credit policy</span>
          </li>
          <li>
            <strong>43</strong>
            <span>country requirements checked</span>
          </li>
          <li>
            <strong>16</strong>
            <span>underwriting questions on every file</span>
          </li>
          <li>
            <strong>3</strong>
            <span>roles, one evidence trail</span>
          </li>
        </ul>
      </header>

      <p className="landing-pick">Choose how you want to look at it</p>
      <div className="role-cards">
        <RoleCard
          icon="user"
          tone="owner"
          kicker="For business owners"
          title="See what you could borrow"
          body="Upload your statements and screenshots. Get your cash flow, what your country's lenders still need, and an indicative limit before you apply."
          preview={<OwnerPreview />}
          onSelect={ownerGo}
          cta={
            demoLoginOn ? (
              <span className="btn role-btn role-btn-owner">
                {busy?.startsWith('owner') ? <Spinner small /> : null}
                Continue as a business owner <Icon name="chevron-right" />
              </span>
            ) : null
          }
        />
        <RoleCard
          icon="shield-check"
          tone="lender"
          kicker="For lenders"
          title="Review a file you can check"
          body="Evidence-linked credit memos, the Challenger's objections and moral-hazard checks, and a grade and limit under each market's policy."
          preview={<LenderPreview />}
          onSelect={lenderGo}
          cta={
            workspace ? (
              <span className="btn role-btn role-btn-lender">
                Continue as a lender <Icon name="chevron-right" />
              </span>
            ) : demoLoginOn ? (
              <div className="role-tenants">
                <span className="muted small">Sign in as an underwriter at</span>
                {lenders.map(([id, name]) => (
                  <button key={id} className="btn btn-secondary role-btn" disabled={!!busy} onClick={() => void go('underwriter', id)}>
                    {busy === `underwriter:${id}` ? <Spinner small /> : <Icon name="shield-check" />}
                    {name} <Icon name="chevron-right" />
                  </button>
                ))}
                <span className="muted small">Each lender is a separate tenant and never sees another lender's cases.</span>
              </div>
            ) : null
          }
        />
      </div>

      <div className="landing-markets" aria-label="Markets">
        <span className="muted small">Rules and demo cases for</span>
        {MARKETS.map((m) => (
          <span key={m.code} className="market-chip">
            <span aria-hidden="true">{m.flag}</span> {m.name}
          </span>
        ))}
      </div>

      <section className="landing-built" aria-label="What the platform does">
        <article>
          <span className="built-k">Business logic</span>
          <h3>Grade and limit you can recompute</h3>
          <ul>
            <li>Grade A–D from 6 weighted factors (margin, stability, trend, debt, coverage, papers), with hard caps for missing papers or open red flags</li>
            <li>Limit = the lowest of cash coverage at the market's DSCR, a revenue share and the product cap</li>
            <li>No model picks a number: every figure comes from code and links to its page</li>
          </ul>
        </article>
        <article>
          <span className="built-k">Country policy</span>
          <h3>Each market's rules, versioned</h3>
          <ul>
            <li>Singapore, Vietnam, Indonesia, the Philippines and Korea: 43 requirements across government, lender and business evidence</li>
            <li>Rate, tenor, DSCR and cap per market; each lender can override them</li>
            <li>Declared sales cross-checked against the tax authority's record</li>
          </ul>
        </article>
        <article>
          <span className="built-k">Role flows</span>
          <h3>Owner, underwriter, lender admin</h3>
          <ul>
            <li>Owners see their limit, what is missing and how to close the gap</li>
            <li>Underwriters see the memo, 12 credit and 4 moral-hazard questions, then decide</li>
            <li>Each lender is a separate tenant; owners never see the red-team findings</li>
          </ul>
        </article>
      </section>

      <ol className="landing-steps">
        <li>
          <span className="step-n">1</span>
          <div>
            <strong>Upload</strong>
            <p>PDF statements, screenshots, photos of receipts and ledgers.</p>
          </div>
        </li>
        <li>
          <span className="step-n">2</span>
          <div>
            <strong>Read, link, check</strong>
            <p>Every row read, every figure tied to its page, 43 rules and 16 questions applied.</p>
          </div>
        </li>
        <li>
          <span className="step-n">3</span>
          <div>
            <strong>A person decides</strong>
            <p>The file arrives with its gaps and objections already listed.</p>
          </div>
        </li>
      </ol>

      {!demoLoginOn ? <p className="muted landing-note">Sign-in is managed by your organisation. Contact your administrator for access.</p> : null}
      {error ? (
        <div className="callout callout-bad small landing-error">
          <Icon name="alert-circle" size={14} />
          <span>{error}</span>
        </div>
      ) : null}
      <p className="muted small landing-note">Demo data is synthetic. LedgerLens drafts and checks; a human lender decides.</p>
    </div>
  )
}

/** Static illustration of the owner dashboard: limit headline and the money split. Not live data. */
function OwnerPreview() {
  const slices = [
    { v: 46, c: 'var(--good)' },
    { v: 28, c: 'color-mix(in srgb, var(--good) 55%, var(--surface))' },
    { v: 26, c: 'color-mix(in srgb, var(--good) 25%, var(--surface))' },
  ]
  let acc = 0
  const r = 26
  const C = 2 * Math.PI * r
  return (
    <div className="role-preview" aria-hidden="true">
      <svg viewBox="0 0 64 64" width="64" height="64">
        <circle cx="32" cy="32" r={r} fill="none" stroke="var(--surface-3)" strokeWidth="10" />
        {slices.map((s, i) => {
          const len = (s.v / 100) * C
          const el = (
            <circle key={i} cx="32" cy="32" r={r} fill="none" stroke={s.c} strokeWidth="10" strokeDasharray={`${len} ${C - len}`} strokeDashoffset={-acc} transform="rotate(-90 32 32)" />
          )
          acc += len
          return el
        })}
      </svg>
      <div className="pv-lines">
        <span className="pv-label">You could borrow up to</span>
        <span className="pv-big">SGD 80,000</span>
        <span className="pv-row">
          <span className="pv-grade pv-grade-a">A</span> Checklist complete · 36-month term
        </span>
      </div>
    </div>
  )
}

/** Static illustration of the lender workbench: a memo line with a linked figure and an objection. Not live data. */
function LenderPreview() {
  return (
    <div className="role-preview role-preview-lender" aria-hidden="true">
      <p className="pv-memo">
        Business inflow averaged <span className="pv-ref">VND 65.0M</span> a month over <span className="pv-ref">6 months</span>.
      </p>
      <div className="pv-objection">
        <span className="pv-sev">High</span> Money flows both ways with one payer
      </div>
    </div>
  )
}

function RoleCard({
  icon,
  tone,
  kicker,
  title,
  body,
  preview,
  cta,
  onSelect,
}: {
  icon: IconName
  tone: 'owner' | 'lender'
  kicker: string
  title: string
  body: string
  preview: ReactNode
  cta?: ReactNode
  onSelect?: () => void
}) {
  const inner = (
    <>
      <div className="role-head">
        <span className="role-icon" aria-hidden="true">
          <Icon name={icon} size={20} />
        </span>
        <span className="role-kicker">{kicker}</span>
      </div>
      <h2 className="role-title">{title}</h2>
      <p className="role-body">{body}</p>
      {preview}
      <div className="role-actions">{cta}</div>
    </>
  )
  return onSelect ? (
    <button type="button" className={`role-card role-${tone} role-card-click`} onClick={onSelect}>
      {inner}
    </button>
  ) : (
    <section className={`role-card role-${tone}`}>{inner}</section>
  )
}
