import { useEffect, useSyncExternalStore } from 'react'
import { fetchPlannerProfessors, type PlannerCourseProfessors, type PlannerProfessor } from '../../api/api'

// One shared cache for every card, row and panel. Requests made in the same
// tick are coalesced into batched calls so a page of cards costs one request.
const BATCH_MS = 40
const BATCH_MAX = 30

const norm = (code: string) => code.replace(/\s+/g, '').toUpperCase()

type Entry = PlannerCourseProfessors | 'missing' | 'failed'
const cache = new Map<string, Entry>()
const pending = new Set<string>()
const listeners = new Set<() => void>()
let timer: ReturnType<typeof setTimeout> | null = null

function notify() {
  listeners.forEach((fn) => fn())
}

async function flush() {
  timer = null
  const codes = [...pending]
  pending.clear()
  for (let i = 0; i < codes.length; i += BATCH_MAX) {
    const chunk = codes.slice(i, i + BATCH_MAX)
    try {
      const found = await fetchPlannerProfessors(chunk)
      for (const code of chunk) cache.set(code, found[code] ?? 'missing')
    } catch {
      for (const code of chunk) cache.set(code, 'failed')
    }
    notify()
  }
}

function request(code: string) {
  if (cache.has(code) || pending.has(code)) return
  pending.add(code)
  timer ??= setTimeout(flush, BATCH_MS)
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

/** Professors for one course: undefined while loading, null when none/unavailable. */
export function useCourseProfessors(code: string | undefined): PlannerProfessor[] | null | undefined {
  const key = code ? norm(code) : ''

  useEffect(() => {
    if (key) request(key)
  }, [key])

  // The cache lives outside React, so it is read through useSyncExternalStore: a plain render-time read
  // would never see an entry that arrives after the first render.
  const entry = useSyncExternalStore(subscribe, () => (key ? cache.get(key) : undefined))

  if (!key) return null
  if (entry === undefined) return undefined
  return typeof entry === 'string' ? null : entry.professors
}

/** Clears failed lookups so the next render asks again. */
export function retryFailedProfessors() {
  for (const [code, entry] of cache) if (entry === 'failed') cache.delete(code)
}

/** Best choice among professors who have enough reviews to trust. */
export const MIN_REVIEWS = 5

export function bestProfessor(professors: PlannerProfessor[]): PlannerProfessor | undefined {
  return professors
    .filter((p) => p.rating != null && p.numRatings >= MIN_REVIEWS)
    .sort((a, b) => (b.rating ?? 0) - (a.rating ?? 0))[0]
}

export function ratingRange(professors: PlannerProfessor[]): [number, number] | null {
  const rated = professors.filter((p) => p.rating != null && p.numRatings > 0).map((p) => p.rating as number)
  return rated.length ? [Math.min(...rated), Math.max(...rated)] : null
}
