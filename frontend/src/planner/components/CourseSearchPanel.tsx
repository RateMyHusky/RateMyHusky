import { useEffect, useState } from 'react'
import { Bookmark, Search } from 'lucide-react'
import { SearchResultCard } from './CourseSearch'
import { usePlannerStore } from '../store/usePlannerStore'
import { fetchPlannerCourses } from '../../api/api'
import { cn } from '../lib/utils'
import type { SearchCourse } from '../types'

const DEBOUNCE_MS = 250

/** Search box, saved filter and results. With `semesterId`, results add straight to that semester. */
export function CourseSearchPanel({ semesterId, initialQuery = '' }: { semesterId?: string; initialQuery?: string }) {
  const [query, setQuery] = useState(initialQuery)
  const [savedOnly, setSavedOnly] = useState(false)
  // Results are tagged with the query they answer, so a stale list is never shown for a new one.
  const [answer, setAnswer] = useState<{ q: string; courses: SearchCourse[] } | null>(null)
  const [failedQ, setFailedQ] = useState<string | null>(null)
  const savedCourses = usePlannerStore((s) => s.savedCourses)

  const q = query.trim()

  useEffect(() => {
    if (!q) return
    let stale = false
    const timer = setTimeout(() => {
      fetchPlannerCourses(q)
        .then((courses) => !stale && setAnswer({ q, courses }))
        .catch(() => !stale && setFailedQ(q))
    }, DEBOUNCE_MS)
    return () => {
      stale = true
      clearTimeout(timer)
    }
  }, [q])

  // With no query, whatever was fetched earlier is not shown.
  const answered = answer?.q === q
  const failed = failedQ === q
  const loading = !!q && !answered && !failed
  const fetched = answered ? answer.courses : []
  const shown = savedOnly
    ? savedCourses.filter(
        (c) => !q || c.code.toLowerCase().includes(q.toLowerCase()) || c.title.toLowerCase().includes(q.toLowerCase()),
      )
    : fetched

  let message: string | null = null
  if (savedOnly) {
    if (shown.length === 0) message = 'No saved courses match. Bookmark a course to find it here.'
  } else if (!q) message = 'Search every Northeastern course by code, title or topic.'
  else if (failed) message = "Couldn't reach the course catalog. Try again in a moment."
  else if (loading && shown.length === 0) message = 'Searching…'
  else if (shown.length === 0) message = `No courses match "${q}".`

  return (
    <>
      <div className="relative">
        <Search className="pointer-events-none absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-zinc-400" />
        <input
          autoFocus
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="e.g. CS 3500, linear algebra"
          className="w-full rounded-xl border border-zinc-200 bg-white py-2.5 pl-10 pr-4 text-sm outline-none transition-shadow focus:border-accent-400 focus:ring-2 focus:ring-accent-100"
        />
      </div>
      <button
        type="button"
        aria-pressed={savedOnly}
        onClick={() => setSavedOnly((v) => !v)}
        className={cn(
          'mt-3 inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium ring-1 ring-inset transition-colors',
          savedOnly ? 'bg-accent-50 text-accent-700 ring-accent-200' : 'text-zinc-500 ring-zinc-200 hover:bg-zinc-50',
        )}
      >
        <Bookmark className={cn('size-3', savedOnly && 'fill-current')} /> Saved only
      </button>

      <div className="mt-4 space-y-3">
        {message && <p className="py-10 text-center text-sm text-zinc-400">{message}</p>}
        {!message && shown.map((course) => <SearchResultCard key={course.code} course={course} semesterId={semesterId} />)}
      </div>
    </>
  )
}
