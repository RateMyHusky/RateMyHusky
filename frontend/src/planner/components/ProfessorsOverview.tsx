import { Star, ArrowRight } from 'lucide-react'
import { Card } from './ui/Card'
import { Badge } from './ui/Badge'
import { useActivePlan } from '../store/usePlannerStore'
import { useCourseDrawer } from '../context/CourseDrawerContext'
import { bestProfessor, ratingRange, useCourseProfessors } from '../lib/courseProfessors'
import { cn, ratingTone } from '../lib/utils'
import type { Course } from '../types'

function Row({ course, term }: { course: Course; term: string }) {
  const { openCourse } = useCourseDrawer()
  const professors = useCourseProfessors(course.code)
  const best = professors ? bestProfessor(professors) : undefined
  const range = professors ? ratingRange(professors) : null
  const chosen = course.professor
  const betterOption =
    chosen?.rating != null && best?.rating != null && best.rating - chosen.rating >= 0.5 && best.slug !== chosen.slug
      ? best
      : undefined

  return (
    <li>
      <button
        type="button"
        onClick={() => openCourse(course.id)}
        className="flex w-full flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3 text-left transition-colors hover:bg-zinc-50"
      >
        <div className="w-28 shrink-0 sm:w-40">
          <p className="text-sm font-medium text-zinc-800">{course.code}</p>
          <p className="truncate text-xs text-zinc-400">{term}</p>
        </div>

        <div className="min-w-[10rem] flex-1">
          {chosen ? (
            <p className="flex items-center gap-1.5 text-sm text-zinc-700">
              <Star className={cn('size-3.5 shrink-0 fill-current', ratingTone(chosen.rating))} />
              <span className="truncate font-medium">{chosen.name}</span>
              {chosen.rating != null && (
                <span className={cn('font-semibold', ratingTone(chosen.rating))}>{chosen.rating.toFixed(1)}</span>
              )}
              {chosen.difficulty != null && (
                <span className="text-xs text-zinc-400">difficulty {chosen.difficulty.toFixed(1)}</span>
              )}
            </p>
          ) : (
            <p className="text-sm text-zinc-400">
              {professors === undefined
                ? 'Loading…'
                : professors && professors.length
                  ? `${professors.length} professors${range ? ` · ${range[0].toFixed(1)}–${range[1].toFixed(1)}★` : ''}`
                  : 'No professor history'}
            </p>
          )}
          {betterOption && (
            <p className="mt-0.5 text-xs text-amber-700">
              {betterOption.name} is rated {betterOption.rating?.toFixed(1)}★ ({betterOption.numRatings} reviews)
            </p>
          )}
        </div>

        <span className="inline-flex shrink-0 items-center gap-1 text-xs font-medium text-accent-700">
          {chosen ? 'Change' : 'Compare'} <ArrowRight className="size-3" />
        </span>
      </button>
    </li>
  )
}

/** Every course still to be taken, with the professor chosen (or what's on offer). */
export function ProfessorsOverview() {
  const plan = useActivePlan()
  if (!plan) return null

  const groups = plan.semesters
    .filter((s) => s.status !== 'completed' && !s.isCoop)
    .map((s) => ({
      semester: s,
      courses: s.courseIds.map((id) => plan.coursesById[id]).filter((c): c is Course => !!c),
    }))
    .filter((g) => g.courses.length > 0)

  if (groups.length === 0) {
    return (
      <Card className="max-w-2xl p-8 text-center">
        <p className="text-sm font-medium text-zinc-700">No upcoming courses yet</p>
        <p className="mt-1 text-sm text-zinc-400">
          Add courses to your semesters, then compare the professors who teach them here.
        </p>
      </Card>
    )
  }

  return (
    <div className="max-w-3xl space-y-4">
      {groups.map(({ semester, courses }) => (
        <Card key={semester.id} className="overflow-hidden">
          <div className="flex items-center justify-between border-b border-zinc-100 px-4 py-2.5">
            <h3 className="text-sm font-semibold text-zinc-800">{semester.term}</h3>
            <Badge tone="neutral">{courses.filter((c) => c.professor).length}/{courses.length} chosen</Badge>
          </div>
          <ul className="divide-y divide-zinc-100">
            {courses.map((c) => (
              <Row key={c.id} course={c} term={semester.term} />
            ))}
          </ul>
        </Card>
      ))}
    </div>
  )
}
