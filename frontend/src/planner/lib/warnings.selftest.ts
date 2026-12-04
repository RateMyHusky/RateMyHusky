import { computeWarnings } from './warnings'
import type { Course, Semester } from '../types'

let failures = 0
function check(name: string, ok: boolean) {
  if (!ok) {
    failures++
    console.error(`FAIL ${name}`)
  } else console.log(`ok   ${name}`)
}

const course = (id: string, code: string, status: Course['status'] = 'planned'): Course => ({
  id, code, title: code, credits: 4, status, source: 'student',
})
const semester = (id: string, term: string, courseIds: string[], status: Semester['status'] = 'planned'): Semester => ({
  id, term, year: 2026, kind: 'fall', isCoop: false, status, courseIds,
})
const texts = { CS3500: 'CS 2510 with a minimum grade of D-', ENGW3302: 'ENGW 1111 (may be taken concurrently)' }
const prereqWarnings = (semesters: Semester[], courses: Course[]) =>
  computeWarnings(semesters, Object.fromEntries(courses.map((c) => [c.id, c])), texts).filter((w) =>
    w.id.startsWith('prereq-'),
  )

// Missing entirely: a warning that names the course.
const missing = prereqWarnings([semester('s1', 'Fall 2026', ['a'])], [course('a', 'CS 3500')])
check('a missing prerequisite is flagged', missing.length === 1 && missing[0].severity === 'warning')
check('it names the missing course', missing[0].detail.includes('CS 2510'))

// Planned in an earlier semester: fine.
check(
  'a prerequisite in an earlier semester is fine',
  prereqWarnings(
    [semester('s1', 'Fall 2026', ['b']), semester('s2', 'Spring 2027', ['a'])],
    [course('a', 'CS 3500'), course('b', 'CS 2510')],
  ).length === 0,
)

// Planned after: a conflict, not a missing course.
const late = prereqWarnings(
  [semester('s1', 'Fall 2026', ['a']), semester('s2', 'Spring 2027', ['b'])],
  [course('a', 'CS 3500'), course('b', 'CS 2510')],
)
check('a prerequisite planned later is a conflict', late.length === 1 && late[0].severity === 'conflict')

// Summer A counts as earlier than Summer B, and both come after spring.
check(
  'a prerequisite in Summer A satisfies a course in Summer B',
  prereqWarnings(
    [semester('s1', 'Summer A 2027', ['b']), semester('s2', 'Summer B 2027', ['a'])],
    [course('a', 'CS 3500'), course('b', 'CS 2510')],
  ).length === 0,
)
check(
  'a prerequisite in Summer B does not satisfy Summer A',
  prereqWarnings(
    [semester('s1', 'Summer A 2027', ['a']), semester('s2', 'Summer B 2027', ['b'])],
    [course('a', 'CS 3500'), course('b', 'CS 2510')],
  ).length === 1,
)

// Same semester does not satisfy a normal prerequisite.
check(
  'a prerequisite in the same semester is flagged',
  prereqWarnings([semester('s1', 'Fall 2026', ['a', 'b'])], [course('a', 'CS 3500'), course('b', 'CS 2510')]).length === 1,
)

// "May be taken concurrently" accepts the same semester.
check(
  'a concurrent prerequisite in the same semester is fine',
  prereqWarnings([semester('s1', 'Fall 2026', ['a', 'b'])], [course('a', 'ENGW 3302'), course('b', 'ENGW 1111')]).length === 0,
)

// The renumbered intro course satisfies the old prerequisite.
check(
  'CS 2100 satisfies a CS 2510 prerequisite',
  prereqWarnings(
    [semester('s1', 'Fall 2026', ['b']), semester('s2', 'Spring 2027', ['a'])],
    [course('a', 'CS 3500'), course('b', 'CS 2100')],
  ).length === 0,
)

// Completed courses are never flagged.
check(
  'completed courses are not checked',
  prereqWarnings([semester('s1', 'Fall 2025', ['a'], 'completed')], [course('a', 'CS 3500', 'completed')]).length === 0,
)

// Courses with no catalog text are not guessed at.
check('no text, no warning', prereqWarnings([semester('s1', 'Fall 2026', ['a'])], [course('a', 'ART 1000')]).length === 0)

if (failures) process.exit(1)
