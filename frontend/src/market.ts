// The market (country) the user is looking at. Chosen in the top bar; filters the case lists and is the default
// country for a new application. Stored per browser; storage failures fall back to memory.
import { useEffect, useState } from 'react'

export type MarketCode = 'SG' | 'VN' | 'ID' | 'PH' | 'KR'

export const MARKETS: { code: MarketCode; name: string; flag: string }[] = [
  { code: 'SG', name: 'Singapore', flag: '🇸🇬' },
  { code: 'VN', name: 'Vietnam', flag: '🇻🇳' },
  { code: 'ID', name: 'Indonesia', flag: '🇮🇩' },
  { code: 'PH', name: 'Philippines', flag: '🇵🇭' },
  { code: 'KR', name: 'Korea', flag: '🇰🇷' },
]

const KEY = 'ledgerlens.market'
const EVENT = 'ledgerlens:market'
let memory: MarketCode = 'VN' // default: the market of the main demo case

function read(): MarketCode {
  try {
    const v = localStorage.getItem(KEY) as MarketCode | null
    if (v && MARKETS.some((m) => m.code === v)) return v
  } catch {
    // storage blocked: fall back to memory
  }
  return memory
}

export function setMarket(code: MarketCode) {
  memory = code
  try {
    localStorage.setItem(KEY, code)
  } catch {
    // storage blocked: memory is enough for this page load
  }
  window.dispatchEvent(new CustomEvent(EVENT))
}

export function useMarket(): MarketCode {
  const [m, setM] = useState<MarketCode>(read)
  useEffect(() => {
    const on = () => setM(read())
    window.addEventListener(EVENT, on)
    return () => window.removeEventListener(EVENT, on)
  }, [])
  return m
}

const ALIASES: Record<string, MarketCode> = { SINGAPORE: 'SG', VIETNAM: 'VN', 'VIET NAM': 'VN', INDONESIA: 'ID', PHILIPPINES: 'PH', KOREA: 'KR', 'SOUTH KOREA': 'KR' }

export function caseMarket(c: { market?: string | null; country: string }): string {
  const raw = (c.market || c.country || '').trim().toUpperCase()
  return ALIASES[raw] ?? raw
}

export function inMarket(c: { market?: string | null; country: string }, m: MarketCode): boolean {
  return caseMarket(c) === m
}
