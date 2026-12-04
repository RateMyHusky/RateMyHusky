import { useEffect, useMemo, useState } from 'react'
import { fetchProgramRequirements } from '../../api/api'
import { useActivePlan } from '../store/usePlannerStore'
import { compactCode } from './prerequisites'
import { evaluateRequirements, type Evaluation, type PlanCourse } from './requirements'
import type { ProgramRequirements } from '../types'

// Requirements are the same for everyone, so one fetch per program per page load.
const cache = new Map<string, ProgramRequirements | null>()

export type RequirementsStatus = 'loading' | 'ready' | 'none' | 'error'

export interface PlanRequirements {
  status: RequirementsStatus
  program?: ProgramRequirements
  evaluation?: Evaluation
  /** The major the requirements are for. */
  major: string
}

/** The active plan checked against its major's catalog requirements. */
export function usePlanRequirements(): PlanRequirements {
  const plan = useActivePlan()
  const major = plan?.student.degree ?? ''
  const concentration = plan?.student.concentration
  // Answers are tagged with the major they answer, so a stale one is never shown for another.
  const [answer, setAnswer] = useState<{ major: string; program: ProgramRequirements | null } | { major: string; failed: true } | null>(null)

  useEffect(() => {
    if (!major || cache.has(major)) return
    let stale = false
    fetchProgramRequirements<ProgramRequirements>(major)
      .then((program) => {
        cache.set(major, program)
        if (!stale) setAnswer({ major, program })
      })
      .catch(() => !stale && setAnswer({ major, failed: true }))
    return () => {
      stale = true
    }
  }, [major])

  const coursesById = plan?.coursesById
  const semesters = plan?.semesters
  const cached = cache.get(major)
  const program = cached !== undefined ? cached : answer?.major === major && 'program' in answer ? answer.program : undefined
  const failed = cached === undefined && answer?.major === major && 'failed' in answer

  const evaluation = useMemo(() => {
    if (!program || !coursesById || !semesters) return undefined
    const inPlan = new Set(semesters.filter((s) => !s.isCoop).flatMap((s) => s.courseIds))
    const courses: PlanCourse[] = Object.values(coursesById)
      .filter((c) => inPlan.has(c.id) && c.code)
      .map((c) => ({ id: c.id, code: compactCode(c.code), credits: c.credits, status: c.status }))
    return evaluateRequirements(
      program.sections,
      program.concentrations.find((c) => c.title === concentration),
      courses,
    )
  }, [program, concentration, coursesById, semesters])

  let status: RequirementsStatus = 'loading'
  if (!major) status = 'none'
  else if (failed) status = 'error'
  else if (program === null) status = 'none'
  else if (program) status = 'ready'
  return { status, program: program ?? undefined, evaluation, major }
}
