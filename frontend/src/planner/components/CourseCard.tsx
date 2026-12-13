import { useDraggable } from '@dnd-kit/core'
import { CSS } from '@dnd-kit/utilities'
import { GripVertical, AlertTriangle, Star } from 'lucide-react'
import type { Course } from '../types'
import { cn, ratingTone } from '../lib/utils'
import { bestProfessor, useCourseProfessors } from '../lib/courseProfessors'
import { useCourseDrawer } from '../context/CourseDrawerContext'

const REQUIREMENT_DOT: Record<string, string> = {
  'Major Requirement': 'bg-accent-500',
  'Math Requirement': 'bg-sky-500',
  'Writing Requirement': 'bg-amber-500',
  'General Education': 'bg-emerald-500',
  Elective: 'bg-zinc-400',
}

export function CourseCard({
  course,
  semesterId,
  draggable = false,
  hasWarning = false,
}: {
  course: Course
  semesterId: string
  draggable?: boolean
  hasWarning?: boolean
}) {
  const { openCourse } = useCourseDrawer()
  const professors = useCourseProfessors(course.status === 'completed' ? undefined : course.code)
  const best = professors ? bestProfessor(professors) : undefined
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({
    id: course.id,
    data: { semesterId },
    disabled: !draggable,
  })

  const style = transform ? { transform: CSS.Translate.toString(transform) } : undefined

  return (
    <div
      ref={setNodeRef}
      style={style}
      data-course-id={course.id}
      onClick={() => openCourse(course.id)}
      className={cn(
        'group flex cursor-pointer items-start gap-2 rounded-xl bg-white px-3 py-2.5 ring-1 ring-inset ring-zinc-100 transition-all hover:-translate-y-0.5 hover:shadow-md hover:ring-zinc-200',
        isDragging && 'opacity-50',
        course.status === 'completed' && 'bg-zinc-50/70',
      )}
    >
      {draggable && (
        <button
          {...attributes}
          {...listeners}
          onClick={(e) => e.stopPropagation()}
          className="mt-0.5 shrink-0 cursor-grab touch-none text-zinc-300 transition-colors hover:text-zinc-500 active:cursor-grabbing"
          aria-label={`Drag ${course.code}`}
        >
          <GripVertical className="size-3.5" />
        </button>
      )}
      <span className={cn('mt-1.5 size-1.5 shrink-0 rounded-full', REQUIREMENT_DOT[course.requirement ?? 'Elective'])} />
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1.5">
          <p className="truncate text-sm font-medium text-zinc-800">{course.code || 'New course'}</p>
          {hasWarning && <AlertTriangle className="size-3 shrink-0 text-amber-500" />}
        </div>
        <p className="truncate text-xs text-zinc-500">{course.title || 'Untitled'}</p>
        {course.professor ? (
          <p className="mt-0.5 flex items-center gap-1 truncate text-[11px] text-zinc-500">
            <Star className={cn('size-3 shrink-0 fill-current', ratingTone(course.professor.rating))} />
            <span className="truncate">{course.professor.name}</span>
            {course.professor.rating != null && (
              <span className={cn('shrink-0 font-semibold', ratingTone(course.professor.rating))}>
                {course.professor.rating.toFixed(1)}
              </span>
            )}
          </p>
        ) : (
          professors &&
          professors.length > 0 && (
            <p className="mt-0.5 truncate text-[11px] font-medium text-accent-700">
              {professors.length} professors{best?.rating != null && ` · best ${best.rating.toFixed(1)}★`} — compare
            </p>
          )
        )}
      </div>
      <span className="shrink-0 text-xs font-medium text-zinc-400">{course.credits}cr</span>
    </div>
  )
}
