import { useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { demoLogin, errorMessage } from '../api'
import { Spinner } from '../components/Badges'
import { Icon, LensMark, type IconName } from '../components/Icons'
import { useTheme } from '../components/theme'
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
        <h1 className="landing-title">Credit evidence for small businesses without a credit file.</h1>
        <p className="landing-sub">
          Bank statements, seller dashboards, receipts and handwritten ledgers become a cash-flow picture where every number links back to the page it came
          from.
        </p>
      </header>

      <div className="role-cards">
        <RoleCard
          icon="user"
          tone="owner"
          title="I'm a business owner"
          body="Upload bank statements, marketplace screenshots and receipts. See your cash flow, what your country's lenders require, and how much you could borrow."
          bullets={['Monthly cash flow read from your own documents', "A checklist of what your country's lenders require", 'An indicative grade and loan limit before you apply']}
        >
          {demoLoginOn ? (
            <button className="btn btn-primary role-btn" disabled={!!busy} onClick={() => void go('owner', null)}>
              {busy?.startsWith('owner') ? <Spinner small /> : null}
              Continue as a business owner <Icon name="chevron-right" />
            </button>
          ) : null}
        </RoleCard>

        <RoleCard
          icon="shield-check"
          tone="lender"
          title="I'm a lender"
          body="Review evidence-linked credit memos, rule on the Challenger's objections, and see each applicant's indicative grade and limit."
          bullets={['Memos where every figure opens its source on the page', 'A Challenger agent that contests the memo before you sign', "Indicative grade and limit under each market's policy"]}
        >
          {workspace ? (
            <button className="btn btn-primary role-btn" disabled={!!busy} onClick={() => void go('underwriter', null)}>
              Continue as a lender <Icon name="chevron-right" />
            </button>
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
          ) : null}
        </RoleCard>
      </div>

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

function RoleCard({
  icon,
  tone,
  title,
  body,
  bullets,
  children,
}: {
  icon: IconName
  tone: 'owner' | 'lender'
  title: string
  body: string
  bullets: string[]
  children?: ReactNode
}) {
  return (
    <section className={`role-card role-${tone}`}>
      <span className="role-icon" aria-hidden="true">
        <Icon name={icon} size={22} />
      </span>
      <h2 className="role-title">{title}</h2>
      <p className="role-body">{body}</p>
      <ul className="role-bullets">
        {bullets.map((b) => (
          <li key={b}>
            <Icon name="check" size={14} /> {b}
          </li>
        ))}
      </ul>
      <div className="role-actions">{children}</div>
    </section>
  )
}
