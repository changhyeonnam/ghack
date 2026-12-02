// Typed fetch helpers for every endpoint in docs/API.md.
// All paths are relative (/api/...) so the same build works behind the Vite proxy,
// FastAPI static serving, and Firebase Hosting rewrites.

import type {
  AgentTrace,
  AuditEntry,
  Benchmark,
  Case,
  CaseCreate,
  CashflowSummary,
  CreditAssessment,
  Outlook,
  ChallengeResult,
  CustomerLetter,
  DecisionRequest,
  DocumentExtraction,
  FeedbackPriorities,
  Health,
  IntakeResult,
  LetterRequest,
  Memo,
  ResolutionRequest,
  StageName,
  MarketSummary,
  MarketContext,
  PrivacyReport,
  ReadingAlertsResponse,
  ReadingResolutionRequest,
  ReadinessReport,
  RulePack,
  SecurityReport,
  RedTeamReport,
} from './types'
import { idToken, session, signOut, type AuthConfig, type Role } from './session'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

/** Fired when the API reports that live AI analysis is paused (budget cap or provider billing limit). */
export const AI_LIMIT_EVENT = 'ledgerlens:ai-limit'

/** True when the case was created in another browser and shared with everyone (read-only here). The API never
 * returns workspace ids, only "you" or "shared". */
export function isSharedFromOthers(c: { workspace?: string | null }): boolean {
  return c.workspace === 'shared'
}

// Each browser gets its own copy of the demo cases, so one reviewer signing a case does not lock it for the next.
const WORKSPACE_KEY = 'ledgerlens.workspace'
let memoryWorkspace = ''

function newWorkspaceId(): string {
  const bytes = new Uint8Array(12)
  crypto.getRandomValues(bytes)
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('')
}

/** A shared demo link (`?demo=<id>`) puts every browser that opens it in the same demo workspace, so a presenter's
 * pre-analysed cases appear on any device, private windows included. Returns true when the workspace changed. */
export function adoptSharedWorkspace(): boolean {
  const url = new URL(window.location.href)
  const id = url.searchParams.get('demo')
  if (id === null) return false
  url.searchParams.delete('demo')
  window.history.replaceState(null, '', url.pathname + url.search + url.hash)
  if (!/^[A-Za-z0-9_-]{8,64}$/.test(id) || id === workspaceId()) return false
  memoryWorkspace = id
  try {
    localStorage.setItem(WORKSPACE_KEY, id)
  } catch {
    // storage blocked: the in-memory id holds for this page load
  }
  return true
}

export function workspaceId(): string {
  if (memoryWorkspace) return memoryWorkspace
  try {
    let id = localStorage.getItem(WORKSPACE_KEY)
    if (!id) {
      id = newWorkspaceId()
      localStorage.setItem(WORKSPACE_KEY, id)
    }
    return id
  } catch {
    // Storage blocked (private mode, sandbox): keep one id for this page load.
    memoryWorkspace ||= newWorkspaceId()
    return memoryWorkspace
  }
}

// Empty when the API is served from the same origin (Cloud Run, Vite proxy). The Firebase Hosting build sets it to
// the Cloud Run URL: Hosting rewrites time out after 60 s, and a live extraction stage can take longer.
const API_BASE = ((import.meta.env.VITE_API_BASE as string | undefined) ?? '').replace(/\/$/, '')

// Short-lived signed tokens that let <img> tags load page renders (they cannot send headers).
const mediaTokens = new Map<string, string>()

function captureTokens(body: unknown) {
  const visit = (o: unknown) => {
    if (o && typeof o === 'object' && 'id' in o && 'media_token' in o) {
      const c = o as { id: string; media_token?: string | null }
      if (c.media_token) mediaTokens.set(c.id, c.media_token)
    }
  }
  if (Array.isArray(body)) body.forEach(visit)
  else visit(body)
}

