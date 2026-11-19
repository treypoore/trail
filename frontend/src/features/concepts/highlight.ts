export interface QuoteSplit {
  before: string
  match: string
  after: string
}

/**
 * Finds `quote` in `text` ignoring whitespace differences (the backend validates evidence the
 * same way). Returns null when it can't be located; callers then show the plain text.
 */
export function splitAtQuote(text: string, quote: string): QuoteSplit | null {
  const words = quote.trim().split(/\s+/).filter(Boolean)
  if (words.length === 0) return null
  const pattern = words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('\\s+')
  const m = new RegExp(pattern).exec(text)
  if (!m) return null
  return {
    before: text.slice(0, m.index),
    match: m[0],
    after: text.slice(m.index + m[0].length),
  }
}
