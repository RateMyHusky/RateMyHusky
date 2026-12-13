import { CheckCircle2, CircleDot, Circle, CircleDashed, Plus, type LucideIcon } from 'lucide-react'
import { Card } from './ui/Card'
import { Button } from './ui/Button'
import { MajorPicker } from './MajorPicker'
import { ConcentrationSelect } from './ConcentrationSelect'
import { useActivePlan } from '../store/usePlannerStore'
import { useCourseDrawer } from '../context/CourseDrawerContext'
import { usePlanRequirements } from '../lib/usePlanRequirements'
import { describeAlts, spaced, type ItemResult, type ItemState } from '../lib/requirements'
import { cn } from '../lib/utils'

const STATE_CONFIG: Record<Exclude<ItemState, 'info'>, { icon: LucideIcon; classes: string }> = {
  done: { icon: CheckCircle2, classes: 'text-emerald-500' },
  planned: { icon: CircleDot, classes: 'text-accent-500' },
  partial: { icon: CircleDashed, classes: 'text-amber-500' },
  missing: { icon: Circle, classes: 'text-zinc-300' },
}

function itemLabel(r: ItemResult) {
  const { item } = r
  if (item.k === 'course') return describeAlts(item.alts)
  if (item.k === 'choose') return item.label.replace(/:\s*$/, '')
  if (item.k === 'credits') return item.text
  return item.text
}

function optionNames(r: ItemResult) {
  if (r.item.k !== 'choose') return ''
  const names = r.item.options.slice(0, 5).map((o) =>
    o.range ? `any ${o.range.subject} ${o.range.min}+` : (o.alts?.[0].codes.map(spaced).join(' + ') ?? ''),
  )
  return names.join(', ') + (r.item.options.length > 5 ? `, +${r.item.options.length - 5} more` : '')
}

function searchCode(r: ItemResult) {
  const { item } = r
  if (item.k === 'course') return item.alts[0].codes[0]
  if (item.k === 'choose') return item.options.find((o) => o.alts)?.alts?.[0].codes[0]
  return undefined
}

export function RequirementList({ onSearch }: { onSearch: (code: string) => void }) {
  const plan = useActivePlan()
  const { openCourse } = useCourseDrawer()
  const { status, program, evaluation, major } = usePlanRequirements()
  if (!plan) return null

  if (status !== 'ready' || !program || !evaluation) {
    return (
      <Card className="p-6">
        <h3 className="text-sm font-semibold text-zinc-900">Requirements</h3>
        {status === 'loading' && <p className="mt-2 text-sm text-zinc-400">Checking the catalog…</p>}
        {status === 'error' && (
          <p className="mt-2 text-sm text-zinc-500">Couldn't load this major's requirements right now.</p>
        )}
        {status === 'none' && (
          <div className="mt-2 space-y-3">
            <p className="text-sm text-zinc-500">
              {major
                ? `We don't have the catalog's requirements for "${major}". Choose your major from the catalog's list to check your plan.`
                : 'Choose your major to check your plan against its requirements.'}
            </p>
            <MajorPicker trigger="Choose your major" />
          </div>
        )}
      </Card>
    )
  }

  return (
    <div className="space-y-5">
      <Card className="p-5">
        <p className="text-sm font-semibold text-zinc-900">{major}</p>
        <p className="mt-0.5 text-xs text-zinc-400">
          {program.totalHours ? `${program.totalHours} total credits · ` : ''}
          {evaluation.missing.length} requirement{evaluation.missing.length === 1 ? '' : 's'} not covered yet
        </p>
        <div className="mt-3 max-w-xs">
          <ConcentrationSelect program={program} value={plan.student.concentration} />
        </div>
      </Card>

      {evaluation.sections.map((section) => (
        <Card key={section.title} className="p-5">
          <h3 className="text-sm font-semibold text-zinc-900">{section.title}</h3>
          {section.areas.map((area, ai) => (
            <div key={`${area.title}-${ai}`} className="mt-3">
              {area.title && (
                <p className="text-xs font-semibold uppercase tracking-wide text-zinc-400">{area.title}</p>
              )}
              <ul className="mt-1 divide-y divide-zinc-50">
                {area.items.map((r, ii) => {
                  if (r.state === 'info') {
                    return (
                      <li key={ii} className="py-2 text-xs italic leading-relaxed text-zinc-400">
                        {itemLabel(r)}
                      </li>
                    )
                  }
                  const { icon: Icon, classes } = STATE_CONFIG[r.state]
                  const code = searchCode(r)
                  const open = r.state === 'missing' || r.state === 'partial'
                  const matched = r.matches[0]
                  return (
                    <li key={ii} className="flex items-start justify-between gap-3 py-2.5">
                      <div className="flex min-w-0 items-start gap-2.5">
                        <Icon className={cn('mt-0.5 size-4 shrink-0', classes)} />
                        <div className="min-w-0">
                          <p className="text-sm text-zinc-700">{itemLabel(r)}</p>
                          {r.item.k === 'choose' && (
                            <p className="mt-0.5 text-xs text-zinc-400">
                              {r.item.n !== null ? `${r.have} of ${r.need} chosen` : `${r.have} of ${r.need} credits`}
                              {open && ` · ${optionNames(r)}`}
                            </p>
                          )}
                          {r.item.k === 'credits' && (
                            <p className="mt-0.5 text-xs text-zinc-400">
                              {r.have} of {r.need} credits from your other courses
                            </p>
                          )}
                        </div>
                      </div>
                      {matched && !open ? (
                        <button
                          type="button"
                          onClick={() => openCourse(matched.courseId)}
                          className="shrink-0 text-xs font-medium text-zinc-500 hover:text-zinc-800"
                        >
                          {r.matches.map((m) => spaced(m.code)).join(', ')}
                        </button>
                      ) : open && code ? (
                        <Button
                          size="sm"
                          variant="secondary"
                          className="shrink-0 !px-2 !py-1"
                          icon={<Plus className="size-3" />}
                          onClick={() => onSearch(code)}
                        >
                          Add
                        </Button>
                      ) : null}
                    </li>
                  )
                })}
              </ul>
            </div>
          ))}
        </Card>
      ))}
    </div>
  )
}
