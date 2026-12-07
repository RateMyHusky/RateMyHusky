// Checks a plan's courses against a program's catalog requirements.
//
// Each course counts toward one requirement. Specific courses are matched first, then "choose N"
// groups, then free electives take what is left, so a group never uses up a course that a named
// requirement needed. Only what the catalog states is checked; prose notes are shown, not scored.

import { holds } from './prerequisites'
import type { CourseStatus, ReqAlt, ReqItem, ReqOption, ReqSection } from '../types'

export interface PlanCourse {
  id: string
  /** Compact: "CS3500". */
  code: string
  credits: number
  status: CourseStatus
}

export type ItemState = 'done' | 'planned' | 'partial' | 'missing' | 'info'

export interface Match {
  courseId: string
  code: string
  status: CourseStatus
}

export interface ItemResult {
  item: ReqItem
  state: ItemState
  matches: Match[]
  /** Credits this requirement is worth, how many are done, and how many are planned (or in progress). */
  total: number
  done: number
  planned: number
  /** For "choose N" groups: how many choices are made out of how many are needed. */
  have: number
  need: number
}

export interface AreaResult {
  title: string | null
  items: ItemResult[]
}

export interface SectionResult {
  title: string
  areas: AreaResult[]
  total: number
  done: number
  planned: number
}

export interface Evaluation {
  sections: SectionResult[]
  total: number
  done: number
  planned: number
  /** Everything not yet satisfied, in page order, for the "you're missing" list. */
  missing: MissingItem[]
}

export interface MissingItem {
  sectionTitle: string
  areaTitle: string | null
  /** "CS 3000 Algorithms and Data" or "Choose 1 of CY 2550, CY 3740, CY 4740". */
  label: string
  /** A course code to search for, when one is obvious. */
  searchCode?: string
  state: ItemState
}

const DEFAULT_COURSE_CREDITS = 4
export const spaced = (code: string) => code.replace(/^([A-Z&-]+)(\d)/, '$1 $2')
const isDone = (s: CourseStatus) => s === 'completed'

const STATUS_RANK: Record<CourseStatus, number> = { completed: 0, 'in-progress': 1, planned: 2 }

class Pool {
  private used = new Set<string>()
  private courses: PlanCourse[]
  constructor(courses: PlanCourse[]) {
    this.courses = [...courses].sort((a, b) => STATUS_RANK[a.status] - STATUS_RANK[b.status])
  }
  /** An unused course for `code`, or its renumbered twin. */
  take(code: string): PlanCourse | undefined {
    const wanted = new Set([code])
    const found = this.courses.find((c) => !this.used.has(c.id) && holds(wanted, c.code))
    if (found) this.used.add(found.id)
    return found
  }
  has(code: string): boolean {
    const wanted = new Set([code])
    return this.courses.some((c) => !this.used.has(c.id) && holds(wanted, c.code))
  }
  /** Unused courses matching a "CS 2300 or higher, except CS 5010" range. */
  takeRange(range: { subject: string; min: number; except: string[] }, limit: number): PlanCourse[] {
    const out: PlanCourse[] = []
    for (const c of this.courses) {
      if (out.length >= limit) break
      if (this.used.has(c.id)) continue
      const m = /^([A-Z&-]+)(\d{4})/.exec(c.code)
      if (!m || m[1] !== range.subject || Number(m[2]) < range.min || range.except.includes(c.code)) continue
      this.used.add(c.id)
      out.push(c)
    }
    return out
  }
  leftover(): PlanCourse[] {
    return this.courses.filter((c) => !this.used.has(c.id))
  }
  /** Takes every code of an alternative, or none. */
  takeAlt(alt: ReqAlt): PlanCourse[] | undefined {
    if (!alt.codes.every((code) => this.has(code))) return undefined
    return alt.codes.map((code) => this.take(code) as PlanCourse)
  }
}

const toMatch = (c: PlanCourse): Match => ({ courseId: c.id, code: c.code, status: c.status })
const creditsOf = (courses: PlanCourse[]) => courses.reduce((n, c) => n + c.credits, 0)

function splitCredits(courses: PlanCourse[], cap: number) {
  let done = 0
  let planned = 0
  for (const c of courses) {
    const room = cap - done - planned
    if (room <= 0) break
    const credit = Math.min(c.credits, room)
    if (isDone(c.status)) done += credit
    else planned += credit
  }
  return { done, planned }
}

function stateOf(done: number, planned: number, total: number): ItemState {
  if (total > 0 && done >= total) return 'done'
  if (total > 0 && done + planned >= total) return 'planned'
  return done + planned > 0 ? 'partial' : 'missing'
}

function altCredits(item: { hours: number | null }, matched: PlanCourse[]) {
  return item.hours ?? (matched.length ? creditsOf(matched) : DEFAULT_COURSE_CREDITS)
}

function evalCourse(item: Extract<ReqItem, { k: 'course' }>, pool: Pool): ItemResult {
  // Prefer an alternative the student is further along on: the pool hands out completed courses first.
  for (const alt of item.alts) {
    const taken = pool.takeAlt(alt)
    if (!taken) continue
    const total = altCredits(item, taken)
    const done = taken.every((c) => isDone(c.status)) ? total : 0
    return {
      item, state: done ? 'done' : 'planned', matches: taken.map(toMatch),
      total, done, planned: total - done, have: 1, need: 1,
    }
  }
  return { item, state: 'missing', matches: [], total: altCredits(item, []), done: 0, planned: 0, have: 0, need: 1 }
}

