import { Star } from 'lucide-react'
import { Card } from './ui/Card'
import { useActivePlan } from '../store/usePlannerStore'
import { useCourseDrawer } from '../context/CourseDrawerContext'
import { cn, ratingTone } from '../lib/utils'

/** Rail card: how many upcoming courses have a professor chosen, and how those picks rate. */
export function ProfessorPicks() {
  const plan = useActivePlan()
  const { openCourse } = useCourseDrawer()
  if (!plan) return null

  const upcoming = plan.semesters
    .filter((s) => s.status !== 'completed' && !s.isCoop)
    .flatMap((s) => s.courseIds.map((id) => plan.coursesById[id]))
    .filter((c): c is NonNullable<typeof c> => !!c)
  const picked = upcoming.filter((c) => c.professor)
  const missing = upcoming.filter((c) => !c.professor)
  const rated = picked.filter((c) => c.professor?.rating != null)
  const avgRating = rated.length ? rated.reduce((n, c) => n + (c.professor?.rating ?? 0), 0) / rated.length : null
  const hard = picked.filter((c) => c.professor?.difficulty != null)
  const avgDifficulty = hard.length ? hard.reduce((n, c) => n + (c.professor?.difficulty ?? 0), 0) / hard.length : null

  return (
    <Card className="p-5">
      <h3 className="text-sm font-semibold text-zinc-900">Your professor picks</h3>
      {upcoming.length === 0 ? (
        <p className="mt-2 text-xs leading-relaxed text-zinc-400">
          Add courses to your plan, then compare the professors who teach them.
        </p>
      ) : (
        <>
          <div className="mt-3 grid grid-cols-3 gap-3">
            <div>
              <p className="text-xl font-semibold text-zinc-900">
                {picked.length}/{upcoming.length}
              </p>
              <p className="text-xs text-zinc-400">chosen</p>
            </div>
            <div>
              <p className={cn('text-xl font-semibold', ratingTone(avgRating))}>{avgRating?.toFixed(1) ?? '—'}</p>
              <p className="text-xs text-zinc-400">avg rating</p>
            </div>
            <div>
              <p className="text-xl font-semibold text-zinc-900">{avgDifficulty?.toFixed(1) ?? '—'}</p>
              <p className="text-xs text-zinc-400">avg difficulty</p>
            </div>
          </div>

          {missing.length > 0 && (
            <div className="mt-4">
              <p className="mb-1.5 text-xs font-medium text-zinc-500">Still to compare</p>
              <ul className="space-y-1">
                {missing.slice(0, 6).map((c) => (
                  <li key={c.id}>
                    <button
                      type="button"
                      onClick={() => openCourse(c.id)}
                      className="flex w-full items-center justify-between rounded-lg px-2 py-1.5 text-left text-xs text-zinc-600 transition-colors hover:bg-zinc-50"
                    >
                      <span className="truncate font-medium">{c.code}</span>
                      <span className="inline-flex shrink-0 items-center gap-1 text-accent-700">
                        <Star className="size-3" /> Compare
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
              {missing.length > 6 && <p className="mt-1 px-2 text-[11px] text-zinc-400">+{missing.length - 6} more</p>}
            </div>
          )}
        </>
      )}
    </Card>
  )
}
