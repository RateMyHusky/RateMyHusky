import { useActivePlan } from '../store/usePlannerStore'
import { usePlanRequirements } from '../lib/usePlanRequirements'
import { Card } from './ui/Card'
import { cn } from '../lib/utils'

function useDegreeStats() {
  const plan = useActivePlan()
  const semesters = plan?.semesters ?? []
  const courses = Object.values(plan?.coursesById ?? {})
  const completedCredits = courses.filter((c) => c.status === 'completed').reduce((sum, c) => sum + c.credits, 0)
  const plannedCredits = courses.filter((c) => c.status === 'planned').reduce((sum, c) => sum + c.credits, 0)
  const expectedCompletion = semesters.length > 0 ? semesters[semesters.length - 1].term : '—'
  return { completedCredits, plannedCredits, expectedCompletion }
}

function Stat({ label, value }: { label: string; value: string | number }) {
  return (
    <div>
      <p className="text-xl font-semibold text-zinc-900">{value}</p>
      <p className="text-xs text-zinc-400">{label}</p>
    </div>
  )
}

/** Two-tone: finished credits solid, planned ones lighter behind them. */
function Bar({ done, planned }: { done: number; planned: number }) {
  return (
    <div className="relative h-2 w-full overflow-hidden rounded-full bg-zinc-100">
      <div className="absolute inset-y-0 left-0 rounded-full bg-accent-200" style={{ width: `${Math.min(100, done + planned)}%` }} />
      <div className="absolute inset-y-0 left-0 rounded-full bg-accent-500" style={{ width: `${Math.min(100, done)}%` }} />
    </div>
  )
}

export function DegreeProgress({ compact = false }: { compact?: boolean }) {
  const stats = useDegreeStats()
  const { status, evaluation } = usePlanRequirements()

  return (
    <Card className={cn('p-5', compact ? '' : 'p-6')}>
      <h3 className="text-sm font-semibold text-zinc-900">Degree Progress</h3>

      <div className={cn('mt-4 grid gap-4', compact ? 'grid-cols-2' : 'grid-cols-4')}>
        <Stat label="Completed credits" value={stats.completedCredits} />
        <Stat label="Planned credits" value={stats.plannedCredits} />
        <Stat label="Requirements missing" value={evaluation ? evaluation.missing.length : '—'} />
        <Stat label="Expected completion" value={stats.expectedCompletion} />
      </div>

      {evaluation ? (
        <div className="mt-5 space-y-3">
          {evaluation.sections
            .filter((s) => s.total > 0)
            .map((section) => {
              const done = (section.done / section.total) * 100
              const planned = (section.planned / section.total) * 100
              return (
                <div key={section.title}>
                  <div className="mb-1 flex items-center justify-between gap-3 text-xs">
                    <span className="truncate font-medium text-zinc-600">{section.title}</span>
                    <span className="shrink-0 text-zinc-400">
                      {Math.round(done)}%{planned >= 1 && ` + ${Math.round(planned)}% planned`}
                    </span>
                  </div>
                  <Bar done={done} planned={planned} />
                </div>
              )
            })}
        </div>
      ) : (
        <p className="mt-5 text-xs leading-relaxed text-zinc-400">
          {status === 'loading'
            ? 'Checking your major…'
            : 'Choose your major to see progress toward its requirements.'}
        </p>
      )}

      <p className="mt-4 text-xs leading-relaxed text-zinc-400">
        Estimated by checking your plan against the catalog. Your official university degree audit remains the
        authoritative source.
      </p>
    </Card>
  )
}
