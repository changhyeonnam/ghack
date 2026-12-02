// Who is using the app and in which portal.
//
// Public demo (auth mode "workspace"): no login; on the first visit a landing page asks for a role, then the visitor switches between the lender workbench and the owner
// portal, and the role travels as a header. Production (auth mode "identity_platform"): an Identity Platform ID token
// whose custom claims carry the role and the lender tenant; the API checks both on every request. Tokens live in
// sessionStorage (cleared when the tab closes) and are refreshed through the Secure Token API.

import { useSyncExternalStore } from 'react'

export type Role = 'owner' | 'underwriter' | 'lender_admin'
export type AuthMode = 'workspace' | 'identity_platform'

export interface AuthConfig {
  mode: AuthMode
  project: string | null
  api_key: string | null
  demo_login: boolean
  email_login?: boolean
  lenders: Record<string, string>
  roles: Role[]
}

export interface Session {
  mode: AuthMode
  role: Role
  lender: string | null
  idToken?: string
  refreshToken?: string
  expiresAt?: number
}

export const SESSION_EVENT = 'ledgerlens:session'
const ROLE_KEY = 'ledgerlens.role'
const TOKEN_KEY = 'ledgerlens.session'

let config: AuthConfig | null = null
// Workspace mode: the role the visitor picked on the landing page. null until they pick one (first visit), which
// is what shows the landing page. Kept in memory as well, for browsers that block storage.
let memoryRole: Role | null = null
let current: Session = { mode: 'workspace', role: readRole() ?? 'underwriter', lender: null }

/** The role chosen on the landing page in workspace mode, or null when none has been chosen yet. */
export function readRole(): Role | null {
  try {
    const r = localStorage.getItem(ROLE_KEY)
    if (r === 'owner' || r === 'underwriter' || r === 'lender_admin') return r
    return r === null ? memoryRole : 'underwriter'
  } catch {
    return memoryRole
  }
}

/** Workspace mode: true once the visitor has picked a role on the landing page. */
export function roleChosen(): boolean {
  return readRole() !== null
}

function emit() {
  window.dispatchEvent(new CustomEvent(SESSION_EVENT))
}

export function session(): Session {
  return current
}

export function authConfig(): AuthConfig | null {
  return config
}

export function isStaff(s: Session = current): boolean {
  return s.role === 'underwriter' || s.role === 'lender_admin'
}

export function setAuthConfig(c: AuthConfig) {
  config = c
  if (c.mode === 'identity_platform') {
    let stored: Session | null = null
    try {
      stored = JSON.parse(sessionStorage.getItem(TOKEN_KEY) ?? 'null') as Session | null
    } catch {
      stored = null
    }
    current = stored && stored.idToken ? { ...stored, mode: 'identity_platform' } : { mode: 'identity_platform', role: 'owner', lender: null }
  } else {
    current = { mode: 'workspace', role: readRole() ?? 'underwriter', lender: null }
  }
  emit()
}

/** Workspace (demo) mode only: switch portal. */
export function setDemoRole(role: Role) {
  if (current.mode !== 'workspace') return
  current = { ...current, role }
  memoryRole = role
  try {
    localStorage.setItem(ROLE_KEY, role)
  } catch {
    // storage blocked: keep for this page load
  }
  emit()
}

/** Back to the landing page: forget the chosen role (workspace mode) or sign out (Identity Platform). */
export function switchRole() {
  if (current.mode !== 'workspace') {
    signOut()
    return
  }
  memoryRole = null
  try {
    localStorage.removeItem(ROLE_KEY)
  } catch {
    // storage blocked: the in-memory flag is enough for this page load
  }
  current = { ...current }
  emit()
}

/** Workspace mode: signed in once a role has been chosen on the landing page. Identity Platform: holds a token. */
export function signedIn(): boolean {
  return current.mode === 'workspace' ? roleChosen() : !!current.idToken
}

export function setTokens(t: { id_token: string; refresh_token: string; expires_in: number; role: Role; lender: string | null }) {
  current = {
    mode: 'identity_platform',
    role: t.role,
    lender: t.lender,
    idToken: t.id_token,
    refreshToken: t.refresh_token,
    expiresAt: Date.now() + (t.expires_in - 60) * 1000,
  }
  try {
    sessionStorage.setItem(TOKEN_KEY, JSON.stringify(current))
  } catch {
    // keep in memory
  }
  emit()
}

export function signOut() {
  try {
    sessionStorage.removeItem(TOKEN_KEY)
  } catch {
    // ignore
  }
  current = { mode: current.mode, role: current.mode === 'workspace' ? (readRole() ?? 'underwriter') : 'owner', lender: null }
  emit()
}

/** A valid ID token, refreshed through the Secure Token API when it is about to expire. */
export async function idToken(): Promise<string | null> {
  if (current.mode !== 'identity_platform' || !current.idToken) return null
  if (current.expiresAt && Date.now() < current.expiresAt) return current.idToken
  if (!current.refreshToken || !config?.api_key) return current.idToken
  const res = await fetch(`https://securetoken.googleapis.com/v1/token?key=${encodeURIComponent(config.api_key)}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({ grant_type: 'refresh_token', refresh_token: current.refreshToken }).toString(),
  })
  if (!res.ok) {
    signOut()
    return null
  }
  const d = (await res.json()) as { id_token: string; refresh_token: string; expires_in: string }
  setTokens({ id_token: d.id_token, refresh_token: d.refresh_token, expires_in: Number(d.expires_in), role: current.role, lender: current.lender })
  return current.idToken ?? null
}

/** React binding: re-render when the role or the sign-in state changes. */

function subscribe(cb: () => void) {
  window.addEventListener(SESSION_EVENT, cb)
  return () => window.removeEventListener(SESSION_EVENT, cb)
}

export function useSession(): Session {
  return useSyncExternalStore(subscribe, () => current)
}
