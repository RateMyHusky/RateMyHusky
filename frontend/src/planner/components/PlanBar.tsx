import { useState } from 'react'
import { Check, MoreHorizontal, Plus, Search, Star } from 'lucide-react'
import { Button } from './ui/Button'
import { Modal } from './ui/Modal'
import { PlanSetupModal } from './PlanSetupModal'
import { useActivePlan, usePlannerStore } from '../store/usePlannerStore'
import { cn } from '../lib/utils'

export type PlanView = 'semesters' | 'professors' | 'requirements'

type Dialog = { kind: 'new' } | { kind: 'setup'; start: 'copy' | 'blank' } | { kind: 'rename' | 'delete'; planId: string } | null

type Start = 'copy' | 'blank'

const START_OPTIONS: { value: Start; label: string; hint: string }[] = [
  { value: 'copy', label: 'Copy of this plan', hint: 'Try a different path from where you are now.' },
  { value: 'blank', label: 'Blank plan', hint: 'Empty semesters. Add courses with search.' },
]

function StartChoiceModal({
  onChoose,
  onClose,
}: {
  onChoose: (start: Start) => void
  onClose: () => void
}) {
  const [start, setStart] = useState<Start>('copy')
  return (
    <Modal open onOpenChange={(open) => !open && onClose()} title="New plan" maxWidthClassName="max-w-sm">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault()
          onChoose(start)
        }}
      >
        <div className="space-y-2" role="radiogroup" aria-label="Start from">
          {START_OPTIONS.map((o) => (
            <button
              key={o.value}
              type="button"
              role="radio"
              aria-checked={start === o.value}
              onClick={() => setStart(o.value)}
              className={cn(
                'w-full rounded-lg px-3.5 py-2.5 text-left ring-1 ring-inset transition-colors',
                start === o.value ? 'bg-accent-50 ring-accent-300' : 'ring-zinc-200 hover:bg-zinc-50',
              )}
            >
              <p className="text-sm font-medium text-zinc-800">{o.label}</p>
              <p className="text-xs text-zinc-400">{o.hint}</p>
            </button>
          ))}
        </div>
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button variant="primary" type="submit">Continue</Button>
        </div>
      </form>
    </Modal>
  )
}

function RenameModal({ initialName, onSubmit, onClose }: { initialName: string; onSubmit: (name: string) => void; onClose: () => void }) {
  const [name, setName] = useState(initialName)
  return (
    <Modal open onOpenChange={(open) => !open && onClose()} title="Rename plan" maxWidthClassName="max-w-sm">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault()
          onSubmit(name)
          onClose()
        }}
      >
        <input
          autoFocus
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Plan name"
          className="w-full rounded-lg border border-zinc-200 bg-white px-3.5 py-2.5 text-sm outline-none focus:border-accent-400 focus:ring-2 focus:ring-accent-100"
        />
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button variant="primary" type="submit" disabled={!name.trim()}>Save</Button>
        </div>
      </form>
    </Modal>
  )
}

