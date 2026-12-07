import { useEffect, useState } from 'react'
import { fetchPlannerPrerequisites } from '../../api/api'

// Catalog prerequisite text for the courses in a plan. Fetched in batches and kept for the page's life.
const cache = new Map<string, string>()
const asked = new Set<string>()
const BATCH = 80

/** {code: prerequisite text} for the codes asked about so far; grows as batches arrive. */
export function usePrerequisiteTexts(codes: string[]): Record<string, string> {
  const [, bump] = useState(0)
  const key = [...new Set(codes)].sort().join(',')

  useEffect(() => {
    const wanted = key ? key.split(',').filter((c) => !asked.has(c)) : []
    if (!wanted.length) return
    let stale = false
    wanted.forEach((c) => asked.add(c))
    ;(async () => {
      for (let i = 0; i < wanted.length; i += BATCH) {
        const chunk = wanted.slice(i, i + BATCH)
        try {
          const found = await fetchPlannerPrerequisites(chunk)
          for (const [code, text] of Object.entries(found)) cache.set(code, text)
        } catch {
          chunk.forEach((c) => asked.delete(c))   // ask again next time
        }
        if (!stale) bump((n) => n + 1)
      }
    })()
    return () => {
      stale = true
    }
  }, [key])

  return Object.fromEntries(cache)
}
