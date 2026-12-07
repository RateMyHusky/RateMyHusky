import { useState } from 'react'
import { Bookmark, Check, ChevronDown, Plus, Star } from 'lucide-react'
import { Card } from './ui/Card'
import { Badge } from './ui/Badge'
import { Button } from './ui/Button'
import { SemesterPickerModal } from './SemesterPickerModal'
import { ProfessorCompare } from './ProfessorCompare'
import { bestProfessor, useCourseProfessors } from '../lib/courseProfessors'
import { usePlannerStore, useActivePlan } from '../store/usePlannerStore'
import { cn, ratingTone } from '../lib/utils'
import type { SearchCourse } from '../types'

/** With `semesterId`, the button adds straight to that semester instead of asking which one. */
export function SearchResultCard({ course, semesterId }: { course: SearchCourse; semesterId?: string }) {
  const [pickerOpen, setPickerOpen] = useState(false)
  const [showProfessors, setShowProfessors] = useState(false)
  const professors = useCourseProfessors(course.code)
  const best = professors ? bestProfessor(professors) : undefined
  const savedCourses = usePlannerStore((s) => s.savedCourses)
  const toggleSavedCourse = usePlannerStore((s) => s.toggleSavedCourse)
  const addCourseFromCatalog = usePlannerStore((s) => s.addCourseFromCatalog)
  const isSaved = savedCourses.some((c) => c.code === course.code)
  const plan = useActivePlan()
  const alreadyThere =
    !!semesterId &&
    !!plan?.semesters
      .find((s) => s.id === semesterId)
      ?.courseIds.some((id) => plan.coursesById[id]?.code === course.code)

  return (
    <>
      <Card className="p-4">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <p className="font-semibold text-zinc-900">{course.code}</p>
              <span className="text-xs text-zinc-400">{course.credits} credits</span>
            </div>
            <p className="text-sm text-zinc-600">{course.title}</p>
          </div>
          <button
            type="button"
            onClick={() => toggleSavedCourse(course)}
            className={cn(
              'shrink-0 rounded-md p-1.5 transition-colors',
              isSaved ? 'text-accent-500' : 'text-zinc-300 hover:text-zinc-500',
            )}
            aria-label={isSaved ? 'Unsave course' : 'Save course'}
          >
            <Bookmark className={cn('size-4', isSaved && 'fill-current')} />
          </button>
        </div>

        <p className="mt-2 line-clamp-4 text-sm leading-relaxed text-zinc-500">{course.description}</p>

        <div className="mt-3 flex flex-wrap items-center gap-1.5">
          {course.department && <Badge tone="accent">{course.department}</Badge>}
          {course.prerequisites && <Badge tone="neutral">Prereq: {course.prerequisites}</Badge>}
        </div>

        <button
          type="button"
          aria-expanded={showProfessors}
          onClick={() => setShowProfessors((v) => !v)}
          className="mt-3 flex w-full items-center justify-between rounded-lg bg-zinc-50 px-3 py-2 text-left text-xs transition-colors hover:bg-zinc-100"
        >
          <span className="flex items-center gap-1.5 text-zinc-600">
            <Star className="size-3.5 text-amber-700" />
            {professors === undefined && 'Loading professors…'}
            {professors === null && 'Professors unavailable'}
            {professors && professors.length === 0 && 'No professor history'}
            {professors && professors.length > 0 && (
              <>
                {professors.length} professors
                {best?.rating != null && (
                  <>
                    {' · best '}
                    <span className={cn('font-semibold', ratingTone(best.rating))}>{best.rating.toFixed(1)}★</span>
                    {` ${best.name}`}
                  </>
                )}
              </>
            )}
          </span>
          <ChevronDown className={cn('size-3.5 text-zinc-400 transition-transform', showProfessors && 'rotate-180')} />
        </button>
        {showProfessors && (
          <div className="mt-2">
            <ProfessorCompare code={course.code} />
          </div>
        )}

        <Button
          size="sm"
          variant="primary"
          className="mt-3.5"
          icon={alreadyThere ? <Check className="size-3.5" /> : <Plus className="size-3.5" />}
          disabled={alreadyThere}
          onClick={() => (semesterId ? addCourseFromCatalog(course, semesterId) : setPickerOpen(true))}
        >
          {alreadyThere ? 'Added' : semesterId ? 'Add' : 'Add to Plan'}
        </Button>
      </Card>

      <SemesterPickerModal
        open={pickerOpen}
        onOpenChange={setPickerOpen}
        onSelect={(semesterId) => {
          addCourseFromCatalog(course, semesterId)
          setPickerOpen(false)
        }}
      />
    </>
  )
}