export function mediaToken(caseId: string): string {
  return mediaTokens.get(caseId) ?? ''
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers)
  headers.set('X-LedgerLens-Workspace', workspaceId())
  const s = session()
  if (s.mode === 'identity_platform') {
    const tok = await idToken()
    if (tok) headers.set('Authorization', `Bearer ${tok}`)
  } else {
    headers.set('X-LedgerLens-Role', s.role)
  }
  const res = await fetch(API_BASE + path, { ...init, headers })
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`
    try {
      const body = (await res.json()) as { detail?: unknown }
      if (body && body.detail !== undefined) {
        detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
      }
    } catch {
      // Non-JSON error body; keep the status text.
    }
    if (res.status === 402) window.dispatchEvent(new CustomEvent(AI_LIMIT_EVENT))
    if (res.status === 401 && s.mode === 'identity_platform') signOut()
    throw new ApiError(res.status, detail)
  }
  if (res.status === 204) return undefined as T
  const body = (await res.json()) as T
  captureTokens(body)
  return body
}

function json<T>(path: string, method: string, body?: unknown): Promise<T> {
  return request<T>(path, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
}

// ---- Health ----
export const getHealth = () => request<Health>('/api/health')

// ---- Cases ----
export const listCases = () => request<Case[]>('/api/cases')
export const createCase = (body: CaseCreate) => json<Case>('/api/cases', 'POST', body)
export const getCase = (caseId: string) => request<Case>(`/api/cases/${encodeURIComponent(caseId)}`)
export const deleteCase = (caseId: string) =>
  json<{ deleted: boolean }>(`/api/cases/${encodeURIComponent(caseId)}`, 'DELETE')

// ---- Documents ----
export function uploadDocuments(caseId: string, files: File[], kinds?: Array<string | null>): Promise<Case> {
  const form = new FormData()
  for (const f of files) form.append('files', f, f.name)
  if (kinds && kinds.some(Boolean)) form.append('kinds', JSON.stringify(kinds))
  return request<Case>(`/api/cases/${encodeURIComponent(caseId)}/documents`, { method: 'POST', body: form })
}
export const deleteDocument = (caseId: string, docId: string) =>
  json<Case>(`/api/cases/${encodeURIComponent(caseId)}/documents/${encodeURIComponent(docId)}`, 'DELETE')
export const documentFileUrl = (caseId: string, docId: string) =>
  `${API_BASE}/api/cases/${encodeURIComponent(caseId)}/documents/${encodeURIComponent(docId)}/file?t=${encodeURIComponent(mediaToken(caseId))}`
/** Page renders are redacted (personal data blacked out) unless the original is explicitly requested. */
export const documentPageUrl = (caseId: string, docId: string, page: number, scale: 1 | 2 = 1, view: 'redacted' | 'original' = 'redacted') =>
  `${API_BASE}/api/cases/${encodeURIComponent(caseId)}/documents/${encodeURIComponent(docId)}/pages/${page}?scale=${scale}` +
  `${view === 'original' ? '&view=original' : ''}&t=${encodeURIComponent(mediaToken(caseId))}`

// ---- Pipeline ----
export const runStage = (caseId: string, stage: StageName | 'all') =>
  json<Case>(`/api/cases/${encodeURIComponent(caseId)}/run?stage=${stage}`, 'POST')

// ---- Artifacts (404 "not ready" until the stage has run) ----
export const getIntake = (caseId: string) => request<IntakeResult>(`/api/cases/${encodeURIComponent(caseId)}/intake`)
export const getExtractions = (caseId: string) =>
  request<DocumentExtraction[]>(`/api/cases/${encodeURIComponent(caseId)}/extractions`)
export const getCashflow = (caseId: string) =>
  request<CashflowSummary>(`/api/cases/${encodeURIComponent(caseId)}/cashflow`)
export const getMemo = (caseId: string) => request<Memo>(`/api/cases/${encodeURIComponent(caseId)}/memo`)
export const getChallenge = (caseId: string) =>
  request<ChallengeResult>(`/api/cases/${encodeURIComponent(caseId)}/challenge`)
export const getLetter = (caseId: string) => request<CustomerLetter>(`/api/cases/${encodeURIComponent(caseId)}/letter`)
export const getAudit = (caseId: string) => request<AuditEntry[]>(`/api/cases/${encodeURIComponent(caseId)}/audit`)
export const getTraces = (caseId: string) => request<AgentTrace[]>(`/api/cases/${encodeURIComponent(caseId)}/traces`)

// ---- Underwriter actions ----
export const resolveObjection = (caseId: string, objectionId: string, body: ResolutionRequest) =>
  json<Case>(
    `/api/cases/${encodeURIComponent(caseId)}/objections/${encodeURIComponent(objectionId)}/resolution`,
    'POST',
    body,
  )
export const signDecision = (caseId: string, body: DecisionRequest) =>
  json<Case>(`/api/cases/${encodeURIComponent(caseId)}/decision`, 'POST', body)
export const generateLetter = (caseId: string, body: LetterRequest) =>
  json<CustomerLetter>(`/api/cases/${encodeURIComponent(caseId)}/letter`, 'POST', body)

// ---- Compliance, privacy, second reader ----
export const getReadiness = (caseId: string) => request<ReadinessReport>(`/api/cases/${encodeURIComponent(caseId)}/readiness`)
export const getPrivacy = (caseId: string) => request<PrivacyReport>(`/api/cases/${encodeURIComponent(caseId)}/privacy`)
export const getSecurity = (caseId: string) => request<SecurityReport>(`/api/cases/${encodeURIComponent(caseId)}/security`)
export const getReadingAlerts = (caseId: string) =>
  request<ReadingAlertsResponse>(`/api/cases/${encodeURIComponent(caseId)}/reading-alerts`)
export const resolveReading = (caseId: string, alertId: string, body: ReadingResolutionRequest) =>
  json<Case>(`/api/cases/${encodeURIComponent(caseId)}/reading-alerts/${encodeURIComponent(alertId)}`, 'POST', body)
export const attestRequirement = (caseId: string, body: { requirement_id: string; satisfied: boolean; value?: number | null; note?: string }) =>
  json<Case>(`/api/cases/${encodeURIComponent(caseId)}/attestations`, 'POST', body)
export const giveConsent = (caseId: string, purposes: string[], language?: string) =>
  json<Case>(`/api/cases/${encodeURIComponent(caseId)}/consents`, 'POST', { purposes, language })
/** Indicative credit grade and loan size. Owners get the owner view (no Challenger data), staff the lender view. */
export const getAssessment = (caseId: string) =>
  request<CreditAssessment>(`/api/cases/${encodeURIComponent(caseId)}/assessment`)
/** Money in/out mix, a six-month revenue projection and what similar businesses borrowed. */
export const getOutlook = (caseId: string) => request<Outlook>(`/api/cases/${encodeURIComponent(caseId)}/outlook`)
export const getRedTeam = (caseId: string) => request<RedTeamReport>(`/api/cases/${encodeURIComponent(caseId)}/redteam`)
export const getMarketContext = (caseId: string) => request<MarketContext>(`/api/cases/${encodeURIComponent(caseId)}/market-context`)
export const getMarkets = () => request<MarketSummary[]>('/api/markets')
export const getRulePack = (market: string, lender?: string | null) =>
  request<RulePack>(`/api/markets/${encodeURIComponent(market)}/rulepack${lender ? `?lender=${encodeURIComponent(lender)}` : ''}`)

// ---- Identity ----
export async function getAuthConfig(): Promise<AuthConfig> {
  const res = await fetch(API_BASE + '/api/auth/config')
  if (!res.ok) throw new ApiError(res.status, 'auth config unavailable')
  return (await res.json()) as AuthConfig
}
export async function demoLogin(role: Role, lender: string) {
  const res = await fetch(API_BASE + '/api/auth/demo-login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ role, lender, seed: workspaceId() }),
  })
  if (!res.ok) throw new ApiError(res.status, (await res.text()).slice(0, 300))
  return (await res.json()) as { id_token: string; refresh_token: string; expires_in: number; role: Role; lender: string | null }
}

// ---- Feedback loop & misc ----
export const getFeedbackPriorities = () => request<FeedbackPriorities>('/api/feedback/priorities')
export const getBenchmark = () => request<Benchmark>('/api/benchmark/latest')
export const seedDemo = (force = false) => json<{ cases: string[] }>(`/api/demo/seed${force ? '?force=true' : ''}`, 'POST')

/** Resolve an optional artifact: returns null on 404 ("not ready"), rethrows anything else. */
export async function optional<T>(p: Promise<T>): Promise<T | null> {
  try {
    return await p
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) return null
    throw e
  }
}

export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) return e.message
  if (e instanceof Error) return e.message
  return String(e)
}
