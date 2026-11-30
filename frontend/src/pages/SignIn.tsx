import { useState } from 'react'
import { demoLogin, errorMessage } from '../api'
import { Spinner } from '../components/Badges'
import { Icon, LensMark } from '../components/Icons'
import { authConfig, setTokens, type Role } from '../session'

/** Identity Platform sign-in. Demo identities are minted server-side as custom tokens with {role, lender} claims, so
 * a reviewer can try the owner portal and two separate lender tenants without creating accounts. */
export default function SignIn() {
  const cfg = authConfig()
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const lenders = Object.entries(cfg?.lenders ?? {})

  const go = async (role: Role, lender: string) => {
    setBusy(`${role}:${lender}`)
    setError(null)
    try {
      setTokens(await demoLogin(role, lender))
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="page narrow signin">
      <div className="panel signin-panel">
        <div className="signin-brand">
          <LensMark />
          <h1 className="page-title">LedgerLens</h1>
        </div>
        <p className="page-sub">
          One evidence pipeline, two portals. Your role and lender come from Identity Platform custom claims and are checked on every
          request; each lender is a separate tenant and never sees another lender's cases.
        </p>
        {cfg?.demo_login ? (
          <div className="signin-options">
            <button className="btn btn-primary signin-btn" disabled={!!busy} onClick={() => void go('owner', lenders[0]?.[0] ?? 'bank-a')}>
              {busy?.startsWith('owner') ? <Spinner small /> : <Icon name="user" />} Business owner
              <span className="muted small">prepare documents, see what the lender will check</span>
            </button>
            {lenders.map(([id, name]) => (
              <button key={id} className="btn signin-btn" disabled={!!busy} onClick={() => void go('underwriter', id)}>
                {busy === `underwriter:${id}` ? <Spinner small /> : <Icon name="shield-check" />} Underwriter · {name}
                <span className="muted small">review, rule on objections, sign</span>
              </button>
            ))}
          </div>
        ) : (
          <p className="muted">Sign-in is managed by your organisation. Contact your administrator for access.</p>
        )}
        {error ? <p className="bad-text small">{error}</p> : null}
        <p className="muted small">Demo identities are per browser. Demo cases use synthetic documents only.</p>
      </div>
    </div>
  )
}
