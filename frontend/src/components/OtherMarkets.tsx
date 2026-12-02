import type { Case } from '../types'
import { MARKETS, caseMarket, setMarket, type MarketCode } from '../market'

/** "2 more in other countries: 🇮🇩 1 · 🇵🇭 1" — click a flag to switch. Hidden when nothing is filtered out. */
export function OtherMarkets({ cases, market }: { cases: Case[]; market: MarketCode }) {
  const counts = new Map<string, number>()
  for (const c of cases) {
    const m = caseMarket(c)
    if (m !== market) counts.set(m, (counts.get(m) ?? 0) + 1)
  }
  const total = [...counts.values()].reduce((a, b) => a + b, 0)
  if (total === 0) return null
  const here = MARKETS.find((x) => x.code === market)
  return (
    <div className="other-markets" role="status">
      <span>
        {total} more {total === 1 ? 'application' : 'applications'} outside {here?.flag} {here?.name}:
      </span>
      {MARKETS.filter((x) => counts.has(x.code)).map((x) => (
        <button key={x.code} type="button" className="other-market-btn" onClick={() => setMarket(x.code)}>
          <span aria-hidden="true">{x.flag}</span> {x.name} <span className="mono">{counts.get(x.code)}</span>
        </button>
      ))}
    </div>
  )
}
