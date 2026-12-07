import { useState } from 'react'
import { Trash2, ArrowRightLeft } from 'lucide-react'
import { Drawer } from './ui/Drawer'
import { Badge } from './ui/Badge'
import { ProvenanceBadge } from './ui/ProvenanceBadge'
import { Button } from './ui/Button'
import { SemesterPickerModal } from './SemesterPickerModal'
import { ProfessorCompare } from './ProfessorCompare'
import { useCourseDrawer } from '../context/CourseDrawerContext'
import { usePlannerStore, useActivePlan } from '../store/usePlannerStore'
import { creditLabel } from '../lib/utils'

const STATUS_LABEL: Record<string, string> = {
  completed: 'Completed',
  'in-progress': 'In Progress',
  planned: 'Planned',
}

export function CourseDrawer() {
  const { selectedCourseId, closeCourse } = useCourseDrawer()
  const plan = useActivePlan()
  const coursesById = plan?.coursesById ?? {}
  const semesters = plan?.semesters ?? []
  const moveCourse = usePlannerStore((s) => s.moveCourse)
  const removeCourseFromPlan = usePlannerStore((s) => s.removeCourseFromPlan)
  const setCourseProfessor = usePlannerStore((s) => s.setCourseProfessor)
  const pushToast = usePlannerStore((s) => s.pushToast)
  const [pickerOpen, setPickerOpen] = useState(false)

  const course = selectedCourseId ? coursesById[selectedCourseId] : null
  const currentSemester = course
    ? semesters.find((s) => s.courseIds.includes(course.id))
    : undefined
  const canEdit = course?.status === 'planned' && currentSemester?.status === 'planned' && !currentSemester.isCoop

  return (
    <>
      <Drawer open={!!course} onOpenChange={(open) => !open && closeCourse()} title={course?.code ?? ''}>
        {course && (
          <div className="space-y-5">
            <div>
              <p className="text-lg font-medium text-zinc-800">{course.title}</p>
              <p className="mt-1 text-sm text-zinc-400">{creditLabel(course.credits)}</p>
            </div>

            <div className="flex flex-wrap gap-1.5">
              {course.requirement && <Badge tone="accent">{course.requirement}</Badge>}
              <ProvenanceBadge source={course.source} />
            </div>

            <div className="rounded-2xl bg-zinc-50/70 p-4 ring-1 ring-inset ring-zinc-100">
              <h4 className="text-sm font-semibold text-zinc-900">Who should teach you this?</h4>
              <p className="mb-3 mt-0.5 text-xs text-zinc-400">
                Compare the professors who've taught {course.code}, then choose one for your plan.
              </p>
              <ProfessorCompare
                code={course.code}
                chosen={course.professor}
                onChoose={course.status === 'completed' ? undefined : (p) => setCourseProfessor(course.id, p)}
              />
            </div>

            <dl className="space-y-3 border-t border-zinc-100 pt-4 text-sm">
              <div className="flex justify-between gap-4">
                <dt className="text-zinc-400">Prerequisites</dt>
                <dd className="text-right text-zinc-700">
                  {course.prerequisites || (course.prereqCodes?.length ? course.prereqCodes.join(', ') : 'None')}
                </dd>
              </div>
              <div className="flex justify-between gap-4">
                <dt className="text-zinc-400">Status</dt>
                <dd className="text-right text-zinc-700">
                  {STATUS_LABEL[course.status]}
                  {currentSemester ? ` — ${currentSemester.term}` : ''}
                </dd>
              </div>
              <div className="flex justify-between gap-4">
                <dt className="text-zinc-400">Source</dt>
                <dd className="text-right text-zinc-700">{course.catalogRef ?? '2024–25 Academic Catalog'}</dd>
              </div>
            </dl>

            {course.description && (
              <p className="border-t border-zinc-100 pt-4 text-sm leading-relaxed text-zinc-500">{course.description}</p>
            )}

            {canEdit && currentSemester && (
              <div className="flex flex-col gap-2 border-t border-zinc-100 pt-4">
                <Button icon={<ArrowRightLeft className="size-3.5" />} onClick={() => setPickerOpen(true)}>
                  Move Course
                </Button>
                <Button
                  variant="danger"
                  icon={<Trash2 className="size-3.5" />}
                  onClick={() => {
                    removeCourseFromPlan(course.id)
                    pushToast(`${course.code} removed from plan.`)
                    closeCourse()
                  }}
                >
                  Remove from Plan
                </Button>
              </div>
            )}
          </div>
        )}
      </Drawer>

      {course && currentSemester && (
        <SemesterPickerModal
          open={pickerOpen}
          onOpenChange={setPickerOpen}
          excludeSemesterId={currentSemester.id}
          onSelect={(semesterId) => {
            moveCourse(course.id, currentSemester.id, semesterId)
            setPickerOpen(false)
            pushToast(`${course.code} moved to ${semesters.find((s) => s.id === semesterId)?.term}.`)
          }}
        />
      )}
    </>
  )
}
