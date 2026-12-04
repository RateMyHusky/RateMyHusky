import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import type {
  ChosenProfessor,
  Course,
  CourseStatus,
  Plan,
  ProvenanceSource,
  RequirementTag,
  SearchCourse,
  Semester,
  StudentInfo,
} from '../types'
import { makeId } from '../lib/utils'

export interface Toast {
  id: string
  message: string
  tone: 'success' | 'info'
}

export interface NewPlanInput {
  name: string
  start: 'copy' | 'blank'
  college: string
  major: string
  campus?: string
  /** Blank plans only: the first fall and last spring the plan covers. */
  startYear?: number
  endYear?: number
}

interface PlannerState {
  plans: Plan[]
  /** The plan being viewed and edited. */
  activePlanId: string | null
  /** The plan the student is actually following. */
  currentPlanId: string | null
  toasts: Toast[]
  savedCourses: SearchCourse[]

  // Plans
  createPlan: (input: NewPlanInput) => void
  renamePlan: (planId: string, name: string) => void
  /** Sets the active plan's major (a programs.json name) and clears a concentration that no longer applies. */
  setPlanMajor: (college: string, major: string) => void
  setConcentration: (title: string | null) => void
  deletePlan: (planId: string) => void
  setActivePlan: (planId: string) => void
  setCurrentPlan: (planId: string) => void

  // Planning actions
  moveCourse: (courseId: string, fromSemesterId: string, toSemesterId: string) => void
  addCourseFromCatalog: (course: SearchCourse, semesterId: string) => void
  addManualCourse: (
    input: { code: string; title: string; credits: number; requirement?: RequirementTag },
    semesterId: string,
  ) => void
  removeCourseFromPlan: (courseId: string) => void
  updateCourseStatus: (courseId: string, status: CourseStatus) => void
  setCourseProfessor: (courseId: string, professor: ChosenProfessor | null) => void
  toggleSavedCourse: (course: SearchCourse) => void

  // Re-import simulation

  // Toasts
  pushToast: (message: string, tone?: Toast['tone']) => void
  dismissToast: (id: string) => void
}

function semesterIsLocked(semester: Semester) {
  // Completed / in-progress semesters are read-only; co-op terms never hold draggable courses.
  return semester.status !== 'planned' || semester.isCoop
}

/** Every fall and spring term from Fall `startYear` through Spring `endYear`, all open for planning. */
function blankSemesters(startYear: number, endYear: number): Semester[] {
  const out: Semester[] = []
  for (let year = startYear; year < endYear; year++) {
    const summerYear = year + 1
    out.push(
      { id: `s-fall${year}`, term: `Fall ${year}`, year, kind: 'fall', isCoop: false, status: 'planned', courseIds: [] },
      { id: `s-spring${summerYear}`, term: `Spring ${summerYear}`, year: summerYear, kind: 'spring', isCoop: false, status: 'planned', courseIds: [] },
    )
    // Summer A and B follow every spring except the graduation spring.
    if (summerYear < endYear) out.push(...summerSemesters(summerYear))
  }
  return out
}

function summerSemesters(year: number): Semester[] {
  return [
    { id: `s-summerA${year}`, term: `Summer A ${year}`, year, kind: 'summerA', isCoop: false, status: 'planned', courseIds: [] },
    { id: `s-summerB${year}`, term: `Summer B ${year}`, year, kind: 'summerB', isCoop: false, status: 'planned', courseIds: [] },
  ]
}

/** Plans saved before summers existed get Summer A and B after each spring that a later fall follows. */
function withSummers(semesters: Semester[]): Semester[] {
  if (semesters.some((s) => s.kind === 'summerA' || s.kind === 'summerB')) return semesters
  const out: Semester[] = []
  semesters.forEach((s, i) => {
    out.push(s)
    const laterFall = semesters.slice(i + 1).some((x) => x.kind === 'fall')
    if (s.kind === 'spring' && laterFall) out.push(...summerSemesters(s.year))
  })
  return out
}

/** Student details for a plan that didn't come from an audit. */
function defaultStudent(): StudentInfo {
  const now = new Date()
  const start = now.getMonth() >= 6 ? now.getFullYear() : now.getFullYear() - 1
  return {
    name: '',
    studentIdMasked: '',
    degree: '',
    campus: 'Boston',
    catalogYear: `${start}–${start + 1}`,
    planName: '',
  }
}

