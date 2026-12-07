// Reads the catalog's prerequisite sentences ("(CS 2500 with a minimum grade of D- and CS 2501)
// or CS 2510") just far enough to tell whether a plan has the courses before the one that needs
// them. Anything it can't judge (consent of instructor, placement, class standing) is left
// unchecked rather than guessed at: a missed warning costs less than a false one.

export type PrereqExpr =
  /** `concurrent`: the catalog allows taking it in the same semester ("may be taken concurrently"). */
  | { op: 'code'; code: string; concurrent?: boolean }
  | { op: 'and' | 'or'; args: PrereqExpr[] }

// Not a course, so the sentence can't be settled from the plan alone.
const UNJUDGEABLE =
  /consent|permission|approval|approved|instructor|equivalent|placement|standing|class level|admission|enrollment|\bmajors?\b|program|\bexam\b|score|\bGPA\b|co-?requisite|concurrent/i

const TOKEN = /\b([A-Z][A-Z&-]{1,5})[\s\u00a0]+(\d{2,4}[A-Z]{0,2})\b(@?)|\b(and|or)\b|(;)|([()])/g

// Undergraduate plans: an "or graduate program admission" alternative and a "(Graduate)" tag don't apply.
const GRADUATE_ONLY = /\s+or\s+graduate\s+(?:program\s+)?admission|\s*\(Graduate\)/gi
const CONCURRENT = /\s*\(may be taken concurrently\)/gi

/** "CS 3500", with a plain or a non-breaking space, -> "CS3500". */
export const compactCode = (code: string) => code.replace(/[\s\u00a0]+/g, '').toUpperCase()

export function parsePrerequisites(raw: string | undefined | null): PrereqExpr | null {
  if (!raw) return null
  // "ENGW 1111 (may be taken concurrently)" becomes "ENGW 1111@"
  const text = raw.replace(GRADUATE_ONLY, '').replace(CONCURRENT, '@')
  if (UNJUDGEABLE.test(text)) return null
  const tokens: string[] = []
  for (const m of text.matchAll(TOKEN)) {
    if (m[1]) tokens.push(compactCode(`${m[1]}${m[2]}`) + m[3])
    else tokens.push(m[5] ? 'and' : (m[4] ?? m[6]))
  }
  if (!tokens.length) return null

  let i = 0
  const isCode = (t: string | undefined) => !!t && /\d/.test(t)

  function atom(): PrereqExpr | null {
    const t = tokens[i]
    if (t === '(') {
      i++
      const inner = or()
      if (!inner || tokens[i] !== ')') return null
      i++
      return inner
    }
    if (isCode(t)) {
      i++
      return t.endsWith('@') ? { op: 'code', code: t.slice(0, -1), concurrent: true } : { op: 'code', code: t }
    }
    return null
  }
  function and(): PrereqExpr | null {
    const first = atom()
    if (!first) return null
    const args = [first]
    // "and", or two terms side by side with the connector lost to the grade text between them.
    while (tokens[i] === 'and' || isCode(tokens[i]) || tokens[i] === '(') {
      if (tokens[i] === 'and') i++
      const next = atom()
      if (!next) return null
      args.push(next)
    }
    return args.length === 1 ? first : { op: 'and', args }
  }
  function or(): PrereqExpr | null {
    const first = and()
    if (!first) return null
    const args = [first]
    while (tokens[i] === 'or') {
      i++
      const next = and()
      if (!next) return null
      args.push(next)
    }
    return args.length === 1 ? first : { op: 'or', args }
  }

  const result = or()
  return result && i === tokens.length ? result : null
}

// A course the catalog renumbered when the intro sequence was redesigned (Fall 2025; see
// backend/teaching_history.py COURSE_SUCCESSORS). Either number satisfies a prerequisite
// written with the other.
const RENUMBERED: [string, string][] = [
  ['CS2500', 'CS2000'], ['CS2501', 'CS2001'],
  ['CS2510', 'CS2100'], ['CS2511', 'CS2101'],
  ['CS3500', 'CS3100'], ['CS3501', 'CS3101'],
]
const EQUIVALENT = new Map<string, string>(RENUMBERED.flatMap(([a, b]) => [[a, b], [b, a]]))

/** True when the plan holds `code`, or the number it was renumbered from/to. */
export function holds(have: ReadonlySet<string>, code: string) {
  const other = EQUIVALENT.get(code)
  return have.has(code) || (!!other && have.has(other))
}

/** `have`: courses in earlier semesters. `now`: those plus the same semester, for "may be taken concurrently". */
export function isSatisfied(expr: PrereqExpr, have: ReadonlySet<string>, now: ReadonlySet<string> = have): boolean {
  if (expr.op === 'code') return holds(expr.concurrent ? now : have, expr.code)
  return expr.op === 'and'
    ? expr.args.every((a) => isSatisfied(a, have, now))
    : expr.args.some((a) => isSatisfied(a, have, now))
}

/** What's still needed, as codes: all of an "and", the nearest option of an "or". */
export function unmet(expr: PrereqExpr, have: ReadonlySet<string>, now: ReadonlySet<string> = have): string[][] {
  // Each inner array is one alternative set; the outer array is "any of these sets".
  if (isSatisfied(expr, have, now)) return []
  if (expr.op === 'code') return [[expr.code]]
  if (expr.op === 'or') return expr.args.flatMap((a) => unmet(a, have, now))
  let sets: string[][] = [[]]
  for (const arg of expr.args) {
    const options = unmet(arg, have, now)
    if (!options.length) continue
    sets = sets.flatMap((s) => options.map((o) => [...s, ...o]))
  }
  return sets
}

/** "CS 2510", "CS 2510 and CS 2511", "CS 2510 or CS 2100". */
export function describeUnmet(sets: string[][]): string {
  const spaced = (code: string) => code.replace(/^([A-Z&-]+)(\d)/, '$1 $2')
  const parts = sets.slice(0, 3).map((s) => s.map(spaced).join(' and '))
  return parts.join(' or ') + (sets.length > 3 ? ' or another option' : '')
}