export function PlanBar({
  view,
  onViewChange,
  onOpenSearch,
}: {
  view: PlanView
  onViewChange: (view: PlanView) => void
  onOpenSearch: () => void
}) {
  const plans = usePlannerStore((s) => s.plans)
  const activePlanId = usePlannerStore((s) => s.activePlanId)
  const currentPlanId = usePlannerStore((s) => s.currentPlanId)
  const { setActivePlan, setCurrentPlan, createPlan, renamePlan, deletePlan } =
    usePlannerStore.getState()
  const active = useActivePlan()
  const [dialog, setDialog] = useState<Dialog>(null)
  const [menuPlanId, setMenuPlanId] = useState<string | null>(null)

  if (!active) return null
  const isCurrent = active.id === currentPlanId
  const target = dialog && 'planId' in dialog ? plans.find((p) => p.id === dialog.planId) : undefined

  function menuItem(label: string, onClick: () => void, danger = false) {
    return (
      <button
        type="button"
        className={cn(
          'w-full rounded-md px-3 py-2 text-left transition-colors hover:bg-zinc-50',
          danger ? 'text-red-600' : 'text-zinc-600',
        )}
        onClick={() => {
          setMenuPlanId(null)
          onClick()
        }}
      >
        {label}
      </button>
    )
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex min-w-0 flex-wrap items-center gap-1.5" role="tablist" aria-label="Plans">
          {plans.map((plan) => {
            const selected = plan.id === activePlanId
            return (
              <div
                key={plan.id}
                className={cn(
                  'relative inline-flex max-w-[260px] items-center rounded-full ring-1 ring-inset transition-colors',
                  selected ? 'bg-accent-50 text-accent-700 ring-accent-200' : 'text-zinc-500 ring-zinc-200 hover:bg-zinc-50',
                )}
              >
                <button
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  onClick={() => setActivePlan(plan.id)}
                  className="inline-flex min-w-0 items-center gap-1.5 rounded-full py-1.5 pl-3.5 pr-1.5 text-sm font-medium"
                >
                  {plan.id === currentPlanId && <Star className="size-3.5 shrink-0 fill-current" aria-label="Current plan" />}
                  <span className="truncate">{plan.name}</span>
                </button>
                <button
                  type="button"
                  onClick={() => setMenuPlanId(menuPlanId === plan.id ? null : plan.id)}
                  aria-label={`Options for ${plan.name}`}
                  aria-haspopup="menu"
                  aria-expanded={menuPlanId === plan.id}
                  className="mr-1 rounded-full p-1 opacity-70 transition-opacity hover:bg-black/5 hover:opacity-100"
                >
                  <MoreHorizontal className="size-4" />
                </button>
                {menuPlanId === plan.id && (
                  <>
                    <div className="fixed inset-0 z-10" onClick={() => setMenuPlanId(null)} />
                    <div
                      role="menu"
                      className="absolute left-0 top-full z-20 mt-1 w-52 rounded-lg bg-white p-1 text-sm font-normal text-zinc-600 shadow-lg ring-1 ring-zinc-200"
                    >
                      {menuItem('Rename plan', () => setDialog({ kind: 'rename', planId: plan.id }))}
                      {plan.id !== currentPlanId && menuItem('Mark as current plan', () => setCurrentPlan(plan.id))}
                      {menuItem('Delete plan', () => setDialog({ kind: 'delete', planId: plan.id }), true)}
                    </div>
                  </>
                )}
              </div>
            )
          })}
          <button
            type="button"
            onClick={() => setDialog({ kind: 'new' })}
            aria-label="New plan"
            className="inline-flex size-8 items-center justify-center rounded-full text-zinc-400 ring-1 ring-inset ring-zinc-200 transition-colors hover:bg-zinc-50 hover:text-zinc-700"
          >
            <Plus className="size-4" />
          </button>
        </div>

        <div className="ml-auto flex items-center gap-2">
          <div className="inline-flex rounded-lg bg-zinc-100 p-0.5 text-xs font-medium" role="group" aria-label="View">
            {(['semesters', 'professors', 'requirements'] as const).map((v) => (
              <button
                key={v}
                type="button"
                aria-pressed={view === v}
                onClick={() => onViewChange(v)}
                className={cn(
                  'rounded-md px-3 py-1.5 capitalize transition-colors',
                  view === v ? 'bg-white text-zinc-900 shadow-sm' : 'text-zinc-700 hover:text-zinc-900',
                )}
              >
                {v}
              </button>
            ))}
          </div>
          <Button size="sm" variant="primary" icon={<Search className="size-3.5" />} onClick={onOpenSearch}>
            Add course
          </Button>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-zinc-400">
        <span>
          {active.student.degree} · {active.student.campus} · Catalog Year {active.student.catalogYear}
        </span>
        {isCurrent ? (
          <span className="inline-flex items-center gap-1 font-medium text-accent-700">
            <Check className="size-3.5" /> Current plan
          </span>
        ) : (
          <button
            type="button"
            onClick={() => setCurrentPlan(active.id)}
            className="inline-flex items-center gap-1 font-medium text-accent-700 hover:underline"
          >
            <Star className="size-3.5" /> Mark as current plan
          </button>
        )}
      </div>

      {dialog?.kind === 'new' && (
        <StartChoiceModal
          onChoose={(start) => setDialog({ kind: 'setup', start })}
          onClose={() => setDialog(null)}
        />
      )}
      {dialog?.kind === 'setup' && (
        <PlanSetupModal start={dialog.start} onCreate={createPlan} onClose={() => setDialog(null)} />
      )}
      {dialog?.kind === 'rename' && target && (
        <RenameModal
          initialName={target.name}
          onSubmit={(name) => renamePlan(target.id, name)}
          onClose={() => setDialog(null)}
        />
      )}
      <Modal
        open={dialog?.kind === 'delete' && !!target}
        onOpenChange={(open) => !open && setDialog(null)}
        title={`Delete "${target?.name ?? ''}"?`}
        description={
          plans.length === 1
            ? 'This is your only plan. Deleting it takes you back to importing a degree audit.'
            : target?.id === currentPlanId
              ? 'This is your current plan. The next plan in the list becomes current.'
              : 'This can’t be undone.'
        }
        maxWidthClassName="max-w-sm"
      >
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setDialog(null)}>Cancel</Button>
          <Button
            variant="danger"
            onClick={() => {
              if (target) deletePlan(target.id)
              setDialog(null)
            }}
          >
            Delete plan
          </Button>
        </div>
      </Modal>
    </div>
  )
}
