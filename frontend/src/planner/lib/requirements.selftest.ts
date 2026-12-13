import { evaluateRequirements, type PlanCourse } from './requirements'
import bscs from './fixtures/bscs.requirements.json'
import type { ProgramRequirements } from '../types'

const program = bscs as unknown as ProgramRequirements

let failures = 0
function check(name: string, ok: boolean) {
  if (!ok) {
    failures++
    console.error(`FAIL ${name}`)
  } else console.log(`ok   ${name}`)
}

let n = 0
const course = (code: string, status: PlanCourse['status'] = 'completed', credits = 4): PlanCourse => ({
  id: `c${n++}`, code, credits, status,
})
const evaluate = (courses: PlanCourse[], concentration?: string) =>
  evaluateRequirements(
    program.sections,
    program.concentrations.find((c) => c.title === concentration),
    courses,
  )
const missingLabels = (courses: PlanCourse[]) => evaluate(courses).missing.map((m) => m.label)

// An empty plan is missing everything named.
const empty = evaluate([])
check('empty plan has nothing done', empty.done === 0 && empty.planned === 0 && empty.total > 0)
check('empty plan lists a named course as missing', missingLabels([]).some((l) => l.startsWith('CS 3000')))

// A named course, done, leaves the missing list and is counted.
const withAlgo = evaluate([course('CS3000')])
check('a completed course is not missing', !withAlgo.missing.some((m) => m.label.startsWith('CS 3000')))
check('a completed course counts as done credits', withAlgo.done === 4)

// A planned course counts as planned, not done.
const planned = evaluate([course('CS3000', 'planned')])
check('a planned course counts as planned', planned.done === 0 && planned.planned === 4)

// An alternative satisfies the same requirement.
check(
  'INPR 1000 satisfies the first-year seminar',
  !missingLabels([course('INPR1000', 'completed', 1)]).some((l) => l.startsWith('CS 1200')),
)

// A course and its lab are needed together.
check(
  'CS 2700 without its lab is still missing',
  missingLabels([course('CS2700')]).some((l) => l.startsWith('CS 2700 + CS 2701')),
)
check(
  'CS 2700 with its lab is satisfied',
  !missingLabels([course('CS2700'), course('CS2701', 'completed', 1)]).some((l) => l.startsWith('CS 2700 + CS 2701')),
)

// A choose group takes one of its options.
check('choose-one lists its options', missingLabels([]).some((l) => l.startsWith('Choose 1 of CY 2550')))
check(
  'taking one option satisfies the group',
  !missingLabels([course('CY3740')]).some((l) => l.startsWith('Choose 1 of CY 2550')),
)

// A range option satisfies the hours group, and never uses a course a named requirement needed.
const electives = evaluate([course('CS4400'), course('CS4700'), course('CS3000')])
const group = electives.sections[0].areas
  .flatMap((a) => a.items)
  .find((r) => r.item.k === 'choose' && r.item.needHours === 12)
check('range options count toward the hours group', !!group && group.have >= 8)
check(
  'a course named elsewhere is not used by the elective range',
  !!group && !group.matches.some((m) => m.code === 'CS3000'),
)

// The same course never satisfies two requirements.
const once = evaluate([course('CY3740')])
const used = once.sections.flatMap((s) => s.areas.flatMap((a) => a.items)).flatMap((r) => r.matches)
check('a course is matched once', used.filter((m) => m.code === 'CY3740').length === 1)

// Renumbered CS 2500 stands in for CS 2000.
check(
  'CS 2500 satisfies CS 2000',
  !missingLabels([course('CS2500'), course('CS2501', 'completed', 1)]).some((l) => l.startsWith('CS 2000 + CS 2001')),
)

// Free electives take what is left.
const free = evaluate([course('ART1000', 'completed', 4)]).sections.flatMap((s) => s.areas.flatMap((a) => a.items))
const credits = free.find((r) => r.item.k === 'credits')
check('leftover courses count as free electives', !!credits && credits.have === 4)

// A concentration's own requirements are included when chosen.
check(
  'a chosen concentration adds its courses',
  evaluate([], 'Systems Concentration').missing.some((m) => m.sectionTitle === 'Systems Concentration'),
)
check('no concentration chosen leaves them out', !empty.missing.some((m) => m.sectionTitle.endsWith('Concentration')))

if (failures) process.exit(1)
