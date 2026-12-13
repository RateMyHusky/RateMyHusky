import { useMemo, useState } from 'react'
import { DndContext, type DragEndEvent, PointerSensor, useSensor, useSensors } from '@dnd-kit/core'
import { SemesterCard } from '../components/SemesterCard'
import { DegreeProgress } from '../components/DegreeProgress'
import { PlannerWarning } from '../components/PlannerWarning'
import { MissingCourses } from '../components/MissingCourses'
import { ProfessorPicks } from '../components/ProfessorPicks'
import { ProfessorsOverview } from '../components/ProfessorsOverview'
import { RequirementList } from '../components/RequirementList'
import { PlanBar, type PlanView } from '../components/PlanBar'
import { CourseSearchDrawer } from '../components/CourseSearchDrawer'
import { CourseDrawer } from '../components/CourseDrawer'
import { ToastStack } from '../components/ui/ToastStack'
import { CourseDrawerProvider } from '../context/CourseDrawerContext'
import { useActivePlan, usePlannerStore } from '../store/usePlannerStore'
import { computeWarnings } from '../lib/warnings'
import { usePrerequisiteTexts } from '../lib/coursePrereqs'
import { compactCode } from '../lib/prerequisites'

export function PlannerPage() {
  const plan = useActivePlan()
  const moveCourse = usePlannerStore((s) => s.moveCourse)
  const [view, setView] = useState<PlanView>('semesters')
  const [searchOpen, setSearchOpen] = useState(false)
  const [searchQuery, setSearchQuery] = useState('')

  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 6 } }))
  const semesters = plan?.semesters
  const coursesById = plan?.coursesById
  const prereqTexts = usePrerequisiteTexts(
    Object.values(coursesById ?? {})
      .filter((c) => c.code)
      .map((c) => compactCode(c.code)),
  )
  const warnings = useMemo(
    () => (semesters && coursesById ? computeWarnings(semesters, coursesById, prereqTexts) : []),
    [semesters, coursesById, prereqTexts],
  )
  if (!plan) return null

  function openSearch(query: string) {
    setSearchQuery(query)
    setSearchOpen(true)
  }

  const reviewWarnings = warnings.filter((w) => w.severity === 'review')

  function handleDragEnd(event: DragEndEvent) {
    const { active, over } = event
    if (!over) return
    const fromSemesterId = active.data.current?.semesterId as string | undefined
    const toSemesterId = over.id as string
    if (!fromSemesterId || fromSemesterId === toSemesterId) return
    moveCourse(active.id as string, fromSemesterId, toSemesterId)
  }

  return (
    <CourseDrawerProvider>
      <div className="planner min-h-screen bg-page px-6 pb-10 pt-[calc(61px+1.5rem)]">
        <div className="mb-4">
          <h1 className="text-xl font-semibold tracking-tight text-zinc-900">Compare professors while building your degree audit</h1>
          <p className="mt-0.5 text-sm text-zinc-500">
            Lay out every semester and see how the professors for each course rate on RateMyHusky before you commit.
          </p>
        </div>
        <PlanBar
          view={view}
          onViewChange={setView}
          onOpenSearch={() => openSearch('')}
        />

        <div className="mt-6 flex gap-6">
          <main className="min-w-0 flex-1">
            {view === 'semesters' ? (
              <DndContext sensors={sensors} onDragEnd={handleDragEnd}>
                <div className="grid grid-cols-[repeat(auto-fill,minmax(260px,1fr))] gap-4 pb-4">
                  {plan.semesters.map((semester) => (
                    <SemesterCard
                      key={semester.id}
                      semester={semester}
                      courses={semester.courseIds
                        .map((id) => plan.coursesById[id])
                        .filter((c): c is NonNullable<typeof c> => !!c)}
                      warnings={warnings}
                    />
                  ))}
                </div>
              </DndContext>
            ) : view === 'professors' ? (
              <ProfessorsOverview />
            ) : (
              <div className="max-w-2xl">
                <RequirementList onSearch={openSearch} />
              </div>
            )}
          </main>

          <aside className="hidden w-80 shrink-0 space-y-4 xl:block">
            <MissingCourses onSearch={openSearch} onSeeAll={() => setView('requirements')} />
            <ProfessorPicks />
            <DegreeProgress compact />
            {(view === 'requirements' ? warnings : reviewWarnings).length > 0 && (
              <div className="space-y-2">
                <p className="px-1 text-xs font-semibold uppercase tracking-wide text-zinc-400">
                  {view === 'requirements' ? 'Advisory notes' : 'Needs advisor review'}
                </p>
                {(view === 'requirements' ? warnings : reviewWarnings).map((w) => (
                  <PlannerWarning key={w.id} warning={w} />
                ))}
              </div>
            )}
          </aside>
        </div>
      </div>

      <CourseSearchDrawer open={searchOpen} onOpenChange={setSearchOpen} initialQuery={searchQuery} />
      <CourseDrawer />
      <ToastStack />
    </CourseDrawerProvider>
  )
}
