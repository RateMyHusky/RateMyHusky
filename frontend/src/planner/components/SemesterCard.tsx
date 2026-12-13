import { useState } from 'react'
import { useDroppable } from '@dnd-kit/core'
import { CheckCircle2, Briefcase, PenLine, Lock, Plus } from 'lucide-react'
import type { Course, PlannerWarningItem, Semester } from '../types'
import { CourseCard } from './CourseCard'
import { Badge } from './ui/Badge'
import { PlannerWarning } from './PlannerWarning'
import { Modal } from './ui/Modal'
import { CourseSearchPanel } from './CourseSearchPanel'
import { cn, creditLabel } from '../lib/utils'

export function SemesterCard({
  semester,
  courses,
  warnings,
}: {
  semester: Semester
  courses: Course[]
  warnings: PlannerWarningItem[]
}) {
  const [searchOpen, setSearchOpen] = useState(false)
  const isDraggableSemester = semester.status === 'planned' && !semester.isCoop
  const { setNodeRef, isOver } = useDroppable({ id: semester.id, disabled: !isDraggableSemester })

  const credits = courses.reduce((sum, c) => sum + c.credits, 0)
  const chosen = courses.filter((c) => c.professor && c.professor.difficulty != null)
  const avgDifficulty = chosen.length
    ? chosen.reduce((sum, c) => sum + (c.professor?.difficulty ?? 0), 0) / chosen.length
    : null
  const semesterWarnings = warnings.filter((w) => w.semesterId === semester.id)

  return (
    <div className="flex min-w-0 flex-col">
      <div className="mb-2.5 flex items-center justify-between px-0.5">
        <div>
          <h3 className="text-sm font-semibold text-zinc-800">{semester.term}</h3>
          <p className="text-xs text-zinc-400">
            {semester.isCoop ? 'Co-op' : creditLabel(credits)}
            {avgDifficulty != null && ` · avg difficulty ${avgDifficulty.toFixed(1)} (${chosen.length}/${courses.length} profs)`}
          </p>
        </div>
        {semester.status === 'completed' && (
          <Badge tone="green" icon={<CheckCircle2 className="size-3" />}>Completed</Badge>
        )}
        {semester.status === 'in-progress' && <Badge tone="blue">In Progress</Badge>}
        {semester.status === 'planned' && (
          <Badge tone="accent" icon={<PenLine className="size-3" />}>Planned</Badge>
        )}
      </div>

      <div
        ref={setNodeRef}
        data-semester-id={semester.id}
        className={cn(
          'flex min-h-[140px] flex-1 flex-col gap-2 rounded-2xl p-2.5 ring-1 ring-inset transition-colors',
          semester.status === 'completed' && 'bg-zinc-50/60 ring-zinc-100',
          semester.status === 'in-progress' && 'bg-sky-50/40 ring-sky-100',
          semester.status === 'planned' && !semester.isCoop && 'bg-planned-bg ring-planned-ring',
          isOver && 'ring-2 ring-accent-400 bg-accent-50',
        )}
      >
        {semester.isCoop ? (
          <div className="flex flex-1 flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-zinc-200 bg-white/60 py-8 text-center">
            <Briefcase className="size-5 text-zinc-400" />
            <p className="text-sm font-medium text-zinc-600">Co-op Work Experience</p>
          </div>
        ) : courses.length === 0 ? (
          <div className="flex flex-1 items-center justify-center rounded-xl border border-dashed border-zinc-200 py-8 text-center text-xs text-zinc-400">
            Drop a course here
          </div>
        ) : (
          courses.map((course) => (
            <CourseCard
              key={course.id}
              course={course}
              semesterId={semester.id}
              draggable={isDraggableSemester}
              hasWarning={warnings.some((w) => w.courseId === course.id)}
            />
          ))
        )}

        {isDraggableSemester && (
          <button
            type="button"
            onClick={() => setSearchOpen(true)}
            className="mt-auto flex items-center justify-center gap-1.5 rounded-xl border border-dashed border-accent-200 bg-white/60 py-2 text-xs font-medium text-accent-700 transition-colors hover:bg-accent-50"
          >
            <Plus className="size-3.5" /> Add course
          </button>
        )}

        {!isDraggableSemester && !semester.isCoop && (
          <div className="mt-1 flex items-center gap-1.5 px-1 text-[11px] text-zinc-400">
            <Lock className="size-3" />
            Locked — completed semesters can't be edited
          </div>
        )}
      </div>

      {semesterWarnings.length > 0 && (
        <div className="mt-2 space-y-1.5">
          {semesterWarnings.map((w) => (
            <PlannerWarning key={w.id} warning={w} compact />
          ))}
        </div>
      )}
      {isDraggableSemester && (
        <Modal open={searchOpen} onOpenChange={setSearchOpen} title={`Add to ${semester.term}`} maxWidthClassName="max-w-xl">
          <div className="max-h-[65vh] overflow-y-auto pr-1">
            <CourseSearchPanel semesterId={semester.id} />
          </div>
        </Modal>
      )}
    </div>
  )
}