function uniqueName(name: string, plans: Plan[]) {
  const taken = new Set(plans.map((p) => p.name))
  if (!taken.has(name)) return name
  let n = 2
  while (taken.has(`${name} (${n})`)) n++
  return `${name} (${n})`
}

export const selectActivePlan = (s: PlannerState): Plan | undefined =>
  s.plans.find((p) => p.id === s.activePlanId)

export const useActivePlan = () => usePlannerStore(selectActivePlan)

export const usePlannerStore = create<PlannerState>()(
  persist(
    (set, get) => {
      /** Applies `fn` to the active plan's courses and semesters. */
      const updateActive = (fn: (plan: Plan) => Partial<Pick<Plan, 'coursesById' | 'semesters'>>) => {
        const { plans, activePlanId } = get()
        set({ plans: plans.map((p) => (p.id === activePlanId ? { ...p, ...fn(p) } : p)) })
      }

      return {
      plans: [],
      activePlanId: null,
      currentPlanId: null,
      toasts: [],
      savedCourses: [],

      createPlan: ({ name, start, college, major, campus, startYear, endYear }) => {
        const { plans, currentPlanId } = get()
        const source = selectActivePlan(get())
        const base = source?.student ?? defaultStudent()
        const student: StudentInfo = { ...base, college, degree: major, campus: campus ?? base.campus }
        const copying = start === 'copy' && !!source
        const fallbackYear = new Date().getFullYear()
        const plan: Plan = {
          id: makeId('plan'),
          name: uniqueName(name.trim() || (copying ? `${source.name} copy` : 'My plan'), plans),
          student,
          coursesById: copying ? structuredClone(source.coursesById) : {},
          semesters: copying
            ? structuredClone(source.semesters)
            : blankSemesters(startYear ?? fallbackYear, endYear ?? (startYear ?? fallbackYear) + 4),
        }
        set({ plans: [...plans, plan], activePlanId: plan.id, currentPlanId: currentPlanId ?? plan.id })
        get().pushToast(`Created "${plan.name}".`, 'success')
      },

      setPlanMajor: (college, major) => {
        const { plans, activePlanId } = get()
        set({
          plans: plans.map((p) =>
            p.id === activePlanId
              ? { ...p, student: { ...p.student, college, degree: major, concentration: undefined } }
              : p,
          ),
        })
      },

      setConcentration: (title) => {
        const { plans, activePlanId } = get()
        set({
          plans: plans.map((p) =>
            p.id === activePlanId ? { ...p, student: { ...p.student, concentration: title ?? undefined } } : p,
          ),
        })
      },

      renamePlan: (planId, name) => {
        const trimmed = name.trim()
        if (!trimmed) return
        set({ plans: get().plans.map((p) => (p.id === planId ? { ...p, name: trimmed } : p)) })
      },

      deletePlan: (planId) => {
        const { plans, activePlanId, currentPlanId } = get()
        const remaining = plans.filter((p) => p.id !== planId)
        set({
          plans: remaining,
          activePlanId: activePlanId === planId ? (remaining[0]?.id ?? null) : activePlanId,
          currentPlanId: currentPlanId === planId ? (remaining[0]?.id ?? null) : currentPlanId,
        })
      },

      setActivePlan: (planId) => set({ activePlanId: planId }),

      setCurrentPlan: (planId) => {
        set({ currentPlanId: planId })
        const name = get().plans.find((p) => p.id === planId)?.name
        if (name) get().pushToast(`"${name}" is now your current plan.`, 'success')
      },

      moveCourse: (courseId, fromSemesterId, toSemesterId) => {
        if (fromSemesterId === toSemesterId) return
        const semesters = selectActivePlan(get())?.semesters ?? []
        const from = semesters.find((s) => s.id === fromSemesterId)
        const to = semesters.find((s) => s.id === toSemesterId)
        if (!from || !to) return
        if (semesterIsLocked(from) || semesterIsLocked(to)) return

        updateActive(() => ({
          semesters: semesters.map((s) => {
            if (s.id === fromSemesterId) {
              return { ...s, courseIds: s.courseIds.filter((id) => id !== courseId) }
            }
            if (s.id === toSemesterId) {
              return { ...s, courseIds: [...s.courseIds, courseId] }
            }
            return s
          }),
        }))
      },

      addCourseFromCatalog: (searchCourse, semesterId) => {
        const id = makeId('course')
        const newCourse: Course = {
          id,
          code: searchCourse.code,
          title: searchCourse.title,
          credits: searchCourse.credits,
          status: 'planned',
          source: 'catalog' as ProvenanceSource,
          prerequisites: searchCourse.prerequisites,
          description: searchCourse.description,
          catalogRef: 'Course Catalog',
        }
        let term = 'plan'
        updateActive(({ semesters, coursesById }) => {
          term = semesters.find((s) => s.id === semesterId)?.term ?? term
          return {
            coursesById: { ...coursesById, [id]: newCourse },
            semesters: semesters.map((s) =>
              s.id === semesterId ? { ...s, courseIds: [...s.courseIds, id] } : s,
            ),
          }
        })
        get().pushToast(`${searchCourse.code} added to ${term}`)
      },

      addManualCourse: (input, semesterId) => {
        const id = makeId('course')
        const newCourse: Course = {
          id,
          code: input.code.toUpperCase(),
          title: input.title,
          credits: input.credits,
          status: 'completed',
          source: 'student',
          requirement: input.requirement,
        }
        updateActive(({ semesters, coursesById }) => ({
          coursesById: { ...coursesById, [id]: newCourse },
          semesters: semesters.map((s) =>
            s.id === semesterId ? { ...s, courseIds: [...s.courseIds, id] } : s,
          ),
        }))
      },

      removeCourseFromPlan: (courseId) => {
        updateActive(({ semesters, coursesById }) => {
          const rest = { ...coursesById }
          delete rest[courseId]
          return {
            coursesById: rest,
            semesters: semesters.map((s) => ({
              ...s,
              courseIds: s.courseIds.filter((id) => id !== courseId),
            })),
          }
        })
      },

      updateCourseStatus: (courseId, status) => {
        updateActive(({ coursesById }) => {
          const existing = coursesById[courseId]
          if (!existing) return {}
          return { coursesById: { ...coursesById, [courseId]: { ...existing, status } } }
        })
      },

      setCourseProfessor: (courseId, professor) => {
        updateActive(({ coursesById }) => {
          const existing = coursesById[courseId]
          if (!existing) return {}
          const updated = { ...existing, professor: professor ?? undefined }
          if (!professor) delete updated.professor
          return { coursesById: { ...coursesById, [courseId]: updated } }
        })
      },

      toggleSavedCourse: (course) => {
        const { savedCourses } = get()
        set({
          savedCourses: savedCourses.some((c) => c.code === course.code)
            ? savedCourses.filter((c) => c.code !== course.code)
            : [...savedCourses, course],
        })
      },

      pushToast: (message, tone = 'info') => {
        const id = makeId('toast')
        set({ toasts: [...get().toasts, { id, message, tone }] })
        setTimeout(() => get().dismissToast(id), 4000)
      },
      dismissToast: (id) => set({ toasts: get().toasts.filter((t) => t.id !== id) }),
      }
    },
    {
      name: 'rmh-planner-state/v1',
      version: 4,
      // v1 held a single plan at the top level; wrap it as the first (and current) plan.
      // v3 saves whole courses instead of codes; the old codes named mock courses, so they are dropped.
      // v4 adds Summer A and B semesters to existing plans.
      migrate: (persisted, version) => {
        const old = persisted as {
          hasImportedPlan?: boolean
          student?: StudentInfo | null
          coursesById?: Record<string, Course>
          semesters?: Semester[]
        }
        const addSummers = (state: PlannerState): PlannerState => ({
          ...state,
          plans: state.plans.map((p) => ({ ...p, semesters: withSummers(p.semesters) })),
        })
        if (version === 3) return addSummers(persisted as PlannerState)
        if (version === 2) return addSummers({ ...(persisted as object), savedCourses: [] } as unknown as PlannerState)
        const plans: Plan[] =
          old.hasImportedPlan && old.student
            ? [
                {
                  id: makeId('plan'),
                  name: old.student.planName,
                  student: old.student,
                  coursesById: old.coursesById ?? {},
                  semesters: old.semesters ?? [],
                },
              ]
            : []
        return addSummers({
          plans,
          activePlanId: plans[0]?.id ?? null,
          currentPlanId: plans[0]?.id ?? null,
          savedCourses: [],
        } as unknown as PlannerState)
      },
      partialize: (s) => ({
        plans: s.plans,
        activePlanId: s.activePlanId,
        currentPlanId: s.currentPlanId,
        savedCourses: s.savedCourses,
      }) as PlannerState,
    },
  ),
)

export { semesterIsLocked }
