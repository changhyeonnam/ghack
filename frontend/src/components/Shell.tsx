import { useEffect, useState, type ReactNode } from 'react'
import { Link, NavLink } from 'react-router-dom'
import { AI_LIMIT_EVENT, getHealth } from '../api'
import { authConfig, isStaff, setDemoRole, signOut, useSession } from '../session'
import { modelDisplayName } from '../format'
import type { Health } from '../types'
import { Icon, LensMark } from './Icons'
import { useTheme } from './theme'

/** Application chrome: wordmark, environment pill, theme toggle, user avatar. */
export function TopBar() {
  const [theme, toggleTheme] = useTheme()
  const [health, setHealth] = useState<Health | null | 'error'>(null)

  useEffect(() => {
    let cancelled = false
    const load = () =>
      getHealth()
        .then((h) => !cancelled && setHealth(h))
        .catch(() => !cancelled && setHealth('error'))
    void load()
    const timer = window.setInterval(load, 60_000)
    window.addEventListener(AI_LIMIT_EVENT, load)
    return () => {
      cancelled = true
      window.clearInterval(timer)
      window.removeEventListener(AI_LIMIT_EVENT, load)
    }
  }, [])

  const limit = health && health !== 'error' ? health.ai_limit : undefined
  return (
    <>
    <header className="topbar">
      <div className="topbar-inner">
        <Link to="/" className="wordmark" aria-label="LedgerLens home">
          <LensMark />
          <span>LedgerLens</span>
        </Link>
        <nav className="topnav" aria-label="Primary">
          <NavLink to="/" end className={({ isActive }) => `topnav-link${isActive ? ' active' : ''}`}>
            Portfolio
          </NavLink>
          <NavLink to="/cases/new" className={({ isActive }) => `topnav-link${isActive ? ' active' : ''}`}>
            New case
          </NavLink>
        </nav>
        <div className="topbar-right">
          <EnvPill health={health} />
          <button
            type="button"
            className="icon-btn tip tip-left"
            onClick={toggleTheme}
            data-tip={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
            aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
          >
            <Icon name={theme === 'dark' ? 'sun' : 'moon'} />
          </button>
          <PortalSwitch />
        </div>
      </div>
    </header>
    {limit?.exhausted ? (
      <div className="ai-limit-banner" role="status">
        <Icon name="alert" size={16} />
        <span>
          <strong>Live AI analysis is paused</strong>
          {limit.reason === 'budget_cap'
            ? ` — this demo's AI budget (USD ${limit.cap_usd.toFixed(2)}) is used up.`
            : ' — the Gemini API key has reached its billing limit.'}{' '}
          Every case analysed so far, including runs shared by other visitors, can still be opened.
        </span>
      </div>
    ) : null}
    </>
  )
}

/** Workspace (demo) mode: switch between the lender workbench and the owner portal. Identity Platform mode: the
 * role comes from the token's custom claims, so this only shows who is signed in and offers sign-out. */
function PortalSwitch() {
  const s = useSession()
  const staff = isStaff(s)
  const label = s.role === 'owner' ? 'Business owner' : s.role === 'lender_admin' ? 'Lender admin' : 'Underwriter'
  const initials = s.role === 'owner' ? 'OW' : s.role === 'lender_admin' ? 'LA' : 'UW'
  if (s.mode === 'workspace') {
    return (
      <div className="portal-switch segmented segmented-sm" role="group" aria-label="Portal">
        <button className={`segment${staff ? ' active' : ''}`} onClick={() => setDemoRole('underwriter')} title="Lender workbench">
          Lender
        </button>
        <button className={`segment${!staff ? ' active' : ''}`} onClick={() => setDemoRole('owner')} title="Owner portal">
          Owner
        </button>
      </div>
    )
  }
  const lender = s.lender ? authConfig()?.lenders[s.lender] ?? s.lender : null
  return (
    <>
      <div className="avatar tip tip-left" data-tip={`Signed in as ${label}${lender ? ` · ${lender}` : ''} (Identity Platform)`} aria-label={label}>
        <span className="avatar-initials">{initials}</span>
      </div>
      <button type="button" className="btn btn-sm btn-ghost" onClick={() => signOut()}>
        Sign out
      </button>
    </>
  )
}

function EnvPill({ health }: { health: Health | null | 'error' }) {
  if (health === null) return <span className="env-pill env-loading" aria-hidden="true" />
  if (health === 'error') {
    return (
      <span className="env-pill env-bad tip tip-left" data-tip="The API at /api/health did not respond">
        <span className="env-dot" />
        API unreachable
      </span>
    )
  }
  const model = modelDisplayName(health.models.flash)
  let label = ''
  let tone = 'env-live'
  if (health.llm_mode === 'live' && health.ai_limit?.exhausted) {
    label = `Paused · cached results only`
    tone = 'env-cached'
  } else if (health.llm_mode === 'live') label = `Live · ${model}`
  else if (health.llm_mode === 'cache_only') {
    label = `Cached · ${model}`
    tone = 'env-cached'
  } else {
    label = 'Offline demo'
    tone = 'env-mock'
  }
  const storage = health.storage === 'gcp' ? 'Google Cloud storage' : 'Local storage'
  const tip = `LLM mode: ${health.llm_mode} · Flash: ${health.models.flash} · Pro: ${health.models.pro} · ${storage}`
  return (
    <span className={`env-pill ${tone} tip tip-left`} data-tip={tip}>
      <span className="env-dot" />
      {label}
      <span className="env-sep" aria-hidden="true" />
      <span className="env-storage">{health.storage === 'gcp' ? 'GCP' : 'Local'}</span>
    </span>
  )
}

export interface Crumb {
  label: ReactNode
  to?: string
}

export function Crumbs({ items }: { items: Crumb[] }) {
  return (
    <nav className="crumbs" aria-label="Breadcrumb">
      <ol>
        {items.map((c, i) => (
          <li key={i}>
            {c.to ? <Link to={c.to}>{c.label}</Link> : <span aria-current="page">{c.label}</span>}
            {i < items.length - 1 ? <Icon name="chevron-right" size={12} className="crumb-sep" /> : null}
          </li>
        ))}
      </ol>
    </nav>
  )
}