function optionMatches(option: ReqOption, pool: Pool, limit: number): PlanCourse[] {
  if (option.range) return pool.takeRange(option.range, limit)
  for (const alt of option.alts ?? []) {
    const taken = pool.takeAlt(alt)
    if (taken) return taken
  }
  return []
}

function evalChoose(item: Extract<ReqItem, { k: 'choose' }>, pool: Pool): ItemResult {
  const byHours = item.n === null
  const need = byHours ? (item.needHours ?? 0) : (item.n ?? 1)
  const total = item.hours ?? (byHours ? need : need * DEFAULT_COURSE_CREDITS)
  const matched: PlanCourse[] = []
  let count = 0
  let credits = 0
  const satisfied = () => (byHours ? credits >= need : count >= need)
  for (const option of item.options) {
    // A range can supply several courses, one at a time; any other option is one choice.
    while (!satisfied()) {
      const taken = optionMatches(option, pool, 1)
      if (!taken.length) break
      matched.push(...taken)
      count++
      credits += creditsOf(taken)
      if (!option.range) break
    }
    if (satisfied()) break
  }
  const { done, planned } = byHours
    ? splitCredits(matched, need)
    : splitCredits(matched, total)
  const have = byHours ? credits : Math.min(count, need)
  const state: ItemState = byHours
    ? stateOf(done, planned, need)
    : have >= need
      ? matched.slice(0, need).every((c) => isDone(c.status)) ? 'done' : 'planned'
      : have > 0 ? 'partial' : 'missing'
  return { item, state, matches: matched.map(toMatch), total, done, planned, have, need }
}

function evalCredits(item: Extract<ReqItem, { k: 'credits' }>, pool: Pool): ItemResult {
  const left = pool.leftover()
  const { done, planned } = splitCredits(left, item.hours)
  return {
    item, state: stateOf(done, planned, item.hours), matches: [],
    total: item.hours, done, planned, have: done + planned, need: item.hours,
  }
}

export function describeAlts(alts: ReqAlt[]) {
  const first = alts[0]
  const head = `${first.codes.map(spaced).join(' + ')}${first.title ? ` ${first.title}` : ''}`
  const rest = alts.slice(1).map((a) => a.codes.map(spaced).join(' + '))
  return rest.length ? `${head} (or ${rest.join(', ')})` : head
}

function describeChoice(item: Extract<ReqItem, { k: 'choose' }>) {
  const names = item.options.slice(0, 4).map((o) =>
    o.range ? `any ${o.range.subject} ${o.range.min}+` : (o.alts?.[0].codes.map(spaced).join(' + ') ?? ''),
  )
  const more = item.options.length > 4 ? `, +${item.options.length - 4} more` : ''
  const what = item.n === null ? `${item.needHours} credits` : `${item.n} of`
  return `Choose ${what} ${names.filter(Boolean).join(', ')}${more}`
}

function searchCodeFor(item: ReqItem): string | undefined {
  if (item.k === 'course') return item.alts[0].codes[0]
  if (item.k === 'choose') return item.options.find((o) => o.alts)?.alts?.[0].codes[0]
  return undefined
}

/** `concentration` is a title from the program's `concentrations`; its sections are checked too. */
export function evaluateRequirements(
  sections: ReqSection[],
  concentration: ReqSection | undefined,
  courses: PlanCourse[],
): Evaluation {
  const all = concentration ? [...sections, concentration] : sections
  const pool = new Pool(courses)

  // Three passes over one flat list, so named courses claim their courses before choices do.
  const results = new Map<ReqItem, ItemResult>()
  const items = all.flatMap((s) => s.areas.flatMap((a) => a.items))
  for (const item of items) if (item.k === 'course') results.set(item, evalCourse(item, pool))
  for (const item of items) if (item.k === 'choose') results.set(item, evalChoose(item, pool))
  for (const item of items) if (item.k === 'credits') results.set(item, evalCredits(item, pool))

  const missing: MissingItem[] = []
  const sectionResults: SectionResult[] = all.map((section) => {
    const areas: AreaResult[] = section.areas.map((area) => ({
      title: area.title,
      items: area.items.map(
        (item) =>
          results.get(item) ?? {
            item, state: 'info' as const, matches: [], total: 0, done: 0, planned: 0, have: 0, need: 0,
          },
      ),
    }))
    for (const area of areas) {
      for (const r of area.items) {
        if (r.state !== 'missing' && r.state !== 'partial') continue
        const label =
          r.item.k === 'course' ? describeAlts(r.item.alts)
          : r.item.k === 'choose' ? describeChoice(r.item)
          : r.item.k === 'credits' ? `${r.need - r.have} more credits of electives`
          : ''
        if (!label) continue
        missing.push({
          sectionTitle: section.title, areaTitle: area.title, label,
          searchCode: searchCodeFor(r.item), state: r.state,
        })
      }
    }
    const flat = areas.flatMap((a) => a.items)
    return {
      title: section.title, areas,
      total: flat.reduce((n, r) => n + r.total, 0),
      done: flat.reduce((n, r) => n + r.done, 0),
      planned: flat.reduce((n, r) => n + r.planned, 0),
    }
  })

  return {
    sections: sectionResults,
    total: sectionResults.reduce((n, s) => n + s.total, 0),
    done: sectionResults.reduce((n, s) => n + s.done, 0),
    planned: sectionResults.reduce((n, s) => n + s.planned, 0),
    missing,
  }
}

