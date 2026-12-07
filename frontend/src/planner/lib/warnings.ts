import type { Course, PlannerWarningItem, Semester } from '../types'
import {
  compactCode, describeUnmet, holds, isSatisfied, parsePrerequisites, unmet, type PrereqExpr,
} from './prerequisites'

const BILLABLE_CREDIT_CAP = 16

/** Courses whose provenance is uncertain enough that an advisor should double check them.
 * In a real system this would come from the parser flagging low-confidence matches
 * (transfer credit, substitutions, unusual NUpath mappings, etc). */
const NEEDS_ADVISOR_REVIEW: Record<string, string> = {
  'c-mscr1230': 'Counted toward an elective requirement — confirm this transfer/substitution with your advisor.',
  'c-insh2102': 'NUpath designation for this course could not be confirmed from the audit — needs advisor review.',
}

export function computeWarnings(
  semesters: Semester[],
  coursesById: Record<string, Course>,
  /** Catalog prerequisite text by compact course code, for courses that don't carry their own. */
  prereqTexts: Record<string, string> = {},
): PlannerWarningItem[] {
  const warnings: PlannerWarningItem[] = []

  // 1. Credit load warnings
  for (const semester of semesters) {
    if (semester.isCoop) continue
    const credits = semester.courseIds.reduce((sum, id) => sum + (coursesById[id]?.credits ?? 0), 0)
    if (credits > BILLABLE_CREDIT_CAP) {
      warnings.push({
        id: `credit-${semester.id}`,
        severity: 'warning',
        title: `${semester.term}: ${credits} credits`,
        detail: '17+ billable credits may result in additional tuition charges. Check the current university policy.',
        semesterId: semester.id,
      })
    }
  }

  // 2. Prerequisites: a course's prerequisites must be in the plan, in an earlier semester.
  const semesterIndexByCourseId = new Map<string, number>()
  semesters.forEach((semester, index) => {
    semester.courseIds.forEach((id) => semesterIndexByCourseId.set(id, index))
  })
  const codesByIndex = new Map<number, Set<string>>()
  for (const [courseId, index] of semesterIndexByCourseId) {
    const code = coursesById[courseId]?.code
    if (!code) continue
    if (!codesByIndex.has(index)) codesByIndex.set(index, new Set())
    codesByIndex.get(index)?.add(compactCode(code))
  }
  const heldBefore = (index: number) => {
    const held = new Set<string>()
    for (const [i, codes] of codesByIndex) if (i < index) codes.forEach((c) => held.add(c))
    return held
  }
  const heldAfter = (index: number) => {
    const held = new Set<string>()
    for (const [i, codes] of codesByIndex) if (i >= index) codes.forEach((c) => held.add(c))
    return held
  }
  const heldThrough = (index: number) => {
    const held = new Set<string>()
    for (const [i, codes] of codesByIndex) if (i <= index) codes.forEach((c) => held.add(c))
    return held
  }

  for (const [index, semester] of semesters.entries()) {
    if (semester.isCoop || semester.status === 'completed') continue
    const before = heldBefore(index)
    const through = heldThrough(index)
    const sameOrLater = heldAfter(index)
    for (const courseId of semester.courseIds) {
      const course = coursesById[courseId]
      if (!course || course.status === 'completed') continue
      const expr = course.prereqCodes?.length
        ? ({ op: 'and', args: course.prereqCodes.map((code) => ({ op: 'code', code: compactCode(code) })) } as PrereqExpr)
        : parsePrerequisites(course.prerequisites || prereqTexts[compactCode(course.code)])
      if (!expr || isSatisfied(expr, before, through)) continue
      const needed = unmet(expr, before, through)
      // If the missing course is in the plan but not earlier, say so: the fix is moving it, not adding it.
      const misplaced = needed.length > 0 && needed.some((set) => set.every((code) => holds(sameOrLater, code)))
      warnings.push({
        id: `prereq-${courseId}`,
        severity: misplaced ? 'conflict' : 'warning',
        title: misplaced ? 'Prerequisite is planned too late' : "You haven't planned a prerequisite",
        detail: misplaced
          ? `${course.code} needs ${describeUnmet(needed)} in an earlier semester than ${semester.term}.`
          : `${course.code} needs ${describeUnmet(needed)} first. Add it to an earlier semester, or ignore this if you have credit for it (AP, transfer, or placement).`,
        semesterId: semester.id,
        courseId,
      })
    }
  }

  // 3. Needs-review flags
  for (const [courseId, detail] of Object.entries(NEEDS_ADVISOR_REVIEW)) {
    const course = coursesById[courseId]
    if (!course) continue
    warnings.push({
      id: `review-${courseId}`,
      severity: 'review',
      title: `${course.code} needs advisor review`,
      detail,
      courseId,
    })
  }

  return warnings
}
