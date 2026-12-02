import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { demoLogin, errorMessage } from '../api'
import { Spinner } from '../components/Badges'
import { Icon, LensMark } from '../components/Icons'
import { useTheme } from '../components/theme'
import { MARKETS } from '../market'
import { authConfig, setDemoRole, setTokens, type Role } from '../session'

type Side = 'owner' | 'lender'

/** Sign-in page.
 *
 * Identity Platform mode: email and password accounts (owners can create their own; lender staff get their role and
 * tenant from an administrator), plus one-click demo identities minted server-side for judges.
 * Workspace mode (public demo, local dev): no accounts; the demo buttons pick the portal for this browser. */
export default function SignIn() {
  const cfg = authConfig()
  const workspace = !cfg || cfg.mode === 'workspace'
  const accounts = !workspace && !!cfg?.api_key && !!cfg?.email_login
  const navigate = useNavigate()
  const [theme, toggleTheme] = useTheme()
  const [side, setSide] = useState<Side>('owner')
  const [signUp, setSignUp] = useState(false)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const lenders = Object.entries(cfg?.lenders ?? {})
  const demoOn = workspace || !!cfg?.demo_login

  const demo = async (role: Role, lender: string | null) => {
    setError(null)
    if (workspace) {
      navigate('/', { replace: true })
      setDemoRole(role)
      return
    }
    setBusy(`demo:${role}:${lender ?? ''}`)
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

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!accounts || !cfg?.api_key) return
    setError(null)
    setBusy('form')
    try {
      const t = await passwordSignIn(cfg.api_key, email.trim(), password, signUp && side === 'owner')
      const claims = jwtClaims(t.idToken)
      const role = (claims.role as Role | undefined) ?? 'owner'
      if (side === 'lender' && role === 'owner') {
        throw new Error('This is a business-owner account. Lender access is issued by your institution’s administrator.')
      }
      navigate('/', { replace: true })
      setTokens({ id_token: t.idToken, refresh_token: t.refreshToken, expires_in: Number(t.expiresIn), role, lender: (claims.lender as string) ?? null })
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="auth">
      <aside className="auth-side">
        <div className="auth-brand">
          <LensMark size={26} />
          <span>LedgerLens</span>
        </div>
        <div className="auth-pitch">
          <h1>Underwrite small businesses from the papers they already keep.</h1>
          <p>
            Statements, seller dashboards, receipts and ledgers are read page by page. The grade and the limit are computed under each market’s policy, and every
            figure opens the line it came from.
          </p>
        </div>

        <figure className="auth-evidence" aria-label="Example: a finding and the statement lines behind it">
          <div className="ev-doc">
            <div className="ev-doc-head">
              <span>bank_statement_2026-05.pdf</span>
              <span>p.3</span>
            </div>
            <div className="ev-row">
              <span>14 May</span>
              <span>SHOPEE PAYOUT 0514</span>
              <span>+12,480,000</span>
            </div>
            <div className="ev-row ev-row-hit">
              <span>15 May</span>
              <span>TRF NGUYEN VAN LONG</span>
              <span>+50,000,000</span>
            </div>
            <div className="ev-row ev-row-hit">
              <span>18 May</span>
              <span>TRF NGUYEN VAN LONG</span>
              <span>−50,000,000</span>
            </div>
          </div>
          <figcaption className="ev-note">
            <strong>Q14 · Circular flow.</strong> 50,000,000 VND came in and went back to the same person. It is left out of sales until the invoices are shown.
          </figcaption>
        </figure>

        <dl className="auth-facts">
          <div>
            <dt>Markets</dt>
            <dd>
              {MARKETS.map((m) => (
                <span key={m.code} title={m.name}>
                  {m.flag} {m.code}
                </span>
              ))}
            </dd>
          </div>
          <div>
            <dt>Country requirements</dt>
            <dd>43, versioned per market</dd>
          </div>
          <div>
            <dt>Underwriting questions</dt>
            <dd>16 on every file: 12 credit, 4 moral hazard</dd>
          </div>
          <div>
            <dt>Roles</dt>
            <dd>Owner, underwriter, lender admin</dd>
          </div>
        </dl>
        <p className="auth-foot">Demo files are synthetic. LedgerLens prepares the file; a person at the lender decides.</p>
      </aside>

      <main className="auth-main">
        <button
          type="button"
          className="icon-btn auth-theme"
          onClick={toggleTheme}
          aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
          title={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
        >
          <Icon name={theme === 'dark' ? 'sun' : 'moon'} />
        </button>

        <div className="auth-card">
          <h2>{signUp && side === 'owner' ? 'Create your account' : 'Sign in'}</h2>
          <div className="auth-switch" role="tablist" aria-label="Account type">
            <button
              type="button"
              role="tab"
              aria-selected={side === 'owner'}
              className={side === 'owner' ? 'on' : ''}
              onClick={() => {
                setSide('owner')
                setError(null)
              }}
            >
              Business owner
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={side === 'lender'}
              className={side === 'lender' ? 'on' : ''}
              onClick={() => {
                setSide('lender')
                setSignUp(false)
                setError(null)
              }}
            >
              Lender staff
            </button>
          </div>
          <p className="auth-hint">
            {side === 'owner'
              ? 'Upload your documents, see what you can borrow and what is still missing.'
              : 'Review memos, rule on objections and decide. Access is issued by your institution.'}
          </p>

          <form className="auth-form" onSubmit={(e) => void submit(e)}>
            <label>
              <span>Email</span>
              <input type="email" autoComplete="email" required disabled={!accounts} value={email} onChange={(e) => setEmail(e.target.value)} />
            </label>
            <label>
              <span>Password</span>
              <input
                type="password"
                autoComplete={signUp ? 'new-password' : 'current-password'}
                required
                minLength={signUp ? 8 : undefined}
                disabled={!accounts}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </label>
            <button type="submit" className="btn btn-primary auth-submit" disabled={!accounts || !!busy}>
              {busy === 'form' ? <Spinner small /> : null}
              {signUp && side === 'owner' ? 'Create account' : 'Sign in'}
            </button>
            {!accounts ? <p className="auth-off">Email accounts are not open in this demo. Use the demo account below.</p> : null}
            {accounts && side === 'owner' ? (
              <button type="button" className="auth-link" onClick={() => setSignUp((v) => !v)}>
                {signUp ? 'I already have an account' : 'New here? Create an owner account'}
              </button>
            ) : null}
          </form>

          {demoOn ? (
            <>
              <div className="auth-or">
                <span>or try it without an account</span>
              </div>
              {side === 'owner' ? (
                <button type="button" className="btn btn-secondary auth-demo" disabled={!!busy} onClick={() => void demo('owner', null)}>
                  {busy?.startsWith('demo:owner') ? <Spinner small /> : <Icon name="user" />}
                  Open the demo owner account
                </button>
              ) : workspace ? (
                <button type="button" className="btn btn-secondary auth-demo" disabled={!!busy} onClick={() => void demo('underwriter', null)}>
                  <Icon name="shield-check" />
                  Open the demo lender workbench
                </button>
              ) : (
                lenders.map(([id, name]) => (
                  <button key={id} type="button" className="btn btn-secondary auth-demo" disabled={!!busy} onClick={() => void demo('underwriter', id)}>
                    {busy === `demo:underwriter:${id}` ? <Spinner small /> : <Icon name="shield-check" />}
                    Demo underwriter at {name}
                  </button>
                ))
              )}
            </>
          ) : null}

          {error ? (
            <div className="callout callout-bad small auth-error" role="alert">
              <Icon name="alert-circle" size={14} />
              <span>{error}</span>
            </div>
          ) : null}
        </div>
      </main>
    </div>
  )
}

/** Email/password sign-in or owner sign-up through the Identity Platform REST API (the web API key is public by design). */
async function passwordSignIn(apiKey: string, email: string, password: string, create: boolean) {
  const op = create ? 'signUp' : 'signInWithPassword'
  const res = await fetch(`https://identitytoolkit.googleapis.com/v1/accounts:${op}?key=${encodeURIComponent(apiKey)}`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ email, password, returnSecureToken: true }),
  })
  const d = (await res.json().catch(() => ({}))) as { idToken?: string; refreshToken?: string; expiresIn?: string; error?: { message?: string } }
  if (!res.ok || !d.idToken || !d.refreshToken) throw new Error(authMessage(d.error?.message))
  return { idToken: d.idToken, refreshToken: d.refreshToken, expiresIn: d.expiresIn ?? '3600' }
}

function authMessage(code?: string): string {
  const c = (code ?? '').split(' ')[0]
  if (c === 'EMAIL_EXISTS') return 'An account with this email already exists. Sign in instead.'
  if (c === 'INVALID_LOGIN_CREDENTIALS' || c === 'INVALID_PASSWORD' || c === 'EMAIL_NOT_FOUND') return 'Email or password is not correct.'
  if (c.startsWith('WEAK_PASSWORD')) return 'Use a password of at least 8 characters.'
  if (c === 'OPERATION_NOT_ALLOWED' || c === 'PASSWORD_LOGIN_DISABLED') return 'Email sign-in is not enabled for this deployment yet. Use the demo account.'
  if (c === 'TOO_MANY_ATTEMPTS_TRY_LATER') return 'Too many attempts. Try again in a few minutes.'
  return 'Sign-in failed. Try again.'
}

function jwtClaims(token: string): Record<string, unknown> {
  try {
    const b = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')
    return JSON.parse(atob(b.padEnd(b.length + ((4 - (b.length % 4)) % 4), '='))) as Record<string, unknown>
  } catch {
    return {}
  }
}
