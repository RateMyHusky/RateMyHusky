import { Plus } from 'lucide-react'
import { Card } from './ui/Card'
import { Button } from './ui/Button'
import { MajorPicker } from './MajorPicker'
import { ConcentrationSelect } from './ConcentrationSelect'
import { usePlanRequirements } from '../lib/usePlanRequirements'
import { useActivePlan } from '../store/usePlannerStore'

const SHOWN = 8

/** Rail card: what the major still needs that the plan doesn't cover. */
export function MissingCourses({
  onSearch,
  onSeeAll,
}: {
  onSearch: (code: string) => void
  onSeeAll: () => void
}) {
  const plan = useActivePlan()
  const { status, program, evaluation, major } = usePlanRequirements()
  if (!plan) return null

  return (
    <Card className="p-5">
      <h3 className="text-sm font-semibold text-zinc-900">Missing for your major</h3>
      {major && <p className="mt-0.5 text-xs text-zinc-400">{major}</p>}

      {status === 'loading' && <p className="mt-3 text-xs text-zinc-400">Checking the catalog…</p>}
      {status === 'error' && (
        <p className="mt-3 text-xs text-zinc-500">Couldn't load this major's requirements right now.</p>
      )}
      {status === 'none' && (
        <div className="mt-3 space-y-2.5">
          <p className="text-xs leading-relaxed text-zinc-500">
            {major
              ? "We don't have the catalog's requirements for this major yet. Pick one from the list to check your plan."
              : 'Choose your major to see what your plan is missing.'}
          </p>
          <MajorPicker trigger="Choose your major" />
        </div>
      )}

      {status === 'ready' && program && evaluation && (
        <div className="mt-3 space-y-3">
          <ConcentrationSelect program={program} value={plan.student.concentration} />
          {evaluation.missing.length === 0 ? (
            <p className="text-xs leading-relaxed text-emerald-700">
              Your plan covers every requirement we could check.
            </p>
          ) : (
            <>
              <p className="text-xs text-zinc-500">
                {evaluation.missing.length} requirement{evaluation.missing.length === 1 ? '' : 's'} not covered yet
              </p>
              <ul className="space-y-1.5">
                {evaluation.missing.slice(0, SHOWN).map((m, i) => (
                  <li key={`${m.label}-${i}`} className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="text-xs leading-snug text-zinc-700">{m.label}</p>
                      <p className="truncate text-[11px] text-zinc-400">{m.areaTitle ?? m.sectionTitle}</p>
                    </div>
                    {m.searchCode && (
                      <Button
                        size="sm"
                        variant="secondary"
                        className="shrink-0 !px-2 !py-1"
                        icon={<Plus className="size-3" />}
                        onClick={() => m.searchCode && onSearch(m.searchCode)}
                        aria-label={`Search for ${m.searchCode}`}
                      >
                        Add
                      </Button>
                    )}
                  </li>
                ))}
              </ul>
              {evaluation.missing.length > SHOWN && (
                <button
                  type="button"
                  onClick={onSeeAll}
                  className="text-xs font-medium text-accent-700 hover:underline"
                >
                  See all {evaluation.missing.length}
                </button>
              )}
            </>
          )}
          <p className="text-[11px] leading-relaxed text-zinc-400">
            Checked against the{' '}
            <a href={program.url} target="_blank" rel="noreferrer" className="underline">
              catalog's requirements
            </a>{' '}
            ({program.edition === 'current' ? 'current edition' : `${program.edition} edition`}). Your official
            degree audit is the authority.
          </p>
        </div>
      )}
    </Card>
  )
}
