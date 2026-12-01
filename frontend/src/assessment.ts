// Display helpers for the indicative credit assessment (grade A-D and loan size).

import { formatCompact, formatNumber } from './format'
import type { AssessmentStatus, StageName, CreditFactor, CreditGrade, GapSeverity, LoanBinding, LoanEstimate } from './types'

/** Stages the owner portal runs: the memo and the Challenger belong to the lender. */
export const OWNER_STAGES: StageName[] = ['intake', 'extract', 'cashflow']

/** Semantic tone per grade: A green, B teal, C amber, D red. */
export const GRADE_TONE: Record<CreditGrade, string> = { A: 'a', B: 'b', C: 'c', D: 'd' }

export const GRADE_MEANING: Record<CreditGrade, string> = {
  A: 'Strong cash flow and a complete file',
  B: 'Sound cash flow with minor gaps',
  C: 'Workable, but gaps or weak spots hold it back',
  D: 'Not enough evidence of repayment capacity yet',
}

export const SEVERITY_LABEL: Record<GapSeverity, string> = {
  blocking: 'Blocking',
  required: 'Required',
  advisory: 'Recommended',
}

export const BINDING_LABEL: Record<LoanBinding, string> = {
  cash_coverage: 'cash coverage',
  revenue_share: 'revenue share',
  product_cap: 'product cap',
  grade: 'grade',
  none: 'none',
}

/** Factor value in its unit. "percent" values are 0-1 ratios, except the revenue trend (already %/month). */
export function formatFactorValue(f: CreditFactor, currency: string): string {
  if (f.value === null || f.value === undefined) return '—'
  const v = f.value
  switch (f.unit) {
    case 'percent':
      if (f.key === 'trend') return `${v > 0 ? '+' : ''}${v.toFixed(1)}%/mo`
      return `${(v * 100).toFixed(0)}%`
    case 'ratio':
      return v.toFixed(2)
    case 'months':
      return `${formatNumber(v, v % 1 === 0 ? 0 : 1)} mo`
    case 'count':
      return formatNumber(v, 0)
    case 'currency':
      return formatCompact(v, currency)
    case 'score':
      return v.toFixed(1)
    default:
      return formatNumber(v, 2)
  }
}

/** 0.11 → "11%", 0.095 → "9.5%". */
export function formatRate(rate: number): string {
  return `${Number((rate * 100).toFixed(2))}%`
}

/** Points with one decimal only when needed: 12 → "12", 7.5 → "7.5". */
export function formatPoints(p: number): string {
  return Number.isInteger(p) ? String(p) : p.toFixed(1)
}

/** The smallest of the three sizing constraints, before the grade factor. A product cap of 0 means "no cap". */
export function baseLimit(loan: LoanEstimate): number {
  const caps = [loan.by_cash_coverage, loan.by_revenue_share]
  if (loan.product_cap > 0) caps.push(loan.product_cap)
  return Math.max(0, Math.min(...caps))
}

/** Index 0-3 of the owner's four-step progress (Upload → Reading → Requirements → Ready). */
export function ownerStep(status: AssessmentStatus): number {
  switch (status) {
    case 'needs_documents':
      return 0
    case 'processing':
      return 1
    case 'missing_items':
      return 2
    default:
      return 3
  }
}
