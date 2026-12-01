import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, NavLink, useNavigate } from 'react-router-dom'
import { AI_LIMIT_EVENT, getHealth } from '../api'
import { authConfig, isStaff, setDemoRole, switchRole, useSession } from '../session'
import { MARKETS, setMarket, useMarket, type MarketCode } from '../market'
import { modelDisplayName } from '../format'
import type { Health } from '../types'
import { Icon, LensMark } from './Icons'
import { useTheme } from './theme'

/** Application chrome: wordmark, environment pill, theme toggle, user avatar. */
export function TopBar() {
  const [theme, toggleTheme] = useTheme()
  const [health, setHealth] = useState<Health | null | 'error'>(null)
  const staff = isStaff(useSession())
  const navigate = useNavigate()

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
        <button type="button" className="wordmark wordmark-btn" aria-label="LedgerLens home: choose business owner or lender"
          title="Home: choose business owner or lender" onClick={() => { switchRole(); navigate('/') }}>
          <LensMark />
          <span>LedgerLens</span>
        </button>
        <nav className="topnav" aria-label="Primary">
          <NavLink to="/" end className={({ isActive }) => `topnav-link${isActive ? ' active' : ''}`}>
            {staff ? 'Portfolio' : 'My applications'}
          </NavLink>
          <NavLink to="/cases/new" className={({ isActive }) => `topnav-link${isActive ? ' active' : ''}`}>
            {staff ? 'New case' : 'New application'}
          </NavLink>
        </nav>
        <div className="topbar-right">
          <MarketPicker />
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

/** Workspace (demo) mode: switch between the lender workbench and the owner portal, or go back to the landing page.
 * Identity Platform mode: the role comes from the token's custom claims, so this shows who is signed in and offers
 * sign-out (which returns to the landing page). */
function PortalSwitch() {
  const s = useSession()
  const navigate = useNavigate()
  const staff = isStaff(s)
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  const label = s.role === 'owner' ? 'Business owner' : s.role === 'lender_admin' ? 'Lender admin' : 'Underwriter'
  const initials = s.role === 'owner' ? 'OW' : s.role === 'lender_admin' ? 'LA' : 'UW'
  const lender = s.lender ? authConfig()?.lenders[s.lender] ?? s.lender : null
  const workspace = s.mode === 'workspace'

  useEffect(() => {
    if (!open) return
    const onDoc = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false)
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', onDoc)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDoc)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  const onSwitch = () => {
    setOpen(false)
    navigate('/', { replace: true })
    switchRole()
  }

  return (
    <>
      {workspace ? (
        <div className="portal-switch segmented segmented-sm" role="group" aria-label="Portal">
          <button className={`segment${staff ? ' active' : ''}`} onClick={() => setDemoRole('underwriter')} title="Lender workbench">
            Lender
          </button>
          <button className={`segment${!staff ? ' active' : ''}`} onClick={() => setDemoRole('owner')} title="Owner portal">
            Owner
          </button>
        </div>
      ) : null}
      <div className="menu-anchor" ref={ref}>
        <button
          type="button"
          className={`avatar avatar-btn${open ? ' active' : ''}`}
          aria-haspopup="menu"
          aria-expanded={open}
          aria-label={`${label}${lender ? ` · ${lender}` : ''}: account menu`}
          onClick={() => setOpen((v) => !v)}
        >
          <span className="avatar-initials">{initials}</span>
        </button>
        {open ? (
          <div className="menu menu-right" role="menu">
            <div className="menu-who">
              <strong>{label}</strong>
              <span className="muted small">{lender ? lender : workspace ? 'Demo workspace in this browser' : 'Identity Platform'}</span>
            </div>
            <div className="menu-sep" />
            {workspace ? (
              <button
                role="menuitem"
                className="menu-item menu-only-narrow"
                onClick={() => {
                  setOpen(false)
                  setDemoRole(staff ? 'owner' : 'underwriter')
                }}
              >
                <Icon name={staff ? 'user' : 'shield-check'} /> {staff ? 'Open the owner portal' : 'Open the lender workbench'}
              </button>
            ) : null}
            <button role="menuitem" className="menu-item" onClick={onSwitch}>
              <Icon name="refresh" /> {workspace ? 'Switch role' : 'Sign out and switch role'}
            </button>
          </div>
        ) : null}
      </div>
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


/** Country the user is looking at: filters the case lists and is the default country for a new application. */
function MarketPicker() {
  const m = useMarket()
  return (
    <label className="market-picker tip tip-left" data-tip="Country rules and cases to show">
      <select value={m} onChange={(e) => setMarket(e.target.value as MarketCode)} aria-label="Country">
        {MARKETS.map((x) => (
          <option key={x.code} value={x.code}>
            {x.flag} {x.name}
          </option>
        ))}
      </select>
      <Icon name="chevron-down" size={14} />
    </label>
  )
}
